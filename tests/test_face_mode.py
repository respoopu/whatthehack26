"""FaceMode on a synthetic scene seen by a slowly drifting handheld camera with
jittery landmarks: judging, face loss, waiting for a face, calibration, resolution change."""
import cv2
import numpy as np
import pytest

import facefake
import synth
from face_mode import FaceMode
from settings import DEFAULTS


class Script:
    """Tracker that replays a list of landmarks (None = no face)."""

    def __init__(self, seq):
        self.seq, self.i = seq, 0

    def detect(self, f, ts):
        v = self.seq[min(self.i, len(self.seq) - 1)]
        self.i += 1
        return v


def drifting(scenes, lost=(), seed=1, jitter=0.7):
    """Camera drifts slowly; returns (frames, landmarks) as the phone would see them."""
    rng = np.random.default_rng(seed)
    L0, frames, lms = facefake.landmarks(), [], []
    for t, s in enumerate(scenes):
        H = np.vstack([cv2.getRotationMatrix2D((640, 360), 0.05 * t, 1.0), [0, 0, 1]])
        H[0, 2] += 1.0 * t
        H[1, 2] -= 0.6 * t
        frames.append(synth.noisy(cv2.warpPerspective(s, H, (synth.W, synth.H)), rng))
        lm = facefake.transform(L0, H) + rng.normal(0, jitter, L0.shape).astype(np.float32)
        lms.append(None if t in lost else lm)
    return frames, lms


def run(scenes, tmp, lost=(), calibrate=False, settings=None, seed=1, jitter=0.7, home=None):
    frames, lms = drifting(scenes, lost, seed, jitter)
    sent, said = [], []
    s = dict(DEFAULTS, aim_file=str(tmp / "aim.json"), **(settings or {}))
    fm = FaceMode(s, Script(lms), sent.append, said.append, home=home)
    if calibrate:
        fm.calibrate()
    fm.start_trial()
    ev = [e for i, f in enumerate(frames) for e in fm.step(f, i / 30)]
    return fm, ev, sent, said


def scenes_with_drop(pt, n_before=25, n_hand=10, n_after=40):
    b = synth.base()
    d = synth.add_drop(b, pt)
    return [b] * n_before + [synth.add_hand(d, 500, 420)] * n_hand + [d] * n_after


def results(ev):
    return [e[1] for e in ev if e[0] == "result"]


def test_hit_in_eye_while_camera_drifts(tmp_path):
    _, ev, sent, _ = run(scenes_with_drop((720, 340)), tmp_path)
    res = results(ev)
    assert len(res) == 1 and res[0].outcome == "hit" and res[0].zone == "eye_l"
    assert all(line.startswith("ARM ") for line in sent)


@pytest.mark.parametrize("seed", [2, 3, 4])
def test_hit_survives_landmark_jitter(tmp_path, seed):
    # MediaPipe points jitter by a pixel or so; each warped frame then shifts slightly.
    _, ev, _, _ = run(scenes_with_drop((720, 340)), tmp_path, seed=seed, jitter=1.5)
    assert [(r.outcome, r.zone) for r in results(ev)] == [("hit", "eye_l")]


@pytest.mark.parametrize("seed", [2, 3])
def test_no_false_result_under_jitter(tmp_path, seed):
    _, ev, _, _ = run([synth.base()] * 90, tmp_path, seed=seed, jitter=1.5)
    assert not results(ev)


def test_miss_on_cheek_has_hint(tmp_path):
    _, ev, _, _ = run(scenes_with_drop(synth.CHEEK_PT), tmp_path)
    (r,) = results(ev)
    assert (r.outcome, r.zone) == ("miss", "face") and r.hint.startswith("Too low")


def test_no_drop_no_result(tmp_path):
    _, ev, _, _ = run([synth.base()] * 90, tmp_path)
    assert not results(ev)


def test_face_lost_mid_trial_still_judges(tmp_path):
    _, ev, _, _ = run(scenes_with_drop((720, 340)), tmp_path, lost=range(30, 40))
    assert [r.outcome for r in results(ev)] == ["hit"]


def test_space_with_no_face_waits_then_arms(tmp_path):
    fm, ev, _, _ = run(scenes_with_drop((720, 340), n_before=40), tmp_path, lost=range(0, 15))
    assert ("armed",) in ev and [r.outcome for r in results(ev)] == ["hit"]


def test_calibration_drop_sets_offset_and_is_not_a_result(tmp_path):
    fm, ev, _, _ = run(scenes_with_drop((720, 340)), tmp_path, calibrate=True)
    assert [e[0] for e in ev if e[0] in ("result", "calibrated")] == ["calibrated"]
    assert (tmp_path / "aim.json").exists() and not fm.calibrating


def test_resolution_change_reanchors(tmp_path):
    lm = facefake.landmarks()
    fm = FaceMode(dict(DEFAULTS, aim_file=str(tmp_path / "a.json")),
                  Script([lm] * 5 + [lm * 0.5] * 5), lambda line: None, lambda text: None)
    fm.start_trial()
    for i in range(5):
        fm.step(synth.base(), i / 30)
    small = cv2.resize(synth.base(), (640, 360))
    for i in range(5):
        fm.step(small, (5 + i) / 30)  # must not raise
    assert fm.anchor_shape == small.shape[:2]


def test_drop_just_off_the_face_is_a_miss(tmp_path):
    _, ev, _, _ = run(scenes_with_drop((880, 520)), tmp_path)  # outside the face oval, still on the print
    assert [(r.outcome, r.zone) for r in results(ev)] == [("miss", "off_face")]


def test_extra_drop_after_calibration_is_not_reported(tmp_path):
    b = synth.base()
    d1 = synth.add_drop(b, (720, 340))
    d2 = synth.add_drop(d1, synth.CHEEK_PT)
    scenes = [b] * 25 + [d1] * 40 + [synth.add_hand(d2, 500, 420)] * 10 + [d2] * 40
    fm, ev, _, _ = run(scenes, tmp_path, calibrate=True)
    assert [e[0] for e in ev if e[0] != "armed"] == ["calibrated"]
    assert fm.runner.result is None  # nothing drawn as a scored HIT/MISS


def test_result_logs_landing_error_in_iris_units(tmp_path):
    _, ev, _, _ = run(scenes_with_drop(synth.CHEEK_PT), tmp_path)
    (r,) = results(ev)
    assert r.err_up < -1.0 and abs(r.err_side) < 1.0 and r.to_dict()["err_up"] == r.err_up


def test_side_cue_does_not_follow_result(tmp_path):
    # A miss off to the side: a "move left/right" cue must not cut off the spoken result.
    (tmp_path / "aim.json").write_text('{"offset": [4.0, -0.7]}')
    d = synth.add_drop(synth.base(), (850, 330))
    frames, lms = drifting(scenes_with_drop((850, 330)) + [d] * 60)
    said = []
    fm = FaceMode(dict(DEFAULTS, aim_file=str(tmp_path / "aim.json")), Script(lms),
                  lambda line: None, lambda text: said.append((i, text)))
    fm.start_trial()
    res_at = None
    for i, f in enumerate(frames):
        for e in fm.step(f, i / 30):
            if e[0] == "result":
                res_at = i
    assert res_at is not None
    assert not [t for j, t in said if res_at <= j < res_at + 90]


@pytest.mark.parametrize("down", [0.25, 0.0])
def test_live_aim_targets_aim_target_down(tmp_path, down):
    from face import IRIS, face_axes, iris_diameter
    fm, _, _, _ = run([synth.base()] * 3, tmp_path, settings={"aim_target_down": down}, jitter=0)
    centre = fm.lm[IRIS[fm.err.eye][0]]
    up, _ = face_axes(fm.lm)
    below = float((centre - np.asarray(fm.err.target)) @ up) / iris_diameter(fm.lm)
    assert abs(below - down) < 0.02


def test_scored_drop_logs_eye_and_arm_angle(tmp_path):
    # The arm sits at the person's home angle (aim is on target), and the drop records it.
    _, ev, _, _ = run(scenes_with_drop((720, 340)), tmp_path, home=120)
    (r,) = results(ev)
    assert r.eye == r.zone == "eye_l" and r.arm_angle == 120


def run_with_rig_leg(scenes, tmp, calibrate=False):
    """Like run(), but a black tripod leg fixed to the camera runs in from the frame edge
    across the lower face. The camera drifts, so in face-aligned terms the leg moves."""
    frames, lms = drifting(scenes)
    for f in frames:
        cv2.line(f, (440, 719), (330, 470), (20, 20, 20), 40)  # across the drift direction
    sent, said = [], []
    s = dict(DEFAULTS, aim_file=str(tmp / "aim.json"))
    fm = FaceMode(s, Script(lms), sent.append, said.append)
    if calibrate:
        fm.calibrate()
    fm.start_trial()
    ev = [e for i, f in enumerate(frames) for e in fm.step(f, i / 30)]
    return fm, ev


def test_camera_fixed_black_leg_is_not_a_drop(tmp_path):
    b = synth.base()
    _, ev = run_with_rig_leg([b] * 25 + [synth.add_hand(b, 500, 420)] * 10 + [b] * 40, tmp_path)
    assert results(ev) == []


def test_drop_found_with_camera_fixed_black_leg_in_view(tmp_path):
    _, ev = run_with_rig_leg(scenes_with_drop((720, 340)), tmp_path)
    (r,) = results(ev)
    assert r.outcome == "hit"
    assert abs(r.x - 720) < 6 and abs(r.y - 340) < 6
