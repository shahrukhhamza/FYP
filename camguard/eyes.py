"""Are the operator's eyes open? Google's MediaPipe Face Landmarker (Apache 2.0), converted to ONNX so OpenCV runs it.

The pose model says where the eyes and nose are. The face around them is cut out straight, 478 points are found on it, and a
second small model reads from those points how far each eye is closed (0 open, 1 closed). It is only trusted when a face is
clearly there and large enough; otherwise the answer is None and Staff Watch goes by the head position."""
import os, threading
import cv2
import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE, BLINK = f"{BASE}/weights/face_landmarks.onnx", f"{BASE}/weights/face_blendshapes.onnx"
SIDE = 256; MIN_EYE_PX = 14                    # pixels between the eyes; below this nobody can tell, not even a person
CLOSED = 0.5                                   # measured with training/test_eyes.py
# the points the blink model was made for (MediaPipe, face_blendshapes_graph)
POINTS = [0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54, 55, 58, 61, 63, 65, 66, 67, 70, 78, 80, 81, 82, 84, 87, 88, 91, 93, 95, 103, 105, 107, 109,
          127, 132, 133, 136, 144, 145, 146, 148, 149, 150, 152, 153, 154, 155, 157, 158, 159, 160, 161, 162, 163, 168, 172, 173, 176, 178, 181, 185, 191, 195, 197, 234, 246, 249,
          251, 263, 267, 269, 270, 276, 282, 283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308, 310, 311, 312, 314, 317, 318, 321, 323, 324, 332, 334, 336, 338, 356, 361, 362,
          365, 373, 374, 375, 377, 378, 379, 380, 381, 382, 384, 385, 386, 387, 388, 389, 390, 397, 398, 400, 402, 405, 409, 415, 454, 466, 468, 469, 470, 471, 472, 473, 474, 475, 476, 477]
_lock = threading.Lock(); _nets = None


def nets():
    global _nets
    if _nets is None:
        try: _nets = (cv2.dnn.readNetFromONNX(FACE), cv2.dnn.readNetFromONNX(BLINK))
        except Exception: _nets = ()
    return _nets


def ready():
    with _lock: return bool(nets())


def _points(net, bgr, mid, size, angle):
    """Cuts out a straight square around the face. Returns (how sure a face is there, 478 points in the picture)."""
    c, s = np.cos(angle) * size / SIDE, np.sin(angle) * size / SIDE
    M = np.array([[c, -s, mid[0] - (c - s) * SIDE / 2], [s, c, mid[1] - (s + c) * SIDE / 2]], np.float32)      # square -> picture
    face = cv2.warpAffine(bgr, M, (SIDE, SIDE), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    net.setInput(cv2.cvtColor(face, cv2.COLOR_BGR2RGB).astype(np.float32)[None] / 255)
    p, sure = net.forward(["Identity", "Identity_1"])
    return float(np.ravel(sure)[0]), np.reshape(p, (478, 3))[:, :2] @ M[:, :2].T + M[:, 2]


def closed(bgr, nose, left, right):
    """How far the eyes are closed (0..1), or None when the face is not clear. Points are (x, y) in the picture."""
    left, right, nose = (np.array(p[:2], np.float32) for p in (left, right, nose)); d = float(np.hypot(*(left - right)))
    if d < MIN_EYE_PX: return None
    if left[0] < right[0]: left, right = right, left          # the person's left eye is on the right side of the picture
    with _lock:
        n = nets()
        if not n: return None
        sure, p = _points(n[0], bgr, ((left + right) / 2 + nose) / 2, d * 3.6, np.arctan2(*(left - right)[::-1]))
        if sure < .5: return None
        a = np.arctan2(*(p[263] - p[33])[::-1]); q = p @ np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])      # once more, exactly around the face found
        lo, hi = q.min(0), q.max(0); m = (lo + hi) / 2
        sure, p = _points(n[0], bgr, np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) @ m, float(max(hi - lo)) * 1.5, a)
        if sure < .5: return None
        n[1].setInput(p[POINTS].astype(np.float32)[None]); b = np.ravel(n[1].forward())
    return float((b[9] + b[10]) / 2)


def eyes_open(bgr, kp):
    """kp: 17x3 pose keypoints. True, False, or None if the face is not clear enough to judge."""
    if min(kp[0][2], kp[1][2], kp[2][2]) < .5: return None
    c = closed(bgr, kp[0], kp[1], kp[2])
    return None if c is None else c < CLOSED
