"""Companion web app: pages render, profiles change, reminders are spoken once."""
import json
from datetime import datetime

import pytest

from history import load_sessions
from profiles import add_user, load_profiles, set_reminders
from web import check_reminders, create_app, next_dose


@pytest.fixture
def env(tmp_path):
    sessions, profiles = tmp_path / "sessions", str(tmp_path / "profiles.json")
    sessions.mkdir()
    app = create_app(str(sessions), profiles)
    app.config["TESTING"] = True
    return app.test_client(), sessions, profiles


def session(root, name, user, started, outcomes, demo=False, arm=True):
    d = root / name
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"user": user, "arm": arm, "started": started, "demo": demo}))
    (d / "trials.jsonl").write_text("".join(
        json.dumps({"event": "result", "outcome": o, "t": started + i, "err_up": 0.2, "err_side": 0.1,
                    "eye": "eye_l"}) + "\n" for i, o in enumerate(outcomes)))


def today(h, m):
    d = datetime.now()
    return datetime(d.year, d.month, d.day, h, m).timestamp()


def test_pages_render_with_no_data(env):
    c, _, _ = env
    assert c.get("/").status_code == 200
    assert c.get("/family").status_code == 200


def test_add_user_and_dashboard(env):
    c, _, profiles = env
    r = c.post("/users", data={"name": " Mary Jane "})
    assert r.status_code == 302 and r.headers["Location"].endswith("/u/Mary%20Jane")
    page = c.get("/u/Mary%20Jane")
    assert page.status_code == 200 and b"Mary Jane" in page.data
    assert c.post("/users", data={"name": "<b>x"}).status_code == 400
    assert c.get("/u/Nobody").status_code == 404
    assert "Mary Jane" in load_profiles(profiles)["users"]


def test_use_sets_active(env):
    c, _, profiles = env
    add_user(profiles, "Alex")
    r = c.post("/u/Alex/use")
    assert r.status_code == 302 and load_profiles(profiles)["active"] == "Alex"
    assert c.post("/u/Nobody/use").status_code == 404


def test_reminders_add_remove(env):
    c, _, profiles = env
    add_user(profiles, "Alex")
    c.post("/u/Alex/reminders", data={"add": "08:00"})
    c.post("/u/Alex/reminders", data={"add": "20:00"})
    c.post("/u/Alex/reminders", data={"remove": "08:00"})
    assert load_profiles(profiles)["users"]["Alex"]["reminders"] == ["20:00"]
    assert b"20:00" in c.get("/u/Alex/reminders").data


def test_welcome_hides_stats_progress_shows_them(env):
    c, sessions, profiles = env
    add_user(profiles, "Demo")
    session(sessions, "demo_1", "Demo", 1e9, ["hit", "miss", "hit", "miss"], demo=True)
    welcome = c.get("/u/Demo").data
    assert b"Hello, Demo" in welcome and b"See my progress" in welcome and b"50%" not in welcome
    progress = c.get("/u/Demo/progress")
    assert progress.status_code == 200 and b"demo data" in progress.data and b"50%" in progress.data
    assert c.get("/u/Nobody/progress").status_code == 404
    add_user(profiles, "Alex")
    session(sessions, "real", "Alex", 1.1e9, ["hit"])
    assert b"demo data" not in c.get("/u/Alex/progress").data


def test_next_dose_message():
    assert next_dose([]) == ("none", "No reminders set")
    assert next_dose([("08:00", "taken"), ("20:00", "upcoming")]) == ("upcoming", "Next eye drops at 20:00")
    assert next_dose([("08:00", "missed"), ("13:00", "due")]) == ("due", "It's time for your eye drops")
    assert next_dose([("08:00", "taken"), ("20:00", "taken")]) == ("done", "All done for today")
    assert next_dose([("08:00", "missed")]) == ("missed", "Missed today at 08:00")


def test_family_shows_taken_and_missed(env):
    c, sessions, profiles = env
    set_reminders(profiles, "Alex", ["00:00", "23:59"])
    session(sessions, "s", "Alex", today(0, 5), ["hit"])
    page = c.get("/family").data
    assert b"Alex" in page and b"taken" in page
    set_reminders(profiles, "Sam", ["00:00"])
    if datetime.now().hour >= 3:  # 00:00 + 2 h has passed
        assert b"missed" in c.get("/family").data


def test_check_reminders_once_and_not_stale(tmp_path):
    p = str(tmp_path / "profiles.json")
    set_reminders(p, "Alex", ["08:00"])
    prof, said = load_profiles(p), []
    day = datetime(2026, 11, 29)
    at = lambda h, m, s=0: day.replace(hour=h, minute=m, second=s).timestamp()  # noqa: E731
    spoken = set()
    assert check_reminders(prof, [], at(8, 0, 30), spoken, said.append) == ["Alex, it's time for your eye drops."]
    assert check_reminders(prof, [], at(8, 1), spoken, said.append) == []
    assert said == ["Alex, it's time for your eye drops."]
    assert check_reminders(prof, [], at(8, 15), set(), said.append) == []  # server started late: stay quiet
    (tmp_path / "s" / "x").mkdir(parents=True)
    (tmp_path / "s" / "x" / "meta.json").write_text(json.dumps({"user": "Alex", "started": at(7, 50)}))
    (tmp_path / "s" / "x" / "trials.jsonl").write_text(json.dumps({"event": "result", "outcome": "hit", "t": 1}) + "\n")
    taken = load_sessions(str(tmp_path / "s"))
    assert check_reminders(prof, taken, at(8, 0, 30), set(), said.append) == []


def test_live_with_no_sessions(env):
    c, _, _ = env
    r = c.get("/api/live")
    assert r.status_code == 200 and r.get_json() == {"session": None}
    assert r.headers["Cache-Control"] == "no-store"
    assert c.get("/live").status_code == 200


def test_live_follows_newest_real_session(env):
    c, sessions, _ = env
    session(sessions, "20260101_080000", "Alex", 1000.0, ["hit"])
    session(sessions, "demo_20260102_080000", "Demo", 9000.0, ["hit", "hit"], demo=True)  # never "live"
    session(sessions, "20260101_090000", "Mary", 2000.0, ["miss", "hit", "miss"])
    st = c.get("/api/live").get_json()
    assert st["session"] == "20260101_090000" and st["user"] == "Mary" and st["running"] is True
    assert (st["n"], st["hits"], st["misses"]) == (3, 1, 2)
    assert [x["outcome"] for x in st["recent"]] == ["miss", "hit", "miss"]  # newest first
    assert st["recent"][0]["line"] == "Missed the eye" and st["recent"][0]["eye"] == "left eye"

    # A new drop appended by the rig shows up on the next poll; summary.json means it has ended.
    d = sessions / "20260101_090000"
    with open(d / "trials.jsonl", "a") as f:
        f.write(json.dumps({"event": "result", "trial": 4, "outcome": "hit", "hint": None, "t": 2010.0}) + "\n")
    (d / "summary.json").write_text("{}")
    st = c.get("/api/live").get_json()
    assert st["n"] == 4 and st["recent"][0]["outcome"] == "hit" and st["running"] is False


def test_live_snapshot_image(env):
    c, sessions, _ = env
    session(sessions, "20260101_090000", "Mary", 2000.0, [])
    d = sessions / "20260101_090000"
    (d / "trials.jsonl").write_text(json.dumps({"event": "result", "trial": 1, "outcome": "hit"}) + "\n")
    assert c.get("/api/live").get_json()["recent"][0]["img"] is None  # no picture saved yet
    (d / "trial_001.png").write_bytes(b"\x89PNG fake")
    img = c.get("/api/live").get_json()["recent"][0]["img"]
    assert img == "/live/img/20260101_090000/1.png"
    assert c.get(img).data == b"\x89PNG fake"
    assert c.get("/live/img/20260101_090000/2.png").status_code == 404
    assert c.get("/live/img/..%2F..%2Fetc/1.png").status_code == 404
