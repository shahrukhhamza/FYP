"""How many cameras can this computer watch? Run it once on every computer you want to use:

    python tools/speed_check.py              or:  ./run-local.sh check      run-local.bat check
    python tools/speed_check.py --cameras 4  when you will show four cameras (the normal is 2)

It times every AI model on the demo clip, then remembers for this computer whether the accurate or the small models
fit (data/speed.json). Close other programs first and plug the laptop in: on battery it is often slower."""
import argparse, json, os, sys, time
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, BASE)
import cv2
import numpy as np
from camguard import vision

# how often the app uses each model for one busy camera, in times a second (see analyse_scene in app.py)
TIMES = {"pose": 2.5, "people": 1.25, "weapon": 2.75, "fight": 1.0}
SPARE = .75                     # the rest of the computer is left for video, clips and the web pages


def pictures():
    cap = cv2.VideoCapture(f"{BASE}/samples/demo/fight_demo.mp4"); out = []
    while len(out) < 40:
        ok, f = cap.read()
        if not ok: break
        out.append(f)
    cap.release()
    if not out: raise SystemExit("samples/demo/fight_demo.mp4 could not be read. Download the project again.")
    return out


def middle(run, frames, n=12):
    """The middle time of n runs in milliseconds. The first runs only warm up."""
    t = []
    for i in range(n + 3):
        f = frames[i % len(frames)]; a = time.perf_counter(); run(f); t.append((time.perf_counter() - a) * 1000)
    return float(np.median(t[3:]))


def cameras(ms):
    """How many cameras fit, from the milliseconds of each model."""
    return int(SPARE / (sum(ms[k] * TIMES[k] for k in ms) / 1000))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--cameras", type=int, default=2, help="how many cameras you want to watch"); want = ap.parse_args().cameras
    print("Checking the speed of this computer. This takes about a minute.\n", flush=True)
    from camguard.fight import FightModel
    from camguard.weapon import WeaponPlugin
    frames = pictures(); same = {}; weapon = WeaponPlugin()
    if weapon.model is not None: same["weapon"] = middle(weapon.detect, frames)
    fit = {}
    for i, name in ((0, "accurate"), (-1, "small")):
        ms = dict(same); there = [n for n in vision.FIGHT if os.path.isfile(f"{BASE}/weights/{n}")]
        fight = FightModel(f"{BASE}/weights/{there[i]}") if there else None
        if fight and fight.net is not None:
            window = [cv2.resize(f, (fight.size, fight.size), interpolation=cv2.INTER_AREA) for f in frames[:11]]        # the size FightWatch.see keeps
            ms["fight"] = middle(lambda f: fight.score(window), frames, 6)
            if there[i] == "fight.pt" and os.path.isfile(f"{BASE}/weights/fight_second.pt"): ms["fight"] *= 2      # when something happens the second model looks too
        for kind, names in (("pose", vision.POSE), ("people", vision.PEOPLE)):
            m = vision.yolo(names[i])
            if m is None: raise SystemExit(f"weights/{names[i]} is missing or cannot be read ({vision.MODEL_ERR.get(names[i])}).")
            ms[kind] = middle(lambda f: m.predict(f, imgsz=480, conf=.3, verbose=False), frames)
        fit[name] = cameras(ms)
        print(f"{name.capitalize()} models: {', '.join(f'{k} {v:.0f} ms' for k, v in ms.items())}. Enough for {fit[name]} busy camera{'s' if fit[name] != 1 else ''}.", flush=True)
    light = fit["accurate"] < want and fit["small"] > fit["accurate"]
    os.makedirs(os.path.dirname(vision.SPEED), exist_ok=True)
    with open(vision.SPEED, "w") as f: json.dump({"light": light, "cameras": fit, "checked": time.strftime("%Y-%m-%d %H:%M")}, f)
    print(f"\nCamGuard will use the {'small' if light else 'accurate'} models on this computer from the next start.")
    if fit["small" if light else "accurate"] < want:
        print(f"It is still slow for {want} cameras. Show fewer cameras at once, or use the faster computer. Alerts will come later than normal.")


if __name__ == "__main__": main()
