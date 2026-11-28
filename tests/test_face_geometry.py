"""Face geometry on synthetic landmarks (no MediaPipe needed)."""
import cv2
import numpy as np

import face
import facefake


def test_homography_recovers_known_warp():
    lm = facefake.landmarks()
    Hk = cv2.getRotationMatrix2D((640, 360), 7, 1.1)
    Hk = np.vstack([Hk, [0, 0, 1]])
    H = face.homography(facefake.transform(lm, Hk), lm)
    back = face.warp_points(facefake.transform(lm, Hk), H)
    assert np.abs(back - lm).max() < 0.5


def test_homography_none_when_degenerate():
    lm = np.zeros((478, 2), np.float32)
    assert face.homography(lm, lm) is None


def test_zones_from_landmarks_classify():
    z = face.zones_from_landmarks(facefake.landmarks(), [1280, 720])
    assert [x["name"] for x in z.zones] == ["eye_l", "eye_r", "face", "off_face"]
    assert z.classify((720, 340))["outcome"] == "hit"
    assert z.classify((640, 550))["name"] == "face"
    assert z.classify((100, 100)) is None and z.outside == "off_face"


def test_iris_units_and_axes():
    lm = facefake.landmarks()
    assert abs(face.iris_diameter(lm) - 90) < 1e-3
    up, side = face.face_axes(lm)
    assert np.allclose(up, [0, -1], atol=1e-6)  # forehead is towards smaller y
    assert side[0] < 0                          # eye1 is left of eye0 in the image


def test_aim_error_split_and_on_target():
    lm = facefake.landmarks()
    e = face.aim_error(lm, (640, 330 - 45))     # half an iris diameter towards forehead
    assert e.eye == 0 and abs(e.up - 0.5) < 1e-3 and abs(e.side) < 1e-3 and e.on_target
    assert not face.aim_error(lm, (640, 330 + 180)).on_target


def test_aim_error_rotation_invariant():
    lm = facefake.landmarks()
    Hk = np.vstack([cv2.getRotationMatrix2D((640, 360), 90, 1.0), [0, 0, 1]])
    p = facefake.transform(np.array([[640, 240]], np.float32), Hk)[0]
    e = face.aim_error(facefake.transform(lm, Hk), p)
    assert abs(e.up - 1.0) < 1e-3 and abs(e.side) < 1e-3


def test_landing_hint():
    lm = facefake.landmarks()
    assert face.landing_hint(lm, (640, 330 - 200), 1.0).startswith("Too high")
    assert face.landing_hint(lm, (640, 330 + 200), 1.0).startswith("Too low")
    assert face.landing_hint(lm, (640, 330), 1.0) is None


def test_trim_cuts_edges():
    f = np.zeros((720, 1280, 3), np.uint8)
    assert face.trim(f, [10, 20, 30, 40]).shape == (690, 1210, 3)
    assert face.trim(f, [0, 0, 0, 0]).shape == f.shape


def test_aim_target_below_iris_centre():
    # The arm steers towards the lower half of the eye (nearer the lower-lid pocket).
    lm = facefake.landmarks()  # eye 0 iris centre (640, 330), iris diameter 90 px, face upright
    e = face.aim_error(lm, (640, 330), target_down=0.25)
    assert abs(e.up - 0.25) < 1e-3 and abs(e.target[1] - 352.5) < 1e-3
    e = face.aim_error(lm, (640, 352.5), target_down=0.25)
    assert abs(e.up) < 1e-3 and abs(e.side) < 1e-3
    Hk = np.vstack([cv2.getRotationMatrix2D((640, 360), 90, 1.0), [0, 0, 1]])
    p = facefake.transform(np.array([[640, 352.5]], np.float32), Hk)[0]
    e = face.aim_error(facefake.transform(lm, Hk), p, target_down=0.25)
    assert abs(e.up) < 1e-3 and abs(e.side) < 1e-3  # "down" follows the face, not the image
