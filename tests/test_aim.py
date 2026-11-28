"""Servo aim controller, spoken aim cues, and aim-point calibration."""
from aim import AimController, AimVoice, aim_point, load_aim, offset_from_landing, save_aim
from face import AimError
from settings import DEFAULTS

S = dict(DEFAULTS)


def err(up=0.0, side=0.0, on=False):
    return AimError(0, up, side, on, (0.0, 0.0))


def feed(c, ups, t0=0.0, fps=30):
    """Feed up-errors at fps; returns [(time, angle)] for every angle sent."""
    out = []
    for i, up in enumerate(ups):
        t = t0 + i / fps
        a = c.update(None if up is None else err(up=up), t)
        if a is not None:
            out.append((t, a))
    return out


def test_moves_at_most_once_per_update_period():
    # 6 s of steady off-target aim at 30 fps: a few big moves, never closer than 2 s apart.
    c = AimController(S)
    sent = feed(c, [2.0] * 180)
    times = [t for t, _ in sent]
    assert 1 <= len(sent) <= 3
    assert all(b - a >= S["arm_update_s"] - 1e-9 for a, b in zip(times, times[1:]))
    assert times[0] >= S["arm_update_s"] - 1e-9  # watches a full period before the first move


def test_one_big_step_to_the_window_median():
    # Noisy aim around up=2.0 iris: one move straight to centre + gain * (2.0 - deadband).
    c = AimController(S)
    noisy = [1.5, 2.5, 2.0, 1.8, 2.2] * 12  # 2 s
    sent = feed(c, noisy + [2.0])
    assert sent == [(sent[0][0], round(90 + 15.0 * (2.0 - 0.5)))]
    assert c.angle == sent[0][1]


def test_jitter_inside_min_step_never_moves():
    c = AimController(S)
    assert feed(c, [0.62, 0.58] * 300) == []  # 20 s of +-0.6 degree wobble


def test_clamp_invert_and_hold_on_loss():
    c = AimController(dict(S, arm_invert=True))
    sent = feed(c, [50.0] * 70)
    assert [a for _, a in sent] == [30]
    assert feed(c, [None] * 120, t0=10.0) == [] and c.angle == 30  # no face: arm holds still


def test_returns_to_centre_when_back_on_target():
    c = AimController(S)
    feed(c, [2.0] * 70)
    sent = feed(c, [0.0] * 70, t0=3.0)
    assert sent[-1][1] == 90


def test_park():
    c = AimController(S)
    feed(c, [3.0] * 70)
    assert c.park() == 90 and c.angle == 90
    assert feed(c, [3.0] * 30, t0=10.0) == []  # parking restarts the 2 s watch


def test_side_cue_debounce_and_cooldown():
    v = AimVoice(S)
    out = [v.update(err(side=2.0), i / 30) for i in range(40)]
    said = [o for o in out if o]
    assert said == ["Move a little right."]  # once: debounced, then cooldown
    assert out.index(said[0]) == 9


def test_side_cue_invert():
    v = AimVoice(dict(S, side_invert=True))
    said = [o for o in (v.update(err(side=2.0), i / 30) for i in range(20)) if o]
    assert said == ["Move a little left."]


def test_face_lost_cue():
    v = AimVoice(S)
    out = [v.update(None, i / 30) for i in range(60)]
    assert [o for o in out if o] == ["I can't see the face. Hold the phone a little higher."]


def test_calibration_round_trip_and_bad_file(tmp_path, capsys):
    p = tmp_path / "aim.json"
    assert load_aim(p) == (0.0, 0.0)
    p.write_text("{not json")
    assert load_aim(p) == (0.0, 0.0) and "[aim]" in capsys.readouterr().out
    off = offset_from_landing((720, 1280, 3), (700, 400), 40.0)
    save_aim(p, off)
    assert load_aim(p) == off
    assert aim_point((720, 1280, 3), off, 40.0) == (700.0, 400.0)
    assert aim_point((720, 1280, 3), off, 80.0) == (760.0, 440.0)  # closer camera: offset scales


def test_hold_suppresses_cues_after_other_speech():
    # The app speaks results/"Ready"; an aim cue right after would cut that line off.
    v = AimVoice(S)
    for i in range(20):
        v.update(err(side=2.0), i / 30)  # first cue fires at frame 9
    v.hold(1.0)
    out = [v.update(err(side=2.0), 1.0 + i / 30) for i in range(1, 100)]  # next 3.3 s
    assert not any(out)


def test_face_lost_said_once_per_loss():
    v = AimVoice(S)
    out = [v.update(None, i / 30) for i in range(600)]  # 20 s with no face
    assert len([o for o in out if o]) == 1
    v.update(err(), 21.0)  # face back
    out = [v.update(None, 21.0 + i / 30) for i in range(1, 90)]
    assert len([o for o in out if o]) == 1


def test_arm_target_continuous_at_lid_edge():
    # Aim hovering on the lid line must not flip the arm between centre and a 10-degree offset.
    a, b = AimController(S), AimController(S)
    feed(a, [0.55] * 70)
    feed(b, [0.45] * 70)
    assert abs(a.angle - b.angle) < 1.5


def test_park_and_on_target_use_home():
    c = AimController(S, home=100)  # default arm_max is 150
    assert c.park() == 100
    assert feed(c, [0.0] * 61) == []  # on target: stays at the home angle
    sent = feed(c, [2.0] * 61, t0=10.0)
    assert sent[-1][1] == round(100 + 15.0 * (2.0 - 0.5))


def test_home_clamped_and_default():
    assert AimController(S, home=500).home == S["arm_max"]
    assert AimController(S).home == S["arm_center"]
