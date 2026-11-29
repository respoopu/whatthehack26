"""A scored drop is spoken and lit on the rig AND logged for the web app's live pop-up.
The web pop-up adds to the voice; it must never replace it."""
from types import SimpleNamespace

import numpy as np

import app
from coach import Coach
from history import load_sessions
from vision import TrialResult
from web import live_state


def run_result(tmp_path, outcome, hint=None):
    said, sent = [], []
    fake = SimpleNamespace(
        link=SimpleNamespace(send=sent.append),
        coach=Coach({"guide_deploy_after_misses": 3, "guide_retract_after_hits": 2}, face_mode=True),
        runner=SimpleNamespace(guide_deployed=False),
        voice=SimpleNamespace(say=said.append),
        session=app.Session(str(tmp_path), meta={"user": "Alex", "arm": False, "started": 1.0, "demo": False}),
        render=lambda frame, debug=None: None,
        args=SimpleNamespace(serial=None, profiles=str(tmp_path / "profiles.json")),
        user="Alex", s={})
    r = TrialResult(trial=1, outcome=outcome, zone="eye_l", drops=1, hint=hint, eye="eye_l")
    app.App.handle_result(fake, r, np.zeros((4, 4, 3), np.uint8))
    return said, sent, live_state(load_sessions(str(tmp_path)))


def test_hit_is_spoken_lit_and_shown_live(tmp_path):
    said, sent, live = run_result(tmp_path, "hit")
    assert said and "landed in the eye" in said[0]
    assert "RESULT HIT" in sent
    assert live["recent"][0]["outcome"] == "hit"


def test_miss_hint_is_spoken_and_shown_live(tmp_path):
    said, sent, live = run_result(tmp_path, "miss", hint="A little lower next time.")
    assert said and "Missed the eye" in said[0] and "A little lower next time." in said[0]
    assert "RESULT MISS" in sent
    assert live["recent"][0]["outcome"] == "miss" and live["recent"][0]["hint"] == "A little lower next time."
