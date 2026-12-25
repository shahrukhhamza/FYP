#!/usr/bin/env python3
"""Train CamGuard's weapon model (weights/weapon.pt): gun, knife, and "object" for harmless things that look like one.

The old model knew only guns and knives, so a phone or a wallet had no other name to go to. It also learned our toy gun
from one shop on one day, and then missed the same gun in clips filmed later. This version adds much more variety, teaches
the look-alikes as their own class, and keeps every shop clip out of training so the shop is an honest test.

Data (all downloaded by this script, no key needed):
  sohas   OD-WeaponDetection, University of Granada, CC BY-SA 4.0: guns, knives, phones, wallets, cards, notes in hands
  cctv    US real-time gun detection in CCTV, University of Seville, CC BY-NC 4.0: real CCTV of a mock attack, 3 cameras
  oi      Open Images V6, CC BY 4.0 labels: guns, knives and look-alike objects
  coco    COCO 2017: people with phones, remotes and bottles, and pictures with nothing to report
  kag1    Guns and Knives Detection in CCTV Videos (Kaggle, kruthisb999)
  kag2    Gun Detection (Kaggle, ugorjiir)
  haris   HARIS Weapon Detection Dataset, Imam Abdulrahman Bin Faisal University (Zenodo 24046984), CC BY-SA 4.0

Honest numbers: tests are the official sohas test pictures, one whole CCTV camera (Cam5) that is never trained on, and our
own shop clips (tools: test_weapon.py). Training pictures that are near-copies of a test picture are removed.

Usage:  python train_weapon.py --out out_weapon [--model yolo26s.pt] [--epochs 80] [--imgsz 640] [--smoke]"""
import argparse, collections, csv, glob, json, os, random, shutil, subprocess, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
import cv2
import numpy as np

NAMES = ["gun", "knife", "object"]
WORD = {"pistol": 0, "gun": 0, "handgun": 0, "rifle": 0, "short_rifle": 0, "short rifle": 0, "shotgun": 0, "knife": 1, "smartphone": 2, "monedero": 2, "billete": 2, "tarjeta": 2}
SOHAS = "https://github.com/ari-dasci/OD-WeaponDetection"
CCTV = "https://huggingface.co/datasets/jsalazar/US-Real-time-gun-detection-in-CCTV-An-open-problem-dataset/resolve/main/weapons_images_2fps.zip"
OI = "https://storage.googleapis.com/openimages"
OI_CLASS = {"/m/0gxl3": 0, "/m/06c54": 0, "/m/06nrc": 0, "/m/04ctx": 1, "/m/058qzx": 1, "/m/02gzp": 1,
            "/m/050k8": 2, "/m/0qjjc": 2, "/m/01d380": 2, "/m/01kb5b": 2, "/m/03wvsk": 2, "/m/01bms0": 2, "/m/01j5ks": 2, "/m/03l9g": 2, "/m/025fsf": 2, "/m/0lt4_": 2, "/m/01lsmm": 2}
OI_MAX = {0: 6000, 1: 2500, 2: 3500}
COCO_IMG = "https://s3.amazonaws.com/images.cocodataset.org/train2017"
COCO_LAB = "https://github.com/ultralytics/assets/releases/download/v0.0.0/coco2017labels.zip"
COCO_MAP = {43: 1, 67: 2, 65: 2, 39: 2, 76: 2, 78: 2}                    # knife; phone, remote, bottle, scissors, hair dryer


def get(url, dst):
    if not os.path.exists(dst): subprocess.run(["curl", "-fsSL", "--retry", "4", "-o", dst + ".part", url], check=True); os.replace(dst + ".part", dst)
    return dst


def grab(jobs):
    def one(j):
        try:
            if not os.path.exists(j[1]): urllib.request.urlretrieve(*j)
            return True
        except Exception: return False
    with ThreadPoolExecutor(32) as ex: return list(ex.map(one, jobs))


def voc(xml):
    """(class, x, y, w, h) in 0..1 units; unknown names are skipped."""
    r = ET.parse(xml).getroot(); out = []; s = r.find("size"); W, H = float(s.find("width").text or 0), float(s.find("height").text or 0)
    if not W or not H: return None
    for o in r.iter("object"):
        c = WORD.get(o.find("name").text.strip().lower()); b = o.find("bndbox")
        if c is None: continue
        x0, y0, x1, y1 = (float(b.find(k).text) for k in ("xmin", "ymin", "xmax", "ymax"))
        x0, x1, y0, y1 = max(0, x0 / W), min(1, x1 / W), max(0, y0 / H), min(1, y1 / H)
        if x1 > x0 and y1 > y0: out.append((c, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0))
    return out


def sohas(root, smoke):
    d = f"{root}/sohas"
    if not os.path.isdir(d): subprocess.run(["git", "clone", "-q", "--depth", "1", SOHAS, d], check=True)
    out = []; w = f"{d}/Weapons and similar handled objects/Sohas_weapon-Detection"
    for img, xml, part in ((f"{w}/images_test", f"{w}/annotations_test/xmls", "test_sohas"), (f"{w}/images", f"{w}/annotations/xmls", "train"),
                           (f"{d}/Pistol detection/Weapons", f"{d}/Pistol detection/xmls", "train"), (f"{d}/Knife_detection/Images", f"{d}/Knife_detection/annotations", "train")):
        for p in sorted(glob.glob(glob.escape(img) + "/*"))[:40 if smoke else None]:
            x = f"{xml}/{os.path.splitext(os.path.basename(p))[0]}.xml"
            if os.path.exists(x) and (b := voc(x)): out.append((p, b, part, "sohas"))
    return out


def cctv(root, smoke):
    d = f"{root}/cctv"
    if not os.path.isdir(d): zipfile.ZipFile(get(CCTV, f"{root}/cctv.zip")).extractall(d)
    out = []
    for x in sorted(glob.glob(f"{d}/**/*.xml", recursive=True)):
        p = next((q for e in (".jpg", ".png", ".jpeg") if os.path.exists(q := x[:-4] + e)), None)
        if p and (b := voc(x)) is not None: out.append((p, b, "test_cctv" if "Cam5" in os.path.basename(p) else "train", "cctv"))
    # frames are half a second apart, so empty ones are nearly the same picture: every sixth is enough for training
    full, empty = [o for o in out if o[1] or o[2] != "train"], [o for o in out if not o[1] and o[2] == "train"]
    return full + empty[::6]


def openimages(root, smoke):
    d = f"{root}/oi"; os.makedirs(d, exist_ok=True); boxes = collections.defaultdict(list); have = collections.defaultdict(set)
    want = tuple(OI_CLASS)
    for f in (("validation-annotations-bbox.csv", "validation", "v5"),) + (() if smoke else (("oidv6-train-annotations-bbox.csv", "train", "v6"),)):
        for line in open(get(f"{OI}/{f[2]}/{f[0]}", f"{root}/{f[0]}")):
            r = line.split(",")
            if r[2] in want and r[10] == "0" and r[11] == "0":              # no groups, no drawings
                c = OI_CLASS[r[2]]; x0, x1, y0, y1 = map(float, r[4:8]); boxes[(f[1], r[0])].append((c, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0)); have[c].add((f[1], r[0]))
    rnd = random.Random(1); pick = set()
    for c, n in OI_MAX.items(): s = sorted(have[c]); rnd.shuffle(s); pick |= set(s[:20 if smoke else n])
    pick = sorted(pick); path = lambda k: f"{d}/{k[1]}.jpg"
    ok = grab([(f"https://open-images-dataset.s3.amazonaws.com/{s}/{i}.jpg", path((s, i))) for s, i in pick])
    return [(path(k), boxes[k], "train", "oi") for k, g in zip(pick, ok) if g]


def coco(root, smoke):
    z = zipfile.ZipFile(get(COCO_LAB, f"{root}/coco_labels.zip")); d = f"{root}/coco"; os.makedirs(d, exist_ok=True); rnd = random.Random(2)
    L = [n for n in z.namelist() if "/labels/train2017/" in n and n.endswith(".txt")]; rnd.shuffle(L); num = collections.Counter(); sel = []
    cap = {"phone": 2500, "knife": 1500, "small": 1500, "people": 3000}
    if smoke: cap = {k: 8 for k in cap}; L = L[:4000]
    for n in L:
        rows = [l.split() for l in z.read(n).decode().splitlines()]; ids = {int(r[0]) for r in rows}
        k = "phone" if 0 in ids and 67 in ids else "knife" if 43 in ids else "small" if 0 in ids and ids & {65, 76, 78, 39} else "people" if 0 in ids else None
        if k is None or num[k] >= cap[k]: continue
        num[k] += 1; b = []
        for r in rows:
            if int(r[0]) not in COCO_MAP: continue
            v = list(map(float, r[1:])); xs, ys = (v[0::2], v[1::2]) if len(v) > 4 else ((v[0] - v[2] / 2, v[0] + v[2] / 2), (v[1] - v[3] / 2, v[1] + v[3] / 2))
            b.append((COCO_MAP[int(r[0])], (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)))
        i = os.path.splitext(os.path.basename(n))[0]; sel.append((f"{COCO_IMG}/{i}.jpg", f"{d}/{i}.jpg", b))
    ok = grab([s[:2] for s in sel]); print("coco", dict(num))
    return [(s[1], s[2], "train", "coco") for s, g in zip(sel, ok) if g]


def kaggle(root, smoke):
    import kagglehub
    out = []; d = kagglehub.dataset_download("kruthisb999/guns-and-knifes-detection-in-cctv-videos") + "/combined_gunsnknifes"
    def rd(t, m):
        r = [l.split() for l in open(t)] if os.path.exists(t) else []
        return [(m[int(x[0])], *map(float, x[1:5])) for x in r if len(x) >= 5 and int(x[0]) in m]
    for s in ("train", "val", "test"):
        for p in sorted(glob.glob(f"{d}/{s}/images/*")): out.append((p, rd(f"{d}/{s}/labels/{os.path.splitext(os.path.basename(p))[0]}.txt", {0: 0, 1: 1}), "test_kag1" if s == "test" else "train", "kag1"))
    d = kagglehub.dataset_download("ugorjiir/gun-detection"); c = glob.glob(f"{d}/**/classes.txt", recursive=True)[0]
    m = {i: 0 for i, n in enumerate(l.strip().lower() for l in open(c)) if "gun" in n}
    for p in sorted(glob.glob(f"{d}/**/*.*", recursive=True)):
        t = os.path.splitext(p)[0] + ".txt"
        if p.lower().endswith((".jpg", ".jpeg", ".png")) and os.path.exists(t): out.append((p, rd(t, m), "train", "kag2"))
    return out


def haris(root, smoke):
    d = f"{root}/haris"
    if not os.path.isdir(d): zipfile.ZipFile(get("https://zenodo.org/api/records/24046984/files/haris-weapon-dataset.zip/content", f"{root}/haris.zip")).extractall(d)
    out = []
    for p in sorted(glob.glob(f"{d}/**/images/**/*.*", recursive=True)):
        t = os.path.splitext(p.replace("/images/", "/labels/"))[0] + ".txt"
        if not p.lower().endswith((".jpg", ".jpeg", ".png")) or not os.path.exists(t): continue
        b = [(int(x[0]), *box(x[1:])) for x in (l.split() for l in open(t)) if len(x) >= 5 and x[0] in "01"]; out.append((p, b, "train", "haris"))
    return out


def site(d):
    """False weapon alarms from CamGuard's Review page: pictures without a weapon."""
    return [(p, [], "train", "site") for p in sorted(glob.glob(f"{d}/weapon_none/*.jpg"))]


def box(v):
    """YOLO box, or a polygon turned into its box."""
    v = list(map(float, v))
    if len(v) == 4: return v
    x, y = v[0::2], v[1::2]; return (min(x) + max(x)) / 2, (min(y) + max(y)) / 2, max(x) - min(x), max(y) - min(y)


def code(p):
    f = cv2.imread(p, cv2.IMREAD_REDUCED_GRAYSCALE_4)
    if f is None: return None
    f = cv2.resize(f, (17, 16), interpolation=cv2.INTER_AREA); return np.packbits(f[:, 1:] > f[:, :-1])


def build(a):
    items = []
    for fn in (sohas, openimages, coco) + (() if a.smoke else (cctv, kaggle, haris)):
        try: got = fn(a.data, a.smoke); items += got; print(fn.__name__, len(got), flush=True)
        except Exception as e: print("!! SKIPPED", fn.__name__, type(e).__name__, e, flush=True)
    if a.site: got = site(a.site); items += got; print("site", len(got), flush=True)
    with ThreadPoolExecutor(8) as ex: codes = list(ex.map(code, [i[0] for i in items]))
    keep = [(i, c) for i, c in zip(items, codes) if c is not None]
    T = np.array([c for i, c in keep if i[2] != "train"]); POP = np.array([bin(i).count("1") for i in range(256)], np.uint8); seen = set(); out = []; copies = 0
    for i, c in keep:
        if i[2] == "train":
            if c.tobytes() in seen: continue
            seen.add(c.tobytes())
            if len(T) and POP[T ^ c].sum(1).min() <= 14: copies += 1; continue          # of 256: practically the same picture as a test picture
        out.append(i)
    print(f"removed {copies} training pictures that copy a test picture", flush=True)
    root = os.path.abspath(f"{a.data}/yolo"); shutil.rmtree(root, ignore_errors=True); rnd = random.Random(3); stat = collections.Counter()
    for n, (p, b, part, src) in enumerate(out):
        if part == "train" and rnd.random() < .05: part = "val"
        for k in ("images", "labels"): os.makedirs(f"{root}/{part}/{k}", exist_ok=True)
        for k in range(4 if part == "train" and src == "cctv" else 1):         # real CCTV is what our cameras see, but only 2% of the pictures
            os.symlink(os.path.abspath(p), f"{root}/{part}/images/{src}_{n}_{k}.jpg")
            open(f"{root}/{part}/labels/{src}_{n}_{k}.txt", "w").write("\n".join("%d %.5f %.5f %.5f %.5f" % t for t in b))
        stat[f"{part}/{src}"] += 1
        for t in b: stat[f"{part}/{NAMES[t[0]]}"] += 1
    print(json.dumps(stat, indent=1, sort_keys=True), flush=True); ys = {}
    for t in [d for d in sorted(os.listdir(root)) if d.startswith("test_")] + ["val"]:
        ys[t] = f"{root}/{t}.yaml"; json.dump({"path": root, "train": "train/images", "val": f"{t}/images", "names": dict(enumerate(NAMES))}, open(ys[t], "w"))   # JSON is valid YAML
    return ys, stat


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data_weapon"); ap.add_argument("--out", default="out_weapon"); ap.add_argument("--model", default="yolo26s.pt")
    ap.add_argument("--epochs", type=int, default=80); ap.add_argument("--imgsz", type=int, default=640); ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-4); ap.add_argument("--resume", action="store_true"); ap.add_argument("--hours", type=float); ap.add_argument("--smoke", action="store_true"); ap.add_argument("--site", help="unpacked training export of CamGuard's Review page"); a = ap.parse_args()
    os.makedirs(a.data, exist_ok=True); os.makedirs(a.out, exist_ok=True); a.out = os.path.abspath(a.out)
    from ultralytics import YOLO
    ys, stat = build(a)
    last = f"{a.out}/run/weights/last.pt"
    if a.resume and os.path.exists(last): YOLO(last).train(resume=True)
    else:
        # Measured (diagnose_weapon.py, 6,000 pictures, start 0.50 mAP50): AdamW 5e-4 with strong colour change and rotation 0.28,
        # 5e-4 with the standard changes 0.38, 1e-4 with strong changes 0.55, 1e-4 with the standard changes 0.62.
        YOLO(a.model).train(optimizer="AdamW", lr0=a.lr, warmup_epochs=1, warmup_bias_lr=0, data=ys["val"], epochs=1 if a.smoke else a.epochs, imgsz=160 if a.smoke else a.imgsz, batch=4 if a.smoke else a.batch,
                            project=a.out, name="run", exist_ok=True, close_mosaic=3, cos_lr=True, patience=20, seed=0, time=a.hours, save_period=5, plots=False)
    best = YOLO(f"{a.out}/run/weights/best.pt"); res = {"counts": dict(stat)}
    for t, y in ys.items():
        m = best.val(data=y, imgsz=a.imgsz, plots=False, verbose=False)
        res[t] = {"mAP50": round(float(m.box.map50), 4), **{best.names[int(c)]: {"P": round(float(m.box.p[i]), 3), "R": round(float(m.box.r[i]), 3), "mAP50": round(float(m.box.ap50[i]), 3)} for i, c in enumerate(m.box.ap_class_index)}}
    json.dump(res, open(f"{a.out}/weapon_metrics.json", "w"), indent=1); shutil.copy(f"{a.out}/run/weights/best.pt", f"{a.out}/weapon.pt")
    print("RESULT", json.dumps({k: v for k, v in res.items() if k != "counts"}))


if __name__ == "__main__": main()
