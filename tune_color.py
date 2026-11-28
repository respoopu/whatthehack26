"""Tune the dye colour range on your real setup.

    python tune_color.py --camera 0

Put a few dyed drops on the target. CLICK on a drop to auto-set the range
around it, then fine-tune the sliders until the drops are solid white in the
mask and nothing else is (iris, lid line, shadows). S = save, Q = quit.
"""
import argparse

import cv2
import numpy as np

from camera import is_live, open_capture
from settings import load_settings, save_settings

WIN = "Dye tuner"
NAMES = ["H lo", "H hi", "S lo", "S hi", "V lo", "V hi"]
MAXV = [179, 179, 255, 255, 255, 255]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", default="0")
    ap.add_argument("--settings", default="settings.json")
    args = ap.parse_args()
    s = load_settings(args.settings)

    is_cam = is_live(args.camera)  # camera index or phone stream URL
    cap = open_capture(args.camera, s["frame_width"], s["frame_height"])
    if not cap.isOpened():
        raise SystemExit(f"Could not open camera/video '{args.camera}'. Try --camera 1 or 2.")

    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    init = [s["dye_hsv_lo"][0], s["dye_hsv_hi"][0], s["dye_hsv_lo"][1], s["dye_hsv_hi"][1],
            s["dye_hsv_lo"][2], s["dye_hsv_hi"][2]]
    for n, m, v in zip(NAMES, MAXV, init):
        cv2.createTrackbar(n, WIN, int(v), m, lambda _: None)

    state = {"hsv": None}

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN and state["hsv"] is not None:
            w = state["hsv"].shape[1]
            x = x % w  # clicks on the mask half map back to the image
            patch = state["hsv"][max(0, y - 3):y + 4, max(0, x - 3):x + 4].reshape(-1, 3)
            h, sat, val = np.median(patch, axis=0).astype(int)
            print(f"clicked HSV = ({h}, {sat}, {val})")
            for n, m, v in zip(NAMES, MAXV, [h - 12, h + 12, max(40, sat - 70), 255, max(30, val - 90), 255]):
                cv2.setTrackbarPos(n, WIN, int(np.clip(v, 0, m)))

    cv2.setMouseCallback(WIN, on_mouse)

    while True:
        ok, frame = cap.read()
        if not ok:
            if is_cam:
                raise SystemExit("Camera stopped returning frames.")
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)  # loop video files
            continue
        hsv = cv2.cvtColor(cv2.GaussianBlur(frame, (5, 5), 0), cv2.COLOR_BGR2HSV)
        state["hsv"] = hsv
        v = [cv2.getTrackbarPos(n, WIN) for n in NAMES]
        lo, hi = np.array([v[0], v[2], v[4]]), np.array([v[1], v[3], v[5]])
        mask = cv2.inRange(hsv, lo, hi)
        view = np.hstack([frame, cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)])
        cv2.putText(view, "Click a drop. Tune until only drops are white. S=save  Q=quit",
                    (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA)
        cv2.imshow(WIN, view)
        k = cv2.waitKey(1) & 0xFF
        if k == ord("s"):
            s["dye_hsv_lo"], s["dye_hsv_hi"] = lo.tolist(), hi.tolist()
            save_settings(s, args.settings)
            print(f"saved dye range {lo.tolist()} - {hi.tolist()} to {args.settings}")
        elif k in (ord("q"), 27):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
