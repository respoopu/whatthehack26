"""Tunable settings. Defaults live here; settings.json overrides any of them."""
import json
import os

DEFAULTS = {
    # Dye colour range in OpenCV HSV (H 0-179, S 0-255, V 0-255).
    # Default suits blue food colouring. Tune with tune_color.py.
    "dye_hsv_lo": [95, 60, 40],
    "dye_hsv_hi": [135, 255, 255],

    # A pixel counts as "changed" if it differs from the reference frame by more
    # than this (0-255, largest of the B/G/R differences, after a light blur).
    "diff_thresh": 28,

    # Dye blobs smaller than this many pixels are ignored (specks, noise).
    # Scale this with resolution: ~40 is right for 1280x720.
    "min_blob_area": 40,

    # A second blob counts as an extra drop only if it is at least this fraction
    # of the largest blob's area. Smaller ones are treated as splash.
    "multi_drop_ratio": 0.3,

    # Frame-to-frame motion: a pixel is "moving" if it changes by more than
    # motion_pixel_thresh; the scene is "still" if under motion_thresh of the
    # plate's pixels are moving.
    "motion_pixel_thresh": 18,
    "motion_thresh": 0.003,

    # How many still frames before we judge a drop (~0.4 s at 30 fps).
    "settle_frames": 12,

    # Frames averaged into the reference image at the start of a trial.
    "arm_frames": 10,

    # If more than this fraction of the plate has changed and is NOT dye, we
    # assume a hand or bottle is in view and wait.
    "occlusion_frac": 0.02,

    # After a result, keep watching this many frames (~8 s at 30 fps) for a
    # second squeeze. After that we stop, so wiping the target before pressing
    # SPACE doesn't get logged as an extra drop.
    "extra_drop_window_frames": 240,

    # If the plate looks changed (but not dye) and still for this many frames
    # (~3 s) while waiting, show "press R" (lighting changed or something
    # was left on the plate when the before picture was taken).
    "stale_frames": 90,

    # Fading-assistance coach.
    "guide_deploy_after_misses": 2,
    "guide_retract_after_hits": 2,

    # Camera.
    "frame_width": 1280,
    "frame_height": 720,
}


def load_settings(path="settings.json"):
    s = dict(DEFAULTS)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            s.update(json.load(f))
    return s


def save_settings(s, path="settings.json"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)
