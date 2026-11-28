"""Per-user progress stats and reminder status, read from session folders."""
import json
from datetime import date, datetime

from history import load_sessions, reminder_status, session_stats, user_stats


def make_session(root, name, meta=None, trials=(), raw_lines=()):
    d = root / name
    d.mkdir(parents=True)
    if meta is not None:
        (d / "meta.json").write_text(json.dumps(meta))
    lines = [json.dumps({"event": "result", **t}) for t in trials] + list(raw_lines)
    (d / "trials.jsonl").write_text("".join(x + "\n" for x in lines))
    return d


def trial(outcome, t=0.0, up=None, side=None, eye=None):
    return {"outcome": outcome, "t": t, "err_up": up, "err_side": side, "eye": eye}


def ts(h, m, day=29):
    return datetime(2026, 11, day, h, m).timestamp()


def alex_session(root, i, hits, n=5, arm=True, user="Alex", started=None):
    trials = [trial("hit" if k < hits else "miss", t=(started or i) + k) for k in range(n)]
    return make_session(root, f"s{i:02d}", {"user": user, "arm": arm, "started": started or float(i), "demo": False},
                        trials)


def test_load_handles_legacy_and_broken_folders(tmp_path):
    make_session(tmp_path, "20261128_153539")  # no meta.json, no drops (old rig version)
    make_session(tmp_path, "s1", {"user": "Alex", "arm": True, "started": 2e9, "demo": False},
                 [trial("hit")], raw_lines=["{garbage", '{"event": "calibration", "outcome": "hit"}'])
    make_session(tmp_path, "s2", {"user": "Sam", "arm": False, "started": 2.1e9, "demo": False}, [trial("miss")])
    (tmp_path / "not_a_dir.txt").write_text("x")
    ss = load_sessions(str(tmp_path))
    assert [s["user"] for s in ss] == ["Unassigned", "Alex", "Sam"]
    assert ss[0]["started"] == datetime(2026, 11, 28, 15, 35, 39).timestamp() and ss[0]["arm"] is None
    assert len(ss[1]["trials"]) == 1  # garbage and the calibration drop are skipped


def test_load_missing_root_is_empty(tmp_path):
    assert load_sessions(str(tmp_path / "nope")) == []


def test_session_stats_counts_and_distance(tmp_path):
    make_session(tmp_path, "s", {"user": "A", "arm": True, "started": 1.0, "demo": False},
                 [trial("hit", up=0.3, side=0.4), trial("miss", up=3, side=4), trial("miss")])
    st = session_stats(load_sessions(str(tmp_path))[0])
    assert (st["n"], st["hits"], st["misses"], st["hit_rate"], st["avg_dist"]) == (3, 1, 2, 0.33, 2.75)


def test_user_stats_first_vs_recent(tmp_path):
    for i, hits in enumerate([1, 1, 2, 3, 4, 5]):
        alex_session(tmp_path, i, hits)
    alex_session(tmp_path, 9, 0, user="Sam")
    us = user_stats(load_sessions(str(tmp_path)), "Alex")
    assert len(us["sessions"]) == 6
    assert us["first"]["hit_rate"] == 0.27 and us["recent"]["hit_rate"] == 0.8
    assert us["first"]["misses_per_session"] == 3.67 and us["recent"]["misses_per_session"] == 1.0
    assert us["last_drop"] == 5 + 4 and us["demo"] is False


def test_user_stats_too_few_sessions(tmp_path):
    alex_session(tmp_path, 0, 3)
    us = user_stats(load_sessions(str(tmp_path)), "Alex")
    assert us["first"] is None and us["recent"] is None and len(us["sessions"]) == 1


def test_user_stats_unknown_user_is_empty(tmp_path):
    us = user_stats([], "Nobody")
    assert us["sessions"] == [] and us["last_drop"] is None and us["with_arm"] is None


def test_arm_and_eye_split(tmp_path):
    make_session(tmp_path, "a", {"user": "A", "arm": True, "started": 1.0, "demo": False},
                 [trial("hit", eye="eye_l"), trial("hit", eye="eye_r")])
    make_session(tmp_path, "b", {"user": "A", "arm": False, "started": 2.0, "demo": False},
                 [trial("miss", eye="eye_l"), trial("miss", eye="eye_l")])
    us = user_stats(load_sessions(str(tmp_path)), "A")
    assert us["with_arm"] == 1.0 and us["without_arm"] == 0.0
    assert us["eyes"] == {"eye_l": 0.33, "eye_r": 1.0}


def test_reminder_status(tmp_path):
    alex_session(tmp_path, 1, 1, started=ts(8, 20))
    make_session(tmp_path, "empty", {"user": "Alex", "arm": True, "started": ts(12, 50), "demo": False})
    ss = load_sessions(str(tmp_path))
    times = ["08:00", "13:00", "20:00"]
    assert reminder_status(times, ss, "Alex", date(2026, 11, 29), ts(15, 30)) == [
        ("08:00", "taken"), ("13:00", "missed"), ("20:00", "upcoming")]
    assert reminder_status(times, ss, "Alex", date(2026, 11, 29), ts(13, 10))[1] == ("13:00", "due")
    assert reminder_status(times, ss, "Sam", date(2026, 11, 29), ts(9, 0))[0] == ("08:00", "due")
