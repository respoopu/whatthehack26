"""Face-mode zones (eye = hit, face = miss, outside = off_face) through the existing judge and coach."""
import cv2
import numpy as np

import synth
from coach import Coach
from settings import DEFAULTS
from vision import TrialResult, TrialRunner
from zones import Zones

FACE = [
    {"name": "eye_l", "label": "eye", "outcome": "hit", "color": [60, 200, 60],
     "points": cv2.ellipse2Poly(synth.EYE_C, (150, 70), 0, 0, 360, 15).tolist()},
    {"name": "face", "label": "face", "outcome": "miss", "color": [200, 200, 200],
     "points": [[340, 130], [940, 130], [940, 600], [340, 600]]},
]


def run(pt):
    r = TrialRunner(dict(DEFAULTS), Zones([dict(z) for z in FACE], outside="off_face"))
    r.start_trial()
    rng = np.random.default_rng(0)
    b = synth.base()
    frames = [synth.noisy(b, rng) for _ in range(20)] + [synth.noisy(synth.add_drop(b, pt), rng) for _ in range(30)]
    return [e[1] for f in frames for e in r.step(f) if e[0] == "result"]


def test_eye_zone_is_hit():
    (res,) = run((720, 340))
    assert (res.outcome, res.zone, res.errors) == ("hit", "eye_l", [])


def test_face_zone_is_miss_with_missed_eye_error():
    (res,) = run(synth.CHEEK_PT)
    assert (res.outcome, res.zone, res.errors) == ("miss", "face", ["missed_eye"])


def test_outside_name_round_trips(tmp_path):
    z = Zones([dict(f) for f in FACE], outside="off_face")
    z.save(tmp_path / "z.json")
    assert Zones.load(tmp_path / "z.json").outside == "off_face"


def test_face_coach_copy_and_no_guide():
    c = Coach(dict(DEFAULTS), face_mode=True)
    for i in range(3):
        actions, speech = c.on_result(TrialResult(i + 1, "miss", "face", 1))
        assert actions == []
    assert speech.startswith("Missed the eye.")
    _, speech = c.on_result(TrialResult(4, "hit", "eye_l", 1))
    assert speech == "Good. The drop landed in the eye."
    c.record(TrialResult(4, "hit", "eye_l", 1))
    assert "guide_events" not in c.summary()
