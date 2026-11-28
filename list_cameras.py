"""Find which camera number is which.

    python list_cameras.py

Tries camera numbers 0-5, prints the ones that work, and saves a snapshot from
each (camera_0.jpg, camera_1.jpg...) so you can see which is the phone.
"""
import cv2

from camera import open_capture

found = False
for i in range(6):
    cap = open_capture(i, 1280, 720)
    if not cap.isOpened():
        continue
    frame = None
    for _ in range(10):  # first frames are often black while exposure settles
        ok, f = cap.read()
        if ok:
            frame = f
    cap.release()
    if frame is None:
        print(f"camera {i}: opens but gives no picture")
        continue
    cv2.imwrite(f"camera_{i}.jpg", frame)
    print(f"camera {i}: {frame.shape[1]}x{frame.shape[0]}  -> saved camera_{i}.jpg")
    found = True

if not found:
    print("No cameras found. Check the camera is plugged in / the phone app is running, "
          "and that camera access is allowed for this terminal in your OS privacy settings.")
