"""Face geometry from MediaPipe Face Landmarker points (478 incl. iris): zones, face
axes, aim error, and the homography that lines frames up with the printed face.

Pure numpy/OpenCV, so it can be tested on synthetic landmarks. MediaPipe is only
imported by FaceTracker."""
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


def trim(frame, t):
    """Cut [top, bottom, left, right] pixels off the edges (e.g. to hide the nozzle)."""
    top, bottom, left, right = (int(v) for v in t)
    h, w = frame.shape[:2]
    return frame[top:h - bottom, left:w - right]


def homography(src_lm, dst_lm):
    """3x3 matrix mapping src landmarks onto dst landmarks, or None if unreliable."""
    src = np.asarray(src_lm, np.float32)[STABLE]
    dst = np.asarray(dst_lm, np.float32)[STABLE]
    try:
        H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
    except cv2.error:
        return None
    if H is None or mask is None or mask.mean() < 0.6:
        return None
    return H


def warp_points(pts, H):
    p = np.asarray(pts, np.float32).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(p, np.asarray(H, np.float64)).reshape(-1, 2)


def zones_from_landmarks(lm, size):
    """eye_l / eye_r (hit) and face (miss) polygons, in priority order."""
    lm = np.asarray(lm)
    defs = [("eye_l", "Eye", "hit", EYE0), ("eye_r", "Eye", "hit", EYE1), ("face", "Face", "miss", FACE_OVAL)]
    zones = [{"name": n, "label": label, "outcome": o, "color": ZONE_COLORS[o],
              "points": np.round(lm[idx]).astype(int).tolist()} for n, label, o, idx in defs]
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


def aim_error(lm, pt):
    """Where pt is relative to the nearest eye, along the face's own axes, in iris units."""
    lm = np.asarray(lm, np.float64)
    p = np.asarray(pt, np.float64).reshape(2)
    centres = [lm[i[0]] for i in IRIS]
    eye = int(np.argmin([np.linalg.norm(p - c) for c in centres]))
    up, side = face_axes(lm)
    d = (p - centres[eye]) / max(iris_diameter(lm), 1e-6)
    poly = lm[EYE_CONTOURS[eye]].astype(np.float32)
    inside = cv2.pointPolygonTest(poly, (float(p[0]), float(p[1])), False) >= 0
    return AimError(eye, float(d @ up), float(d @ side), bool(inside), (float(centres[eye][0]), float(centres[eye][1])))


def landing_hint(lm, pt, tol):
    """Coaching line for where a drop landed relative to the nearest eye, or None if close."""
    e = aim_error(lm, pt)
    if e.up > tol:
        return "Too high. Aim a little lower."
    if e.up < -tol:
        return "Too low. Aim a little higher."
    if abs(e.side) > tol:
        return "Off to the side. Line the tip up over the eye."
    return None
