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
