#!/usr/bin/env python3
"""Checks a weapon model on whole video clips the way the app uses it: 5 pictures a second, alarm when 3 of the last 5 see a weapon.

Usage:  python training/test_weapon.py --clips folder [--weights weights/weapon.pt] [--imgsz 416] [--conf 0.35]
The folder needs labels.csv with the header clip,weapon (weapon is 1 or 0)."""
import argparse, csv, os
from collections import deque
import cv2
from ultralytics import YOLO

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(); ap.add_argument("--clips", required=True); ap.add_argument("--weights", default=f"{BASE}/weights/weapon.pt")
ap.add_argument("--imgsz", type=int, default=416); ap.add_argument("--conf", type=float, default=.35); a = ap.parse_args()
m = YOLO(a.weights); weapons = [i for i, n in m.names.items() if n in ("gun", "knife", "pistol", "rifle")]; res = []
for r in csv.DictReader(open(f"{a.clips}/labels.csv", newline="")):
    v = cv2.VideoCapture(f"{a.clips}/{r['clip']}"); q = deque(maxlen=5); alarm = False; last = -1; best = 0
    while True:
        ok, f = v.read()
        if not ok: break
        t = v.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if t - last < .2: continue
        last = t; c = max(m.predict(f, imgsz=a.imgsz, conf=.05, classes=weapons, verbose=False)[0].boxes.conf.tolist() or [0]); best = max(best, c)
        q.append(c >= a.conf); alarm |= sum(q) >= 3
    res.append((int(r["weapon"]), alarm)); print(r["clip"], "weapon" if res[-1][0] else "normal", "ALARM" if alarm else "-", f"best {best:.2f}", flush=True)
yes, no = [x for y, x in res if y], [x for y, x in res if not y]
print(f"clips with a weapon found: {sum(yes)}/{len(yes)}, false alarms: {sum(no)}/{len(no)}")
