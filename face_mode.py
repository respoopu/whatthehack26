"""Face mode: the phone is fixed to the bottle and moves in the hand over a printed face.

Every frame:
  1. MediaPipe finds the face (478 points).
  2. Aim: where the drop would land (calibrated aim point) vs the nearest eye ->
     servo angle (up/down) and spoken left/right cues. Runs whenever a face is seen.
  3. Judging: the frame is warped into the "anchor" frame (the view when the trial
     started) using a homography between the face points. The print is flat, so in
     anchor space it looks still and the existing TrialRunner works unchanged.
No GUI and no hardware in here: send/say are callables, the tracker is injected."""
import cv2
import numpy as np

from aim import AimController, AimVoice, aim_point, load_aim, offset_from_landing, save_aim
from face import aim_error, hint_from_error, homography, iris_diameter, trim, warp_points, zones_from_landmarks
from vision import TrialRunner, edge_dye_mask


class FaceMode:
    def __init__(self, settings, tracker, send, say, home=None):
        self.s = settings
        self.tracker = tracker
        self.send = send
        self.say = say
        # zones are set when a trial anchors on a face; change/motion tolerate landmark jitter
        self.runner = TrialRunner(dict(settings, align_tol_px=settings["face_align_tol_px"]), None)
        self.ctrl = AimController(settings, home)
        self.cues = AimVoice(settings)
        self.offset = load_aim(settings["aim_file"])
        self.lm = None
        self.anchor_lm = None
        self.anchor_shape = None
        self.frame_shape = None
        self.H = None              # current frame -> anchor frame
        self.aim_pt = None
        self.err = None
        self.zones = None          # anchor-space zones
        self.waiting_for_face = False
        self.calibrating = False

    # ---------- actions ----------
    def start_trial(self):
        """New trial: anchors on the next frame that shows a face."""
        self.waiting_for_face = True

    def rearm(self):
        if self.anchor_lm is not None:
            self.runner.rearm()

    def calibrate(self):
        """The next judged drop sets the aim point instead of being scored."""
        self.calibrating = True

    def park(self):
        a = self.ctrl.park()
        self.send(f"ARM {a}")
        return a

    # ---------- per frame ----------
    def step(self, frame, now):
        events = []
        frame = trim(frame, self.s["image_trim"])
        self.frame_shape = frame.shape[:2]
        lm = self.tracker.detect(frame, int(now * 1000))
        self.lm = lm

        if lm is not None:
            self.aim_pt = aim_point(frame.shape, self.offset, iris_diameter(lm))
            self.err = aim_error(lm, self.aim_pt, self.s["aim_target_down"])
        else:
            self.aim_pt = self.err = None
        angle = self.ctrl.update(self.err, now)
        if angle is not None:
            self.send(f"ARM {angle}")
        cue = self.cues.update(self.err, now)
        if cue:
            self.say(cue)

        if lm is None:
            self.H = None
            return events
        if self.waiting_for_face:
            self.waiting_for_face = False
            self._anchor(lm, frame.shape, new_trial=True)
        elif self.anchor_lm is not None and frame.shape[:2] != self.anchor_shape:
            print("[face] camera resolution changed, re-anchoring")
            self._anchor(lm, frame.shape, new_trial=False)
        if self.anchor_lm is None or self.runner.state == self.runner.IDLE:
            return events

        self.H = homography(lm, self.anchor_lm)
        if self.H is None:
            return events
        h, w = self.anchor_shape
        warped = cv2.warpPerspective(frame, self.H, (w, h))
        for ev in self.runner.step(warped, self._rig_mask(frame, (w, h))):
            if ev[0] == "result":
                ev = self._on_result(ev[1])
            elif ev[0] == "extra_drop" and self.runner.state == self.runner.IDLE:
                continue
            events.append(ev)
            self.cues.hold(now)  # the app speaks on every event; don't talk over it
        return events

    def _rig_mask(self, frame, size):
        """Face-aligned mask of what to ignore: dye-coloured things touching the camera
        frame edge (tripod, cable), and whatever is outside the camera's view (filled
        black by the warp), plus a margin for warp blur and jitter."""
        if not self.s.get("ignore_edge_dye", True):
            return None
        m = cv2.warpPerspective(edge_dye_mask(frame, self.s), self.H, size, flags=cv2.INTER_NEAREST,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=255)
        pad = int(self.s.get("ignore_dye_pad_px", 0))
        if pad > 0:
            m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1)))
        return m

    def _anchor(self, lm, shape, new_trial):
        self.anchor_lm = np.array(lm, np.float32)
        self.anchor_shape = shape[:2]
        self.zones = zones_from_landmarks(self.anchor_lm, [shape[1], shape[0]])
        self.runner.set_zones(self.zones)
        if new_trial:
            self.runner.start_trial()
        else:
            self.runner.rearm()

    def _on_result(self, r):
        if self.calibrating:
            landing = warp_points([[r.x, r.y]], np.linalg.inv(self.H))[0]
            self.offset = offset_from_landing(self.frame_shape, landing, iris_diameter(self.lm))
            save_aim(self.s["aim_file"], self.offset)
            self.calibrating = False
            self.runner.stop()  # not a scored trial: no extra-drop watch, no HIT/MISS on screen
            print(f"[aim] calibrated: offset {self.offset[0]:+.2f}, {self.offset[1]:+.2f} iris diameters")
            return ("calibrated", r)
        e = aim_error(self.anchor_lm, (r.x, r.y), self.s["aim_target_down"])
        r.err_up, r.err_side = round(e.up, 2), round(e.side, 2)
        r.eye = ("eye_l", "eye_r")[e.eye]
        r.arm_angle = self.ctrl.last_sent
        if r.outcome == "miss":
            r.hint = hint_from_error(e, self.s["hint_tol"])
        return ("result", r)
