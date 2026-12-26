#!/usr/bin/env python3
"""Second version of CamGuard's fight model: more CCTV video, and a large model that teaches the small one.

What is new compared with train_fight.py
  1. The model trains on exactly what the app sees: 5 pictures a second for two seconds. The first version trained on
     smoother video, and lost about 5 points when it ran inside the app.
  2. More data: AIRTLab (acted fights, plus hugs and claps that look like fights), UBI-Fights and SCVD (CCTV), RWF-2000 (2,000 CCTV clips,
     released by its author on Zenodo, CC BY 4.0), Bus Violence (CC BY 4.0) and UCF-Crime (long real CCTV).
  3. Teacher and student: MViT-v2 (large, slow) learns first. S3D (small, runs on a laptop) then learns from the labels and
     from the teacher's opinion of every clip.

Honest numbers: the test clips of the first version stay the test clips here, so old and new can be compared. New sources get
their own test part, split by scene. Training clips that look like a copy of any test clip are removed. Test clips are
scored once, after the epoch and the alarm level are chosen on validation clips.

Usage:  python train_fight_v2.py --out out_fight [--teacher-epochs 12] [--epochs 20] [--smoke]     (run it again to resume)"""
import argparse, collections, csv, fcntl, glob, hashlib, json, os, random, re, subprocess, time, zipfile
from concurrent.futures import ProcessPoolExecutor
import cv2
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from train_fight import MEAN, STD, build, get_rlvs, get_surv, report

N, FPS, SIDE, CROP, FRAMES = 11, 5, 256, 224, 16            # 11 pictures at 5 a second = the app's two seconds; the network gets 16
MEVA_N = 150                                                # recordings of five minutes
AIRT = "https://github.com/airtlab/A-Dataset-for-Automatic-Violence-Detection-in-Videos"
UBI = "https://socia-lab.di.ubi.pt/EventDetection/UBI_FIGHTS.zip"
SCVD = "toluwaniaremu/smartcity-cctv-violence-detection-dataset-scvd"
HERE = os.path.dirname(os.path.abspath(__file__))


def side(group, test=.2, val=.1):
    h = int(hashlib.md5(group.encode()).hexdigest(), 16) % 1000 / 1000
    return "test" if h < test else "val" if h < test + val else "train"


def get_airt(root):
    d = f"{root}/airt"
    if not os.path.isdir(d): subprocess.run(["git", "clone", "-q", "--depth", "1", AIRT, d], check=True)
    out = []
    for p in sorted(glob.glob(f"{d}/violence-detection-dataset/*/*/*.mp4")):
        kind, _, n = p.split("/")[-3:]; g = f"airt-{kind}-{n}"                              # both cameras filmed the same act: keep them together
        out.append({"path": p, "y": int(kind == "violent"), "src": "airt", "group": g, "part": side(g)})
    return out


def get_ubi(root):
    d = f"{root}/ubi"
    if not os.path.isdir(d):
        subprocess.run(["curl", "-fsSL", "--retry", "4", "-o", f"{root}/ubi.zip", UBI], check=True); zipfile.ZipFile(f"{root}/ubi.zip").extractall(d); os.remove(f"{root}/ubi.zip")
    ann = {os.path.splitext(os.path.basename(p))[0]: p for p in glob.glob(f"{d}/**/annotation/*.csv", recursive=True)}
    test = {l.strip() for p in glob.glob(f"{d}/**/test_videos.csv", recursive=True) for l in open(p)}; out = []
    for p in sorted(glob.glob(f"{d}/**/videos/**/*.mp4", recursive=True)):
        k = os.path.splitext(os.path.basename(p))[0]
        if k not in ann: continue
        out.append({"path": p, "y": int(k.startswith("F")), "src": "ubi", "group": k, "part": "test" if k in test else side(k, 0 if test else .2), "ann": ann[k]})
    return out


def get_scvd(root):
    import kagglehub
    d = kagglehub.dataset_download(SCVD); seen = set(); out = []
    for p in sorted(glob.glob(f"{d}/**/*.*", recursive=True)):
        if not p.lower().endswith((".mp4", ".avi")): continue
        low = p.lower(); n = os.path.basename(p)
        if n in seen: continue
        seen.add(n); y = 0 if "/normal" in low or "nonviol" in low or "non-viol" in low else 1
        out.append({"path": p, "y": y, "src": "scvd", "group": f"scvd-{n}", "part": "train"})     # its own test part is known to share scenes with training, so it is not used as a test
    return out


def get_site(d):
    """Clips people answered on CamGuard's Review page (its training export, unpacked). Never a test here: the app tests on the ones it kept back."""
    return [{"path": f"{d}/clips/{os.path.basename(r['clip'])}", "y": int(r["label"] == "fight"), "src": "site", "group": f"site-{r['camera']}-{r['time'][:13]}", "part": side(f"site-{r['camera']}-{r['time'][:13]}", 0)}
            for r in csv.DictReader(open(f"{d}/labels.csv"))]


def zipped(url, d):
    if not os.path.isdir(d):
        subprocess.run(["curl", "-fsSL", "--retry", "4", "-o", f"{d}.zip", url], check=True); zipfile.ZipFile(f"{d}.zip").extractall(d); os.remove(f"{d}.zip")


def fetch(fn, root):
    """The weapon training uses some of these clips too, at the same time and in the same folder: one download at a time for each source."""
    os.makedirs(root, exist_ok=True)
    with open(f"{root}/{fn.__name__}.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX); return fn(root)


def get_rwf(root):
    """2,000 five-second CCTV clips. The authors' own validation part is kept as a test here."""
    d = f"{root}/rwf"
    if not os.path.isdir(d):
        t = f"{root}/rwf_parts"; os.makedirs(t, exist_ok=True); base = "https://zenodo.org/api/records/15687512/files/RWF-2000.7z"
        if not os.path.exists(f"{t}/ok"):
            subprocess.run("seq -w 1 13 | timeout 5400 xargs -P 4 -I{} curl -fsSL --retry 5 -o %s/RWF-2000.7z.0{} %s.0{}/content" % (t, base), shell=True, check=True); open(f"{t}/ok", "w").close()
        # A few clips have names too long for Linux, so 7z reports an error although the rest is unpacked. Count the clips instead.
        subprocess.run(["rm", "-rf", f"{d}.tmp"]); r = subprocess.run(["7z", "x", "-y", "-bd", f"-o{d}.tmp", f"{t}/RWF-2000.7z.001"], stdout=subprocess.DEVNULL).returncode
        n = len(glob.glob(f"{d}.tmp/**/*.avi", recursive=True)) + len(glob.glob(f"{d}.tmp/**/*.mp4", recursive=True)); print("RWF-2000 clips unpacked:", n, "7z code", r, flush=True)
        if n < 1800: raise RuntimeError(f"only {n} of 2000 clips unpacked")
        os.rename(f"{d}.tmp", d); subprocess.run(["rm", "-r", t])
    out = []
    for p in sorted(glob.glob(f"{d}/**/*.avi", recursive=True) + glob.glob(f"{d}/**/*.mp4", recursive=True)):
        low = p.lower(); y = int("nonfight" not in low); g = "rwf-" + re.sub(r"_\d+$", "", os.path.splitext(os.path.basename(p))[0])      # clips cut from one video share the name before _0, _1 ...
        out.append({"path": p, "y": y, "src": "rwf", "group": g, "part": "test" if "/val/" in low else side(g, 0)})
    held = {i["group"] for i in out if i["part"] == "test"}
    return [i for i in out if i["part"] == "test" or i["group"] not in held]


def get_bus(root):
    d = f"{root}/bus"; zipped("https://zenodo.org/api/records/7044203/files/bus-violence.zip/content", d); out = []
    for p in sorted(glob.glob(f"{d}/**/*.mp4", recursive=True)): out.append({"path": p, "y": int("noviol" not in p.lower() and "nonviol" not in p.lower()), "src": "bus", "group": None, "part": "train"})
    return out


def get_ucf(root):
    """Real CCTV: the marked fighting seconds, and short normal recordings."""
    out = []; base = "https://huggingface.co/datasets/duongve/UCF_crime_extract_event/resolve/main/SubDataset"
    for n, part in (("Burglary_Explosion_Fighting_UCF_Crime_extract_event_part2", None), ("Training_Normal_Videos_Part_1_under_30s", "train"), ("Training_Normal_Videos_Part_2_under_30s", "train"), ("Testing_Normal_Videos_Anomaly_under_30s", "test")):
        d = f"{root}/ucf_{n[:28]}"; zipped(f"{base}/{n}.zip", d)
        for p in sorted(glob.glob(f"{d}/**/*.mp4", recursive=True)):
            b = os.path.basename(p)
            if part is None and "fighting" not in b.lower(): continue
            g = "ucf-" + b.split("_x264")[0]; out.append({"path": p, "y": int(part is None), "src": "ucf", "group": g, "part": part or side(g, .25)})
    return out


def get_meva(root):
    """Hard cases: two-second pieces of ordinary CCTV that the model in weights/ finds most like a fight, such as people crossing a busy hall.
    Counting false alarms per hour showed that these are what sets it off. Only from the training cameras of meva.py."""
    import sys
    from meva import cam_of, training_recordings
    sys.path.insert(0, os.path.dirname(HERE)); from camguard.fight import FightModel
    d = f"{root}/meva"; done = f"{d}/list.json"
    if os.path.exists(done): return json.load(open(done))
    os.makedirs(d, exist_ok=True); net = FightModel(f"{os.path.dirname(HERE)}/weights/fight.pt"); out = []; rnd = random.Random(13)
    if net.net is None: raise RuntimeError("weights/fight.pt did not load")
    for n, (k, f) in enumerate(training_recordings(f"{d}/raw", MEVA_N, 21)):
        v = cv2.VideoCapture(f); fps = v.get(cv2.CAP_PROP_FPS) or 30; i = 0; nx = 0.0; fr = []; got = []
        while v.grab():
            if i >= nx:
                ok, im = v.retrieve(); nx += fps / FPS
                if ok: fr.append(cv2.resize(im, (SIDE, SIDE), interpolation=cv2.INTER_AREA))
                if len(fr) == 2 * N: fr = fr[N:]
                if len(fr) == N:
                    if np.abs(fr[0].astype(np.int16) - fr[-1]).mean() > 1: got.append((net.score([cv2.resize(x, (net.size, net.size)) for x in fr]), i, list(fr)))
                    if len(got) > 60: got = sorted(got, key=lambda g: -g[0])[:20] + rnd.sample(got, 3)
            i += 1
        v.release(); g = "meva-" + os.path.basename(k)[:16] + cam_of(k)
        for s, q, x in {q: (s, q, x) for s, q, x in sorted(got, key=lambda g: -g[0])[:12] + rnd.sample(got, min(2, len(got)))}.values():
            p = f"{d}/{os.path.basename(k)[:-4]}_{q}.avi"; w = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"MJPG"), FPS, (SIDE, SIDE)); [w.write(im) for im in x]; w.release()
            out.append({"path": p, "y": 0, "src": "meva", "group": g, "part": "val" if cam_of(k) == "G424" else "train"})
        if n % 20 == 0: print("meva", n, "recordings,", len(out), "pieces", flush=True)
    json.dump(out, open(done, "w")); return out


def look(fr):
    """256 bits that say how the video looks, to find copies."""
    g = np.mean([cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (17, 16), interpolation=cv2.INTER_AREA).astype(np.float32) for f in fr[::4]], axis=0)
    return (g[:, 1:] > g[:, :-1]).flatten()


def windows(job):
    """Cuts one video into two-second windows at 5 pictures a second. Each window is saved as one tall JPEG."""
    it, out, limit = job; cv2.setNumThreads(1); name = hashlib.md5(it["path"].encode()).hexdigest()[:16]
    v = cv2.VideoCapture(it["path"]); fps = v.get(cv2.CAP_PROP_FPS) or 25; fps = fps if 5 <= fps <= 120 else 25
    lab = None
    if it.get("ann"): lab = [int(float(r[0])) for r in csv.reader(open(it["ann"])) if r and re.match(r"^[\d.]+$", r[0])]
    fr, at, k, nx = [], [], 0, 0.0
    most = 150 if it["part"] == "train" and not it.get("ann") else 600          # training takes only a few pieces of a long video, so half a minute is enough
    while len(fr) < most and v.grab():
        if k >= nx:
            ok, f = v.retrieve()
            if ok: fr.append(cv2.resize(f, (SIDE, SIDE), interpolation=cv2.INTER_AREA)); at.append(k)
            nx += fps / FPS
        k += 1
    v.release()
    if len(fr) < 6: return None
    starts = [0] if len(fr) <= N else list(range(0, len(fr) - N + 1, 5)); got = []
    for s in starts:
        idx = [min(s + i, len(fr) - 1) for i in range(N)]; y = it["y"]
        if lab:
            m = np.mean([lab[min(at[i], len(lab) - 1)] for i in idx])
            if .1 < m < .8: continue                                                         # half in, half out: no clear label
            y = int(m >= .8)
        got.append((idx, y))
    random.Random(it["path"]).shuffle(got)
    if it["part"] == "train" and lab: got = [g for g in got if g[1]][:limit * 2] + [g for g in got if not g[1]][:limit]
    elif it["part"] == "train": got = got[:limit]
    else: got = sorted(got)[:12]
    res = []
    for n, (idx, y) in enumerate(got):
        p = f"{out}/{name}_{n}.jpg"; cv2.imwrite(p, np.vstack([fr[i] for i in idx]), [cv2.IMWRITE_JPEG_QUALITY, 78]); res.append((p, y))
    return res, look(fr[:150])


def prepare(a):
    """One at a time: the training may start while the preparation is still running, and then it waits for it."""
    with open(f"{a.data}/prepare.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX); return prepare_all(a)


def prepare_all(a):
    cache = f"{a.data}/windows{'_site' if a.site else ''}.json"
    if os.path.exists(cache): return json.load(open(cache))
    items = []; old = {(c["src"], c["path"]): c for c in json.load(open(a.split))}
    for fn in ((get_surv, get_airt) if a.smoke else (get_surv, get_rlvs, get_airt, get_rwf, get_ucf, get_bus, get_ubi, get_scvd, get_meva)) + ((get_site,) if a.site else ()):
        try: got = fn(a.site) if fn is get_site else fetch(fn, a.data)
        except Exception as e: print("!! SKIPPED", fn.__name__, type(e).__name__, e, flush=True); continue
        for i in got:
            if "part" not in i: i["part"] = old.get((i["src"], os.path.basename(i["path"])), {}).get("part", "train")
        if a.smoke: random.Random(0).shuffle(got); got = got[:16]
        items += got; print(fn.__name__, collections.Counter((i["part"], i["y"]) for i in got), flush=True)
    w = f"{a.data}/win"; os.makedirs(w, exist_ok=True); t0 = time.time(); keep = []
    with ProcessPoolExecutor(os.cpu_count()) as ex:
        for n, (i, g) in enumerate(zip(items, ex.map(windows, [(i, w, a.per_clip) for i in items], chunksize=4))):
            if g and g[0]: keep.append((i, *g))
            if n % 500 == 499: print(f"  cut {n + 1}/{len(items)} videos, {time.time() - t0:.0f} s", flush=True)
    T = np.array([c for i, _, c in keep if i["part"] == "test"]); out = []; copies = 0
    for i, win, c in keep:
        if i["part"] != "test" and (T != c).sum(1).min() <= 20: copies += 1; continue       # of 256 bits
        out.append({k: i[k] for k in ("src", "part", "y", "group")} | {"clip": os.path.basename(i["path"]), "win": win})
    print(f"removed {copies} training videos that look like a test video", flush=True); json.dump(out, open(cache, "w")); return out


class Windows(Dataset):
    def __init__(self, rows, train, soft=None): self.rows, self.train, self.soft = rows, train, soft
    def __len__(self): return len(self.rows)

    def __getitem__(self, k):
        p, y = self.rows[k][:2]; x = cv2.imread(p)[..., ::-1].reshape(N, SIDE, SIDE, 3)
        if self.train:
            r = random.random
            if r() < .5: s = random.randint(0, 2); x = x[s:N - random.randint(0, 2)]          # a slow computer drops pictures
            s, q = random.uniform(.5, 1), random.uniform(.8, 1.25); h, w = min(SIDE, int(SIDE * s * q)), min(SIDE, int(SIDE * s / q)); t, l = random.randint(0, SIDE - h), random.randint(0, SIDE - w)
            x = x[:, t:t + h, l:l + w]
            if r() < .5: x = x[:, :, ::-1]
            if r() < .3:
                M = cv2.getRotationMatrix2D((w / 2, h / 2), random.uniform(-15, 15), 1.1); x = np.stack([cv2.warpAffine(np.ascontiguousarray(f), M, (w, h), borderMode=cv2.BORDER_REFLECT) for f in x])
            if r() < .2: x = np.repeat(x.mean(-1, keepdims=True), 3, -1)
            if r() < .3: z = random.choice((56, 72, 96, 128)); x = np.stack([cv2.resize(f, (z, z)) for f in np.ascontiguousarray(x).astype(np.uint8)])
            x = x.astype(np.float32) * random.uniform(.55, 1.4) + random.uniform(-25, 25)
            if r() < .2: x = x + np.random.normal(0, random.uniform(3, 14), x.shape[1:]).astype(np.float32)
            x = np.clip(x, 0, 255).astype(np.uint8)
        x = np.stack([cv2.resize(np.ascontiguousarray(x[i]), (CROP, CROP), interpolation=cv2.INTER_AREA) for i in np.linspace(0, len(x) - 1, FRAMES).round().astype(int)])
        return torch.from_numpy(x.transpose(3, 0, 1, 2).copy()), y, self.soft[k] if self.soft is not None else -1.0


def teacher(pretrained=True):
    from torchvision.models.video import MViT_V2_S_Weights, mvit_v2_s
    m = mvit_v2_s(weights=MViT_V2_S_Weights.KINETICS400_V1 if pretrained else None); m.head[1] = nn.Linear(m.head[1].in_features, 2); return m


def norm(x, dev, kind):
    m, s = (MEAN, STD) if kind == "s3d" else ((.45,) * 3, (.225,) * 3)
    return (x.to(dev, non_blocking=True).float() / 255 - torch.tensor(m, device=dev)[None, :, None, None, None]) / torch.tensor(s, device=dev)[None, :, None, None, None]


@torch.no_grad()
def predict(m, rows, dev, kind, a, bs=16):
    m.eval(); out = []
    for x, _, _ in DataLoader(Windows(rows, False), batch_size=bs, num_workers=a.workers):
        x = norm(x, dev, kind)
        with torch.autocast(dev, enabled=dev == "cuda"): out.append(((m(x).float().softmax(1) + m(x.flip(-1)).float().softmax(1)) / 2)[:, 1].cpu() if kind != "s3d" else m(x).float().softmax(1)[:, 1].cpu())
    return torch.cat(out).numpy()


def flat(clips): return [(p, y, c["src"], n) for n, c in enumerate(clips) for p, y in c["win"]]


def fit(kind, m, tr, va, dev, a, epochs, lr, soft=None):
    """Trains one network, saving after every epoch so a stopped run can continue."""
    ck = f"{a.out}/{kind}_ck.pt"; best = f"{a.out}/{kind}_best.pt"; m = m.to(dev); bs = 4 if a.smoke else a.batch if kind == "s3d" else a.batch // 2
    # every source and class counts by the square root of its size, so 2,000 web clips do not drown 200 CCTV clips
    cnt = collections.Counter((r[2], r[1]) for r in tr); boost = {"surv": 2.0, "rwf": 2.0, "ubi": 1.5, "scvd": 1.5, "ucf": 1.5, "meva": 1.5, "bus": .7}
    w = [boost.get(r[2], 1) / cnt[(r[2], r[1])] ** .5 for r in tr]; per = min(len(tr), a.per_epoch); per -= per % bs
    dl = DataLoader(Windows(tr, True, soft), batch_size=bs, sampler=WeightedRandomSampler(w, per), num_workers=a.workers, drop_last=True, pin_memory=dev == "cuda", persistent_workers=a.workers > 0)
    head = [p for n, p in m.named_parameters() if n.startswith(("head", "classifier"))]; ids = {id(p) for p in head}
    opt = torch.optim.AdamW([{"params": [p for p in m.parameters() if id(p) not in ids]}, {"params": head}], lr=lr, weight_decay=.05)
    sch = torch.optim.lr_scheduler.OneCycleLR(opt, [lr, lr * 8], total_steps=epochs * len(dl), pct_start=.1); sc = torch.amp.GradScaler(dev, enabled=dev == "cuda")
    ema = torch.optim.swa_utils.AveragedModel(m, multi_avg_fn=torch.optim.swa_utils.get_ema_multi_avg_fn(.998), use_buffers=True); start, top, hist = 0, -1, []
    if os.path.exists(ck):
        c = torch.load(ck, map_location=dev, weights_only=False); m.load_state_dict(c["m"]); ema.load_state_dict(c["ema"]); opt.load_state_dict(c["opt"]); sch.load_state_dict(c["sch"]); sc.load_state_dict(c["sc"]); start, top, hist = c["ep"], c["top"], c["hist"]; print(f"{kind}: continuing from epoch {start}", flush=True)
    vy = np.array([r[1] for r in va]); vs = np.array([r[2] for r in va])
    for ep in range(start, epochs):
        m.train(); t0 = time.time(); tot = 0
        for x, y, q in dl:
            x, y, q = norm(x, dev, kind), y.to(dev), q.to(dev).float(); opt.zero_grad(set_to_none=True)
            with torch.autocast(dev, enabled=dev == "cuda"): o = m(x).float()
            loss = nn.functional.cross_entropy(o, y, label_smoothing=.05)
            if soft is not None: loss = .4 * loss + .6 * nn.functional.binary_cross_entropy(o.softmax(1)[:, 1].clamp(1e-4, 1 - 1e-4), q)
            sc.scale(loss).backward(); sc.unscale_(opt); nn.utils.clip_grad_norm_(m.parameters(), 2.0); sc.step(opt); sc.update(); sch.step(); ema.update_parameters(m); tot += loss.item()
        p = predict(ema.module, va, dev, kind, a); aucs = {s: report(p[vs == s], vy[vs == s], .5)["auc"] for s in sorted(set(vs))}; ok = [v for v in aucs.values() if v is not None]
        hist.append({"epoch": ep + 1, "loss": round(tot / len(dl), 4), "val_auc": aucs, "acc": round(float(np.mean((p >= .5) == vy)), 4)}); score = float(np.mean(ok)) if ok else 0
        if score > top: top = score; torch.save(ema.module.state_dict(), best)
        torch.save({"m": m.state_dict(), "ema": ema.state_dict(), "opt": opt.state_dict(), "sch": sch.state_dict(), "sc": sc.state_dict(), "ep": ep + 1, "top": top, "hist": hist}, ck)
        print(f"{kind} epoch {ep + 1}/{epochs}", hist[-1], f"{time.time() - t0:.0f} s", flush=True)
    m.load_state_dict(torch.load(best, map_location=dev, weights_only=True)); return m, hist


def level(p, y, cap=.04):
    """The lowest alarm level that keeps false alarms on validation windows at 4% or less."""
    return round(next((float(t) for t in np.arange(.3, .97, .01) if np.mean(p[y == 0] >= t) <= cap), .97), 2)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data_fight"); ap.add_argument("--out", default="out_fight"); ap.add_argument("--split", default=f"{HERE}/results/split.json")
    ap.add_argument("--site", help="unpacked training export of CamGuard's Review page")
    ap.add_argument("--teacher-epochs", type=int, default=12); ap.add_argument("--epochs", type=int, default=20); ap.add_argument("--batch", type=int, default=16); ap.add_argument("--per-clip", type=int, default=3)
    ap.add_argument("--per-epoch", type=int, default=6000); ap.add_argument("--workers", type=int, default=os.cpu_count()); ap.add_argument("--smoke", action="store_true"); ap.add_argument("--prepare-only", action="store_true"); a = ap.parse_args()
    os.makedirs(a.data, exist_ok=True); os.makedirs(a.out, exist_ok=True); random.seed(7); np.random.seed(7); torch.manual_seed(7); torch.backends.cudnn.benchmark = True
    if a.smoke: a.epochs = a.teacher_epochs = 1; a.per_epoch = 8; a.workers = 0
    dev = "cuda" if torch.cuda.is_available() else "cpu"; clips = prepare(a)
    if a.prepare_only: print("data ready", len(clips)); return
    part = {p: [c for c in clips if c["part"] == p] for p in ("train", "val", "test")}
    print("windows", {p: dict(collections.Counter(f"{r[2]}/{r[1]}" for r in flat(v))) for p, v in part.items()}, flush=True)
    assert not {c["group"] for c in part["test"] if c["group"]} & {c["group"] for c in part["train"] + part["val"] if c["group"]}, "a scene is in both test and training"
    if a.smoke: part = {p: random.sample(v, min(6, len(v))) for p, v in part.items()}
    tr, va = flat(part["train"]), flat(part["val"]); sf = f"{a.out}/soft.npy"; big, h1 = fit("mvit", teacher(not a.smoke), tr, va, dev, a, a.teacher_epochs, 1e-4)
    if os.path.exists(sf) and len(np.load(sf)) == len(tr): soft = np.load(sf)
    else: soft = predict(big, tr, dev, "mvit", a); np.save(sf, soft)
    small, h2 = fit("s3d", build(not a.smoke), tr, va, dev, a, a.epochs, 2e-4, soft.tolist()); res = {"history_teacher": h1, "history": h2, "smoke": a.smoke}
    for kind, m in (("teacher", big), ("fight", small)):
        k = "mvit" if kind == "teacher" else "s3d"; vy = np.array([r[1] for r in va]); th = level(predict(m, va, dev, k, a), vy); r = {"threshold": th}
        for s in sorted({c["src"] for c in part["test"]}):
            c = [x for x in part["test"] if x["src"] == s]; rows = flat(c); p = predict(m, rows, dev, k, a); y = np.array([q[1] for q in rows]); r[f"test_{s}_windows"] = report(p, y, th)
            first = {}                                                                          # one answer per clip: its first two seconds, as in the first version's test
            for q, v in zip(rows, p): first.setdefault(q[3], (v, q[1]))
            r[f"test_{s}"] = report(np.array([v for v, _ in first.values()]), np.array([t for _, t in first.values()]), th)
        res[kind] = r
        torch.save({"arch": k, "classes": ["normal", "fight"], "threshold": th, "frames": FRAMES, "seconds": 2.0, "size": CROP, "test": r,
                    "state": {n: v.half().cpu() if v.is_floating_point() else v.cpu() for n, v in m.state_dict().items()}}, f"{a.out}/{kind}.pt")
    json.dump(res, open(f"{a.out}/fight_metrics.json", "w"), indent=1); json.dump([{k: c[k] for k in ("src", "part", "y", "group", "clip")} for c in clips], open(f"{a.out}/fight_split.json", "w"))
    print("RESULT", json.dumps({k: res[k] for k in ("teacher", "fight")}), flush=True)


if __name__ == "__main__": main()
