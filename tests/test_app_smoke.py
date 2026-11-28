"""Drive the real App loop (window mode) with scripted keypresses on a synthetic
video. cv2's window functions are stubbed, so this runs without a display."""
import json

import cv2
import numpy as np
import pytest

import synth
import app as app_mod


def make_video(path):
    rng = np.random.default_rng(5)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (synth.W, synth.H))
    b = synth.base()
    hit = synth.add_drop(b, synth.POCKET_PT)
    miss = synth.add_drop(b, synth.CHEEK_PT)
    seq = (
        [b] * 25 + [synth.add_hand(b, 500 + 8 * i, 420) for i in range(15)] + [miss] * 40   # trial 1: miss
        + [b] * 25 + [synth.add_hand(b, 500, 420)] * 10 + [miss] * 40                      # trial 2: miss -> guide in
        + [b] * 25 + [synth.add_hand(b, 500, 420)] * 10 + [hit] * 40                       # trial 3: hit
    )
    for f in seq:
        vw.write(synth.noisy(f, rng))
    vw.release()
    return len(seq)


@pytest.fixture
def stub_gui(monkeypatch):
    keys = {}
    frame_no = {"n": 0}
    monkeypatch.setattr(cv2, "namedWindow", lambda *a, **k: None)
    monkeypatch.setattr(cv2, "imshow", lambda *a, **k: None)
    monkeypatch.setattr(cv2, "destroyAllWindows", lambda *a, **k: None)
    monkeypatch.setattr(cv2, "setMouseCallback", lambda *a, **k: None)

    def wait_key(ms):
        frame_no["n"] += 1
        return keys.get(frame_no["n"], -1)

    monkeypatch.setattr(cv2, "waitKey", wait_key)
    return keys


def test_full_session_with_keys(tmp_path, monkeypatch, stub_gui):
    monkeypatch.chdir(tmp_path)
    make_video(tmp_path / "v.avi")
    json.dump({"size": [synth.W, synth.H], "zones": synth.ZONES}, open(tmp_path / "zones.json", "w"))

    # SPACE at the start of each trial segment, D to toggle debug, G twice (manual guide), Q never
    # needed (video ends). 'r' before trial 1 is also exercised.
    stub_gui.update({1: ord("r"), 82: ord(" "), 160: ord(" "), 30: ord("d"), 200: ord("g"), 201: ord("g"),
                     230: ord("m")})
    app_mod.main(["--camera", "v.avi", "--no-audio", "--manual-zones"])

    sess = next((tmp_path / "sessions").iterdir())
    lines = [json.loads(x) for x in open(sess / "trials.jsonl")]
    outcomes = [(x["trial"], x["outcome"], x["guide_deployed"]) for x in lines if x["event"] == "result"]
    assert outcomes == [(1, "miss", False), (2, "miss", False), (3, "hit", True)]
    summary = json.load(open(sess / "summary.json"))
    assert summary["guide_events"] == [[2, "in"]]
    assert (sess / "trial_001.png").exists() and (sess / "trial_003.png").exists()


def test_zone_size_mismatch_forces_redraw_headless(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make_video(tmp_path / "v.avi")
    json.dump({"size": [640, 480], "zones": synth.ZONES}, open(tmp_path / "zones.json", "w"))
    with pytest.raises(SystemExit, match="draw zones"):
        app_mod.main(["--camera", "v.avi", "--headless", "--manual-zones"])


class FlakyCap:
    """Live source that drops 3 frames mid-stream, then recovers."""

    def __init__(self, frames):
        self.frames = frames
        self.i = 0

    def read(self):
        self.i += 1
        if 40 <= self.i < 43:
            return False, None
        if self.i > len(self.frames) + 3:
            return False, None
        return True, self.frames[min(self.i, len(self.frames) - 1)]

    def isOpened(self):
        return True

    def set(self, *a):
        pass

    def release(self):
        pass


def test_live_stream_survives_dropped_frames(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    json.dump({"size": [synth.W, synth.H], "zones": synth.ZONES}, open(tmp_path / "zones.json", "w"))
    rng = np.random.default_rng(9)
    b = synth.base()
    frames = [synth.noisy(f, rng) for f in [b] * 30 + [synth.add_hand(b, 500, 420)] * 10
              + [synth.add_drop(b, synth.POCKET_PT)] * 30]
    cap = FlakyCap(frames)
    monkeypatch.setattr(app_mod.cv2, "VideoCapture", lambda *a: cap)
    monkeypatch.setattr(app_mod.time, "sleep", lambda s: None)
    app_mod.main(["--camera", "http://192.168.1.5:4747/video", "--headless", "--manual-zones"])
    sess = next((tmp_path / "sessions").iterdir())
    lines = [json.loads(x) for x in open(sess / "trials.jsonl")]
    assert [x["outcome"] for x in lines] == ["hit"]
