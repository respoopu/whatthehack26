"""Servo aim controller, spoken aim cues, and aim-point calibration."""
from aim import AimController, AimVoice, aim_point, load_aim, offset_from_landing, save_aim
from face import AimError
from settings import DEFAULTS

S = dict(DEFAULTS)


def err(up=0.0, side=0.0, on=False):
    return AimError(0, up, side, on, (0.0, 0.0))


def test_on_target_drives_to_center_and_off_target_moves():
    c = AimController(S)
    sent = [c.update(err(up=2.0), t * 0.2) for t in range(30)]
    assert max(a for a in sent if a is not None) <= 150 and c.angle > 110
    for t in range(30, 80):
        c.update(err(on=True), t * 0.2)
    assert abs(c.angle - 90) < 2


def test_clamp_invert_and_hold_on_loss():
    c = AimController(dict(S, arm_invert=True))
    for t in range(60):
        c.update(err(up=50.0), t * 0.2)
    assert c.angle >= 30 and round(c.angle) == 30
    before = c.angle
    assert c.update(None, 100.0) is None and c.angle == before


def test_rate_limit_and_min_step():
    c = AimController(S)
    sends = [c.update(err(up=3.0), i / 30) for i in range(30)]  # 1 s at 30 fps
    assert sum(a is not None for a in sends) <= 10
    c2 = AimController(S)
    assert all(c2.update(err(up=0.05), i) is None for i in range(20))  # < 2 degree change: never sent


def test_park():
    c = AimController(S)
    c.update(err(up=3.0), 0)
    assert c.park() == 90 and c.angle == 90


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
    for t in range(80):
        a.update(err(up=0.55, on=True), t * 0.2)
        b.update(err(up=0.55, on=False), t * 0.2)
    assert abs(a.angle - b.angle) < 1.0
    c = AimController(S)
    for t in range(80):
        c.update(err(up=0.3, on=False), t * 0.2)
    assert abs(c.angle - 90) < 1.0  # inside the deadband
