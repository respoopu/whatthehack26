"""Demo data is clearly labelled, shows improvement, and re-seeding replaces only itself."""
import json

from history import load_sessions, user_stats
from profiles import load_profiles
from seed_demo import seed


def test_seed_is_labelled_and_rerunnable(tmp_path):
    root, prof = tmp_path / "sessions", str(tmp_path / "profiles.json")
    real = root / "20261129_201000"
    real.mkdir(parents=True)
    (real / "meta.json").write_text(json.dumps({"user": "Alex", "started": 1.0}))
    seed(str(root), prof)
    seed(str(root), prof)
    ss = load_sessions(str(root))
    assert sum(s["user"] == "Demo" for s in ss) == 8 and all(s["demo"] for s in ss if s["user"] == "Demo")
    assert real.exists() and any(s["user"] == "Alex" for s in ss)
    us = user_stats(ss, "Demo")
    assert us["demo"] is True
    assert us["first"]["hit_rate"] < us["recent"]["hit_rate"]
    assert us["without_arm"] < us["with_arm"]
    assert us["first"]["avg_dist"] > us["recent"]["avg_dist"]
    demo = load_profiles(prof)["users"]["Demo"]
    assert demo["reminders"] == ["08:00", "20:00"] and len(demo["hit_angles"]) == 5 and demo["home_angle"]
