"""Regression tests for bugs found in code review."""
import cv2
import numpy as np

import synth
from hardware import SerialLink
from settings import DEFAULTS
from vision import TrialRunner
from zones import Zones


def runner():
    return TrialRunner(dict(DEFAULTS), synth.zones())


def feed(r, frames, seed=0):
    rng = np.random.default_rng(seed)
    ev = []
    for f in frames:
        ev += r.step(synth.noisy(f, rng))
    return ev


def hit_then(frames_after):
    r = runner()
    r.start_trial()
    b = synth.base()
    one = synth.add_drop(b, synth.POCKET_PT)
    ev = feed(r, [b] * 15 + [one] * 20)
    assert ev[-1][0] == "result"
    return r, feed(r, frames_after, seed=1)


def test_m_key_while_arming_does_not_crash():
    r = runner()
    r.start_trial()
    b = synth.base()
    r.step(b)
    assert r.mark_off_plate()[1].zone == "off_plate"
    # later dye on the plate must not be reported as an "extra drop"
    assert feed(r, [synth.add_drop(b, synth.POCKET_PT)] * 30) == []


def test_wiping_before_space_is_not_an_extra_drop():
    b = synth.base()
    smear = b.copy()
    cv2.line(smear, (560, 440), (620, 445), synth.BLUE_DYE, 6)
    cv2.line(smear, (650, 450), (720, 445), synth.BLUE_DYE, 6)
    r, ev = hit_then([synth.add_hand(b, 600, 420)] * 10 + [smear] * 30)
    assert ev == [] and "multiple_drops" not in r.result.errors


def test_real_second_drop_still_counted():
    b = synth.base()
    two = synth.add_drop(synth.add_drop(b, synth.POCKET_PT), synth.CHEEK_PT)
    r, ev = hit_then([synth.add_hand(two, 600, 300)] * 10 + [two] * 30)
    assert [e[0] for e in ev] == ["extra_drop"] and r.result.drops == 2


def test_extra_drop_window_closes():
    b = synth.base()
    two = synth.add_drop(synth.add_drop(b, synth.POCKET_PT), synth.CHEEK_PT)
    one = synth.add_drop(b, synth.POCKET_PT)
    wait = DEFAULTS["extra_drop_window_frames"] + 5
    r, ev = hit_then([one] * wait + [synth.add_hand(two, 600, 300)] * 10 + [two] * 30)
    assert ev == []


def test_r_before_first_trial_starts_trial_one():
    r = runner()
    r.rearm()
    assert r.trial == 1 and r.state == r.ARMING


def test_stale_reference_flagged():
    r = runner()
    r.start_trial()
    b = synth.base()
    feed(r, [b] * 15)
    left_behind = b.copy()
    cv2.rectangle(left_behind, (400, 480), (520, 560), (30, 30, 30), -1)  # e.g. a cap left on the plate
    feed(r, [left_behind] * (DEFAULTS["stale_frames"] + 20))
    assert r.stale and r.state == r.WAITING


def test_zones_remember_resolution(tmp_path):
    z = Zones([dict(x) for x in synth.ZONES], size=[1280, 720])
    p = tmp_path / "zones.json"
    z.save(p)
    assert Zones.load(p).size == [1280, 720]


class FakeSer:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.sent = b""

    def read(self, n):
        return self.chunks.pop(0) if self.chunks else b""

    def write(self, b):
        self.sent += b


def test_serial_reassembles_split_lines():
    link = SerialLink(None)
    link.ser = FakeSer([b"BTN NE", b"XT\r\nKNOB 20", b"48\n\xff\xfegarbage", b""])
    assert link.poll() == []              # half a line so far: wait for the rest
    assert link.poll() == ["BTN NEXT"]
    assert link.poll() == ["KNOB 2048"]
    assert link.poll() == []              # trailing garbage without a newline is held, not emitted
    link.send("GUIDE IN")
    assert link.ser.sent == b"GUIDE IN\n"
