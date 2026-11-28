"""Live aim: turns the aim error into servo angles and spoken cues, and stores the
calibrated aim point (where a drop lands in the picture, relative to the centre)."""
import json
import math
import os

FACE_LOST = "I can't see the face. Hold the phone a little higher."


class AimController:
    """Arm servo angle from the up/down aim error: smoothed, clamped, rate-limited."""

    def __init__(self, settings):
        self.s = settings
        self.park()

    def park(self):
        self.angle = float(self.s["arm_center"])
        self.last_sent = int(self.s["arm_center"])
        self.last_send_t = -math.inf
        return self.last_sent

    def update(self, err, now):
        """Returns the angle to send, or None. With no face (err None) the arm holds still."""
        if err is None:
            return None
        s = self.s
        # Continuous deadband: no correction within arm_deadband of the eye centre, then a
        # ramp. (Snapping to centre whenever the aim is inside the lid made the arm jump
        # ~10 degrees each time the aim crossed the lid line.)
        sign = -1 if s["arm_invert"] else 1
        excess = max(0.0, abs(err.up) - s["arm_deadband"])
        target = s["arm_center"] + sign * s["arm_gain"] * math.copysign(excess, err.up)
        target = min(max(target, s["arm_min"]), s["arm_max"])
        self.angle += s["arm_ema"] * (target - self.angle)
        a = int(round(self.angle))
        if abs(a - self.last_sent) >= s["arm_min_step"] and now - self.last_send_t >= 1.0 / s["arm_max_hz"]:
            self.last_sent, self.last_send_t = a, now
            return a
        return None


class AimVoice:
    """Spoken left/right corrections and a 'can't see the face' warning, sharing one cooldown."""

    def __init__(self, settings):
        self.s = settings
        self.last_said = -math.inf
        self.side_run = 0        # consecutive frames off to one side (signed)
        self.lost_since = None
        self.lost_said = False   # "can't see the face" is said once per loss

    def hold(self, now):
        """Someone else just spoke (a result, "Ready"): no cue for a full cooldown."""
        self.last_said = now
        self.side_run = 0

    def _say(self, text, now):
        if now - self.last_said < self.s["voice_cooldown_s"]:
            return None
        self.last_said = now
        return text

    def update(self, err, now):
        if err is None:
            self.side_run = 0
            if self.lost_since is None:
                self.lost_since = now
            if not self.lost_said and now - self.lost_since >= self.s["face_lost_say_s"]:
                said = self._say(FACE_LOST, now)
                self.lost_said = said is not None
                return said
            return None
        self.lost_since = None
        self.lost_said = False
        if abs(err.side) <= self.s["side_tol"]:
            self.side_run = 0
            return None
        sign = 1 if err.side > 0 else -1
        self.side_run = self.side_run + sign if self.side_run * sign > 0 else sign
        if abs(self.side_run) < self.s["side_frames"]:
            return None
        right = (sign > 0) != bool(self.s["side_invert"])
        return self._say("Move a little right." if right else "Move a little left.", now)


def load_aim(path):
    """Saved aim offset (iris units from the image centre), or (0, 0) if missing or unreadable."""
    if not os.path.exists(path):
        return (0.0, 0.0)
    try:
        with open(path, encoding="utf-8") as f:
            dx, dy = json.load(f)["offset"]
        return (float(dx), float(dy))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"[aim] could not read {path} ({e}); using the image centre. Press C to recalibrate.")
        return (0.0, 0.0)


def save_aim(path, offset):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"offset": [float(offset[0]), float(offset[1])]}, f, indent=2)


def aim_point(shape, offset, iris_px):
    """Pixel where a drop would land now. The offset scales with iris size, i.e. with distance."""
    h, w = shape[:2]
    return (w / 2 + offset[0] * iris_px, h / 2 + offset[1] * iris_px)


def offset_from_landing(shape, pt, iris_px):
    h, w = shape[:2]
    return ((pt[0] - w / 2) / iris_px, (pt[1] - h / 2) / iris_px)
