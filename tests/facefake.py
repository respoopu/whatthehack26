"""Synthetic MediaPipe-style face landmarks (478 points incl. iris) for tests."""
import cv2
import numpy as np

import face


def _ellipse(c, axes, n, start_deg=0.0):
    a = np.deg2rad(start_deg + 360.0 * np.arange(n) / n)
    return np.stack([c[0] + axes[0] * np.cos(a), c[1] + axes[1] * np.sin(a)], axis=1)


def landmarks(eye0=(640, 330), eye1=(470, 250), eye_axes=(150, 70), eye1_axes=(60, 25), iris_r=45,
              face_box=(340, 130, 940, 600)):
    """eye0 = the eye whose lid contour includes landmark 33 (synth.EYE_C by default)."""
    x0, y0, x1, y1 = face_box
    idx = np.arange(478)
    lm = np.zeros((478, 2), np.float32)
    # Everything not placed below sits on a deterministic grid inside the face box.
    lm[:, 0] = x0 + 30 + (idx % 22) * (x1 - x0 - 60) / 21
    lm[:, 1] = y0 + 30 + (idx // 22) * (y1 - y0 - 60) / 21
    oval_c = ((x0 + x1) / 2, (y0 + y1) / 2)
    oval_axes = ((x1 - x0) / 2, (y1 - y0) / 2)
    lm[face.FACE_OVAL] = _ellipse(oval_c, oval_axes, len(face.FACE_OVAL), -90)  # 10 top, 152 bottom
    for contour, c, axes in ((face.EYE_CONTOURS[0], eye0, eye_axes), (face.EYE_CONTOURS[1], eye1, eye1_axes)):
        lm[list(contour)] = _ellipse(c, axes, len(contour))
    for iris, c in zip(face.IRIS, (eye0, eye1)):
        lm[iris[0]] = c
        lm[list(iris[1:])] = _ellipse(c, (iris_r, iris_r), 4)  # 469/471 and 470/472 are opposite
    return lm


def transform(lm, H):
    return cv2.perspectiveTransform(np.asarray(lm, np.float32).reshape(-1, 1, 2), np.asarray(H, np.float64)).reshape(-1, 2)
