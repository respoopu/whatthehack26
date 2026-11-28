import numpy as np
import pytest

import synth
from settings import DEFAULTS
from vision import TrialRunner


def run(frames, runner=None):
    r = runner or TrialRunner(dict(DEFAULTS), synth.zones())
    if r.state == r.IDLE:
        r.start_trial()
    events = []
    for f in frames:
        events += r.step(f)
    return r, events


def scene(drops=(), hand_passes=True, settle=30, seed=1, splash=()):
    """Still plate -> hand comes in and leaves -> drops visible -> still."""
    rng = np.random.default_rng(seed)
    b = synth.base()
    frames = [synth.noisy(b, rng) for _ in range(20)]
    after = b
    for d in drops:
        after = synth.add_drop(after, d)
    for s in splash:
        after = synth.add_drop(after, s, r=3)
    if hand_passes:
        for i in range(15):
            frames.append(synth.noisy(synth.add_hand(after, 500 + i * 10, 420), rng))
    frames += [synth.noisy(after, rng) for _ in range(settle)]
    return frames


@pytest.mark.parametrize("pt,outcome,zone", [
    (synth.POCKET_PT, "hit", "pocket"),
    (synth.IRIS_PT, "near", "eye"),
    (synth.CHEEK_PT, "miss", "plate"),
])
def test_classifies_landing(pt, outcome, zone):
    r, ev = run(scene([pt]))
    assert ev[0] == ("armed",)
    results = [e for e in ev if e[0] == "result"]
    assert len(results) == 1
    res = results[0][1]
    assert (res.outcome, res.zone, res.drops) == (outcome, zone, 1)
    assert abs(res.x - pt[0]) < 3 and abs(res.y - pt[1]) < 3


def test_hint_direction():
    _, ev = run(scene([synth.IRIS_PT]))
    assert "lower" in ev[-1][1].hint
    _, ev = run(scene([synth.CHEEK_PT]))
    assert "higher" in ev[-1][1].hint
    _, ev = run(scene([synth.POCKET_PT]))
    assert ev[-1][1].hint is None


def test_no_result_while_hand_still_over_plate():
    rng = np.random.default_rng(2)
    b = synth.base()
    frames = [synth.noisy(b, rng) for _ in range(20)]
    held = synth.add_hand(synth.add_drop(b, synth.POCKET_PT), 560, 330)
    frames += [synth.noisy(held, rng) for _ in range(40)]  # hand perfectly still, covering plate
    _, ev = run(frames)
    assert [e for e in ev if e[0] == "result"] == []


def test_no_result_without_dye():
    _, ev = run(scene([]))
    assert [e for e in ev if e[0] == "result"] == []


def test_two_drops_flagged():
    _, ev = run(scene([synth.POCKET_PT, synth.CHEEK_PT]))
    res = [e for e in ev if e[0] == "result"][0][1]
    assert res.drops == 2 and "multiple_drops" in res.errors


def test_splash_not_counted_as_second_drop():
    _, ev = run(scene([synth.POCKET_PT], splash=[(700, 470), (590, 480)]))
    res = [e for e in ev if e[0] == "result"][0][1]
    assert res.drops == 1 and "multiple_drops" not in res.errors


def test_extra_drop_after_result():
    rng = np.random.default_rng(3)
    r, ev = run(scene([synth.POCKET_PT]))
    two = synth.add_drop(synth.add_drop(synth.base(), synth.POCKET_PT), synth.IRIS_PT)
    frames = [synth.noisy(synth.add_hand(two, 600, 380), rng) for _ in range(8)]
    frames += [synth.noisy(two, rng) for _ in range(30)]
    _, ev2 = run(frames, r)
    assert ev2 and ev2[0][0] == "extra_drop"
    assert "multiple_drops" in r.result.errors


def test_arming_waits_for_stillness():
    rng = np.random.default_rng(4)
    b = synth.base()
    moving = [synth.noisy(synth.add_hand(b, 400 + 15 * i, 400), rng) for i in range(30)]
    r, ev = run(moving)
    assert ev == [] and r.state == r.ARMING
