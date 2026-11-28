"""Face geometry from MediaPipe Face Landmarker points (478 incl. iris): zones, face
axes, aim error, and the homography that lines frames up with the printed face.

Pure numpy/OpenCV, so it can be tested on synthetic landmarks. MediaPipe is only
imported by FaceTracker."""
import os
from dataclasses import dataclass

import cv2
import numpy as np

from zones import Zones

# Standard MediaPipe face-mesh index lists.
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
             152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
EYE0 = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
EYE1 = [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466]
EYE_CONTOURS = (EYE0, EYE1)
IRIS = ((468, 469, 470, 471, 472), (473, 474, 475, 476, 477))  # centre first; ring pairs 1/3 and 2/4 opposite
FOREHEAD, CHIN = 10, 152
NOSE = [1, 2, 4, 5, 6, 168, 197, 195]
BROWS = [70, 63, 105, 66, 107, 336, 296, 334, 293, 300]
EYE_CORNERS = [33, 133, 263, 362]
STABLE = FACE_OVAL + NOSE + BROWS + EYE_CORNERS  # used for the homography (no lips)

ZONE_COLORS = {"hit": [60, 200, 60], "miss": [200, 200, 200]}
# Drops are watched for a little beyond the face outline, so one that just misses the
# face is judged ("off_face", a miss) instead of never being seen.
OFF_FACE_SCALE = 1.25


def trim(frame, t):
    """Cut [top, bottom, left, right] pixels off the edges (e.g. to hide the nozzle)."""
    top, bottom, left, right = (int(v) for v in t)
    h, w = frame.shape[:2]
    return frame[top:h - bottom, left:w - right]


def homography(src_lm, dst_lm, max_err_px=4.0):
    """3x3 matrix mapping src landmarks onto dst landmarks, or None if unreliable.

    Least squares over all stable points rather than RANSAC: MediaPipe's points
    jitter smoothly (no wild outliers), so averaging all of them gives the steadiest
    fit, while RANSAC's inlier cut-off throws whole frames away once jitter nears it."""
    src = np.asarray(src_lm, np.float32)[STABLE]
    dst = np.asarray(dst_lm, np.float32)[STABLE]
    try:
        H, _ = cv2.findHomography(src, dst, 0)
    except cv2.error:
        return None
    if H is None or not np.isfinite(H).all():
        return None
    err = np.linalg.norm(warp_points(src, H) - dst, axis=1).mean()
    return H if err <= max_err_px else None


def warp_points(pts, H):
    p = np.asarray(pts, np.float32).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(p, np.asarray(H, np.float64)).reshape(-1, 2)


def zones_from_landmarks(lm, size):
    """eye_l / eye_r (hit), face and a margin around it called off_face (miss), in priority order."""
    lm = np.asarray(lm, np.float64)
    oval = lm[FACE_OVAL]
    c = oval.mean(axis=0)
    polys = [("eye_l", "Eye", "hit", lm[EYE0]), ("eye_r", "Eye", "hit", lm[EYE1]),
             ("face", "Face", "miss", oval), ("off_face", "Off face", "miss", c + OFF_FACE_SCALE * (oval - c))]
    zones = [{"name": n, "label": label, "outcome": o, "color": ZONE_COLORS[o] if n != "off_face" else [110, 110, 110],
              "points": np.round(p).astype(int).tolist()} for n, label, o, p in polys]
    return Zones(zones, size=size, outside="off_face")


def iris_diameter(lm):
    """Mean iris diameter in pixels (both eyes, both ring pairs). Adult irises are ~11.7 mm."""
    lm = np.asarray(lm)
    d = [np.linalg.norm(lm[i[a]] - lm[i[b]]) for i in IRIS for a, b in ((1, 3), (2, 4))]
    return float(np.mean(d))


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else v


def face_axes(lm):
    """(up, side) unit vectors: up = chin -> forehead; side = eye 0 -> eye 1, made perpendicular to up."""
    lm = np.asarray(lm, np.float64)
    up = _unit(lm[FOREHEAD] - lm[CHIN])
    across = lm[IRIS[1][0]] - lm[IRIS[0][0]]
    side = _unit(across - (across @ up) * up)
    return up, side


@dataclass
class AimError:
    eye: int                 # 0 = eye containing landmark 33, 1 = eye containing 263
    up: float                # iris units; + = point is towards the forehead from the eye centre
    side: float              # iris units; + = from eye 0 towards eye 1 (the person's left)
    on_target: bool          # point inside that eye's lid polygon
    target: tuple            # (x, y) eye centre (iris centre landmark)


def aim_error(lm, pt, target_down=0.0):
    """Where pt is relative to the nearest eye's target, along the face's own axes, in iris units.

    The target is target_down iris diameters below the iris centre (towards the chin),
    i.e. the lower half of the eye, nearer the lower-lid pocket. on_target is still
    "anywhere inside the eye"."""
    lm = np.asarray(lm, np.float64)
    p = np.asarray(pt, np.float64).reshape(2)
    centres = [lm[i[0]] for i in IRIS]
    eye = int(np.argmin([np.linalg.norm(p - c) for c in centres]))
    up, side = face_axes(lm)
    iris = max(iris_diameter(lm), 1e-6)
    target = centres[eye] - target_down * iris * up
    d = (p - target) / iris
    poly = lm[EYE_CONTOURS[eye]].astype(np.float32)
    inside = cv2.pointPolygonTest(poly, (float(p[0]), float(p[1])), False) >= 0
    return AimError(eye, float(d @ up), float(d @ side), bool(inside), (float(target[0]), float(target[1])))


def landing_hint(lm, pt, tol):
    """Coaching line for where a drop landed relative to the nearest eye, or None if close."""
    return hint_from_error(aim_error(lm, pt), tol)


def hint_from_error(e, tol):
    if e.up > tol:
        return "Too high. Aim a little lower."
    if e.up < -tol:
        return "Too low. Aim a little higher."
    if abs(e.side) > tol:
        return "Off to the side. Line the tip up over the eye."
    return None


MODEL_HELP = ("Download it with:\n"
              "  mkdir -p models && curl -L -o models/face_landmarker.task "
              "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task\n"
              "or run the old click-to-draw mode with --manual-zones.")


class FaceTrackerError(RuntimeError):
    pass


class FaceTracker:
    """MediaPipe Face Landmarker (video mode, one face). detect() returns 478 pixel points or None."""

    def __init__(self, model_path):
        if not os.path.exists(model_path):
            raise FaceTrackerError(f"Face model not found at {model_path} (expected models/face_landmarker.task).\n"
                                   + MODEL_HELP)
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
        except ImportError as e:
            raise FaceTrackerError(f"mediapipe is not installed ({e}). Run: pip install -r requirements.txt\n"
                                   "The face model lives at models/face_landmarker.task. " + MODEL_HELP)
        self._mp = mp
        opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=model_path),
                                            running_mode=vision.RunningMode.VIDEO, num_faces=1)
        self._lm = vision.FaceLandmarker.create_from_options(opts)
        self._last_ts = -1

    def detect(self, frame_bgr, ts_ms):
        ts = int(ts_ms)
        if ts <= self._last_ts:
            ts = self._last_ts + 1  # MediaPipe needs strictly increasing timestamps
        self._last_ts = ts
        rgb = np.ascontiguousarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        res = self._lm.detect_for_video(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb), ts)
        if not res.face_landmarks:
            return None
        h, w = frame_bgr.shape[:2]
        return np.array([(p.x * w, p.y * h) for p in res.face_landmarks[0]], np.float32)
