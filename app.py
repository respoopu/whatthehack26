"""DropCoach: live eye-drop landing detector.

    python app.py --camera 0 --serial /dev/cu.usbserial-0001     (Mac)
    python app.py --camera 0 --serial COM3                       (Windows)

Keys: SPACE next trial | R retake "before" picture | Z redraw zones | M missed plate
      G toggle guide | D debug masks | Q quit
"""
import argparse
import json
import os
import sys
import time

import cv2

from camera import is_live, open_capture
from coach import Coach
from hardware import SerialLink, Speaker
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


def open_source(src, w, h):
    cap = open_capture(src, w, h)
    if not cap.isOpened():
        sys.exit(f"Could not open camera/video '{src}'. Run list_cameras.py to find the right number.")
    return cap


class Session:
    def __init__(self, root="sessions"):
        self.dir = os.path.join(root, time.strftime("%Y%m%d_%H%M%S"))
        os.makedirs(self.dir, exist_ok=True)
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

    H, W = img.shape[:2]
    # top status bar
    cv2.rectangle(img, (0, 0), (W, 62), (0, 0, 0), -1)
    cv2.putText(img, STATE_TEXT[runner.state], (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    hits = sum(h["outcome"] == "hit" for h in coach.history)
    line2 = (f"Trial {runner.trial}   Hits {hits}/{len(coach.history)}   Guide {'IN' if coach.guide else 'OUT'}"
             f"   motion {runner.last_motion:.3f}")
    if a is not None:
        line2 += f"   occl {a.occlusion:.3f}"
    if knob is not None:
        line2 += f"   knob {knob}"
    line2 += f"   {fps:.0f} fps"
    cv2.putText(img, line2, (12, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1, cv2.LINE_AA)
    if coach.guide:
        cv2.circle(img, (W - 24, 31), 12, (255, 120, 0), -1)

    # big result + hint
    if r is not None:
        c = OUTCOME_COLOR[r.outcome]
        txt = OUTCOME_TEXT[r.outcome] + ("  x" + str(r.drops) if r.drops > 1 else "")
        cv2.putText(img, txt, (20, 130), cv2.FONT_HERSHEY_DUPLEX, 2.0, (0, 0, 0), 8, cv2.LINE_AA)
        cv2.putText(img, txt, (20, 130), cv2.FONT_HERSHEY_DUPLEX, 2.0, c, 3, cv2.LINE_AA)
        if r.hint:
            cv2.rectangle(img, (0, H - 70), (W, H - 36), (0, 0, 0), -1)
            cv2.putText(img, r.hint, (12, H - 46), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1, cv2.LINE_AA)

    if runner.stale:
        cv2.rectangle(img, (0, H - 70), (W, H - 36), (0, 0, 120), -1)
        cv2.putText(img, "Plate looks different from the before picture (lighting? object left on it?). Press R.",
                    (12, H - 46), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)

    cv2.rectangle(img, (0, H - 30), (W, H), (0, 0, 0), -1)
    cv2.putText(img, "SPACE next | R retake before | Z zones | M missed plate | G guide | D debug | Q quit",
                (12, H - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (170, 170, 170), 1, cv2.LINE_AA)

    if debug and a is not None:
        _inset(img, a.change_mask, "changed", 0)
        _inset(img, a.dye_mask, "dye", 1)
    return img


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
        self.cap = open_source(args.camera, self.s["frame_width"], self.s["frame_height"])
        ok, frame = self.cap.read()
        if not ok:
            sys.exit("Camera opened but returned no frame.")
        print(f"[camera] {frame.shape[1]}x{frame.shape[0]}")

        if not args.headless:
            cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
        self.zones = self._load_zones(frame)

        self.link = SerialLink(args.serial)
        self.voice = Speaker(enabled=not (args.no_audio or args.headless))
        self.coach = Coach(self.s)
        self.runner = TrialRunner(self.s, self.zones)
        self.session = Session()
        self.debug = False
        self.knob = None
        self.fps = 0.0
        self.link.send("GUIDE OUT")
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

    # ---------- actions ----------
    def next_trial(self):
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
        print(f"[trial {r.trial}] {r.outcome.upper()} zone={r.zone} drops={r.drops} "
              f"at=({r.x},{r.y}) errors={r.errors}")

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
        return draw(frame, self.runner, self.zones, self.coach,
                    self.debug if debug is None else debug, self.knob, self.fps)

    # ---------- main loop ----------
    def run(self):
        try:
            self._loop()
        finally:
            # Always save the summary and park the guide, even after Ctrl-C or a crash.
            summary = self.coach.summary()
            self.session.close(summary)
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

            for ev in self.runner.step(frame):
                if ev[0] == "armed":
                    print(f"[trial {self.runner.trial}] armed")
                    self.voice.say("Ready.")
                elif ev[0] == "result":
                    self.handle_result(ev[1], frame)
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
                self.runner.rearm()
                self.link.send("READY")
            elif k == ord("d"):
                self.debug = not self.debug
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
    ap.add_argument("--zones", default="zones.json")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--autostart", action="store_true", help="start trial 1 immediately")
    ap.add_argument("--headless", action="store_true",
                    help="no window: replay a video, print results, write the session log")
    App(ap.parse_args(argv)).run()


if __name__ == "__main__":
    main()
