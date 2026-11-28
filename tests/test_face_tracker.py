"""MediaPipe wrapper: clear error when the model is missing; no face on a blank frame."""
import os

import numpy as np
import pytest

import face

MODEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", "face_landmarker.task")


def test_missing_model_message():
    with pytest.raises(face.FaceTrackerError) as e:
        face.FaceTracker("models/nope.task")
    msg = str(e.value)
    assert "models/face_landmarker.task" in msg and "--manual-zones" in msg


@pytest.mark.skipif(not os.path.exists(MODEL), reason="model not downloaded")
def test_blank_frame_has_no_face():
    t = face.FaceTracker(MODEL)
    assert t.detect(np.zeros((720, 1280, 3), np.uint8), 0) is None
