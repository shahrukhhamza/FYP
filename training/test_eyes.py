#!/usr/bin/env python3
"""Eyes open or closed: the old check (Haar cascades) against the new one (camguard/eyes.py), on faces neither was made with by us.

Data: Closed Eyes In The Wild (Song et al. 2014, NUAA), 1,192 faces with closed eyes and 1,231 with open eyes. For research use:
the pictures are only downloaded for the test and are not part of CamGuard.
The faces are put on a larger grey picture and made smaller, like a face on a desk camera, and found with the app's own pose model.
The limit is chosen on one half of the pictures; the numbers printed are from the other half.

Usage: python training/test_eyes.py [--data data_eyes]      (needs unrar, 7z or bsdtar)"""
import argparse, glob, json, os, random, subprocess, sys, zlib
import cv2
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from camguard import eyes, vision
URL = "https://parnec.nuaa.edu.cn/_upload/tpl/02/db/731/template731/pages/xtan/databases/"


def pictures(d):
    out = []
    for p in sorted(glob.glob(f"{d}/**/*.jpg", recursive=True) + glob.glob(f"{d}/**/*.jpeg", recursive=True)):
        q = p.lower()
        if "closed" in q.split(d.lower())[-1]: out.append((p, 1))
        elif "open" in q.split(d.lower())[-1]: out.append((p, 0))
    return out


def rates(rows, col, limit=None):
    """Share of closed eyes found, share of open eyes called closed, share without an answer."""
    v = [(r[0], None if r[col] is None else bool(r[col] >= limit if limit is not None else not r[col])) for r in rows]
    c, o = [x for y, x in v if y], [x for y, x in v if not y]
    return {"closed_found": round(sum(x is True for x in c) / max(1, len(c)), 3), "open_called_closed": round(sum(x is True for x in o) / max(1, len(o)), 3),
            "no_answer": round(sum(x is None for _, x in v) / max(1, len(v)), 3), "closed": len(c), "open": len(o)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data_eyes"); ap.add_argument("--limit", type=int, default=0); a = ap.parse_args()
    items = pictures(a.data); random.Random(0).shuffle(items); items = items[:a.limit or None]
    print(len(items), "pictures,", sum(y for _, y in items), "closed", flush=True)
    pose = vision.yolo(vision.pick(vision.POSE)); res = {}
    for height in (120, 70, 45):                                             # height of the face picture in pixels
        rows = []; missed = 0
        for p, y in items:
            im = cv2.imread(p)
            if im is None: continue
            k = height / im.shape[0]; im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
            im = cv2.imdecode(cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 80])[1], 1)
            bg = np.full((height * 3, height * 4, 3), 110, np.uint8); t, l = height // 2, height * 2 - im.shape[1] // 2; bg[t:t + im.shape[0], l:l + im.shape[1]] = im
            r = pose(bg, imgsz=640, verbose=False)[0]; kp = r.keypoints.data.cpu().numpy() if r.keypoints is not None and len(r.boxes) else []
            if not len(kp) or min(kp[0][:3, 2]) < .5: missed += 1; continue
            kp = kp[0]; rows.append((y, vision.haar_eyes_open(bg, kp), eyes.closed(bg, *kp[:3]), zlib.crc32(os.path.basename(p).encode()) % 2))
        tune, test = [r for r in rows if r[3]], [r for r in rows if not r[3]]
        best = max([i / 20 for i in range(2, 18)], key=lambda t: (lambda m: m["closed_found"] - 2 * m["open_called_closed"])(rates(tune, 2, t)))
        res[height] = {"faces_not_found": missed, "old": rates(test, 1), "new": rates(test, 2, eyes.CLOSED), "best_limit_on_other_half": round(float(best), 2), "new_with_best_limit": rates(test, 2, best)}
        print("##", height, json.dumps(res[height]), flush=True)
    json.dump(res, open("eyes_result.json", "w"), indent=1)


if __name__ == "__main__": main()
