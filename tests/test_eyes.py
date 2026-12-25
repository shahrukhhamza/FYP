"""The eyes-closed check of Staff Watch."""
import os
import cv2
import numpy as np
import pytest
from camguard import eyes


def test_no_face_gives_no_answer():
    kp = np.array([[320, 260, .9], [350, 230, .9], [290, 230, .9]] + [[0, 0, 0]] * 14)
    assert eyes.ready() and eyes.eyes_open(np.full((480, 640, 3), 110, np.uint8), kp) is None


def test_small_or_hidden_face_gives_no_answer():
    im = np.full((480, 640, 3), 110, np.uint8)
    assert eyes.closed(im, (100, 105), (104, 100), (96, 100)) is None
    assert eyes.eyes_open(im, np.zeros((17, 3))) is None


def test_open_eyes_are_open():
    u = pytest.importorskip("ultralytics"); p = os.path.join(os.path.dirname(u.__file__), "assets", "zidane.jpg")
    if not os.path.isfile(p): pytest.skip("the sample picture is not in this version")
    from camguard import vision
    im = cv2.imread(p); k = vision.yolo(vision.pick(vision.POSE))(im, imgsz=640, verbose=False)[0].keypoints.data.cpu().numpy()
    got = [eyes.eyes_open(im, x) for x in k]; assert True in got and False not in got
