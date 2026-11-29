"""Tunable settings. Defaults live here; settings.json overrides any of them."""
import json
import os

DEFAULTS = {
    # Dye colour range in OpenCV HSV (H 0-179, S 0-255, V 0-255).
    # Default suits black food colouring: any hue, brightness (V) 60 or less.
    # Only NEW dark pixels count (dye must also differ from the before picture),
    # so pupils, hair and dark clothes already on the print are ignored. A black
    # drop right on a black pupil barely changes the picture and can be missed.
    # Tune with tune_color.py.
    "dye_hsv_lo": [0, 0, 0],
    "dye_hsv_hi": [179, 255, 60],
    # Areas already dye-coloured in the before picture (tripod, hair, old drops) are
    # not watched, plus this many pixels around them, so their edges shifting by a
    # pixel or two isn't taken for a new drop.
    "ignore_dye_pad_px": 6,
    # Face mode: ignore dye-coloured things that touch the edge of the camera picture
    # (black tripod legs, cable). They move with the camera, so they slide across the
    # face when the rig moves; a drop on the face never reaches the frame edge.
    "ignore_edge_dye": True,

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

    # ---- Face mode (phone fixed to the bottle, printed face) ----
    # Pixels cut off the [top, bottom, left, right] edges, e.g. to hide the nozzle.
    "image_trim": [0, 0, 0, 0],
    # Arm servo: angle = centre + gain * up/down aim error (iris diameters), clamped.
    "arm_center": 90,
    "arm_min": 30,
    "arm_max": 150,
    "arm_gain": 15.0,
    # The arm aims this many iris diameters below the iris centre: the lower half of
    # the eye, nearer the lower-lid pocket. Scoring is unchanged (anywhere in the eye = hit).
    "aim_target_down": 0.25,
    # No correction while the up/down error is within this many iris diameters of the eye centre.
    "arm_deadband": 0.5,
    # Flip if the arm moves the wrong way.
    "arm_invert": False,
    # The arm watches the aim for arm_update_s seconds, then makes one move to the
    # median aim of that window, skipped if it is under arm_min_step degrees.
    # Shorter = more responsive, longer = calmer.
    "arm_update_s": 2.0,
    "arm_min_step": 3,
    # Say "move left/right" when the side error exceeds side_tol (iris diameters)
    # for side_frames frames in a row. Flip side_invert if the direction sounds wrong.
    "side_tol": 1.0,
    "side_frames": 10,
    "side_invert": False,
    # After a miss, hint "too high/low/to the side" beyond this many iris diameters.
    "hint_tol": 1.0,
    # Minimum seconds between spoken aim cues; say "can't see the face" after this long without one.
    "voice_cooldown_s": 4.0,
    "face_lost_say_s": 1.5,
    # Face mode tolerates this much misalignment (pixels) between warped frames when
    # looking for change/motion, because the face points jitter. Manual mode uses 0.
    "face_align_tol_px": 3,
    # Where the calibrated aim point is saved, and the MediaPipe model file.
    "aim_file": "aim.json",
    "face_model": "models/face_landmarker.task",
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
