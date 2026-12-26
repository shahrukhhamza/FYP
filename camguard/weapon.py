"""Weapon detector PLUG-IN. The system never depends on which model sits here.

Order of preference:
  1. weights/weapon.pt   a YOLO model trained on guns/knives (you download it, see weights/README.md)
  2. weights/yolov8n.pt  stock COCO model: has no gun class, so only knife / baseball bat / scissors
                          are treated as 'weapon-like'. Demo fallback, not a real gun detector.
"""
import os
from collections import deque

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEAPON_WORDS = ("gun", "pistol", "handgun", "rifle", "firearm", "weapon", "knife", "shotgun")
COCO_WEAPON_LIKE = {"knife", "baseball bat", "scissors"}
CONF = 0.35
SIZE = 640                                # picture size for the model. At 416 it missed small guns and gave 6 false alarms on our 25 normal clips, at 640 only 1
UNSURE = 0.2                              # weaker sightings raise nothing, but a person can be asked about them


class WeaponPlugin:
    def __init__(self, base=None):
        base = base or BASE
        self.model = None
        self.kind = "none"
        self.name = "no model loaded"
        self.warning = ""
        self.votes = {}
        self.faint = 0.0                                      # best sighting in the last picture, also below CONF
        try:
            from ultralytics import YOLO
        except Exception as e:                                # package missing
            self.name = f"not available ({type(e).__name__})"
            return
        custom, stock = f"{base}/weights/weapon.pt", f"{base}/weights/yolov8n.pt"
        if os.path.exists(custom):
            try:
                self.model, self.kind, self.name = YOLO(custom), "custom", "weapon.pt (your weapon model)"
                return
            except Exception as e:                            # damaged or wrong format: refuse it, keep the old detector
                self.warning = f"weapon.pt was refused ({type(e).__name__}); the previous detector stays active"
        if os.path.exists(stock):
            try:
                self.model, self.kind, self.name = YOLO(stock), "coco", "yolov8n COCO (knife/bat/scissors only, demo fallback)"
            except Exception as e:
                self.warning += f" stock model failed ({type(e).__name__})"

    def _is_weapon(self, label):
        label = label.lower()
        if self.kind == "custom":
            return any(w in label for w in WEAPON_WORDS)
        return label in COCO_WEAPON_LIKE

    def detect(self, bgr):
        """Returns list of dicts: label, conf, box (x1,y1,x2,y2 in frame pixels). Weapon-class only."""
        if self.model is None:
            return []
        try:
            res = self.model.predict(bgr, imgsz=SIZE, conf=UNSURE if self.kind == "custom" else CONF, verbose=False)[0]
        except Exception as e:                                # a detector error must never stop the rest of the system
            self.warning = f"detector error ({type(e).__name__}: {e}); weapon detector paused"
            self.model, self.kind = None, "none"
            return []
        out = []; self.faint = 0.0
        for b in res.boxes:
            label = res.names[int(b.cls)]
            if self._is_weapon(label): self.faint = max(self.faint, float(b.conf))
            if self._is_weapon(label) and float(b.conf) >= CONF:
                out.append({"label": label, "conf": round(float(b.conf), 2), "box": [int(v) for v in b.xyxy[0].tolist()]})
        return out

    def vote(self, cam, found):
        """Frame voting: needs 3 of the last 5 checks to see a weapon before it counts as a signal."""
        q = self.votes.setdefault(cam, deque(maxlen=5))
        q.append(1 if found else 0)
        return sum(q) >= 3
