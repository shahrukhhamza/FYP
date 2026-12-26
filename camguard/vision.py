"""Shared vision helpers: lazy YOLO loading, face blur, zone geometry.
Every model is optional. If ultralytics or a weight file is missing the feature reports itself as unavailable
instead of crashing the camera thread."""
import json, os, platform, shutil, threading
import cv2
import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HAAR = cv2.data.haarcascades if hasattr(cv2, "data") else ""
_face = cv2.CascadeClassifier(os.path.join(_HAAR, "haarcascade_frontalface_default.xml"))
_profile = cv2.CascadeClassifier(os.path.join(_HAAR, "haarcascade_profileface.xml"))
_eye = cv2.CascadeClassifier(os.path.join(_HAAR, "haarcascade_eye_tree_eyeglasses.xml"))
_load_lock = threading.Lock()
MODEL_ERR = {}
# best model first. On our test the larger ones found clearly more people, phones and hands; CAMGUARD_LIGHT=1 picks the
# small ones, for a slow computer with many cameras. tools/speed_check.py measures the computer and remembers the choice
PEOPLE, POSE = ("yolo26s.pt", "yolov8n.pt"), ("yolo26s-pose.pt", "yolov8n-pose.pt")
FIGHT = ("fight_large.pt", "fight.pt")


SPEED = os.path.join(os.environ.get("DATA_DIR") or f"{BASE}/data", "speed.json")


def light():
    """Whether to use the small models: CAMGUARD_LIGHT (1 or 0) decides, otherwise what the speed check found."""
    if os.environ.get("CAMGUARD_LIGHT") in ("0", "1"): return os.environ["CAMGUARD_LIGHT"] == "1"
    try:
        with open(SPEED) as f: return json.load(f)["light"] is True
    except (OSError, ValueError, KeyError, TypeError): return False


def pick(names):
    """The file to use: the best one that is there, or the small one on a slow computer."""
    order = names[::-1] if light() else names
    return next((n for n in order if os.path.isfile(f"{BASE}/weights/{n}")), names[-1])


def intel():
    """Whether to run the models through OpenVINO, Intel's own engine: two to six times faster on Intel and AMD processors, with practically the
    same answers. Not with an NVIDIA card, which is faster still. CAMGUARD_ENGINE=torch turns it off."""
    if os.environ.get("CAMGUARD_ENGINE") == "torch" or platform.machine().lower() not in ("x86_64", "amd64"): return False
    try:
        import openvino, torch                                        # noqa: F401
        return not torch.cuda.is_available()
    except Exception: return False


def open_yolo(path):
    """Opens a YOLO file, through the fast engine when it can. The converted copy is made once for each version of the file. Raises if the file is broken."""
    from ultralytics import YOLO
    m = YOLO(path)
    if not intel(): return m
    from ultralytics.utils import LOGGER
    level = LOGGER.level; LOGGER.setLevel("ERROR")                      # the conversion prints a page of notes
    try:
        st = os.stat(path); d = os.path.join(os.path.dirname(SPEED), "fast", f"{os.path.splitext(os.path.basename(path))[0]}-{st.st_size}-{int(st.st_mtime)}"); out = f"{d}/m_openvino_model"
        if not os.path.isfile(f"{d}/ok"):
            shutil.rmtree(d, ignore_errors=True); os.makedirs(d); shutil.copy(path, f"{d}/m.pt")
            YOLO(f"{d}/m.pt").export(format="openvino", dynamic=True, imgsz=640, verbose=False); os.remove(f"{d}/m.pt"); open(f"{d}/ok", "w").close()
        q = YOLO(out, task=m.task); q.predict(np.zeros((360, 640, 3), np.uint8), imgsz=640, verbose=False); return q
    except Exception as e:                                             # anything wrong with the fast engine: the normal one still works
        MODEL_ERR[f"fast {os.path.basename(path)}"] = type(e).__name__; return YOLO(path)
    finally: LOGGER.setLevel(level)


def yolo(name):
    """A NEW model instance (tracking keeps state inside the model, so every camera gets its own)."""
    path = f"{BASE}/weights/{name}"
    if not os.path.exists(path):
        MODEL_ERR[name] = "weight file missing"; return None
    try:
        with _load_lock: return open_yolo(path)
    except Exception as e:                       # ultralytics not installed or a broken weight
        MODEL_ERR[name] = type(e).__name__; return None


_haar_lock = threading.Lock()             # one OpenCV cascade must not be used by two threads at once: it crashes at random


def faces(bgr):
    g = cv2.equalizeHist(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
    m = max(24, bgr.shape[1] // 30)
    with _haar_lock:
        out = list(_face.detectMultiScale(g, 1.1, 4, minSize=(m, m)))
        out += list(_profile.detectMultiScale(g, 1.1, 4, minSize=(m, m)))
    return out


def blur_faces(bgr, boxes=None):
    """Pixelates every face found (or the boxes given). Used for clips and snapshots in the evidence vault."""
    out = bgr.copy()
    for (x, y, w, h) in (faces(bgr) if boxes is None else boxes):
        x0, y0 = max(0, int(x - w * .15)), max(0, int(y - h * .2)); x1, y1 = min(out.shape[1], int(x + w * 1.15)), min(out.shape[0], int(y + h * 1.2))
        roi = out[y0:y1, x0:x1]
        if roi.size:
            small = cv2.resize(roi, (max(1, roi.shape[1] // 12), max(1, roi.shape[0] // 12)))
            out[y0:y1, x0:x1] = cv2.resize(small, (roi.shape[1], roi.shape[0]), interpolation=cv2.INTER_NEAREST)
    return out


def haar_eyes_open(bgr, kp):
    """The older eye check, only used when the face files in weights/ are missing. kp: 17x3 pose keypoints. Looks for open eyes in the eye band. None if the face is not clear enough to judge."""
    nose, le, re_ = kp[0], kp[1], kp[2]
    if min(nose[2], le[2], re_[2]) < 0.5: return None
    d = max(8.0, abs(float(le[0] - re_[0])))
    cx, cy = (le[0] + re_[0]) / 2, (le[1] + re_[1]) / 2
    x0, x1 = int(cx - d * 1.3), int(cx + d * 1.3); y0, y1 = int(cy - d * .8), int(cy + d * .7)
    roi = bgr[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
    if roi.size == 0 or roi.shape[1] < 24: return None
    g = cv2.equalizeHist(cv2.cvtColor(cv2.resize(roi, (120, int(120 * roi.shape[0] / roi.shape[1]) or 1)), cv2.COLOR_BGR2GRAY))
    with _haar_lock: return len(_eye.detectMultiScale(g, 1.1, 3, minSize=(14, 14))) > 0


def in_poly(pt, poly):
    """pt (x, y) and poly [[x, y], ...] in the same units."""
    if len(poly) < 3: return False
    return cv2.pointPolygonTest(np.array(poly, np.float32), (float(pt[0]), float(pt[1])), False) >= 0


def line_y_at(line, x):
    """Height of a two-point line at x, or None if x is outside the line's span."""
    (x1, y1), (x2, y2) = line
    if x1 == x2 or not (min(x1, x2) <= x <= max(x1, x2)): return None
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1)


def in_window(start, end, hhmm):
    """Is the time 'HH:MM' inside start-end? Handles windows over midnight like 22:00-06:00."""
    if not start or not end: return True
    return start <= hhmm < end if start <= end else (hhmm >= start or hhmm < end)
