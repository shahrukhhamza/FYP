#!/usr/bin/env python3
"""Checks weights/fight.pt the way the app uses it: 5 frames a second, on the CCTV test clips the model never trained on.
Also scores the old arm-movement rule on the same clips.

Usage:  python training/test_fight.py --surv data/surv --split training/results/split.json [--part test]"""
import argparse, json, os, sys, time
import cv2
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from camguard import vision
from camguard.activity import SceneWatch
from camguard.fight import FightModel

ap = argparse.ArgumentParser(); ap.add_argument("--surv", required=True); ap.add_argument("--split", required=True)
ap.add_argument("--part", default="test"); ap.add_argument("--weights"); ap.add_argument("--skip-rule", action="store_true"); a = ap.parse_args()
clips = [c for c in json.load(open(a.split)) if c["src"] == "surv" and c["part"] == a.part]
model = FightModel(a.weights); assert model.net is not None, vision.MODEL_ERR
new, old, y, took = [], [], [], []
for c in clips:
    v = cv2.VideoCapture(f"{a.surv}/{'fight' if c['y'] else 'noFight'}/{c['path']}"); fps = v.get(cv2.CAP_PROP_FPS) or 25; fr = []
    while True:
        ok, f = v.read()
        if not ok: break
        fr.append(f)
    fr = [fr[int(i)] for i in np.arange(0, min(len(fr), fps * 2.05), fps / 5)]                # what the app sees in two seconds
    fr = [cv2.resize(f, (960, int(960 * f.shape[0] / f.shape[1]))) if f.shape[1] > 960 else f for f in fr]
    t = time.time(); new.append(model.score([cv2.resize(f, (model.size, model.size), interpolation=cv2.INTER_AREA) for f in fr])); took.append(time.time() - t)
    y.append(c["y"])
    if a.skip_rule: continue
    pose = vision.yolo("yolov8n-pose.pt"); w = SceneWatch(1, {"fight_s": 0.8}); hit = False   # the clips are short, so the rule gets an easier limit than the app's 2 s
    for n, f in enumerate(fr):
        r = pose.track(f, persist=True, imgsz=480, conf=0.3, verbose=False, classes=[0])[0]
        if r.boxes.id is None: continue
        ps = list(zip(r.boxes.id.int().tolist(), r.boxes.xyxy.tolist(), r.keypoints.data.cpu().numpy()))
        hit |= bool(w.step(ps, None, f.shape[1], f.shape[0], [], [], n / 5))
    old.append(hit)
y = np.array(y); new = np.array(new)


def show(name, h):
    h = np.array(h); tp, fp = int((h & (y == 1)).sum()), int((h & (y == 0)).sum()); p, n = int(y.sum()), int((y == 0).sum())
    print(f"{name}: accuracy {(tp + n - fp) / len(y):.1%}, fights found {tp}/{p}, false alarms {fp}/{n}")
    return {"clips": len(y), "accuracy": round((tp + n - fp) / len(y), 4), "tp": tp, "fn": p - tp, "fp": fp, "tn": n - fp}


res = show(f"fight model at {model.level}", new >= model.level)
if a.part == "test" and not a.weights:                                            # the app shows this next to the training results
    json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(a.split)), "app_check.json"), "w"), indent=1)
if old: show("old arm-movement rule", old)
print(f"{np.mean(took):.2f} s per window on {model.dev}")
