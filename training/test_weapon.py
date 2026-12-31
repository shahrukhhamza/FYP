#!/usr/bin/env python3
"""Tests the weapon model on short clips exactly as the app watches: 5 pictures a second, the app's own choice of pictures and votes.

Usage:  python training/test_weapon.py --clips folder [--weights weights/weapon.pt]
The folder needs labels.csv with the columns clip, weapon (1 or 0). Clips of people are never published: keep them on your computer.
The app may start at any picture, so every clip is run from two starting points. A result like 2.5 means one clip worked from only one of them."""
import argparse, csv, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2
from ultralytics import YOLO
from camguard.clip import Clip, fit
from camguard.weapon import SHARP, WeaponPlugin

ap = argparse.ArgumentParser(); ap.add_argument("--clips", required=True); ap.add_argument("--weights"); a = ap.parse_args()
w = WeaponPlugin(); res = []
if a.weights: w.model, w.kind = YOLO(a.weights), "custom"
for r in csv.DictReader(open(f"{a.clips}/labels.csv", newline="")):
    v = Clip(f"{a.clips}/{r['clip']}"); frames = []; last = -1
    while v.grab():
        t = v.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if t - last < .2: continue
        last = t; f = v.retrieve()[1]; frames.append((fit(f), cv2.imencode('.jpg', f, [cv2.IMWRITE_JPEG_QUALITY, 95])[1] if max(f.shape[:2]) >= SHARP else None))      # packed, a sharp clip fills the memory otherwise
    seen = {}; hit = 0
    for start in (0, 1):
        cam = f"{r['clip']}-{start}"; alarm = False
        for i, (f, big) in enumerate(frames):
            if not w.due(cam, i + start): continue
            if i not in seen: seen[i] = w.detect(f, None if big is None else cv2.imdecode(big, 1))
            alarm |= w.vote(cam, seen[i], i + start)
        hit += alarm / 2
    res.append((int(r["weapon"]), hit)); print(r["clip"], "weapon" if res[-1][0] else "normal", {0: "-", .5: "ALARM from one start", 1: "ALARM"}[hit], flush=True)
yes, no = [x for y, x in res if y], [x for y, x in res if not y]
print(f"clips with a weapon found: {sum(yes)}/{len(yes)}, false alarms: {sum(no)}/{len(no)}")
