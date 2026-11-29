"""Synthetic eye-plate scene for testing without a camera."""
import cv2
import numpy as np

import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from zones import Zones  # noqa: E402

W, H = 1280, 720
EYE_C = (640, 330)

# Zones in priority order, same shape as zones.json
ZONES = [
    {"name": "pocket", "label": "pocket", "outcome": "hit", "color": [60, 200, 60],
     "points": [[540, 400], [600, 425], [680, 425], [740, 400], [730, 445], [640, 470], [550, 445]]},
    {"name": "eye", "label": "eye", "outcome": "near", "color": [0, 190, 255],
     "points": cv2.ellipse2Poly(EYE_C, (150, 70), 0, 0, 360, 15).tolist()},
    {"name": "plate", "label": "plate", "outcome": "miss", "color": [200, 200, 200],
     "points": [[340, 130], [940, 130], [940, 600], [340, 600]]},
]

POCKET_PT = (640, 440)
IRIS_PT = (670, 330)  # on the brown iris, off the pupil: black dye on a black pupil is invisible
CHEEK_PT = (640, 550)

DYE = (15, 15, 20)  # BGR, black food colouring as the camera sees it (V ~20)
SKIN = (140, 170, 215)


def zones():
    return Zones([dict(z) for z in ZONES])


def base(seed=0):
    img = np.full((H, W, 3), 90, np.uint8)  # table
    cv2.rectangle(img, (340, 130), (940, 600), (225, 225, 230), -1)  # plate / skin (light)
    cv2.ellipse(img, EYE_C, (150, 70), 0, 0, 360, (245, 245, 245), -1)  # sclera
    cv2.circle(img, EYE_C, 45, (40, 70, 110), -1)  # brown iris
    cv2.circle(img, EYE_C, 18, (20, 20, 20), -1)  # pupil
    cv2.ellipse(img, EYE_C, (150, 70), 0, 0, 360, (90, 110, 150), 3)  # lid line
    cv2.ellipse(img, (640, 435), (95, 25), 0, 0, 180, (170, 170, 215), -1)  # pink pocket
    return img


def noisy(img, rng, sigma=3.0):
    n = rng.standard_normal(img.shape, dtype=np.float32) * sigma
    return np.clip(img.astype(np.float32) + n, 0, 255).astype(np.uint8)


def add_drop(img, pt, r=11, color=DYE):
    out = img.copy()
    cv2.circle(out, pt, r, color, -1, cv2.LINE_AA)
    return out


def add_hand(img, x, y):
    out = img.copy()
    cv2.ellipse(out, (x, y), (120, 160), 20, 0, 360, SKIN, -1)
    cv2.rectangle(out, (x - 15, y - 260), (x + 15, y - 130), (230, 230, 240), -1)  # bottle
    return out
