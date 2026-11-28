"""DropCoach: live eye-drop landing detector.

Face mode (default): the phone is fixed to the bottle and held over a printed face.
The app finds the eyes, moves the arm servo to correct up/down aim, speaks
left/right corrections, and judges where the blue drop lands (HIT = in an eye).

    python app.py --camera 0 --serial /dev/cu.usbserial-0001     (Mac)
    python app.py --camera 0 --serial COM3                       (Windows)
    python app.py --camera 0 --manual-zones                      (old click-drawn zones, fixed camera)

Keys: SPACE next trial | C calibrate aim (face mode) | R retake "before" picture | D debug masks | Q quit
      Manual mode only: Z redraw zones | M missed plate | G toggle guide
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

from camera import is_live, open_capture
from coach import Coach
from face import FaceTracker, FaceTrackerError, trim, warp_points, zones_from_landmarks
from face_mode import FaceMode
from hardware import SerialLink, Speaker
from profiles import add_user, home_angle, load_profiles, record_hit_angle, valid_name
from settings import load_settings
from vision import TrialRunner
from zones import Zones, edit_zones

WIN = "DropCoach"
OUTCOME_COLOR = {"hit": (60, 200, 60), "near": (0, 170, 255), "miss": (60, 60, 230)}
OUTCOME_TEXT = {"hit": "HIT", "near": "NEAR MISS", "miss": "MISS"}
STATE_TEXT = {
    "IDLE": "Press SPACE (or the button) to start a trial",
    "ARMING": "Taking the 'before' picture... keep hands off the plate",
    "WAITING": "Ready. Give ONE drop.",
    "RESULT": "Wipe or swap the target, then SPACE for the next trial",
}
FACE_STATE_TEXT = {
    "IDLE": "SPACE (or the button) to start a trial.  C = calibrate the aim point",
    "ARMING": "Hold the phone steady over the face...",
    "WAITING": "Ready. Give ONE drop.",
    "RESULT": "Wipe the print, then SPACE for the next trial",
}


def open_source(src, w, h):
    cap = open_capture(src, w, h)
    if not cap.isOpened():
        sys.exit(f"Could not open camera/video '{src}'. Run list_cameras.py to find the right number.")
    return cap


class Session:
    def __init__(self, root="sessions", meta=None):
        self.dir = os.path.join(root, time.strftime("%Y%m%d_%H%M%S"))
        os.makedirs(self.dir, exist_ok=True)
        if meta is not None:  # who used the rig, with or without the arm (read by web.py)
            with open(os.path.join(self.dir, "meta.json"), "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2)
        self.log = open(os.path.join(self.dir, "trials.jsonl"), "a", encoding="utf-8")
        print(f"[session] logging to {self.dir}")

    def write(self, event, r, img=None):
        self.log.write(json.dumps({"event": event, **r.to_dict()}) + "\n")
        self.log.flush()
        if img is not None:
            suffix = "" if event == "result" else "_extra"
            cv2.imwrite(os.path.join(self.dir, f"trial_{r.trial:03d}{suffix}.png"), img)

    def close(self, summary):
        self.log.close()
        with open(os.path.join(self.dir, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)


def draw(frame, runner, zones, coach, debug, knob, fps):
    img = frame.copy()
    zones.draw(img)
    ox, oy = runner.crop[:2]
    a = runner.last
    if a is not None and runner.state in ("WAITING", "RESULT"):
        cv2.drawContours(img, [b.contour for b in a.blobs], -1, (255, 255, 0), 2, offset=(ox, oy))
        cv2.drawContours(img, [b.contour for b in a.splash], -1, (180, 180, 0), 1, offset=(ox, oy))

    r = runner.result
    if r is not None and r.x is not None:
        c = OUTCOME_COLOR[r.outcome]
        p = (int(r.x), int(r.y))
        cv2.circle(img, p, 16, c, 3, cv2.LINE_AA)
        cv2.drawMarker(img, p, c, cv2.MARKER_CROSS, 40, 2, cv2.LINE_AA)

    W = img.shape[1]
    hits = sum(h["outcome"] == "hit" for h in coach.history)
    line2 = (f"Trial {runner.trial}   Hits {hits}/{len(coach.history)}   Guide {'IN' if coach.guide else 'OUT'}"
             f"   motion {runner.last_motion:.3f}")
    if a is not None:
        line2 += f"   occl {a.occlusion:.3f}"
    if knob is not None:
        line2 += f"   knob {knob}"
    line2 += f"   {fps:.0f} fps"
    _status(img, STATE_TEXT[runner.state], line2)
    if coach.guide:
        cv2.circle(img, (W - 24, 31), 12, (255, 120, 0), -1)
    _result_text(img, r)
    _stale_bar(img, runner, "Plate looks different from the before picture (lighting? object left on it?). Press R.")
    _key_help(img, "SPACE next | R retake before | Z zones | M missed plate | G guide | D debug | Q quit")
    if debug and a is not None:
        _inset(img, a.change_mask, "changed", 0)
        _inset(img, a.dye_mask, "dye", 1)
    return img


def draw_face(frame, fm, coach, debug, fps):
    """Face-mode overlay: live eye/face outlines, aim crosshair, arm angle, result."""
    s = fm.s
    img = trim(frame, s["image_trim"]).copy()
    H, W = img.shape[:2]
    runner, a, r = fm.runner, fm.runner.last, fm.runner.result
    if fm.lm is not None:
        zones_from_landmarks(fm.lm, [W, H]).draw(img)
    hinv = np.linalg.inv(fm.H) if fm.H is not None else None
    if hinv is not None and a is not None and runner.state in ("WAITING", "RESULT"):
        ox, oy = runner.crop[:2]
        for b in a.blobs:
            c = warp_points(b.contour.reshape(-1, 2) + (ox, oy), hinv).astype(np.int32)
            cv2.polylines(img, [c], True, (255, 255, 0), 2, cv2.LINE_AA)
    if hinv is not None and r is not None and r.x is not None:
        p = tuple(int(v) for v in warp_points([[r.x, r.y]], hinv)[0])
        c = OUTCOME_COLOR[r.outcome]
        cv2.circle(img, p, 16, c, 3, cv2.LINE_AA)
        cv2.drawMarker(img, p, c, cv2.MARKER_CROSS, 40, 2, cv2.LINE_AA)

    # aim: where the drop would land now, and an arrow to the nearest eye
    if fm.aim_pt is not None:
        on = fm.err is not None and fm.err.on_target
        c = (60, 220, 60) if on else (0, 140, 255)
        p = tuple(int(v) for v in fm.aim_pt)
        cv2.drawMarker(img, p, c, cv2.MARKER_TILTED_CROSS, 34, 3, cv2.LINE_AA)
        if fm.err is not None and not on:
            cv2.arrowedLine(img, p, tuple(int(v) for v in fm.err.target), c, 2, cv2.LINE_AA, tipLength=0.08)

    # arm angle bar (right edge)
    lo, hi = s["arm_min"], s["arm_max"]
    top, bot, x = 80, H - 50, W - 30
    cv2.rectangle(img, (x - 8, top), (x + 8, bot), (40, 40, 40), -1)
    frac = (fm.ctrl.angle - lo) / max(1e-6, hi - lo)
    y = int(bot - frac * (bot - top))
    cv2.rectangle(img, (x - 12, y - 4), (x + 12, y + 4), (255, 200, 0), -1)
    cv2.putText(img, f"arm {fm.ctrl.angle:.0f}", (x - 70, top - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 200, 0), 1,
                cv2.LINE_AA)

    if fm.calibrating:
        line1 = "CALIBRATING: the next drop sets the aim point" + ("" if runner.state == "WAITING" else " (SPACE first)")
    elif fm.waiting_for_face:
        line1 = "Looking for the face..."
    else:
        line1 = FACE_STATE_TEXT[runner.state]
    hits = sum(h["outcome"] == "hit" for h in coach.history)
    line2 = (f"Trial {runner.trial}   Hits {hits}/{len(coach.history)}   "
             f"{'face OK' if fm.lm is not None else 'NO FACE'}   motion {runner.last_motion:.3f}")
    if a is not None:
        line2 += f"   occl {a.occlusion:.3f}"
    line2 += f"   {fps:.0f} fps"
    _status(img, line1, line2)
    _result_text(img, r)
    _stale_bar(img, runner, "The face looks different from the before picture (lighting? something on the print?). Press R.")
    _key_help(img, "SPACE trial | C calibrate aim | R retake before | D debug | Q quit")
    if debug and a is not None:
        _inset(img, a.change_mask, "changed", 0)
        _inset(img, a.dye_mask, "dye", 1)
    return img


def _status(img, line1, line2):
    W = img.shape[1]
    cv2.rectangle(img, (0, 0), (W, 62), (0, 0, 0), -1)
    cv2.putText(img, line1, (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(img, line2, (12, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1, cv2.LINE_AA)


def _result_text(img, r):
    """Big result + hint."""
    if r is None:
        return
    H, W = img.shape[:2]
    c = OUTCOME_COLOR[r.outcome]
    txt = OUTCOME_TEXT[r.outcome] + ("  x" + str(r.drops) if r.drops > 1 else "")
    cv2.putText(img, txt, (20, 130), cv2.FONT_HERSHEY_DUPLEX, 2.0, (0, 0, 0), 8, cv2.LINE_AA)
    cv2.putText(img, txt, (20, 130), cv2.FONT_HERSHEY_DUPLEX, 2.0, c, 3, cv2.LINE_AA)
    if r.hint:
        cv2.rectangle(img, (0, H - 70), (W, H - 36), (0, 0, 0), -1)
        cv2.putText(img, r.hint, (12, H - 46), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1, cv2.LINE_AA)


def _stale_bar(img, runner, text):
    if runner.stale:
        H, W = img.shape[:2]
        cv2.rectangle(img, (0, H - 70), (W, H - 36), (0, 0, 120), -1)
        cv2.putText(img, text, (12, H - 46), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)


def _key_help(img, text):
    H, W = img.shape[:2]
    cv2.rectangle(img, (0, H - 30), (W, H), (0, 0, 0), -1)
    cv2.putText(img, text, (12, H - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (170, 170, 170), 1, cv2.LINE_AA)


def _inset(img, mask, label, slot):
    H, W = img.shape[:2]
    w = W // 5
    h = max(1, int(mask.shape[0] * w / mask.shape[1]))
    small = cv2.cvtColor(cv2.resize(mask, (w, h)), cv2.COLOR_GRAY2BGR)
    x, y = W - w - 10, 72 + slot * (h + 24)
    if y + h > H:
        return
    img[y:y + h, x:x + w] = small
    cv2.rectangle(img, (x, y), (x + w, y + h), (255, 255, 255), 1)
    cv2.putText(img, label, (x + 4, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)


class App:
    def __init__(self, args):
        self.args = args
        self.s = load_settings(args.settings)
        self.user, home = self._resolve_user()
        self.cap = open_source(args.camera, self.s["frame_width"], self.s["frame_height"])
        ok, frame = self.cap.read()
        if not ok:
            sys.exit("Camera opened but returned no frame.")
        print(f"[camera] {frame.shape[1]}x{frame.shape[0]}")

        if not args.headless:
            cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
        self.face_mode = not args.manual_zones
        self.link = SerialLink(args.serial)
        self.voice = Speaker(enabled=not (args.no_audio or args.headless))
        if self.face_mode:
            try:
                tracker = FaceTracker(args.face_model or self.s["face_model"])
            except FaceTrackerError as e:
                sys.exit(str(e))
            self.face = FaceMode(self.s, tracker, self.link.send, self.voice.say, home=home)
            self.zones = None
            self.runner = self.face.runner
            self.face.park()
        else:
            self.face = None
            self.zones = self._load_zones(frame)
            self.runner = TrialRunner(self.s, self.zones)
            self.link.send("GUIDE OUT")
        self.coach = Coach(self.s, face_mode=self.face_mode)
        self.session = Session(meta={"user": self.user, "arm": bool(args.serial),
                                     "started": time.time(), "demo": False})
        self.debug = False
        self.knob = None
        self.fps = 0.0
        if args.autostart or args.headless:
            self.next_trial()

    def _load_zones(self, frame):
        zones = Zones.load(self.args.zones)
        size = [frame.shape[1], frame.shape[0]]
        if zones is not None and zones.size and zones.size != size:
            print(f"[zones] {self.args.zones} was drawn at {zones.size[0]}x{zones.size[1]} but the "
                  f"camera gives {size[0]}x{size[1]}. Zones must be redrawn.")
            zones = None
        if zones is None:
            if self.args.headless:
                sys.exit(f"No usable {self.args.zones}; draw zones in the live app first (press Z).")
            zones = edit_zones(WIN, frame, self.cap.read if is_live(self.args.camera) else None)
            if zones is None:
                sys.exit("Zone drawing cancelled.")
            zones.save(self.args.zones)
            print(f"[zones] saved {self.args.zones}")
        return zones

    def _resolve_user(self):
        """--user, else the person picked in the web app (profiles.json "active"), else Guest."""
        path = self.args.profiles
        user = self.args.user or load_profiles(path)["active"] or "Guest"
        if not valid_name(user):
            print(f"[user] '{user}' is not a valid name (letters, digits, space, - and ' only); using Guest")
            user = "Guest"
        user = user.strip()
        home = None
        if user != "Guest":  # Guest is shared by everyone (e.g. demo visitors): always arm_center
            try:
                home = home_angle(add_user(path, user), user)
            except OSError as e:
                print(f"[user] could not write {path} ({e}); the arm home angle won't be learned")
        print(f"[user] {user} (arm home {home if home is not None else self.s['arm_center']})")
        return user, home

    # ---------- actions ----------
    def next_trial(self):
        if self.face_mode:
            self.face.start_trial()
        else:
            self.runner.start_trial()
        self.link.send("READY")

    def handle_result(self, r, frame):
        self.link.send(f"RESULT {r.outcome.upper()}")
        actions, speech = self.coach.on_result(r)
        for act in actions:
            self.link.send("GUIDE IN" if act == "guide_in" else "GUIDE OUT")
        self.runner.guide_deployed = self.coach.guide
        self.voice.say(speech)
        self.coach.record(r)
        self.session.write("result", r, self.render(frame, debug=False))
        # Learn only with a real arm connected (otherwise the angle was never applied), and not for Guest.
        if r.outcome == "hit" and r.arm_angle is not None and self.args.serial and self.user != "Guest":
            try:
                home = record_hit_angle(self.args.profiles, self.user, r.arm_angle,
                                        self.s["arm_min"], self.s["arm_max"])
                print(f"[user] {self.user}: hit with the arm at {r.arm_angle}, home angle now {home}")
            except OSError as e:
                print(f"[user] could not save the arm angle ({e})")
        print(f"[trial {r.trial}] {r.outcome.upper()} zone={r.zone} drops={r.drops} "
              f"at=({r.x},{r.y}) errors={r.errors}")

    def handle_calibrated(self, r, frame):
        self.voice.say("Aim calibrated.")
        self.session.write("calibration", r, self.render(frame, debug=False))
        print(f"[trial {r.trial}] calibration drop at ({r.x},{r.y}) -> {self.s['aim_file']}")

    def handle_extra(self, r, frame):
        self.voice.say(self.coach.on_extra_drop(r))
        self.coach.record(r)
        self.session.write("extra_drop", r, self.render(frame, debug=False))
        print(f"[trial {r.trial}] extra drop -> drops={r.drops}")

    def toggle_guide(self):
        self.coach.guide = not self.coach.guide
        self.runner.guide_deployed = self.coach.guide
        self.link.send("GUIDE IN" if self.coach.guide else "GUIDE OUT")

    def render(self, frame, debug=None):
        debug = self.debug if debug is None else debug
        if self.face_mode:
            return draw_face(frame, self.face, self.coach, debug, self.fps)
        return draw(frame, self.runner, self.zones, self.coach, debug, self.knob, self.fps)

    # ---------- main loop ----------
    def run(self):
        try:
            self._loop()
        finally:
            # Always save the summary and park the arm/guide, even after Ctrl-C or a crash.
            summary = self.coach.summary()
            self.session.close(summary)
            if self.face_mode:
                self.face.park()
            else:
                self.link.send("GUIDE OUT")
            self.link.close()
            self.cap.release()
            if not self.args.headless:
                cv2.destroyAllWindows()
            print("\n=== Session summary ===")
            print(json.dumps(summary, indent=2))

    def _read(self):
        """Read a frame. Live sources (USB camera, phone over Wi-Fi) get retried and
        reopened for up to ~10 s, so a Wi-Fi hiccup doesn't end the session."""
        ok, frame = self.cap.read()
        if ok or not is_live(self.args.camera):
            return ok, frame
        for attempt in range(20):
            print(f"[camera] no frame, retrying ({attempt + 1}/20)...")
            time.sleep(0.5)
            if attempt % 4 == 3:
                self.cap.release()
                self.cap = open_capture(self.args.camera, self.s["frame_width"], self.s["frame_height"])
            ok, frame = self.cap.read()
            if ok:
                print("[camera] back")
                self.runner.motion.reset()
                return ok, frame
        print("[camera] gave up: camera/stream not responding")
        return False, None

    def _loop(self):
        t_prev = time.time()
        while True:
            ok, frame = self._read()
            if not ok:
                break

            events = self.face.step(frame, time.time()) if self.face_mode else self.runner.step(frame)
            for ev in events:
                if ev[0] == "armed":
                    print(f"[trial {self.runner.trial}] armed")
                    self.voice.say("Ready.")
                elif ev[0] == "result":
                    self.handle_result(ev[1], frame)
                elif ev[0] == "calibrated":
                    self.handle_calibrated(ev[1], frame)
                elif ev[0] == "extra_drop":
                    self.handle_extra(ev[1], frame)

            for line in self.link.poll():
                if line == "BTN NEXT":
                    self.next_trial()
                elif line.startswith("KNOB "):
                    try:
                        self.knob = int(line.split()[1])
                    except (IndexError, ValueError):
                        pass

            now = time.time()
            self.fps = 0.9 * self.fps + 0.1 / max(1e-3, now - t_prev)
            t_prev = now

            if self.args.headless:
                continue

            cv2.imshow(WIN, self.render(frame))
            k = cv2.waitKey(1) & 0xFF
            if k in (ord("q"), 27):
                break
            elif k == ord(" "):
                self.next_trial()
            elif k == ord("r"):
                (self.face.rearm if self.face_mode else self.runner.rearm)()
                self.link.send("READY")
            elif k == ord("d"):
                self.debug = not self.debug
            elif k == ord("c") and self.face_mode:
                self.face.calibrate()
                self.face.cues.hold(time.time())
                self.voice.say("Calibrating. Give one drop.")
            elif k in (ord("g"), ord("m"), ord("z")) and self.face_mode:
                print("[keys] G, M and Z only work with --manual-zones")
            elif k == ord("g"):
                self.toggle_guide()
            elif k == ord("m"):
                ev = self.runner.mark_off_plate()
                if ev:
                    self.handle_result(ev[1], frame)
            elif k == ord("z"):
                new = edit_zones(WIN, frame, self._read if is_live(self.args.camera) else None)
                if new is not None:
                    self.zones = new
                    self.zones.save(self.args.zones)
                    self.runner.set_zones(new)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--camera", default="0", help="camera index (0, 1, 2...) or a video file to replay")
    ap.add_argument("--serial", default=None, help="ESP32 port: /dev/cu.usbserial-XXXX (Mac) or COM3 (Windows)")
    ap.add_argument("--settings", default="settings.json")
    ap.add_argument("--zones", default="zones.json", help="manual mode: zones file")
    ap.add_argument("--manual-zones", action="store_true",
                    help="old mode: fixed camera, click-drawn zones (pocket/eye/plate) instead of face detection")
    ap.add_argument("--face-model", default=None, help="MediaPipe face model (default from settings: "
                                                         "models/face_landmarker.task)")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--user", default=None, help="who is using the rig (default: the person picked in web.py)")
    ap.add_argument("--profiles", default="profiles.json", help="household profiles file (shared with web.py)")
    ap.add_argument("--autostart", action="store_true", help="start trial 1 immediately")
    ap.add_argument("--headless", action="store_true",
                    help="no window: replay a video, print results, write the session log")
    App(ap.parse_args(argv)).run()


if __name__ == "__main__":
    main()
