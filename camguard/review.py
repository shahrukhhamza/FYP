"""Human in the loop: people's answers teach the next fight and weapon model.

1. Clips to learn from come from three places: alerts a person already decided, moments the AI was unsure about (saved
   only when the administrator turned that on), and events people report because the AI missed them.
2. A person says what each clip shows. About one clip in three is kept back as this site's own test and is never exported.
3. A newly trained fight model is compared with the running one on those kept clips. It can go live only when it is
   better there AND an administrator approves it. The old model is kept, so going back is one click."""
import csv, io, os, re, shutil, threading, time, zipfile
import cv2
import numpy as np

ANSWERS = {"fight": "A fight", "weapon": "A weapon", "normal": "Normal activity", "other": "Something else real", "unclear": "Can't tell"}
TEST_EVERY, MIN_TEST = 3, 5                  # every third answer is kept for testing; a model test needs 5 fights and 5 normal clips
SAME_S = 600                                 # clips from one camera within ten minutes look alike: they stay on the same side
UNSURE_GAP_S, UNSURE_MAX = 600, 100          # per camera and detector; and waiting in total


def detector(inc):
    """Which detector raised an alert."""
    if inc.get("rule"): return inc["rule"]
    if inc["kind"] == "robbery": return "weapon" if any(e.get("kind") == "weapon" for e in inc.get("evidence", [])) else "robbery"
    return inc["kind"]


def verdict(inc):
    """What the person said about an alert: True real, False normal, None not decided. Drills never count."""
    if inc.get("drill") or inc["kind"] == "drill": return None
    v = (inc.get("response") or {}).get("verdict")
    if v:
        if "drill" in str(v.get("reason", "")).lower(): return None
        return bool(v["real"])
    return True if inc["status"] in ("confirmed", "escalating") and inc.get("by") else False if inc["status"] == "rejected" else None


def scorecard(incidents):
    """Per detector: how many of its alerts people called real and normal on this site."""
    out = {}
    for i in incidents:
        v = verdict(i)
        if v is None or i["kind"] == "duress" or i.get("reported_by"): continue
        r = out.setdefault(detector(i), {"real": 0, "normal": 0}); r["real" if v else "normal"] += 1
    return out


class Reviews:
    def __init__(self, load, save, folder, clips):
        self.lock = threading.RLock(); self.items = load(); self.save_to, self.dir, self.clips = save, folder, clips; os.makedirs(folder, exist_ok=True)
        for k, it in list(self.items.items()):                                   # the app stopped while these were being written
            if not it["ready"]:
                if self.files(k, True): it["ready"] = True
                else: del self.items[k]

    def save(self): self.save_to(self.items)

    # ---------- clips ----------
    def files(self, key, blurred=False):
        """The pictures of one clip, in order. Alerts keep theirs with the alert."""
        d = f"{self.clips}/{key[1:]}" if key[0] == "a" else f"{self.dir}/{key}"
        if not os.path.isdir(d): return []
        return [f"{d}/{f}" for f in sorted(os.listdir(d)) if re.fullmatch((r"b" if blurred else r"") + r"\d+\.jpg", f)]

    def add(self, src, det, cam, cam_name, frames, ai="", score=None, answer=None, by="", note="", blur=None, wait=True):
        """frames: [(time, jpeg bytes)]. Returns the new item. wait=False: the pictures are written in the background, because hiding faces takes a while."""
        with self.lock:
            n = max([int(k[1:]) for k in self.items if k[0] != "a"] or [0]) + 1; key = src[0] + str(n); t = time.time()
            it = {"key": key, "src": src, "det": det, "cam": cam, "cam_name": cam_name, "t": t, "ai": ai, "score": score, "frames": len(frames),
                  "times": [round(x - frames[-1][0], 2) for x, _ in frames], "answer": None, "note": note[:300], "ready": False}
            self.items[key] = it
            if answer: self.answer(key, answer, by)
            else: self.save()
        if wait: self.write(it, frames, blur)
        else: threading.Thread(target=self.write, args=(it, frames, blur), daemon=True).start()
        return it

    def write(self, it, frames, blur):
        d = f"{self.dir}/{it['key']}"; os.makedirs(d, exist_ok=True)
        for i, (_, jpg) in enumerate(frames):
            with open(f"{d}/{i:03d}.jpg", "wb") as f: f.write(jpg)
            img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            cv2.imwrite(f"{d}/b{i:03d}.jpg", blur(img) if blur else img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        with self.lock:
            if it["key"] in self.items: it["ready"] = True; self.save()
            else: shutil.rmtree(d, ignore_errors=True)                       # deleted while it was being written

    def room_for(self, det, cam):
        """May another unsure moment be saved? Not too often per camera, and not more than people can check."""
        with self.lock:
            u = [i for i in self.items.values() if i["src"] == "unsure"]
            return sum(i["answer"] is None for i in u) < UNSURE_MAX and not any(i["cam"] == cam and i["det"] == det and time.time() - i["t"] < UNSURE_GAP_S for i in u)

    def sync(self, incidents):
        """Fight and weapon alerts that a person decided become examples by themselves."""
        with self.lock:
            new = False
            for i in incidents:
                key = f"a{i['id']}"; v = verdict(i); det = detector(i)
                if v is None or key in self.items or det not in ("fight", "weapon") or not i.get("clip") or i.get("reported_by"): continue
                self.items[key] = {"key": key, "src": "alert", "det": det, "cam": i["cam"], "cam_name": i.get("cam_name", i["cam"]), "t": i["t"], "ai": i["title"], "score": None,
                                   "frames": i["clip"], "answer": None, "note": "", "ready": True}
                self.answer(key, det if v else "normal", i.get("by", "")); new = True
            return new

    # ---------- answers ----------
    def side(self, it):
        """Test or training. Decided once and never changed: a clip that was trained on can not become a test."""
        if it["answer"] == "weapon": return "train"                      # there is no site test for the weapon model
        near = [o for o in self.items.values() if o is not it and o.get("part") and o["cam"] == it["cam"] and abs(o["t"] - it["t"]) < SAME_S]
        if near: return near[0]["part"]
        n = sum(o.get("part") is not None and o["answer"] == it["answer"] for o in self.items.values() if o is not it)
        return "test" if n % TEST_EVERY == TEST_EVERY - 1 else "train"

    def answer(self, key, answer, by):
        with self.lock:
            it = self.items.get(key)
            if not it or answer not in ANSWERS: return None
            it.update(answer=answer, by=by, answered=time.time())
            if not it.get("part") and answer in ("fight", "weapon", "normal"): it["part"] = self.side(it)
            self.save(); return it

    def remove(self, key):
        with self.lock:
            it = self.items.get(key)
            if not it or it["src"] == "alert": return False
            del self.items[key]; shutil.rmtree(f"{self.dir}/{key}", ignore_errors=True); self.save(); return True

    def clean(self, days):
        """The site's own limit for old videos also counts here. The answers stay, the pictures go."""
        if not days or days < 1: return 0
        n = 0; cut = time.time() - days * 86400
        with self.lock:
            for k, it in list(self.items.items()):
                d = f"{self.dir}/{k}"
                if k[0] != "a" and it["t"] < cut and os.path.isdir(d):
                    shutil.rmtree(d, ignore_errors=True); n += 1
                    if it["answer"] is None: del self.items[k]
            if n: self.save()
        return n

    def waiting(self):
        """Unanswered clips, the ones the AI was least sure about first."""
        with self.lock: return sorted((i for i in self.items.values() if i["answer"] is None and i["ready"]), key=lambda i: (abs((i["score"] if i["score"] is not None else 1) - .5), -i["t"]))

    def usable(self, part, answers):
        with self.lock: got = [i for i in self.items.values() if i.get("part") == part and i["answer"] in answers and i["ready"]]
        return [i for i in got if self.files(i["key"])]

    def counts(self):
        c = {p: {a: len(self.usable(p, (a,))) for a in ("fight", "weapon", "normal")} for p in ("train", "test")}
        with self.lock: return c | {"waiting": sum(i["answer"] is None and i["ready"] for i in self.items.values()), "answered": sum(i["answer"] is not None for i in self.items.values())}

    # ---------- training data ----------
    def export(self, path):
        """A zip for training/train_fight_v2.py --site and training/train_weapon.py --site. Test clips are left out on purpose."""
        items = self.usable("train", ("fight", "weapon", "normal")); tmp = path + ".mp4"; rows = io.StringIO(); w = csv.writer(rows); w.writerow(["clip", "label", "camera", "time", "source"])
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
            for it in items:
                pics = [cv2.imread(p) for p in self.files(it["key"])]; pics = [p for p in pics if p is not None]
                if len(pics) < 6: continue
                if it["answer"] != "weapon":
                    h, wd = pics[0].shape[:2]; v = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), rate(it, len(pics)), (wd, h))
                    for p in pics: v.write(p if p.shape[:2] == (h, wd) else cv2.resize(p, (wd, h)))
                    v.release(); z.write(tmp, f"clips/{it['key']}.mp4")
                    w.writerow([f"{it['key']}.mp4", it["answer"], it["cam"], time.strftime("%Y-%m-%d %H:%M", time.localtime(it["t"])), it["src"]])
                if it["answer"] == "weapon" or it["det"] == "weapon":            # false weapon alarms need no boxes; real weapons do
                    for n in sorted({len(pics) // 4, len(pics) // 2, 3 * len(pics) // 4}):
                        z.writestr(f"{'weapon_needs_boxes' if it['answer'] == 'weapon' else 'weapon_none'}/{it['key']}_{n}.jpg", cv2.imencode(".jpg", pics[n], [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes())
            z.writestr("labels.csv", rows.getvalue()); z.writestr("READ_ME.txt", READ_ME)
        if os.path.exists(tmp): os.remove(tmp)
        with self.lock:
            for it in items: it["exported"] = time.time()
            self.save()
        return len(items)


READ_ME = """CamGuard training data from this site. It shows people's faces: keep it private and delete it after training.

clips/ and labels.csv    fight and normal clips.     python training/train_fight_v2.py --site THIS_FOLDER --data data_fight --out out_fight
weapon_none/             false weapon alarms.        python training/train_weapon.py --site THIS_FOLDER --data data_weapon --out out_weapon
weapon_needs_boxes/      real weapons. Draw a box around each one first (for example in CVAT or Label Studio) and add them to the weapon data.

Clips kept back for testing are not in here. Upload the new fight.pt on the Review page: it is compared with the
running model on those clips, and it can only go live when it is better and an administrator approves it.
"""


def rate(it, n):
    """Pictures a second. Alerts are saved at five a second."""
    t = it.get("times") or []
    return max(1.0, min(15.0, (n - 1) / (t[-1] - t[0]))) if len(t) > 1 and t[-1] > t[0] else 5.0


# ---------- comparing models ----------
def clip_alarm(model, pics, fps):
    """The same rule as on a live camera: two seconds at a time, once a second, two of three must agree."""
    n = max(2, int(round(model.seconds * fps)) + 1); step = max(1, int(round(fps))); votes = []
    small = [cv2.resize(p, (model.size, model.size), interpolation=cv2.INTER_AREA) for p in pics]
    for s in range(0, max(1, len(small) - n + 1), step):
        votes.append(model.score(small[s:s + n]) >= model.level)
        if sum(votes[-3:]) >= 2: return True
    return False


def judge(models, items, reviews, tick=None):
    """Every model on the same kept-back clips. models: {name: FightModel}."""
    out = {m: {"tp": 0, "fn": 0, "fp": 0, "tn": 0} for m in models}
    for k, it in enumerate(items):
        pics = [p for p in (cv2.imread(f) for f in reviews.files(it["key"])) if p is not None]
        for name, m in models.items():
            hit = len(pics) >= 6 and clip_alarm(m, pics, rate(it, len(pics))); real = it["answer"] == "fight"
            out[name]["tp" if hit and real else "fn" if real else "fp" if hit else "tn"] += 1
        if tick: tick((k + 1) / len(items))
    return out


def better(new, old):
    """Finds at least as many fights with no more false alarms, and improves one of the two."""
    return new["tp"] >= old["tp"] and new["fp"] <= old["fp"] and (new["tp"] > old["tp"] or new["fp"] < old["fp"])


class ModelGate:
    """Upload, compare, approve, go back. Nothing here changes the running model without approve()."""
    def __init__(self, live, folder, reviews, make, load, save):
        """live: the running FightModel. make(path): loads another one without touching it."""
        self.live, self.dir, self.reviews, self.make, self.save_to = live, folder, reviews, make, save
        self.lock = threading.Lock(); self.log = load(); os.makedirs(folder, exist_ok=True); self.test = None
        if os.path.exists(self.at("candidate")): os.remove(self.at("candidate"))          # an untested upload from before a restart

    def at(self, n): return f"{self.dir}/{n}.pt"

    def state(self):
        t = self.reviews.counts()["test"]
        return {"loaded": self.live.net is not None, "custom": os.path.exists(self.at("fight")), "can_go_back": os.path.exists(self.at("previous")) or os.path.exists(self.at("fight")),
                "test": self.test, "log": self.log[-10:][::-1], "need": MIN_TEST, "have": {"fight": t["fight"], "normal": t["normal"]}}

    def upload(self, data, by):
        if self.test and self.test["state"] == "testing": return "A test is already running"
        p = self.at("candidate")
        with open(p, "wb") as f: f.write(data)
        m = self.make(p)
        if m.net is None: os.remove(p); return "This is not a CamGuard fight model (fight.pt from training)"
        items = self.reviews.usable("test", ("fight", "normal")); f = sum(i["answer"] == "fight" for i in items); n = len(items) - f
        if f < MIN_TEST or n < MIN_TEST:
            os.remove(p); return f"Not enough test clips yet: {f} of {MIN_TEST} fights and {n} of {MIN_TEST} normal clips. Check more clips first."
        self.test = {"state": "testing", "progress": 0, "by": by, "t": time.time(), "fights": f, "normals": n}
        threading.Thread(target=self.run, args=(m, items), daemon=True).start()

    def run(self, m, items):
        t = self.test
        try:
            r = judge({"new": m, "old": self.live} if self.live.net is not None else {"new": m}, items, self.reviews, lambda x: t.update(progress=x))
            r.setdefault("old", {"tp": 0, "fn": t["fights"], "fp": 0, "tn": t["normals"]})
            t.update(r, better=better(r["new"], r["old"]), state="done")
        except Exception as e: t.update(state="failed", error=type(e).__name__)

    def note(self, what, by, **x): self.log.append({"t": time.time(), "what": what, "by": by, **x}); self.save_to(self.log)

    def approve(self, by):
        with self.lock:
            t = self.test
            if not t or t["state"] != "done" or not os.path.exists(self.at("candidate")): return "Upload and test a model first"
            if not t["better"]: return "This model is not better than the running one, so it cannot go live"
            if os.path.exists(self.at("fight")): os.replace(self.at("fight"), self.at("previous"))
            os.replace(self.at("candidate"), self.at("fight"))
            if not self.live.swap(self.at("fight")):
                os.remove(self.at("fight"))
                if os.path.exists(self.at("previous")): os.replace(self.at("previous"), self.at("fight"))
                return "The new model could not be loaded. The old one is still running."
            self.note("New fight model went live", by, new=t["new"], old=t["old"]); self.test = None

    def back(self, by):
        with self.lock:
            if not os.path.exists(self.at("fight")): return "The original model is already running"
            os.remove(self.at("fight"))
            if os.path.exists(self.at("previous")): os.replace(self.at("previous"), self.at("fight"))
            self.live.swap(self.at("fight") if os.path.exists(self.at("fight")) else None)
            self.note("Went back to the model before", by); self.test = None
