"""Open a camera index, a phone stream URL, or a video file, the same way everywhere."""
import sys

import cv2


def is_live(src):
    """Camera index or network stream (http://, rtsp://), as opposed to a recorded video file."""
    return str(src).isdigit() or "://" in str(src)


def open_capture(src, width=None, height=None):
    src = str(src)
    if src.isdigit():
        idx = int(src)
        cap = None
        if sys.platform == "win32":
            # DirectShow opens faster and honours the resolution request more reliably
            # than Windows' default (Media Foundation) backend.
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap = None
        if cap is None:
            cap = cv2.VideoCapture(idx)
        if width and height:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        return cap
    return cv2.VideoCapture(src)
