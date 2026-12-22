#!/usr/bin/env python3
"""Train CamGuard's fight model (weights/fight.pt) by fine-tuning a video network.

A fight is a movement, so the model looks at 16 frames covering about two seconds, not at one picture. It starts from
S3D trained on Kinetics-400 (human actions) and learns two classes: normal, fight.

Data (downloaded by this script, no key needed):
  RLVS   Real Life Violence Situations, about 2,000 clips from YouTube (Soliman et al., 2019)
  SURV   Surveillance Camera Fight Dataset, 300 CCTV clips, MIT licence (Akti, Tataroglu, Ekenel, 2019)

How the numbers are kept honest:
  - SURV lists which YouTube video each clip was cut from. Clips from one video never appear in both training and test.
  - RLVS has no such list, so near-identical clips are grouped by picture similarity and kept on one side.
  - The best epoch and the alarm threshold are chosen on validation clips. Test clips are used once, at the end.

Usage:  python train_fight.py --out out [--epochs 10] [--smoke]
Writes: out/fight.pt, out/metrics.json, out/curve.png, out/confusion.png, out/split.json
"""
import argparse, copy, glob, json, os, random, re, subprocess, time, zipfile
from concurrent.futures import ProcessPoolExecutor
import cv2
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset

FRAMES, SECONDS, SIDE, CROP = 16, 2.0, 256, 224
MEAN, STD = (0.43216, 0.394666, 0.37645), (0.22803, 0.22145, 0.216989)
SURV_URL = "https://github.com/sayibet/fight-detection-surv-dataset"
RLVS_KAGGLE = "mohamedmustafa/real-life-violence-situations-dataset"
RLVS_URL = "https://huggingface.co/datasets/khoipd/Violence/resolve/main/Real_Life_Violence_Dataset.zip"


# ---------- data ----------
def get_surv(root):
    d = f"{root}/surv"
    if not os.path.isdir(f"{d}/fight"): subprocess.run(["git", "clone", "-q", "--depth", "1", SURV_URL, d], check=True)
    group, cur = {}, None
    for line in open(f"{d}/videos.txt", encoding="utf-8", errors="ignore"):
        rng = re.match(r"\s*(nofi|fi)(\d+)\s*-\s*(?:nofi|fi)(\d+)\s*:\s*(.+)", line)
        one = re.match(r"\s*(nofi|fi)(\d+)\s*:", line)
        if "http" in line and not rng: cur = line.strip()
        elif rng:
            for i in range(int(rng[2]), int(rng[3]) + 1): group.setdefault(f"{rng[1]}{i:03d}", rng[4].strip())
        elif one and cur: group[f"{one[1]}{int(one[2]):03d}"] = cur
    out = []
    for folder, y in (("fight", 1), ("noFight", 0)):
        for p in sorted(glob.glob(f"{d}/{folder}/*.mp4")):
            k = os.path.splitext(os.path.basename(p))[0]
            out.append({"path": p, "y": y, "src": "surv", "group": group.get(k)})
    return out


def get_rlvs(root):
    d = None
    try:
        import kagglehub
        d = kagglehub.dataset_download(RLVS_KAGGLE); print("RLVS from Kaggle:", d, flush=True)
    except Exception as e:
        print("Kaggle not available (", type(e).__name__, "), using the Hugging Face copy", flush=True)
        d = f"{root}/rlvs"
        if not glob.glob(f"{d}/**/*.mp4", recursive=True):
            z = f"{root}/rlvs.zip"
            subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", z, RLVS_URL], check=True)
            zipfile.ZipFile(z).extractall(d); os.remove(z)
    seen, out = set(), []
    for p in sorted(glob.glob(f"{d}/**/*.*", recursive=True)):
        n = os.path.basename(p)
        if not n.lower().endswith((".mp4", ".avi")) or n in seen: continue       # the archive holds some folders twice
        seen.add(n); out.append({"path": p, "y": 0 if n.lower().startswith("nv") or "nonviolence" in p.lower() else 1, "src": "rlvs", "group": None})
    return out


def read_windows(job):
    """Up to n windows of 16 frames (as JPEG) spread over the clip, and a small picture code to find near-copies."""
    path, n = job; cv2.setNumThreads(1)
    v = cv2.VideoCapture(path); fps = v.get(cv2.CAP_PROP_FPS) or 25; fps = fps if 5 <= fps <= 120 else 25
    total = 0
    while total < fps * 8 and v.grab(): total += 1
    v.release()
    if total < 8: return None
    span = min(total, int(round(fps * SECONDS))); n = 1 if total < span * 1.3 else n
    want = [np.linspace(s, s + span - 1, FRAMES).round().astype(int) for s in np.linspace(0, total - span, n).astype(int)]
    need = {int(i) for w in want for i in w}; jpg = {}; tiny = []; last = None
    v = cv2.VideoCapture(path)
    for i in range(total):                       # only the frames that are used get converted and resized
        if not v.grab(): break
        if i not in need: continue
        ok, f = v.retrieve()
        if not ok: continue
        f = cv2.resize(f, (SIDE, SIDE), interpolation=cv2.INTER_AREA); last = jpg[i] = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 88])[1]
        tiny.append(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA).astype(np.float32))
    v.release()
    if len(jpg) < 8: return None
    g = np.mean(tiny, axis=0)
    return [[jpg.get(int(i), last) for i in w] for w in want], (g[:, 1:] > g[:, :-1]).flatten()


def group_copies(items, codes, limit=8):
    """Clips whose average picture is almost the same come from the same scene: give them one group."""
    par = list(range(len(items)))
    def find(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    C = np.array(codes)
    for i in range(len(items)):
        for j in np.nonzero((C[i + 1:] != C[i]).sum(1) <= limit)[0] + i + 1: par[find(j)] = find(i)
    for i, it in enumerate(items): it["group"] = f"rlvs-{find(i)}"


def split(items, seed=7):
    """About 25% of SURV and 15% of RLVS for test, 15% of each for validation. A whole source goes to one side.
    Of 400 random draws, the one with fight and normal clips closest to those shares is used."""
    rnd = random.Random(seed)
    for src, share in (("surv", {"test": .25, "val": .15}), ("rlvs", {"test": .15, "val": .15})):
        mine = [i for i in items if i["src"] == src]; count = {}
        for n, i in enumerate(mine):
            i["group"] = i["group"] or f"{src}-single-{n}"; count.setdefault(i["group"], [0, 0])[i["y"]] += 1
        total = [sum(c[y] for c in count.values()) for y in (0, 1)]; best = None
        for _ in range(400 if mine else 0):
            gs = sorted(count); rnd.shuffle(gs); where = {}; miss = 0
            for part, frac in share.items():
                have = [0, 0]; want = [frac * t for t in total]
                for g in gs:
                    if g not in where and all(have[y] + count[g][y] <= want[y] + 1 for y in (0, 1)):
                        where[g] = part; have = [have[y] + count[g][y] for y in (0, 1)]
                miss += sum(abs(have[y] - want[y]) for y in (0, 1))
            if best is None or miss < best[0]: best = (miss, where)
        for i in mine: i["part"] = best[1].get(i["group"], "train")


class Clips(Dataset):
    def __init__(self, items, train): self.items, self.train = items, train
    def __len__(self): return len(self.items)

    def __getitem__(self, k):
        it = self.items[k]; w = random.choice(it["wins"]) if self.train else it["wins"][len(it["wins"]) // 2]
        x = np.stack([cv2.imdecode(j, 1) for j in w])[..., ::-1]
        if self.train:
            s = random.uniform(.55, 1); a = random.uniform(.8, 1.25)
            h, wd = min(SIDE, int(SIDE * s * a)), min(SIDE, int(SIDE * s / a)); t, l = random.randint(0, SIDE - h), random.randint(0, SIDE - wd)
            x = x[:, t:t + h, l:l + wd]
            if random.random() < .5: x = x[:, :, ::-1]
            if random.random() < .15: x = np.repeat(x.mean(-1, keepdims=True), 3, -1)                     # night cameras are grey
            if random.random() < .3: x = np.stack([cv2.resize(f, (72, 72)) for f in x.astype(np.uint8)])    # far-away people are blurry
            x = np.clip(x * random.uniform(.6, 1.35) + random.uniform(-20, 20), 0, 255)
        x = np.stack([cv2.resize(f.astype(np.uint8), (CROP, CROP)) for f in x]).astype(np.float32) / 255
        return torch.from_numpy(((x - MEAN) / STD).astype(np.float32).transpose(3, 0, 1, 2)), it["y"]


# ---------- model ----------
def build(pretrained=True):
    from torchvision.models.video import S3D_Weights, s3d
    m = s3d(weights=S3D_Weights.KINETICS400_V1 if pretrained else None)
    m.classifier[1] = nn.Conv3d(1024, 2, kernel_size=1)
    return m


@torch.no_grad()
def scores(m, dl, dev):
    m.eval(); p, y = [], []
    for x, t in dl:
        with torch.autocast(dev, enabled=dev == "cuda"): o = m(x.to(dev))
        p += o.float().softmax(1)[:, 1].cpu().tolist(); y += t.tolist()
    return np.array(p), np.array(y)


def report(p, y, th):
    h = p >= th; tp, fp, fn, tn = (int(v) for v in ((h & (y == 1)).sum(), (h & (y == 0)).sum(), (~h & (y == 1)).sum(), (~h & (y == 0)).sum()))
    pos, neg = p[y == 1], p[y == 0]
    auc = float(np.mean((pos[:, None] > neg[None]) + .5 * (pos[:, None] == neg[None]))) if len(pos) and len(neg) else None
    r = lambda a, b: round(a / b, 4) if b else None
    return {"clips": len(y), "accuracy": r(tp + tn, len(y)), "precision": r(tp, tp + fp), "recall": r(tp, tp + fn),
            "false_alarm_rate": r(fp, fp + tn), "f1": r(2 * tp, 2 * tp + fp + fn), "auc": auc and round(auc, 4), "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data"); ap.add_argument("--out", default="out")
    ap.add_argument("--epochs", type=int, default=10); ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--smoke", action="store_true", help="a one-minute check of the code on a few clips, not a real model")
    a = ap.parse_args(); os.makedirs(a.data, exist_ok=True); os.makedirs(a.out, exist_ok=True)
    random.seed(7); np.random.seed(7); torch.manual_seed(7)
    dev = "cuda" if torch.cuda.is_available() else "cpu"; print("device", dev, torch.cuda.get_device_name() if dev == "cuda" else "", flush=True)
    items = get_surv(a.data) + ([] if a.smoke else get_rlvs(a.data))
    t0 = time.time()
    got = []
    with ProcessPoolExecutor(os.cpu_count()) as ex:
        for g in ex.map(read_windows, [(i["path"], 3) for i in items], chunksize=8):
            got.append(g)
            if len(got) % 200 == 0: print(f"  read {len(got)}/{len(items)} clips, {time.time() - t0:.0f} s", flush=True)
    codes = []; keep = []
    for i, g in zip(items, got):
        if g: i["wins"] = g[0]; keep.append(i); codes.append(g[1])
    items = keep; r = [n for n, i in enumerate(items) if i["src"] == "rlvs"]
    if r: group_copies([items[n] for n in r], [codes[n] for n in r])
    split(items)
    parts = {p: [i for i in items if i["part"] == p] for p in ("train", "val", "test")}
    for p, v in parts.items(): print(p, len(v), {s: [sum(i["src"] == s and i["y"] == y for i in v) for y in (0, 1)] for s in ("surv", "rlvs")}, flush=True)
    assert not {i["group"] for i in parts["test"]} & {i["group"] for i in parts["train"] + parts["val"]}, "a source is in both train and test"
    json.dump([{k: (os.path.basename(i["path"]) if k == "path" else i[k]) for k in ("path", "y", "src", "group", "part")} for i in items], open(f"{a.out}/split.json", "w"))
    print(f"read {len(items)} clips in {time.time() - t0:.0f} s", flush=True)
    if a.smoke: parts = {p: random.sample(v, min(8, len(v))) for p, v in parts.items()}; a.epochs, a.batch = 1, 4

    kw = dict(batch_size=a.batch, num_workers=0 if a.smoke else os.cpu_count(), pin_memory=dev == "cuda")
    tr = DataLoader(Clips(parts["train"], True), shuffle=True, drop_last=True, **kw); va = DataLoader(Clips(parts["val"], False), **kw)
    m = build(not a.smoke).to(dev); head = list(m.classifier.parameters()); ids = {id(p) for p in head}
    opt = torch.optim.AdamW([{"params": [p for p in m.parameters() if id(p) not in ids], "lr": 1e-4}, {"params": head, "lr": 1e-3}], weight_decay=1e-2)
    sch = torch.optim.lr_scheduler.OneCycleLR(opt, [1e-4, 1e-3], total_steps=max(1, a.epochs * len(tr)), pct_start=.15)
    n1 = np.mean([i["y"] for i in parts["train"]]); loss_f = nn.CrossEntropyLoss(torch.tensor([.5 / max(1 - n1, .01), .5 / max(n1, .01)], dtype=torch.float32).to(dev), label_smoothing=.05)
    sc = torch.amp.GradScaler(dev, enabled=dev == "cuda"); best, hist = None, []
    for ep in range(a.epochs):
        m.train(); t0 = time.time(); tot = 0
        for x, y in tr:
            opt.zero_grad(set_to_none=True)
            with torch.autocast(dev, enabled=dev == "cuda"): loss = loss_f(m(x.to(dev)), y.to(dev))
            sc.scale(loss).backward(); sc.step(opt); sc.update(); sch.step(); tot += loss.item()
        p, y = scores(m, va, dev); v = report(p, y, .5); hist.append({"epoch": ep + 1, "loss": round(tot / max(1, len(tr)), 4), **v})
        print(f"epoch {ep + 1}/{a.epochs} loss {hist[-1]['loss']} val acc {v['accuracy']} auc {v['auc']} ({time.time() - t0:.0f} s)", flush=True)
        if best is None or (v["auc"] or 0) > best[0]: best = (v["auc"] or 0, copy.deepcopy(m.state_dict()), p, y, ep + 1)
    m.load_state_dict(best[1]); p, y = best[2], best[3]
    # alarm level: the lowest one that keeps false alarms on validation clips at 5% or less
    th = next((float(t) for t in np.arange(.5, .96, .01) if np.mean(p[y == 0] >= t) <= .05), .95) if (y == 0).any() else .5
    res = {"best_epoch": best[4], "threshold": round(th, 2), "validation": report(p, y, th)}
    for s in ("surv", "rlvs"):
        v = [i for i in parts["test"] if i["src"] == s]
        if v: res[f"test_{s}"] = report(*scores(m, DataLoader(Clips(v, False), **kw), dev), th)
    res["history"] = hist; res["smoke"] = a.smoke; res["counts"] = {k: len(v) for k, v in parts.items()}
    torch.save({"arch": "s3d", "classes": ["normal", "fight"], "threshold": round(th, 2), "frames": FRAMES, "seconds": SECONDS, "size": CROP,
                "test": {k: v for k, v in res.items() if k.startswith("test")}, "state": {k: v.half().cpu() if v.is_floating_point() else v.cpu() for k, v in m.state_dict().items()}}, f"{a.out}/fight.pt")
    json.dump(res, open(f"{a.out}/metrics.json", "w"), indent=1)
    try: plots(res, a.out)
    except Exception as e: print("plots skipped:", e)
    print("RESULT", json.dumps({k: v for k, v in res.items() if k != "history"}), flush=True)


def plots(res, out):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    h = res["history"]; e = [x["epoch"] for x in h]; f, ax = plt.subplots(1, 2, figsize=(9, 3.4))
    ax[0].plot(e, [x["loss"] for x in h]); ax[0].set(title="Training loss", xlabel="epoch")
    ax[1].plot(e, [x["accuracy"] for x in h]); ax[1].set(title="Validation accuracy", xlabel="epoch"); f.tight_layout(); f.savefig(f"{out}/curve.png", dpi=150)
    ts = [k for k in res if k.startswith("test_")]; f, ax = plt.subplots(1, len(ts), figsize=(4 * len(ts), 3.6), squeeze=False)
    for a, k in zip(ax[0], ts):
        r = res[k]; M = [[r["tn"], r["fp"]], [r["fn"], r["tp"]]]; a.imshow(M, cmap="Blues")
        for i in range(2):
            for j in range(2): a.text(j, i, M[i][j], ha="center", va="center", fontsize=15, color="white" if M[i][j] > np.max(M) / 2 else "black")
        a.set(title={"test_surv": "CCTV test clips", "test_rlvs": "RLVS test clips"}[k], xticks=[0, 1], yticks=[0, 1], xticklabels=["normal", "fight"], yticklabels=["normal", "fight"], xlabel="model said", ylabel="truth")
    f.tight_layout(); f.savefig(f"{out}/confusion.png", dpi=150)


if __name__ == "__main__": main()
