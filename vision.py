"""Drop detection and the per-trial state machine. No GUI or hardware in here,
so it can be tested on synthetic frames or replayed from a video."""
import time
from dataclasses import dataclass, field, asdict

import cv2
import numpy as np


@dataclass
class Blob:
    cx: float
    cy: float
    area: float
    contour: np.ndarray = field(repr=False)


@dataclass
class Analysis:
    blobs: list            # significant dye blobs, largest first
    splash: list           # small dye blobs ignored as splash
    occlusion: float       # fraction of plate changed by something that isn't dye
    dye_mask: np.ndarray
    change_mask: np.ndarray


@dataclass
class TrialResult:
    trial: int
    outcome: str                   # "hit" | "near" | "miss" (face mode: "hit" | "miss")
    zone: str                      # zone name, or the zones' outside name ("off_plate" / "off_face")
    drops: int
    x: float = None
    y: float = None
    area: float = None
    offset_px: float = None
    hint: str = None
    errors: list = field(default_factory=list)
    guide_deployed: bool = False
    err_up: float = None           # face mode: landing vs aim target (lower half of nearest eye), iris diameters (+ = towards forehead)
    err_side: float = None         # face mode: + = towards the person's left
    eye: str = None                # face mode: nearest eye, "eye_l" | "eye_r"
    arm_angle: int = None          # face mode: arm servo angle when the drop landed
    t: float = field(default_factory=time.time)

    def to_dict(self):
        return asdict(self)


def _blur(img):
    return cv2.GaussianBlur(img, (5, 5), 0)


def _diff(ref, img, tol_px):
    """Per-pixel absolute difference. With tol_px > 0, a pixel only counts as different
    if it differs from every reference pixel within tol_px, so a frame that is
    misaligned by a pixel or two (face mode, warped by jittery landmarks) doesn't light
    up every edge. A drop is far bigger than the tolerance and still shows."""
    if tol_px <= 0:
        return cv2.absdiff(ref, img)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * tol_px + 1, 2 * tol_px + 1))
    lo, hi = cv2.erode(ref, k), cv2.dilate(ref, k)
    return cv2.max(cv2.subtract(img, hi), cv2.subtract(lo, img))


def edge_dye_mask(frame, s):
    """Dye-coloured regions that touch the edge of the camera picture. With black dye
    these are the tripod legs, hub and cable: fixed to the camera, so they slide across
    the face when the rig moves, but a drop on the face never reaches the frame edge."""
    hsv = cv2.cvtColor(_blur(frame), cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, np.array(s["dye_hsv_lo"], np.uint8), np.array(s["dye_hsv_hi"], np.uint8))
    _, lab = cv2.connectedComponents(m, connectivity=8)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    edge = edge[edge != 0]
    return np.isin(lab, edge).astype(np.uint8) * 255


class DropDetector:
    def __init__(self, settings):
        self.s = settings
        self.k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self.k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        self.k9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))

    @staticmethod
    def make_reference(frames):
        return np.median(np.stack(frames), axis=0).astype(np.uint8)

    def watch_mask(self, ref, roi):
        """The part of roi to watch for drops: everything except what was already
        dye-coloured in the before picture, plus a small margin. A drop can't show on
        top of its own colour, and with black dye this drops the tripod, cable, hair
        and old drops, whose edges would otherwise look new when the picture shifts
        by a pixel or two."""
        s = self.s
        hsv = cv2.cvtColor(_blur(ref), cv2.COLOR_BGR2HSV)
        old = cv2.inRange(hsv, np.array(s["dye_hsv_lo"], np.uint8), np.array(s["dye_hsv_hi"], np.uint8))
        pad = int(s.get("ignore_dye_pad_px", 0))
        if pad > 0:
            old = cv2.dilate(old, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1)))
        return cv2.bitwise_and(roi, cv2.bitwise_not(old))

    def analyse(self, ref, frame, roi):
        s = self.s
        fb = _blur(frame)
        d = _diff(_blur(ref), fb, s.get("align_tol_px", 0))
        change = (d.max(axis=2) > s["diff_thresh"]).astype(np.uint8) * 255
        change &= roi

        hsv = cv2.cvtColor(fb, cv2.COLOR_BGR2HSV)
        dye = cv2.inRange(hsv, np.array(s["dye_hsv_lo"], np.uint8), np.array(s["dye_hsv_hi"], np.uint8))
        dye &= change  # must be dye-coloured AND new since the reference
        dye = cv2.morphologyEx(dye, cv2.MORPH_OPEN, self.k3)
        dye = cv2.morphologyEx(dye, cv2.MORPH_CLOSE, self.k5)

        roi_px = max(1, cv2.countNonZero(roi))
        non_dye = cv2.bitwise_and(change, cv2.bitwise_not(cv2.dilate(dye, self.k9)))
        non_dye = cv2.morphologyEx(non_dye, cv2.MORPH_OPEN, self.k3)
        occlusion = cv2.countNonZero(non_dye) / roi_px

        contours, _ = cv2.findContours(dye, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        blobs = []
        for c in contours:
            a = cv2.contourArea(c)
            if a < s["min_blob_area"]:
                continue
            M = cv2.moments(c)
            if M["m00"] == 0:
                continue
            blobs.append(Blob(M["m10"] / M["m00"], M["m01"] / M["m00"], a, c))
        blobs.sort(key=lambda b: -b.area)

        sig, splash = [], []
        if blobs:
            big = blobs[0].area
            for b in blobs:
                (sig if b.area >= s["multi_drop_ratio"] * big else splash).append(b)
        return Analysis(sig, splash, occlusion, dye, change)


class MotionMeter:
    """Fraction of plate pixels that changed since the previous frame."""

    def __init__(self, settings):
        self.s = settings
        self.prev = None

    def reset(self):
        self.prev = None

    def __call__(self, frame, roi):
        g = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (7, 7), 0)
        if self.prev is None:
            self.prev = g
            return 1.0
        m = (_diff(self.prev, g, self.s.get("align_tol_px", 0)) > self.s["motion_pixel_thresh"]).astype(np.uint8) * 255
        self.prev = g
        return cv2.countNonZero(m & roi) / max(1, cv2.countNonZero(roi))


class TrialRunner:
    """IDLE -> ARMING -> WAITING -> RESULT. Call step(frame) every frame.

    ARMING: waits for the plate to be still, then averages frames into a
            reference image ("before" picture).
    WAITING: compares each frame to the reference. When dye has appeared, the
            hand/bottle has left the plate, and the scene has been still for
            settle_frames, the drop is judged.
    RESULT: keeps watching; a further drop adds a "multiple_drops" error.
    """

    IDLE, ARMING, WAITING, RESULT = "IDLE", "ARMING", "WAITING", "RESULT"

    def __init__(self, settings, zones):
        self.s = settings
        self.zones = zones
        self.det = DropDetector(settings)
        self.motion = MotionMeter(settings)
        self.state = self.IDLE
        self.trial = 0
        self.ref = None
        self.watch = None         # roi minus what was already dye-coloured in the reference
        self.roi = None           # plate mask, cropped to its bounding box
        self.crop = (0, 0, 0, 0)  # x, y, w, h of that bounding box in the full frame
        self._full_shape = None
        self.result = None
        self.last = None          # last Analysis (cropped coords), for drawing
        self.last_motion = 0.0
        self._arm_buf = []
        self._still = 0
        self._result_age = 0      # frames since the result, for the extra-drop window
        self.guide_deployed = False

    def set_zones(self, zones):
        self.zones = zones
        self._full_shape = None  # forces ROI/crop rebuild (and re-arm) on next frame

    def start_trial(self):
        self.trial += 1
        self.state = self.ARMING
        self.result = None
        self.last = None
        self._arm_buf = []
        self._still = 0
        self._result_age = 0
        self.motion.reset()

    def rearm(self):
        """Retake the reference without starting a new trial number.
        Before the first trial, this just starts trial 1."""
        if self.trial == 0:
            return self.start_trial()
        self.state = self.ARMING
        self.result = None
        self.last = None
        self._arm_buf = []
        self._still = 0
        self._result_age = 0
        self.motion.reset()

    @property
    def stale(self):
        """True if the plate has looked changed-but-not-dye and still for a while:
        the before picture is probably out of date (lighting shift, object left on plate)."""
        a = self.last
        return (self.state == self.WAITING and a is not None and not a.blobs
                and a.occlusion >= self.s["occlusion_frac"] and self._still >= self.s["stale_frames"])

    def stop(self):
        """Back to IDLE without a result (e.g. after a calibration drop)."""
        self.state = self.IDLE
        self.result = None
        self.last = None

    def mark_off_plate(self):
        """Operator says the drop missed the plate entirely."""
        if self.state not in (self.WAITING, self.ARMING):
            return None
        self.result = TrialResult(self.trial, "miss", "off_plate", 0, errors=["off_plate"],
                                  hint="Missed the eye completely. Steady the hand and aim for the lower lid.",
                                  guide_deployed=self.guide_deployed)
        self.state = self.RESULT
        return ("result", self.result)

    def step(self, frame, ignore=None):
        """Returns a list of events: ("armed",), ("result", r), ("extra_drop", r).
        ignore: optional full-frame mask of pixels never to judge (e.g. the camera rig)."""
        events = []
        if self.roi is None or self._full_shape != frame.shape[:2]:
            full = self.zones.roi_mask(frame.shape)
            x, y, w, h = cv2.boundingRect(full)
            if w < 10 or h < 10:
                raise ValueError("The plate zone is outside the camera image. Redraw the zones "
                                 "(were they drawn at a different camera resolution?)")
            self.crop = (x, y, w, h)
            self.roi = full[y:y + h, x:x + w]
            self._full_shape = frame.shape[:2]
            self.ref = None
            self.motion.reset()
            if self.state in (self.WAITING, self.RESULT):
                self.rearm()  # zones changed mid-trial: retake the reference
        x, y, w, h = self.crop
        frame = frame[y:y + h, x:x + w]  # only process the plate's bounding box

        mot = self.motion(frame, self.roi)
        self.last_motion = mot
        still = mot < self.s["motion_thresh"]
        self._still = self._still + 1 if still else 0

        if self.state == self.ARMING:
            if still:
                self._arm_buf.append(frame.copy())
            else:
                self._arm_buf = []
            if len(self._arm_buf) >= self.s["arm_frames"]:
                self.ref = self.det.make_reference(self._arm_buf)
                self.watch = self.det.watch_mask(self.ref, self.roi)
                self._arm_buf = []
                self._still = 0
                self.state = self.WAITING
                events.append(("armed",))
            return events

        if self.state not in (self.WAITING, self.RESULT) or self.ref is None:
            return events
        if self.state == self.RESULT:
            self._result_age += 1
            # Off-plate results (M key) have nothing to compare against, and after the
            # window closes the operator is probably wiping the target.
            if self.result.zone == "off_plate" or self._result_age > self.s["extra_drop_window_frames"]:
                return events

        watch = self.watch
        if ignore is not None:
            watch = cv2.bitwise_and(watch, cv2.bitwise_not(ignore[y:y + h, x:x + w]))
        a = self.det.analyse(self.ref, frame, watch)
        self.last = a
        settled = self._still >= self.s["settle_frames"] and a.occlusion < self.s["occlusion_frac"]
        if not settled or not a.blobs:
            return events

        if self.state == self.WAITING:
            self.result = self._judge(a)
            self.state = self.RESULT
            self._result_age = 0
            events.append(("result", self.result))
        elif not self._original_intact(a):
            # First drop moved or vanished: the target is being wiped/swapped. Stop watching.
            self._result_age = self.s["extra_drop_window_frames"] + 1
        elif len(a.blobs) > self.result.drops:
            self.result.drops = len(a.blobs)
            if "multiple_drops" not in self.result.errors:
                self.result.errors.append("multiple_drops")
            events.append(("extra_drop", self.result))
        return events

    def _original_intact(self, a):
        ox, oy, oa = self._orig
        tol = max(8.0, np.sqrt(oa))
        return any(np.hypot(b.cx - ox, b.cy - oy) < tol and 0.5 * oa < b.area < 2.5 * oa for b in a.blobs)

    def to_full(self, cx, cy):
        """Cropped coords -> full-frame coords."""
        return cx + self.crop[0], cy + self.crop[1]

    def _judge(self, a):
        b = a.blobs[0]
        self._orig = (b.cx, b.cy, b.area)
        fx, fy = self.to_full(b.cx, b.cy)
        z = self.zones.classify((fx, fy))
        outcome = z["outcome"] if z else "miss"
        zone = z["name"] if z else self.zones.outside
        hint, dist = self.zones.offset_hint((fx, fy))
        errors = []
        if outcome == "near":
            errors.append("landed_on_eye_not_pocket")
        elif outcome == "miss":
            errors.append("missed_eye")
        if len(a.blobs) > 1:
            errors.append("multiple_drops")
        if outcome == "hit":
            hint = None
        return TrialResult(self.trial, outcome, zone, len(a.blobs), round(fx, 1), round(fy, 1),
                           round(b.area, 1), None if dist is None else round(dist, 1), hint, errors,
                           self.guide_deployed)
