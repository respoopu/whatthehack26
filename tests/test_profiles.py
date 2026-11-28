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
