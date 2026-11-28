"""Zone editor on a live feed, with cv2's window functions stubbed (no display needed)."""
import cv2
import numpy as np

import zones as zones_mod


def drive(monkeypatch, script, read_frame=None, snapshot=None, visible=lambda n: 1.0):
    """script: {loop_index: ("key", code) | ("click", (x, y))}"""
    n = {"i": 0}
    shown = []
    cb = {}
    monkeypatch.setattr(cv2, "setMouseCallback", lambda w, f, *a: cb.__setitem__("f", f))
    monkeypatch.setattr(cv2, "imshow", lambda w, img: shown.append(img))
    monkeypatch.setattr(cv2, "getWindowProperty", lambda w, p: visible(n["i"]))

    def wait_key(ms):
        n["i"] += 1
        act = script.get(n["i"])
        if act and act[0] == "click":
            cb["f"](cv2.EVENT_LBUTTONDOWN, *act[1], 0, None)
            return -1
        return act[1] if act else -1

    monkeypatch.setattr(cv2, "waitKey", wait_key)
    snap = snapshot if snapshot is not None else np.zeros((720, 1280, 3), np.uint8)
    return zones_mod.edit_zones("w", snap, read_frame), shown, n


def three_zones(start=1):
    s, k = {}, start
    for _ in range(3):
        for p in [(100, 100), (200, 100), (150, 200)]:
            s[k] = ("click", p); k += 1
        s[k] = ("key", 13); k += 1
    return s


def test_live_editor_shows_new_frames_and_saves(monkeypatch):
    count = {"n": 0}

    def reader():
        count["n"] += 1
        return True, np.full((720, 1280, 3), count["n"] % 256, np.uint8)

    z, shown, _ = drive(monkeypatch, three_zones(start=5), reader)
    assert z is not None and [x["name"] for x in z.zones] == ["pocket", "eye", "plate"]
    assert z.size == [1280, 720]
    assert count["n"] >= 10
    assert shown[1][400, 640, 0] != shown[5][400, 640, 0]  # picture is live, not a still


def test_enter_needs_three_points(monkeypatch):
    script = {1: ("click", (10, 10)), 2: ("key", 13), 3: ("key", 27)}
    z, _, n = drive(monkeypatch, script, lambda: (True, np.zeros((720, 1280, 3), np.uint8)))
    assert z is None and n["i"] == 3  # Enter with 1 point didn't advance; Esc cancelled


def test_freeze_stops_reading(monkeypatch):
    count = {"n": 0}

    def reader():
        count["n"] += 1
        return True, np.zeros((720, 1280, 3), np.uint8)

    script = {2: ("key", ord("f")), 10: ("key", 27)}
    drive(monkeypatch, script, reader)
    assert count["n"] == 2


def test_unsupported_visibility_property_does_not_cancel(monkeypatch):
    z, _, _ = drive(monkeypatch, three_zones(), lambda: (True, np.zeros((720, 1280, 3), np.uint8)),
                    visible=lambda n: -1.0)
    assert z is not None


def test_closing_window_cancels(monkeypatch):
    z, _, n = drive(monkeypatch, {}, lambda: (True, np.zeros((720, 1280, 3), np.uint8)),
                    visible=lambda i: 1.0 if i < 4 else 0.0)
    assert z is None and n["i"] == 4


def test_still_snapshot_mode_without_reader(monkeypatch):
    z, _, _ = drive(monkeypatch, three_zones(), None)
    assert z is not None and z.size == [1280, 720]
