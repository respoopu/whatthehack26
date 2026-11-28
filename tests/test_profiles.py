"""Profiles store: users, reminders and the learned arm home angle."""
import json

from profiles import add_user, load_profiles, record_hit_angle, set_active, set_reminders, valid_name

EMPTY = {"active": None, "users": {}}


def test_missing_file_gives_empty_defaults(tmp_path):
    assert load_profiles(str(tmp_path / "nope.json")) == EMPTY


def test_corrupt_file_gives_defaults(tmp_path):
    p = tmp_path / "profiles.json"
    p.write_text("{not json")
    assert load_profiles(str(p)) == EMPTY
    p.write_text(json.dumps({"users": {"A": {}}}))
    assert load_profiles(str(p))["users"]["A"] == {"reminders": [], "home_angle": None, "hit_angles": []}


def test_add_user_and_set_active_round_trip(tmp_path):
    p = str(tmp_path / "profiles.json")
    add_user(p, "Alex")
    set_active(p, "Sam")
    got = load_profiles(p)
    assert got["active"] == "Sam" and set(got["users"]) == {"Alex", "Sam"}


def test_home_angle_is_median_of_last_five_hits(tmp_path):
    p = str(tmp_path / "profiles.json")
    for a in (120, 150, 140, 141, 139, 142):
        home = record_hit_angle(p, "Alex", a, 65, 180)
    assert home == 141
    u = load_profiles(p)["users"]["Alex"]
    assert u["hit_angles"] == [150, 140, 141, 139, 142] and u["home_angle"] == 141


def test_home_angle_clamped(tmp_path):
    assert record_hit_angle(str(tmp_path / "profiles.json"), "Alex", 200, 65, 180) == 180


def test_record_does_not_lose_concurrent_change(tmp_path):
    p = str(tmp_path / "profiles.json")
    add_user(p, "Alex")
    set_active(p, "Sam")  # e.g. the web app, while the rig is running
    record_hit_angle(p, "Alex", 130, 65, 180)
    assert load_profiles(p)["active"] == "Sam"


def test_set_reminders_validates(tmp_path):
    p = str(tmp_path / "profiles.json")
    set_reminders(p, "Alex", ["20:00", "8:00", "08:00", "25:00", "x", "08:00"])
    assert load_profiles(p)["users"]["Alex"]["reminders"] == ["08:00", "20:00"]


def test_valid_name():
    assert valid_name("Alex") and valid_name("Mary-Jane O'Neil")
    for bad in ("", "   ", "a/b", "<b>", "a" * 31, None):
        assert not valid_name(bad)


def test_unreadable_file_is_backed_up_not_wiped(tmp_path):
    p = tmp_path / "profiles.json"
    broken = '{"users": {"Alex": {"reminders": ["08:00"], "home_angle": 141}},}'  # trailing comma
    p.write_text(broken)
    add_user(str(p), "Sam")
    assert (tmp_path / "profiles.json.bad").read_text() == broken  # the household can be recovered


def test_concurrent_saves_never_fail_or_corrupt(tmp_path):
    import threading
    p, errors = str(tmp_path / "profiles.json"), []

    def writer(name):
        try:
            for i in range(150):
                set_reminders(p, name, [f"{i % 24:02d}:00"])
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=writer, args=(n,)) for n in ("Alex", "Sam", "Kim")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errors == []
    json.loads((tmp_path / "profiles.json").read_text())
    assert not list(tmp_path.glob("*.tmp"))


def test_hand_edited_bad_values_are_dropped(tmp_path):
    p = tmp_path / "profiles.json"
    p.write_text('{"users": {"A": {"reminders": ["8am", "24:00", "08:00"], "home_angle": NaN, '
                 '"hit_angles": [Infinity, 130]}}}')
    assert load_profiles(str(p))["users"]["A"] == {"reminders": ["08:00"], "home_angle": None, "hit_angles": [130]}
