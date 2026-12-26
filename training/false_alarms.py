#!/usr/bin/env python3
"""Counts CamGuard's false alarms per hour of ordinary CCTV, with the whole camera check of app.py, not only the models.

The video is MEVA (Kitware and IARPA, CC BY 4.0): people act out ordinary things at a school, a bus station and a hospital, so every
fight, weapon, fall, littering or hands-raised alert is false. Recordings are five minutes long and are downloaded one by one. The app's clock follows
the video, so nothing is skipped on a slow computer. Same choice of recordings every time (--seed), two for each camera.
train_weapon.py learns from every second camera in this set. Look at "unseen" for an honest number of a model trained with it.

Usage:  python training/false_alarms.py --out runs/false_alarms [--part 0 --parts 4]        then  --report"""
import argparse, collections, glob, json, os, random, subprocess, sys, tempfile, threading, time
from concurrent.futures import Future
from meva import WEB, cam_of, listing


def recordings(seed, each):
    random.seed(seed); by = collections.defaultdict(list); out = []
    for k, z in listing(): by[cam_of(k)].append((k, z))
    for c, v in sorted(by.items()): v = [k for k, z in v if z > 2e6]; out += random.sample(v, min(each, len(v)))
    random.shuffle(out); return out


def report(out):
    R = {}
    for f in glob.glob(f"{out}/part*.json"): R |= json.load(open(f))
    cams = sorted({cam_of(k) for k in R})
    for name, keep in (("all", cams), ("unseen", cams[1::2])):
        r = [v for k, v in R.items() if cam_of(k) in keep]; h = sum(v["seconds"] for v in r) / 3600; num = collections.Counter(e[1] for v in r for e in v["events"])
        num["weapon sighting"] = sum(v["weapon"] for v in r); num["hands raised"] = sum(v["hands"] for v in r)
        if h: print(f"{name}: {len(r)} recordings, {h:.1f} hours, {sum(v['people'] >= 1 for v in r)} with people most of the time"); [print(f"  {k}: {n}, {n / h:.2f} per hour") for k, n in num.most_common()]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--part", type=int, default=0); ap.add_argument("--parts", type=int, default=1)
    ap.add_argument("--seed", type=int, default=7); ap.add_argument("--each", type=int, default=2); ap.add_argument("--report", action="store_true"); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True); a.out = os.path.abspath(a.out)
    if a.report: return report(a.out)
    todo = recordings(a.seed, a.each)[a.part::a.parts]
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="camguard_fa_"); os.chdir(base); sys.path.insert(0, base)
    if a.parts > 1:                                                            # several at once: one core each is twice as fast as sharing them all
        import cv2, torch, ultralytics.utils.torch_utils as tu
        tu.NUM_THREADS = 1; torch.set_num_threads(1); cv2.setNumThreads(1)
    import cv2, app
    wall = time.time; clock = [wall()]; time.time = lambda: clock[0]

    class AtOnce:                                                              # the fight model answers before the next picture
        def submit(self, f, *x): r = Future(); r.set_result(f(*x)); return r

    class NoThread(threading.Thread):
        def start(self): pass
    app.fight_model.pool = AtOnce(); path = f"{a.out}/part{a.part}.json"; done = json.load(open(path)) if os.path.exists(path) else {}

    def picture(c, im, kind, n):
        im = im.copy()
        for d in c.weapon_found: x0, y0, x1, y1 = d["box"]; cv2.rectangle(im, (x0, y0), (x1, y1), (0, 0, 255), 2)
        cv2.imwrite(f"{a.out}/{kind}_{a.part}_{len(done)}_{n}.jpg", im)
    for key in todo:
        if key in done: continue
        f = f"{a.out}/now{a.part}.avi"
        if subprocess.run(["curl", "-sf", "--retry", "3", "-o", f, WEB + key]).returncode: print("not downloaded", key); continue
        clock[0] += 1000; t0 = clock[0]; events = []; real = app.threading.Thread; app.threading.Thread = NoThread
        c = app.Cam(os.path.basename(key), "rtsp://recording"); app.threading.Thread = real; app.cams[c.id] = c
        def alert(inc, im): events.append([round(clock[0] - t0, 1), inc["title"].split(": ", 1)[-1], inc.get("score")]); picture(c, im, "alert", len(events)) if im is not None else None
        c.zones = [{"id": "all", "type": "litter", "name": "", "pts": [[0, 0], [1, 0], [1, 1], [0, 1]]}]      # the whole picture: harder than a zone on the floor only
        c.raise_incident = alert; c.ask = lambda *x: None; v = cv2.VideoCapture(f); fps = v.get(cv2.CAP_PROP_FPS) or 30; i = 0; due = 0.0; started = wall()
        num = {"weapon": 0, "hands": 0}; last = {"weapon": -99, "hands": -99}; people = []
        while v.grab():
            t = i / fps; i += 1
            if t < due: continue
            due += 1 / app.ANALYSE_FPS; im = v.retrieve()[1]
            if im is None: continue
            if im.shape[1] > 960: im = cv2.resize(im, (960, int(960 * im.shape[0] / im.shape[1])), interpolation=cv2.INTER_AREA)
            clock[0] = t0 + t; c.analyse(im, clock[0]); people.append(c.crowd)
            for k, seen in (("weapon", c.weapon_seen), ("hands", c.hu_seen)):
                if seen != clock[0]: continue
                if t - last[k] > 20: num[k] += 1; picture(c, im, k, num[k])
                last[k] = t
        done[key] = {"seconds": i / fps, "events": events, **num, "people": round(sum(people) / max(1, len(people)), 2)}; v.release(); os.remove(f); app.cams.pop(c.id)
        print(os.path.basename(key), done[key], round(wall() - started), "s", flush=True); json.dump(done, open(path, "w"))


if __name__ == "__main__": main()
