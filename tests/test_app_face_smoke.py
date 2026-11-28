"""Drive the real App loop in face mode (the default) with a fake face tracker."""
import json

import cv2
import numpy as np
import pytest

import app as app_mod
import facefake
import synth
from test_app_smoke import stub_gui  # noqa: F401  (fixture)


class FakeTracker:
    def __init__(self, path):
        pass

    def detect(self, f, ts):
        return facefake.landmarks()


class FakeLink:
    sent = []

    def __init__(self, port=None, baud=115200):
        FakeLink.sent = []

    def send(self, line):
        FakeLink.sent.append(line)

    def poll(self):
        return []

    def close(self):
        pass


def write_video(path, frames):
    rng = np.random.default_rng(2)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (synth.W, synth.H))
    for f in frames:
        vw.write(synth.noisy(f, rng))
    vw.release()


def test_face_mode_session(tmp_path, monkeypatch, stub_gui):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_mod, "FaceTracker", FakeTracker)
    monkeypatch.setattr(app_mod, "SerialLink", FakeLink)
    b = synth.base()
    hit = synth.add_drop(b, (720, 340))
    write_video("v.avi", [b] * 25 + [synth.add_hand(hit, 500, 420)] * 10 + [hit] * 40)
    stub_gui.update({2: ord(" ")})
    app_mod.main(["--camera", "v.avi", "--no-audio"])
    sess = next((tmp_path / "sessions").iterdir())
    res = [json.loads(x) for x in open(sess / "trials.jsonl")]
    assert [(r["outcome"], r["zone"]) for r in res if r["event"] == "result"] == [("hit", "eye_l")]
    assert not (tmp_path / "zones.json").exists()  # face mode never opens the zone editor
    assert FakeLink.sent[0] == "ARM 90" and FakeLink.sent[-1] == "ARM 90"  # parked at start and exit
    assert "RESULT HIT" in FakeLink.sent and not any(s.startswith("GUIDE") for s in FakeLink.sent)


def test_calibration_key_logs_calibration_not_result(tmp_path, monkeypatch, stub_gui):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_mod, "FaceTracker", FakeTracker)
    b = synth.base()
    hit = synth.add_drop(b, (720, 340))
    write_video("v.avi", [b] * 25 + [synth.add_hand(hit, 500, 420)] * 10 + [hit] * 40)
    stub_gui.update({1: ord("c"), 2: ord(" ")})
    app_mod.main(["--camera", "v.avi", "--no-audio"])
    sess = next((tmp_path / "sessions").iterdir())
    events = [json.loads(x)["event"] for x in open(sess / "trials.jsonl")]
    assert events == ["calibration"] and (tmp_path / "aim.json").exists()


def test_missing_model_exits_with_help(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_video("v.avi", [synth.base()] * 5)
    with pytest.raises(SystemExit, match="--manual-zones"):
        app_mod.main(["--camera", "v.avi", "--headless"])


def _hit_video():
    b = synth.base()
    hit = synth.add_drop(b, (720, 340))
    write_video("v.avi", [b] * 25 + [synth.add_hand(hit, 500, 420)] * 10 + [hit] * 40)


def test_session_tagged_with_user_and_home_learned(tmp_path, monkeypatch, stub_gui):
    from profiles import load_profiles
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_mod, "FaceTracker", FakeTracker)
    monkeypatch.setattr(app_mod, "SerialLink", FakeLink)
    _hit_video()
    stub_gui.update({2: ord(" ")})
    app_mod.main(["--camera", "v.avi", "--no-audio", "--user", "Alex", "--serial", "FAKE"])
    sess = next((tmp_path / "sessions").iterdir())
    meta = json.load(open(sess / "meta.json"))
    assert meta["user"] == "Alex" and meta["arm"] is True and meta["demo"] is False
    (r,) = [json.loads(x) for x in open(sess / "trials.jsonl") if '"result"' in x]
    assert r["eye"] == "eye_l" and r["arm_angle"] == 90
    assert load_profiles("profiles.json")["users"]["Alex"]["hit_angles"] == [90]


def test_active_profile_used_and_home_parks_arm(tmp_path, monkeypatch, stub_gui):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_mod, "FaceTracker", FakeTracker)
    monkeypatch.setattr(app_mod, "SerialLink", FakeLink)
    (tmp_path / "profiles.json").write_text(json.dumps({"active": "Sam", "users": {"Sam": {"home_angle": 120}}}))
    _hit_video()
    stub_gui.update({2: ord(" ")})
    app_mod.main(["--camera", "v.avi", "--no-audio"])
    sess = next((tmp_path / "sessions").iterdir())
    assert json.load(open(sess / "meta.json"))["user"] == "Sam"
    assert FakeLink.sent[0] == "ARM 120"


@pytest.mark.parametrize("args", [["--user", "Alex"], ["--serial", "FAKE"]])
def test_no_learning_without_arm_or_as_guest(tmp_path, monkeypatch, stub_gui, args):
    # No arm connected: the angle is only what would have been sent. Guest: shared by strangers.
    from profiles import load_profiles
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_mod, "FaceTracker", FakeTracker)
    monkeypatch.setattr(app_mod, "SerialLink", FakeLink)
    _hit_video()
    stub_gui.update({2: ord(" ")})
    app_mod.main(["--camera", "v.avi", "--no-audio"] + args)
    users = load_profiles("profiles.json")["users"]
    assert "Guest" not in users and all(u["hit_angles"] == [] for u in users.values())
