"""Weapon detector PLUG-IN. The system never depends on which model sits here.

Order of preference:
  1. weights/weapon.pt   a YOLO model trained on guns/knives (you download it, see weights/README.md)
  2. weights/yolov8n.pt  stock COCO model: has no gun class, so only knife / baseball bat / scissors
                          are treated as 'weapon-like'. Demo fallback, not a real gun detector.
"""
import os, time
from collections import deque
from .vision import open_yolo

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEAPON_WORDS = ("gun", "pistol", "handgun", "rifle", "firearm", "weapon", "knife", "shotgun")
COCO_WEAPON_LIKE = {"knife", "baseball bat", "scissors"}
CONF = 0.45
SIZE = 640                                # picture size for the model. At 416 it gave several times more false alarms on our own normal clips
SHARP = 1280                              # recorded clips with this much real detail are looked at larger. Enlarging a small picture only adds false alarms
SLOW = 0.2                                # seconds. A computer that needs longer for a sharp look goes back to SIZE for clips that play as a camera
BIGGEST = 0.35                            # part of the picture. Real weapons in our clips fill at most 0.06; a dark, empty night picture was once called one big weapon
UNSURE = 0.2                              # weaker sightings raise nothing, but a person can be asked about them



def same_place(a, b):
    """Two boxes whose middles are closer than twice the larger box."""
    return all(abs(a[i] + a[i + 2] - b[i] - b[i + 2]) / 2 < 2 * max(a[i + 2] - a[i], b[i + 2] - b[i]) for i in (0, 1))


class WeaponPlugin:
    def __init__(self, base=None):
        base = base or BASE
        self.model = None
        self.kind = "none"
        self.name = "no model loaded"
        self.warning = ""
        self.votes = {}; self.hot = {}; self.took = deque(maxlen=3)
        self.faint = 0.0                                      # best sighting in the last picture, also below CONF
        try:
            import ultralytics                                # noqa: F401
        except Exception as e:                                # package missing
            self.name = f"not available ({type(e).__name__})"
            return
        custom, stock = f"{base}/weights/weapon.pt", f"{base}/weights/yolov8n.pt"
        if os.path.exists(custom):
            try:
                self.model, self.kind, self.name = open_yolo(custom), "custom", "weapon.pt (your weapon model)"
                return
            except Exception as e:                            # damaged or wrong format: refuse it, keep the old detector
                self.warning = f"weapon.pt was refused ({type(e).__name__}); the previous detector stays active"
        if os.path.exists(stock):
            try:
                self.model, self.kind, self.name = open_yolo(stock), "coco", "yolov8n COCO (knife/bat/scissors only, demo fallback)"
            except Exception as e:
                self.warning += f" stock model failed ({type(e).__name__})"

    def _is_weapon(self, label):
        label = label.lower()
        if self.kind == "custom":
            return any(w in label for w in WEAPON_WORDS)
        return label in COCO_WEAPON_LIKE

    def quick(self):
        """Whether this computer keeps up with sharp looks: the middle one of the last three counts, because the first is always slow."""
        return len(self.took) < 3 or sorted(self.took)[1] <= SLOW

    def detect(self, bgr, full=None):
        """Returns list of dicts: label, conf, box (x1,y1,x2,y2 in frame pixels). Weapon-class only.
        full is the same picture before it was made smaller. It is used when it holds enough detail to show a small or far weapon better."""
        if self.model is None:
            return []
        sharp = full is not None and max(full.shape[:2]) >= SHARP; k = max(bgr.shape[:2]) / max(full.shape[:2]) if sharp else 1; t0 = time.perf_counter()
        try:
            res = self.model.predict(full if sharp else bgr, imgsz=SHARP if sharp else SIZE, conf=UNSURE if self.kind == "custom" else CONF, verbose=False)[0]
        except Exception as e:                                # a detector error must never stop the rest of the system
            self.warning = f"detector error ({type(e).__name__}: {e}); weapon detector paused"
            self.model, self.kind = None, "none"
            return []
        if sharp: self.took.append(time.perf_counter() - t0)
        out = []; self.faint = 0.0
        for b in res.boxes:
            label = res.names[int(b.cls)]; _, _, w, h = b.xywhn[0].tolist()
            if w * h > BIGGEST: continue
            if self._is_weapon(label): self.faint = max(self.faint, float(b.conf))
            if self._is_weapon(label) and float(b.conf) >= CONF:
                out.append({"label": label, "conf": round(float(b.conf), 2), "box": [int(v * k) for v in b.xyxy[0].tolist()]})
        return out

    def due(self, cam, n):
        """Whether to look at picture number n: every second one, and every one for a second after a sighting. A short sighting is missed otherwise."""
        return n % 2 == 1 or n - self.hot.get(cam, -99) <= 5

    def vote(self, cam, found, n=0):
        """Needs a weapon in about the same place in 3 of the last 5 looks before it counts as a signal. False sightings jump around."""
        q = self.votes.setdefault(cam, deque(maxlen=5))
        q.append([d["box"] for d in found])
        if found: self.hot[cam] = n
        return any(sum(any(same_place(d["box"], b) for b in look) for look in q) >= 3 for d in found)
