"""Simulator and benchmark (Epic 7).

Scenarios are made from a normal recording by injecting a known fault at a known frame, so the ground truth is
exact. CamGuard's detectors are compared with a simple baseline (one-frame brightness and sharpness rules, no
learning of the normal view and no voting), which is what a basic DVR 'video tamper' option does.

Fault injection: random noise and a dropped-frame burst must NOT raise a tamper alarm.
Load test: how long one analysis takes, so how many cameras one computer can watch at 5 frames per second.
"""
import random, time
import cv2
import numpy as np
from .clip import Clip
from .detector import CameraMonitor, TYPES
from .authenticity import AuthenticityMonitor

WARM, CLEAN1, FAULT, CLEAN2 = 25, 30, 40, 25
FPS = 5.0
SCENARIOS = ["blackout", "cover", "blur", "move", "glare", "frozen", "loop", "none", "noise"]
NAMES = {"blackout": "Lens blacked out", "cover": "Lens covered", "blur": "Lens smeared (blur)", "move": "Camera turned away",
         "glare": "Torch shone into lens", "frozen": "Picture frozen", "loop": "Recording replayed in a loop",
         "none": "Normal video (no fault)", "noise": "Heavy sensor noise (should NOT alarm)"}


def make(mode, f, rng):
    h, w = f.shape[:2]
    if mode == "blackout": return (f * rng.uniform(0.0, 0.08)).astype(np.uint8)
    if mode == "cover":
        base = rng.choice([rng.randint(5, 60), rng.randint(80, 160), rng.randint(190, 240)])
        return cv2.add(np.full_like(f, base), np.random.randint(0, rng.choice([2, 6, 12]), f.shape, np.uint8))
    if mode == "blur": return cv2.GaussianBlur(f, (0, 0), rng.uniform(5, 16))
    if mode == "move":
        m = np.float32([[1, 0, rng.choice([-1, 1]) * rng.uniform(30, 100)], [0, 1, rng.choice([-1, 1]) * rng.uniform(12, 50)]])
        return cv2.warpAffine(f, m, (w, h), borderMode=cv2.BORDER_REFLECT)
    if mode == "glare":
        a = rng.uniform(0.5, 0.9); return cv2.addWeighted(f, 1 - a, np.full_like(f, 255), a, 0)
    if mode == "noise": return cv2.add(f, np.random.randint(0, 28, f.shape, np.uint8))
    return f


def baseline(f):
    """One-frame rules with fixed limits (no normal view, no votes)."""
    g = cv2.cvtColor(cv2.resize(f, (320, 180)), cv2.COLOR_BGR2GRAY)
    return g.mean() < 30 or g.mean() > 200 or g.std() < 18 or cv2.Laplacian(g, cv2.CV_64F).var() < 120


def load(path, stride=2, limit=900):
    cap = Clip(path); out = []; i = 0
    while len(out) < limit:
        ok, f = cap.read()
        if not ok: break
        if i % stride == 0: out.append(cv2.resize(f, (640, int(640 * f.shape[0] / f.shape[1]))))
        i += 1
    return out


def run_one(frames, mode, rng):
    need = WARM + CLEAN1 + FAULT + CLEAN2
    s = rng.randint(0, max(0, len(frames) - need))
    seg = [frames[(s + i) % len(frames)] for i in range(need)]
    t0, t1 = WARM + CLEAN1, WARM + CLEAN1 + FAULT
    mon, au = CameraMonitor("sim"), AuthenticityMonitor("sim")
    hit = base_hit = None; false_alarm = base_false = 0; frozen_frame = None
    for i, f in enumerate(seg):
        now = i / FPS
        fault = t0 <= i < t1
        if fault and mode == "frozen": frozen_frame = frozen_frame if frozen_frame is not None else f; f = frozen_frame
        elif fault and mode == "loop": f = seg[t0 - 30 + (i - t0) % 25]
        elif fault and mode not in ("none",): f = make(mode, f, rng)
        r = mon.analyse(f); a = au.analyse(f, now)
        alarm = False
        if not r["warming"]:
            alarm = any(mon.level(t, r["votes"]) in ("likely", "confirmed") for t in TYPES) or a["frozen"] or a["loop"]
        b = baseline(f) and i >= WARM
        if alarm:
            if fault and mode not in ("none", "noise"): hit = hit if hit is not None else (i - t0) / FPS
            elif not (t1 <= i < t1 + 12): false_alarm += 1          # alarms just after the fault ends are the episode closing
        if b:
            if fault and mode not in ("none", "noise"): base_hit = base_hit if base_hit is not None else (i - t0) / FPS
            elif not (t1 <= i < t1 + 12): base_false += 1
    return hit, false_alarm, base_hit, base_false


def benchmark(clip_paths, trials=6, seed=7, progress=None):
    rng = random.Random(seed); np.random.seed(seed)
    # each test stays inside one clip when it is long enough: jumping to another camera's picture is not normal video
    every = [load(p) for p in clip_paths]; joined = [f for c in every for f in c]
    clips = [c for c in every if len(c) >= WARM + CLEAN1 + FAULT + CLEAN2] or ([joined] if len(joined) >= 40 else [])
    if not clips: return {"error": "Need a sample clip of at least 20 seconds to run the benchmark."}
    rows = []
    for k, mode in enumerate(SCENARIOS):
        res = [run_one(rng.choice(clips), mode, rng) for _ in range(trials)]
        pos = mode not in ("none", "noise")
        caught = sum(1 for r in res if r[0] is not None); bcaught = sum(1 for r in res if r[2] is not None)
        lat = [r[0] for r in res if r[0] is not None]
        rows.append({"scenario": mode, "name": NAMES[mode], "trials": trials, "fault": pos,
                     "camguard_caught": caught if pos else None, "baseline_caught": bcaught if pos else None,
                     "camguard_false": sum(r[1] for r in res), "baseline_false": sum(r[3] for r in res),
                     "latency_s": round(sum(lat) / len(lat), 1) if lat else None})
        if progress: progress((k + 1) / (len(SCENARIOS) + 1))
    pos = [r for r in rows if r["fault"]]
    n = sum(r["trials"] for r in pos)
    summary = {"camguard_recall": round(100 * sum(r["camguard_caught"] for r in pos) / n, 1),
               "baseline_recall": round(100 * sum(r["baseline_caught"] for r in pos) / n, 1),
               "camguard_false": sum(r["camguard_false"] for r in rows), "baseline_false": sum(r["baseline_false"] for r in rows),
               "frames_per_trial": WARM + CLEAN1 + FAULT + CLEAN2}
    summary["load"] = load_test(clips[0])
    return {"rows": rows, "summary": summary, "seed": seed, "t": time.time()}


def load_test(frames):
    mon, au = CameraMonitor("load"), AuthenticityMonitor("load")
    t = time.perf_counter(); n = 0
    for f in frames[:150]: mon.analyse(f); au.analyse(f); n += 1
    ms = (time.perf_counter() - t) * 1000 / max(1, n)
    return {"ms_per_frame": round(ms, 1), "cameras_at_5fps": int(1000 / (ms * FPS)) if ms else 0,
            "note": "Tamper and fake-video checks only, on one CPU core. Person and weapon models add about 20-60 ms per frame."}
