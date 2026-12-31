"""CamGuard AI LIVE: AI camera watch for control rooms, Safe City centres and hostels.
Real camera / video input, real detectors, a person confirms before anyone is called, tamper-evident evidence.
Run:  python3 -m pip install -r requirements.txt   then   python3 app.py   and open http://localhost:8000
A camera source can be: 0 (webcam), an rtsp:// or http:// stream URL, or a video file (uploaded or a path)."""
import asyncio, base64, hashlib, itertools, json, os, re, shutil, threading, time, uuid
from collections import deque
import cv2, httpx, numpy as np
from fastapi.concurrency import run_in_threadpool
from fastapi import FastAPI, File, UploadFile, Form, Depends, Request, Response, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from camguard import verify as vmod
from camguard.detector import CameraMonitor, W, H
from camguard.authenticity import AuthenticityMonitor
from camguard.verify import Verifier, order_incidents
from camguard.vault import Vault, verify_files, expired_ids
from camguard.weapon import WeaponPlugin
from camguard.auth import Auth, ROLES, SESSION_HOURS, password_problems
from camguard.staffwatch import DeskWatch, ShiftLog, LABEL as DESK_LABEL
from camguard.activity import SceneWatch, far_people
from camguard.stay import look
from camguard.clip import Clip, fit
from camguard.posture import hands_up
from camguard.litter import LitterWatch, left_objects
from camguard.fall import FallWatch
from camguard import upkeep
from camguard.telegram import API as TG_API, GuardBot
from camguard.fight import FightModel, FightWatch, camera_level
from camguard.review import ANSWERS, ModelGate, Reviews, scorecard, verdict
from camguard import store
from camguard import playbook as pbmod, escalation as escmod, cases as casemod, simulator, vision, response as resp

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR") or f"{BASE}/data"; UP = f"{DATA}/uploads"; SNAP = f"{DATA}/snaps"; CLIPS = f"{DATA}/clips"
for d in (UP, SNAP, CLIPS): os.makedirs(d, exist_ok=True)
SET_PATH = f"{DATA}/settings.json"
app = FastAPI(title="CamGuard AI")


@app.middleware("http")
async def guard_rails(request: Request, call_next):
    """Every request: refuse changes sent by another website, keep a busy session alive, add the basic safety headers."""
    if request.method in ("POST", "DELETE", "PUT"):
        o = request.headers.get("origin"); hosts = (request.headers.get("host"), request.headers.get("x-forwarded-host"))
        if o and o != "null" and o.split("://")[-1] not in hosts: return JSONResponse({"error": "This request came from another website"}, 403)
    try: r = await call_next(request)
    except Exception as e:
        import traceback; traceback.print_exc()
        return JSONResponse({"error": "Something went wrong inside CamGuard. Try again."}, 500)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN", "Referrer-Policy": "same-origin"})
    u = getattr(request.state, "user", None)
    if u and u["expires"] - time.time() < (SESSION_HOURS - 1) * 3600 and "set-cookie" not in r.headers:      # renewed about once an hour: a night shift is not signed out
        start_session(r, u, request)
    return r


async def jbody(request):
    try: j = await request.json()
    except Exception: j = None
    if not isinstance(j, dict): raise HTTPException(400, "That request could not be read")
    return j


@app.exception_handler(HTTPException)
async def plain_error(request, e): return JSONResponse({"error": e.detail, "detail": e.detail}, e.status_code)


@app.exception_handler(ValueError)
@app.exception_handler(TypeError)
@app.exception_handler(AttributeError)
async def bad_value(request, e):
    import traceback; traceback.print_exception(e)
    return JSONResponse({"error": "One of the values is not valid"}, 400)

app.mount("/static", StaticFiles(directory=f"{BASE}/static"), name="static")
store.init()
vault = Vault(f"{DATA}/vault.jsonl")
auth = Auth(DATA)
verifier = Verifier()
weapon = WeaponPlugin()
cams, events = {}, deque(maxlen=300)
ANALYSE_FPS = 5.0
SITE_MODEL = f"{DATA}/models/fight.pt"          # a model this site approved on the Review page; without it the one that ships with CamGuard runs
fight_model = FightModel(SITE_MODEL if os.path.exists(SITE_MODEL) else None)
if fight_model.net is None: fight_model.load()
# Real CCTV: ask ffmpeg for RTSP over TCP (no broken frames on Wi-Fi) and give up on a dead camera after 5 s.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000")


class Grabber:
    """Reads a live stream on its own thread and keeps only the newest frame. Without this, a slow analysis step lets the
    camera's buffer fill up, the picture runs seconds behind, and the time check wrongly calls it a delayed recording."""
    def __init__(self, cap, tap=None):
        self.tap = tap                             # called with every picture, also the ones the slower checks skip
        self.cap = cap; self.frame = None; self.seq = 0; self.sent = 0; self.alive = True; self.ok = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.alive:
            ok, fr = self.cap.read()
            if not ok: self.ok = False; time.sleep(0.05); continue
            self.ok = True; self.frame = fr; self.seq += 1
            if self.tap:
                try: self.tap(fr, time.time())
                except Exception: pass                # never stop reading the camera

    def read(self):
        t0 = time.time()
        while self.alive and self.seq == self.sent and time.time() - t0 < 1.0: time.sleep(0.005)
        if self.seq == self.sent: return False, None
        self.sent = self.seq; return True, self.frame

    def get(self, k): return self.cap.get(k)
    def set(self, k, v): return self.cap.set(k, v)
    def release(self): self.alive = False; time.sleep(0.05); self.cap.release()
PRE_S, POST_S = 5.0, 5.0                       # incident clip: seconds before and after
BACK_S = 30                                     # how far back a person can report a missed event
io_lock = threading.Lock()


def _key(path):
    """Settings and records go to Postgres when DATABASE_URL is set; clip meta files stay beside their frames."""
    rel = os.path.relpath(path, DATA).replace(os.sep, "/")
    return None if not store.enabled or rel.startswith(("clips/", "uploads/", "snaps/")) else rel


def jload(path, default):
    k = _key(path)
    if k:
        try: v = store.kv_get(k, None)
        except Exception as e: print("db read failed:", e); v = None
        return default if v is None else v
    try: return json.load(open(path))
    except Exception: return default


def jsave(path, obj, indent=1):
    k = _key(path)
    if k:
        with io_lock: store.kv_set(k, obj)
        return
    with io_lock:
        tmp = path + ".tmp"; text = json.dumps(obj, indent=indent)
        with open(tmp, "w") as f: f.write(text); f.flush(); os.fsync(f.fileno())           # on disk before it replaces the old file: a power cut cannot leave half a file
        os.replace(tmp, path)


def need(perm):
    """Route guard: the caller must have a valid session and a role that includes `perm`."""
    def dep(request: Request):
        u = auth.user_from_token(request.cookies.get("cg_session", ""))
        if not u: raise HTTPException(401, "Please sign in")
        request.state.user = u
        if perm and perm not in ROLES[u["role"]]["perms"]: raise HTTPException(403, "Your role is not allowed to do this")
        return u
    return dep


def has(u, perm): return perm in ROLES[u["role"]]["perms"]


def need_any(*perms):
    def dep(request: Request):
        u = auth.user_from_token(request.cookies.get("cg_session", ""))
        if not u: raise HTTPException(401, "Please sign in")
        request.state.user = u
        if not any(p in ROLES[u["role"]]["perms"] for p in perms): raise HTTPException(403, "Your role is not allowed to do this")
        return u
    return dep


# ---------- site profile and settings ----------
PROFILES = {
    "control_room": {"label": "Control room", "text": "Monitoring centre: camera integrity, verified alerts and Staff Watch on every desk.",
                     "staff": {"sleep_s": 20, "away_s": 60, "phone_s": 20, "look_s": 30, "grace_s": 20}, "scene": {"loiter_s": 90, "unattended_s": 90}},
    "safe_city": {"label": "Safe City", "text": "Streets and public places: loitering, unattended bags, fights, restricted areas and tampered cameras.",
                  "staff": {"sleep_s": 15, "away_s": 45, "phone_s": 15, "look_s": 30, "grace_s": 15}, "scene": {"loiter_s": 120, "unattended_s": 60}},
    "hostel": {"label": "Hostel", "text": "Gates, corridors and boundary walls: after-hours entry, climbing, tailgating, loitering and fights.",
               "staff": {"sleep_s": 20, "away_s": 60, "phone_s": 20, "look_s": 30, "grace_s": 20}, "scene": {"loiter_s": 60, "unattended_s": 120}},
}


def settings():
    s = jload(SET_PATH, {})
    s.setdefault("token", ""); s.setdefault("chat", ""); s.setdefault("profile", "control_room")
    s.setdefault("site", "Main control room"); s.setdefault("duty_phone", "")
    s.setdefault("staff", {}); s.setdefault("scene", {}); s.setdefault("auto_dispatch", True)
    s.setdefault("mode", "team"); s.setdefault("onboarded", False); s.setdefault("keep_days", 0); s.setdefault("watch_url", "")
    s.setdefault("save_unsure", False)
    return s


def profile_cfg(kind):
    s = settings(); p = PROFILES.get(s["profile"], PROFILES["control_room"])
    return {**p[kind], **{k: float(v) for k, v in s.get(kind, {}).items() if str(v).strip()}}


def event(cam, text, level="info", kind=""):
    e = {"t": time.time(), "cam": cam, "text": text, "level": level, "kind": kind}
    events.appendleft(e)
    vault.add("event", {"cam": cam, "text": text, "level": level})


# ---------- incidents survive a restart ----------
INC_PATH = f"{DATA}/incidents.json"
_inc_dirty = threading.Event()


def save_incidents(): _inc_dirty.set()


def _inc_writer():
    while True:
        _inc_dirty.wait(); time.sleep(0.5); _inc_dirty.clear()
        try: jsave(INC_PATH, list(verifier.incidents.values()), indent=None)
        except Exception: pass


def load_incidents():
    for i in jload(INC_PATH, []):
        if i.get("status") == "escalating": i["status"] = "confirmed"
        verifier.incidents[i["id"]] = i
    used = set(verifier.incidents) | {r["data"].get("id", 0) for r in vault.records() if r["kind"] == "incident"} | \
        {int(d) for d in os.listdir(CLIPS) if d.isdigit()}
    vmod._ids = itertools.count(max(used, default=0) + 1)


threading.Thread(target=_inc_writer, daemon=True).start()


# ---------- human in the loop: clips people answered, and new fight models ----------
reviews = Reviews(lambda: jload(f"{DATA}/reviews.json", {}), lambda x: jsave(f"{DATA}/reviews.json", x, indent=None), f"{DATA}/review", CLIPS)
gate = ModelGate(fight_model, f"{DATA}/models", reviews, FightModel, lambda: jload(f"{DATA}/models.json", []), lambda x: jsave(f"{DATA}/models.json", x))


# ---------- camera health history (hourly uptime, kept 7 days) ----------
HEALTH_PATH = f"{DATA}/health.json"
HEALTH = jload(HEALTH_PATH, {})


def health_tick(name, dt, up):
    k = time.strftime("%Y%m%d%H"); h = HEALTH.setdefault(name, {}); b = h.setdefault(k, [0.0, 0.0])
    b[1] += dt
    if up: b[0] += dt


def _health_writer():
    while True:
        time.sleep(30)
        cut = time.strftime("%Y%m%d%H", time.localtime(time.time() - 7 * 86400))
        for n in HEALTH: HEALTH[n] = {k: v for k, v in HEALTH[n].items() if k >= cut}
        try: jsave(HEALTH_PATH, HEALTH)
        except Exception: pass


threading.Thread(target=_health_writer, daemon=True).start()

# ---------- Staff Watch shift log ----------
SHIFT_PATH = f"{DATA}/staffwatch.json"
shiftlog = ShiftLog(jload(SHIFT_PATH, {}))
def _shift_writer():
    while True:
        time.sleep(20)
        try: jsave(SHIFT_PATH, shiftlog.d)
        except Exception: pass


threading.Thread(target=_shift_writer, daemon=True).start()


def sha(b): return hashlib.sha256(b).hexdigest()


WHOLE = [[(0, 0), (1, 0), (1, 1), (0, 1)]]


class Cam:
    def __init__(self, name, source, cid=None, cfg=None):
        cfg = cfg or {}
        self.id = cid or uuid.uuid4().hex[:6]; self.name = name; self.source = source; self.demo = bool(cfg.get("demo"))
        self.role = cfg.get("role", "scene"); self.operator = cfg.get("operator", "")
        self.zones = cfg.get("zones", []); self.lines = cfg.get("lines", []); self.key_areas = cfg.get("key_areas", [])
        self.is_file = isinstance(source, str) and os.path.isfile(source)
        self.mon = CameraMonitor(self.id); self.auth = AuthenticityMonitor(self.id); self.apply_key_areas()
        self.desk = DeskWatch(self.id, profile_cfg("staff")); self.scene = SceneWatch(self.id, profile_cfg("scene")); self.litter = LitterWatch(); self.left = left_objects(); self.bag_told = -1e9; self.falls = FallWatch()
        self.jpg = None; self.raw = None; self.full = None; self.status = {"state": "connecting", "text": "Connecting", "metrics": {}}
        self.checks = {"tamper": "ok", "frozen": "ok", "loop": "ok", "time": "ok", "key_areas": "ok"}
        self.last_ok = None; self.offline_open = False; self.n = 0; self.stop = False
        self.weapon_seen = 0; self.hu_seen = 0; self.hu = deque(maxlen=10); self.weapon_found = []
        self.pose = self.det = None; self.people = []; self.far = []; self.names = ({}, {}); self.crowd = 0; self.fight = FightWatch(fight_model); self.alert_until = 0
        self.ring = deque(maxlen=int(PRE_S * ANALYSE_FPS)); self.recording = {}   # incident id -> frames being collected
        self.back = deque(maxlen=int(BACK_S * ANALYSE_FPS)); self.faint = deque(maxlen=5); self.asked = {}        # the last half minute, for a missed event; weak weapon sightings
        self.drift0 = None; self.drift = 0.0; self.last_health = time.time(); self.started = time.time()
        threading.Thread(target=self.run, daemon=True).start()

    def cfg(self):
        return {"id": self.id, "name": self.name, "source": str(self.source), "role": self.role, "operator": self.operator,
                "zones": self.zones, "lines": self.lines, "key_areas": self.key_areas}

    def apply_key_areas(self):
        """Key areas are drawn in 0..1 units; the tamper monitor wants boxes in its 320x180 analysis frame."""
        self.mon.key_areas = {}; self.mon.area_votes = {}; self.mon.ref_std = {}
        for a in self.key_areas:
            xs, ys = [p[0] for p in a["pts"]], [p[1] for p in a["pts"]]
            x, y = int(min(xs) * W), int(min(ys) * H); w, h = max(4, int((max(xs) - min(xs)) * W)), max(4, int((max(ys) - min(ys)) * H))
            self.mon.key_areas[a.get("name") or a["id"]] = (x, y, w, h)

    def open(self):
        src = int(self.source) if str(self.source).isdigit() else self.source
        if self.is_file: return Clip(src)
        cap = cv2.VideoCapture(src)
        try: cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception: pass
        return Grabber(cap, self.fight.see if self.fight.on and self.role != "desk" else None)

    def run(self):
        cap = self.open(); fps = (cap.get(cv2.CAP_PROP_FPS) or 12) if self.is_file else 12
        if not fps or fps > 250: fps = 12
        nxt = 0.0; due = time.time(); seen = 0.0
        while not self.stop:
            if self.is_file:                           # a recording plays at true speed: wait when early, skip frames when late
                due += 1.0 / fps; late = time.time() - due
                if late < 0: time.sleep(-late)
                for _ in range(min(int(max(late, 0) * fps), int(fps))):
                    if not cap.grab(): break
                    if self.fight.on and self.role != "desk" and due - seen >= 0.19:
                        got, sk = cap.retrieve()
                        if got: self.fight.see(sk, due); seen = due
                    due += 1.0 / fps
                if late > 2: due = time.time()
            ok, fr = cap.read()
            now = time.time()
            self.health(now)
            if not ok:
                if self.is_file:                       # loop an uploaded clip
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0); self.mon.again(); self.auth.reset(); self.fight.cut(); continue      # the normal view is already known
                if self.last_ok is None or now - self.last_ok > 3:
                    self.status = {"state": "offline", "text": "Offline: no video", "metrics": {}}
                    if not self.offline_open:
                        self.offline_open = True
                        inc = verifier.new("camera_offline", f"{self.name}: camera offline", "confirmed", self.id, "No video for 3 seconds. The cable, power or network may have been cut.")
                        self.raise_incident(inc, None)
                    cap.release(); time.sleep(2); cap = self.open()
                time.sleep(0.2); continue
            self.full = fr if self.is_file else None; fr = fit(fr)
            self.last_ok = now
            if self.offline_open: self.offline_open = False; camera_back(self)
            if not self.is_file: self.time_check(cap, now)
            self.raw = fr
            if self.is_file and self.fight.on and self.role != "desk" and now - seen >= 0.19: self.fight.see(fr, now); seen = now
            if now < nxt: continue
            nxt = max(nxt + 1.0 / ANALYSE_FPS, now - 1.0 / ANALYSE_FPS)      # keeps the average rate even when frames arrive unevenly
            try: self.analyse(fr, now)
            except Exception as e:
                self.status = {"state": "warn", "text": f"Analysis error: {type(e).__name__}", "metrics": {}}
                self.jpg = cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()
        cap.release()

    def health(self, now):
        dt = now - self.last_health
        if dt >= 1.0:
            health_tick(self.name, min(dt, 5.0), self.last_ok is not None and now - self.last_ok < 3); self.last_health = now

    def time_check(self, cap, now):
        """E8-US3: the stream's own clock must move with the wall clock. A replayed or delayed recording drifts."""
        pos = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if pos <= 0: return
        d = now - pos
        if self.drift0 is None or now - self.started < 10: self.drift0 = d; return
        self.drift = d - self.drift0
        bad = abs(self.drift) > 10
        self.checks["time"] = "bad" if bad else "ok"
        inc = verifier.tamper(self.id, "timestamp", "confirmed" if bad else None, 0, kind="video_fake")
        if inc:
            inc["detail"] = f"The camera's clock is {abs(self.drift):.0f} s {'behind' if self.drift > 0 else 'ahead of'} real time. The video may be a replay or delayed."
            self.raise_incident(inc, self.raw)

    # ----- analysis -----
    def models(self):
        if self.pose is None: self.pose = vision.yolo(vision.pick(vision.POSE)) or False
        if self.det is None: self.det = vision.yolo(vision.pick(vision.PEOPLE)) or False

    def run_pose(self, fr, track):
        if not self.pose: return []
        r = (self.pose.track(fr, persist=True, imgsz=480, conf=0.3, verbose=False, classes=[0]) if track
             else self.pose.predict(fr, imgsz=480, conf=0.3, verbose=False))[0]
        if r.boxes is None or r.keypoints is None: return []
        ids = r.boxes.id.int().cpu().tolist() if r.boxes.id is not None else list(range(len(r.boxes)))
        return list(zip(ids, r.boxes.xyxy.cpu().numpy().tolist(), r.keypoints.data.cpu().numpy()))

    def analyse(self, fr, now):
        a = self.mon.analyse(fr); self.n += 1
        au = self.auth.analyse(fr, now) if not self.is_file else {"frozen": False, "loop": False}   # a looping clip would look like a replay
        state, text = "ok", "Normal"
        self.checks.update({"tamper": "ok", "frozen": "bad" if au["frozen"] else "ok", "loop": "bad" if au["loop"] else "ok",
                            "key_areas": "bad" if a.get("blocked_areas") else "ok"})
        marks = []
        if a["warming"]:                                                    # people and weapons need no normal view, so nobody walks through unseen
            if self.role != "desk": state, text = self.analyse_scene(fr, now, state, text, marks)
            if state == "ok": state, text = "connecting", "Learning the normal view"
        else:
            for t in ("blackout", "cover", "blur", "move", "glare"):
                lvl = self.mon.level(t, a["votes"])
                inc = verifier.tamper(self.id, t, lvl, a["votes"][t])
                if lvl in ("likely", "confirmed"):
                    state, text = "tamper", f"Tamper: {t}"; self.checks["tamper"] = "bad"
                    if inc: self.raise_incident(inc, fr)
                elif lvl == "possible" and state == "ok": state, text = "warn", f"Possible {t}"; self.checks["tamper"] = "warn"
            for area in self.key_areas:
                nm = area.get("name") or area["id"]; blocked = nm in a.get("blocked_areas", [])
                inc = verifier.tamper(self.id, f"key area '{nm}' blocked", "likely" if blocked else None, 0)
                if blocked and state == "ok": state, text = "warn", f"Key area blocked: {nm}"
                if inc:
                    inc["detail"] = f"Something is blocking the key area '{nm}' while the rest of the view is normal."; self.raise_incident(inc, fr)
            for k in ("frozen", "loop"):
                lvl = "confirmed" if au[k] else None
                inc = verifier.tamper(self.id, k, lvl, 0, kind="video_fake")
                if au[k]:
                    state, text = "tamper", f"Fake video: {k}"
                    if inc: self.raise_incident(inc, fr)
            if self.role == "desk": state, text = self.analyse_desk(fr, now, state, text, marks)
            else: state, text = self.analyse_scene(fr, now, state, text, marks)
        self.status = {"state": state, "text": text, "metrics": a["metrics"]}
        self.draw(fr, now, marks)

    def analyse_scene(self, fr, now, state, text, marks):
        if weapon.model is not None and weapon.due(self.id, self.n):
            found = weapon.detect(fr, self.full if weapon.quick() else None); self.weapon_found = found
            seen3 = weapon.vote(self.id, found, self.n); self.faint.append(0.0 if seen3 else weapon.faint)
            if sum(f > 0 for f in self.faint) >= 2 and now - self.weapon_seen > 20 and not seen3: self.ask("weapon", max(self.faint), now)
            if seen3:
                self.weapon_seen = now
                sig = verifier.signal("weapon", self.id)
                if sig[0]: self.raise_incident(sig[0], fr)
        self.models()
        if self.n % 2 == 0:
            self.people = self.run_pose(fr, track=True)
            hu = any(hands_up(k) for _, _, k in self.people)
            self.hu.append(1 if hu else 0)
            if sum(self.hu) >= 4:                      # sustained for about two seconds
                if now - self.hu_seen > 30: event(self.name, "Hands raised: a possible signal that needs a person to check", "warn", "posture")
                self.hu_seen = now
                sig = verifier.signal("posture", self.id)
                if sig[0]: self.raise_incident(sig[0], fr)
            bags = []
            if self.det and self.n % 4 == 0:
                r = self.det.track(fr, persist=True, imgsz=480, conf=0.35, verbose=False, classes=[0, 24, 26, 28])[0]
                seen = []
                if r.boxes is not None and r.boxes.id is not None:
                    seen = list(zip(r.boxes.id.int().cpu().tolist(), r.boxes.xyxy.cpu().numpy().tolist(), r.boxes.cls.int().cpu().tolist()))
                bags = [s for s in seen if s[2] != 0]; self.far = [s[:2] for s in seen if s[2] == 0]
            everyone = far_people(self.people, self.far, self.names); self.crowd = len(everyone)
            found = self.scene.step(everyone, bags if (self.det and self.n % 4 == 0) else None, fr.shape[1], fr.shape[0], self.zones, self.lines, now, fight_rule=not self.fight.on,
                                    looks={i: look(fr, b) for i, b, _ in everyone} if any(z.get("type") == "loiter" for z in self.zones) else None)
            for box in self.falls.step(self.people, now):
                found.append({"rule": "fall", "title": "Person fell and is not getting up", "level": "likely"}); self.scene.marks.append(box)
            if self.det and self.n % 4 == 0:
                wait = self.scene.cfg["unattended_s"]
                if any(f["rule"] == "unattended" for f in found): self.bag_told = now
                for box in self.left.step(fr, [p[1] for p in everyone], WHOLE, now, wait):
                    if now - self.bag_told > 30:                                      # the bag rule may have told about the same one
                        found.append({"rule": "unattended", "title": f"Object left alone for over {int(wait)} s", "level": "possible"}); self.scene.marks.append(box); self.bag_told = now
                clean = [z for z in self.zones if z.get("type") == "litter"]
                for box in self.litter.step(fr, [p[1] for p in everyone], [z["pts"] for z in clean], now):
                    x, y = (box[0] + box[2]) / 2 / fr.shape[1], box[3] / fr.shape[0]; name = next((z.get("name") for z in clean if vision.in_poly((x, y), z["pts"])), "")
                    found.append({"rule": "litter", "title": "Possible littering" + (f": {name}" if name else ""), "level": "possible"}); self.scene.marks.append(box)
            for f in found:
                inc = verifier.new("suspicious", f"{self.name}: {f['title']}", f["level"], self.id,
                                   f"{f['title']}. Seen by the {f['rule']} rule on {self.name}.")
                inc["rule"] = f["rule"]; self.alert_until = now + 4
                self.raise_incident(inc, fr)
                if f["rule"] in ("fight", "climb"):          # a fight or climb next to a weapon signal raises the robbery grade
                    verifier.signal("posture", self.id)
        if self.fight.on and self.fight.step(fr, self.crowd, now):
            inc = verifier.new("suspicious", f"{self.name}: Possible fight", "likely", self.id,
                               f"Possible fight. The fight model was {int(self.fight.score * 100)}% sure on {self.name}. A person must check the video.")
            inc["rule"] = "fight"; inc["score"] = round(self.fight.score, 3); self.alert_until = now + 4
            self.raise_incident(inc, fr); verifier.signal("posture", self.id)
        almost = self.fight.unsure(now) if self.fight.on else None
        if almost: self.ask("fight", almost, now)
        marks += self.scene.marks
        if now < self.alert_until and state == "ok": state, text = "warn", "Suspicious activity"
        if now - self.hu_seen < 3 and state == "ok": state, text = "warn", "Possible hands up"
        if now - self.weapon_seen < 3: state, text = ("warn", "Possible weapon") if state != "tamper" else (state, f"Possible weapon. {text}")      # never hidden by another status
        return state, text

    def ask(self, det, score, now):
        """The AI was not sure enough for an alert. When the site allows it, the last ten seconds wait on the Review page for a person."""
        if self.demo or now - self.asked.get(det, 0) < 60: return
        self.asked[det] = now
        if not settings()["save_unsure"] or not reviews.room_for(det, self.id): return
        frames = [f for f in self.back if now - f[0] <= 10]
        if len(frames) < 10: return
        what = "a fight" if det == "fight" else "a weapon"
        threading.Thread(target=reviews.add, args=("unsure", det, self.id, self.name, frames), daemon=True,
                         kwargs={"ai": f"{round(score * 100)}% sure this was {what}, so it raised no alert", "score": round(score, 3), "blur": vision.blur_faces}).start()

    def analyse_desk(self, fr, now, state, text, marks):
        self.models()
        if self.n % 2 == 0:
            people = [(b, k) for _, b, k in self.run_pose(fr, track=False)]
            phones = []
            if self.det:
                r = self.det.predict(fr, imgsz=480, conf=0.3, verbose=False, classes=[67])[0]
                phones = r.boxes.xyxy.cpu().numpy().tolist() if r.boxes is not None else []
            zone = next((z["pts"] for z in self.zones if z.get("type") == "desk"), None)
            prev = self.desk.state
            for kind, st, dur in self.desk.step(people, phones, fr, now, zone):
                who = self.operator or self.name
                if kind == "nudge":
                    shiftlog.count(time.strftime("%Y-%m-%d"), self.name, self.operator, "nudges")
                    event(self.name, f"Nudge to {who}: {DESK_LABEL[st].lower()} for {int(dur)} s", "warn", "staff")
                elif kind == "escalate":
                    shiftlog.count(time.strftime("%Y-%m-%d"), self.name, self.operator, "escalations")
                    inc = verifier.new("staff", f"{who}: {DESK_LABEL[st].lower()}", "likely", self.id,
                                       f"{who} at {self.name} has been '{DESK_LABEL[st].lower()}' for {int(dur)} s and did not respond to the nudge.")
                    inc["operator"] = self.operator; inc["desk_state"] = st
                    self.raise_incident(inc, fr)
                elif kind == "recovered":
                    event(self.name, f"{who} is back to normal after the nudge", "info", "staff")
            if self.desk.box is not None: marks.append(self.desk.box)
        dt = 1.0 / ANALYSE_FPS
        if self.desk.state != "starting": shiftlog.add(time.strftime("%Y-%m-%d"), self.name, self.operator, self.desk.state, dt)
        if state == "ok":
            st = self.desk.state
            if st == "attentive": text = "Operator attentive"
            elif st != "starting": state, text = "warn", DESK_LABEL[st]
            else: text = "Watching the desk"
        return state, text

    def draw(self, fr, now, marks):
        """The picture people see: no text burned in, just thin zone outlines and boxes around what matters."""
        vis = fr.copy(); h, w = vis.shape[:2]
        for z in self.zones + self.key_areas:
            pts = np.array([[int(x * w), int(y * h)] for x, y in z.get("pts", [])], np.int32)
            if len(pts) >= 3:
                col = {"restricted": (60, 60, 230), "curfew": (40, 140, 240), "loiter": (40, 190, 240), "entry": (200, 160, 40), "desk": (120, 200, 90), "litter": (180, 200, 60)}.get(z.get("type"), (220, 220, 220))
                cv2.polylines(vis, [pts], True, col, 1, cv2.LINE_AA)
        for ln in self.lines:
            if len(ln.get("pts", [])) == 2:
                (x1, y1), (x2, y2) = ln["pts"]; cv2.line(vis, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), (60, 60, 230), 2, cv2.LINE_AA)
        for d in self.weapon_found if now - self.weapon_seen < 3 else []:
            x1, y1, x2, y2 = d["box"]; cv2.rectangle(vis, (x1, y1), (x2, y2), (40, 40, 230), 2)
        for b in marks:
            col = (90, 200, 120) if self.role == "desk" and self.desk.state == "attentive" else (40, 150, 245)
            cv2.rectangle(vis, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), col, 2, cv2.LINE_AA)
        self.jpg = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 72])[1].tobytes()
        small = cv2.imencode(".jpg", cv2.resize(fr, (640, int(640 * h / w))), [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()
        self.ring.append((now, small)); self.back.append((now, small))
        for iid, rec in list(self.recording.items()):
            rec["frames"].append((now, small))
            if now - rec["t0"] >= POST_S: del self.recording[iid]; threading.Thread(target=finish_clip, args=(iid, rec), daemon=True).start()

    def raise_incident(self, inc, frame):
        inc["cam_name"] = self.name; inc["title"] = inc["title"].replace(self.id, self.name)
        if self.demo: inc["drill"] = True                    # labelled as a drill everywhere, never counted as a real event
        if inc["kind"] in ("camera_tamper", "video_fake", "camera_offline", "staff", "suspicious"):
            camera = inc["kind"] != "suspicious"                 # a camera stays broken until fixed; a new fight an hour later is a new alert
            same = next((i for i in list(verifier.incidents.values()) if i is not inc and i["title"] == inc["title"] and i.get("cam") == inc.get("cam")
                         and (i["status"] == "pending_confirm" or resp.active(i)) and not (i.get("response") or {}).get("closed")
                         and (camera or time.time() - i.get("t_last", i["t"]) < 600)), None)
            if same:        # the same problem again before anyone decided: one alert that says "again", not a pile
                verifier.incidents.pop(inc["id"], None)
                same["repeats"] = same.get("repeats", 0) + 1; same["t_last"] = time.time()
                same.setdefault("timeline", []).append({"t": time.time(), "what": "Seen again"}); save_incidents()
                return
        data = {"id": inc["id"], "kind": inc["kind"], "title": inc["title"], "level": inc["level"], "cam": self.name}
        if frame is not None:
            p = f"{SNAP}/incident_{inc['id']}.jpg"; ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
            open(p, "wb").write(buf.tobytes()); inc["snap"] = p; data["snapshot_sha256"] = sha(buf.tobytes())
            cv2.imwrite(f"{SNAP}/incident_{inc['id']}_b.jpg", vision.blur_faces(frame))
            self.recording[inc["id"]] = {"t0": time.time(), "frames": list(self.ring), "cam": self.name}
        inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Detected: {inc['detail']}"})
        vault.add("incident", data); save_incidents()
        event(self.name, f"{inc['title']}: waiting for a person to confirm", "alert", inc["kind"])
        start_response(inc)


def camera_back(c):
    """The picture returned by itself. If nobody has gone yet, there is nothing left to do, so the alert closes."""
    for i in list(verifier.incidents.values()):
        r = i.get("response")
        if i["kind"] != "camera_offline" or i.get("cam") != c.id or not r or r["closed"]: continue
        i.setdefault("timeline", []).append({"t": time.time(), "what": "The picture came back"})
        if r["stage"] in ("detected", "dispatched") and not r["verdict"]:
            resp.close(r, "Camera came back by itself", "", "CamGuard (automatic)")
            if r.get("guard"): threading.Thread(target=bot.tell, args=(r["guard"].get("id"), f"Stand down: {c.name} is working again."), daemon=True).start()
        save_incidents()
    event(c.name, "The picture came back", "info", "camera")


def finish_clip(iid, rec):
    """Writes the incident clip (5 s before, 5 s after) as numbered JPEGs, a face-blurred copy, and its hash."""
    d = f"{CLIPS}/{iid}"; os.makedirs(d, exist_ok=True); h = hashlib.sha256()
    frames = rec["frames"]
    for n, (t, jpg) in enumerate(frames):
        open(f"{d}/{n:03d}.jpg", "wb").write(jpg); h.update(jpg)
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        cv2.imwrite(f"{d}/b{n:03d}.jpg", vision.blur_faces(img), [cv2.IMWRITE_JPEG_QUALITY, 70])
    t_inc = rec["t0"]
    meta = {"incident": iid, "frames": len(frames), "fps": ANALYSE_FPS, "t": [round(t - t_inc, 2) for t, _ in frames], "sha256": h.hexdigest()}
    jsave(f"{d}/meta.json", meta)
    vault.add("clip", {"incident": iid, "frames": len(frames), "sha256": meta["sha256"]})
    inc = verifier.incidents.get(iid)
    if inc: inc["clip"] = len(frames); save_incidents()


def verify_clips(only=None):
    problems = []; gone = expired_ids(vault)
    for r in vault.records():
        if r["kind"] != "clip" or r["data"]["incident"] in gone or only not in (None, r["data"]["incident"]): continue
        iid = r["data"]["incident"]; d = f"{CLIPS}/{iid}"; h = hashlib.sha256()
        try:
            for n in range(r["data"]["frames"]): h.update(open(f"{d}/{n:03d}.jpg", "rb").read())
            if h.hexdigest() != r["data"]["sha256"]: problems.append({"incident": iid, "problem": "clip edited"})
        except FileNotFoundError: problems.append({"incident": iid, "problem": "clip deleted"})
    return problems


# ---------- alert delivery ----------
def send_telegram(inc, who, to=None):
    s = settings()
    if not s["token"] or not s["chat"]:
        return ""                                                  # the team uses the CamGuard app; this group copy is optional and off
    text = (f"CamGuard AI ALERT ({s['site']})\n{inc['title']}\nLevel: {inc['level']}\nWhy: {inc['detail']}\n"
            f"{'For: ' + to + chr(10) if to else ''}Confirmed by: {who}\nTime: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(inc['t']))}")
    try:
        url = f"{TG_API}/bot{s['token']}"
        snap = inc.get("snap")
        if snap: snap = snap.replace(".jpg", "_b.jpg")                                    # only the copy with blurred faces leaves the site
        if snap and os.path.exists(snap):
            r = httpx.post(url + "/sendPhoto", data={"chat_id": s["chat"], "caption": text}, files={"photo": open(snap, "rb")}, timeout=20)
        else:
            r = httpx.post(url + "/sendMessage", data={"chat_id": s["chat"], "text": text}, timeout=20)
        return "sent to Telegram" if r.status_code == 200 else f"Telegram refused: {r.status_code} {r.text[:80]}"
    except Exception as e:
        return f"not sent: {type(e).__name__} (no internet?)"


# ---------- single image / clip check ----------
def judge_frame(bgr):
    g = cv2.cvtColor(cv2.resize(bgr, (W, H)), cv2.COLOR_BGR2GRAY)
    mean, std = float(g.mean()), float(g.std()); lap = float(cv2.Laplacian(g, cv2.CV_64F).var()); sat = float((g >= 250).mean())
    if mean < 25: v = "blackout (camera dark or lens fully covered)"
    elif sat > 0.45 or (mean > 180 and std < 40): v = "glare (too bright, washed out)"
    elif std < 14: v = "cover (lens blocked, flat picture)"
    elif lap < 300: v = "blur (picture has lost detail)"
    else: v = "normal"
    return v, {"brightness": round(mean, 1), "contrast": round(std, 1), "sharpness": round(lap, 1), "saturated": round(sat, 3)}


@app.post("/api/check")
async def check(file: UploadFile = File(...), u=Depends(need("check"))):
    raw = await file.read(); path = f"{UP}/check_{uuid.uuid4().hex[:6]}_{os.path.basename(file.filename or 'x')}"
    open(path, "wb").write(raw)
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if img is not None:
        v, m = judge_frame(img)
        found = weapon.detect(img) if weapon.model is not None else []
        vis = img.copy()
        for d in found:
            x1, y1, x2, y2 = d["box"]; cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 0, 255), 3)
        small = cv2.resize(vis, (640, int(640 * vis.shape[0] / vis.shape[1])))
        b64 = "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", small)[1].tobytes()).decode()
        wtxt = (f"Weapon-like object found ({len(found)}, best confidence {max(d['conf'] for d in found)}). This is only a possible signal; a person must check." if found
                else "No weapon found.")
        return {"kind": "image", "verdict": v, "metrics": m, "weapon": wtxt, "image": b64, "note": "One picture has no normal view to compare with, so the limits are tuned to a 640x480 camera."}
    return await run_in_threadpool(check_video, path)                          # the cameras and pages go on meanwhile


CHECK_S = 180                                       # a longer clip is checked for weapons up to here


def check_video(path):
    """Tampering and weapons in a clip, watched as a camera is: the same pictures, and a weapon counts after the same number of looks."""
    cap = Clip(path); fps = cap.get(cv2.CAP_PROP_FPS) or 12
    if not fps or fps > 250: fps = 12
    mon = CameraMonitor("check"); key = f"check{uuid.uuid4().hex[:6]}"; i = n = 0; due = 0.0; first = {}; worst = {}; sure = []; brief = []; best = (0, None); W0 = weapon.model is not None
    while True:
        ok, fr = cap.read()
        if not ok: break
        t = i / fps; i += 1
        if t + 1e-6 < due: continue
        due += 1 / ANALYSE_FPS; a = mon.analyse(fr); n += 1
        if not a["warming"]:
            for k in ("blackout", "cover", "blur", "move", "glare"):
                lvl = mon.level(k, a["votes"])
                if lvl in ("likely", "confirmed"): first.setdefault(k, round(t, 1)); worst[k] = lvl
        if W0 and t < CHECK_S and weapon.due(key, n):
            im = fit(fr); found = weapon.detect(im, fr); hit = weapon.vote(key, found, n)
            if found: (sure if hit else brief).append(t)
            top = max(found, key=lambda d: d["conf"], default=None)
            if top and (hit, top["conf"]) > (best[0] >= 1, best[0] % 1):         # the clearest picture, one from a real alert first
                x0, y0, x1, y1 = top["box"]; vis = im.copy(); cv2.rectangle(vis, (x0, y0), (x1, y1), (0, 0, 255), 3); best = (hit + min(top["conf"], .99), vis)
    cap.release(); weapon.votes.pop(key, None); weapon.hot.pop(key, None)
    if n == 0: return JSONResponse({"error": "This file is neither a picture nor a video I can read."}, 400)

    def moments(ts):
        out = []
        for t in ts:
            if not out or t - out[-1][1] > 3: out.append([t, t])
            out[-1][1] = t
        return ", ".join(f"{a:.1f} s" for a, _ in out[:6]) + (" and later" if len(out) > 6 else "")
    if not W0: wtxt = "The weapon model is not loaded."
    elif sure: wtxt = f"Weapon-like object found at {moments(sure)}. This is only a possible signal; a person must check."
    elif brief: wtxt = f"Something like a weapon was seen at {moments(brief)}, but too briefly for an alert. Please look at that moment yourself."
    else: wtxt = "No weapon found. A small, far or partly hidden weapon can be missed."
    if W0 and i / fps > CHECK_S: wtxt += f" Only the first {CHECK_S // 60} minutes were checked for weapons."
    return {"kind": "video", "seconds": round(i / fps, 1), "verdict": "normal" if not first else "tamper found", "weapon": wtxt, "weapon_found": bool(sure),
            **({"image": "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", best[1])[1].tobytes()).decode()} if best[1] is not None else {}),
            "events": [{"type": t, "first_at_s": s, "level": worst[t]} for t, s in first.items()],
            "note": "The first 5 seconds are used to learn the normal view, so tampering from second 0 is not seen as a change. In a clip filmed by hand, \"move\" only means that the phone moved."}


# ---------- cameras ----------
def hide_password(src):
    """rtsp://user:secret@host -> rtsp://user:****@host. Also covers addresses that carry the password as a parameter."""
    src = re.sub(r"(://[^/@:]*:)[^/]*@", r"\1****@", str(src))
    return re.sub(r"(?i)((?:password|passwd|pwd|pass)=)[^&\s_]+", r"\1****", src)


def cam_json(c):
    j = {"id": c.id, "name": c.name, "source": "uploaded clip" if c.is_file else hide_password(c.source), "is_file": c.is_file, "demo": c.demo,
         "role": c.role, "operator": c.operator, "zones": c.zones, "lines": c.lines, "key_areas": c.key_areas,
         "checks": c.checks, "drift_s": round(c.drift, 1), **c.status}
    if c.role == "desk": j["desk"] = c.desk.view(time.time())
    return j


CAMS_PATH = f"{DATA}/cameras.json"


def save_cams(): jsave(CAMS_PATH, [c.cfg() for c in list(cams.values()) if not c.demo])       # the demo camera is gone after a restart


def load_cams():
    for s in jload(CAMS_PATH, []):
        c = Cam(s["name"], s["source"], s.get("id"), s); cams[c.id] = c


@app.post("/api/camera")
def add_camera(name: str = Form(""), source: str = Form(""), role: str = Form("scene"), operator: str = Form(""), u=Depends(need("cameras"))):
    if not source.strip(): return JSONResponse({"error": "Give a source"}, 400)
    c = Cam(name.strip() or f"Camera {len(cams) + 1}", source.strip(), cfg={"role": role if role in ("scene", "desk") else "scene", "operator": operator.strip()})
    cams[c.id] = c; save_cams(); event(c.name, "Camera added"); return {"ok": True, "id": c.id}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...), name: str = Form(""), role: str = Form("scene"), operator: str = Form(""), u=Depends(need("cameras"))):
    p = f"{UP}/{uuid.uuid4().hex[:6]}_{os.path.basename(file.filename or 'clip.mp4')}"
    with open(p, "wb") as f:
        while part := await file.read(1 << 20): f.write(part)
    cap = Clip(p); ok = cap.read()[0]; cap.release()
    if not ok: os.remove(p); return JSONResponse({"error": "That file is not a video CamGuard can play. Use an MP4 clip."}, 400)
    c = Cam(name.strip() or os.path.basename(file.filename or "clip"), p, cfg={"role": role if role in ("scene", "desk") else "scene", "operator": operator.strip()})
    cams[c.id] = c; save_cams(); event(c.name, "Recorded clip added as a camera"); return {"ok": True, "id": c.id}


@app.post("/api/camera/{cid}/config")
async def cam_config(cid: str, request: Request, u=Depends(need("cameras"))):
    """Name, role (scene or desk), operator, zones, lines and key areas. Shapes are lists of [x, y] in 0..1."""
    c = cams.get(cid)
    if not c: return JSONResponse({"error": "No such camera"}, 404)
    j = await jbody(request)
    def shapes(lst, kinds, npts):
        out = []
        for z in lst or []:
            pts = [[min(1.0, max(0.0, float(x))), min(1.0, max(0.0, float(y)))] for x, y in z.get("pts", [])][:24]
            if z.get("type") not in kinds or len(pts) < npts: continue
            out.append({"id": str(z.get("id") or uuid.uuid4().hex[:6])[:12], "type": z["type"], "name": str(z.get("name", ""))[:40], "pts": pts,
                        **{k: str(z[k])[:5] for k in ("start", "end") if z.get(k)}, **({"seconds": float(z["seconds"])} if z.get("seconds") else {})})
        return out
    if "name" in j and str(j["name"]).strip():
        old = c.name; c.name = str(j["name"]).strip()[:60]
        if old != c.name:                                # guards are linked by camera name: keep them covering it
            gs = guards()
            for g in gs: g["cams"] = [c.name if x == old else x for x in g.get("cams") or []]
            jsave(GUARDS_PATH, gs)
        if old != c.name and old in HEALTH: HEALTH[c.name] = HEALTH.pop(old)
    src = str(j.get("source") or "").strip()
    if src and not c.is_file:                            # a new address or password; the camera thread picks it up when it reconnects
        if "****" in src: return JSONResponse({"error": "Type the full address with the real password, not the hidden one"}, 400)
        if not (src.isdigit() or src.startswith(SOURCE_OK)): return JSONResponse({"error": "The address must start with rtsp:// or http://"}, 400)
        c.source = src
    if j.get("role") in ("scene", "desk"): c.role = j["role"]
    if "operator" in j: c.operator = str(j["operator"]).strip()[:40]
    if "zones" in j: c.zones = shapes(j["zones"], ("restricted", "curfew", "loiter", "entry", "litter", "desk"), 3)
    if "lines" in j: c.lines = shapes(j["lines"], ("boundary",), 2)
    if "key_areas" in j: c.key_areas = shapes(j["key_areas"], ("key",), 3); c.apply_key_areas()
    c.scene = SceneWatch(c.id, profile_cfg("scene"))
    save_cams(); vault.add("config", {"camera": c.name, "by": u["username"], "zones": len(c.zones), "lines": len(c.lines), "key_areas": len(c.key_areas), "role": c.role})
    return cam_json(c)


@app.delete("/api/camera/{cid}")
def del_camera(cid: str, u=Depends(need("cameras"))):
    c = cams.pop(cid, None)
    if c: c.stop = True; save_cams(); event(c.name, "Camera removed")
    return {"ok": bool(c)}



# ---------- onboarding: test a camera, check readiness, back up the setup ----------
SOURCE_OK = ("rtsp://", "rtsps://", "http://", "https://", "rtmp://")


def probe_source(src):
    src = src.strip()
    if not src: return {"ok": False, "error": "Type the camera address first."}
    if not (src.isdigit() or src.lower().startswith(SOURCE_OK)):
        return {"ok": False, "error": "The address should start with rtsp:// or http://, or be a number like 0 for a webcam."}
    t0 = time.time()
    cap = cv2.VideoCapture(int(src) if src.isdigit() else src)
    try:
        if not cap.isOpened():
            host = src.split("@")[-1].split("/")[0] if "://" in src else "this device"
            return {"ok": False, "error": f"Could not open the stream. Check that the camera is on, the laptop is on the same Wi-Fi or network as {host}, and the user name, password and path are right."}
        fr = None
        for _ in range(15):
            ok, fr = cap.read()
            if ok and fr is not None: break
            time.sleep(0.2)
        if fr is None: return {"ok": False, "error": "The camera answered but sent no picture. The path after the address is probably wrong for this brand."}
        h, w = fr.shape[:2]; fps = cap.get(cv2.CAP_PROP_FPS) or 0
        small = cv2.resize(fr, (480, int(480 * h / w))) if w > 480 else fr
        jpg = base64.b64encode(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()).decode()
        notes = []
        if w < 640: notes.append("The picture is small. Detection works better at 1280x720 or more: raise the camera's resolution.")
        if fps and fps < 5: notes.append("The camera sends very few frames per second.")
        if w > 1920: notes.append("This is a very large picture. If the laptop feels slow, switch the camera to a lower stream (substream, 720p).")
        return {"ok": True, "width": w, "height": h, "fps": round(fps, 1), "seconds": round(time.time() - t0, 1), "snapshot": "data:image/jpeg;base64," + jpg, "notes": notes}
    finally:
        cap.release()


@app.post("/api/camera/test")
def test_camera(source: str = Form(""), u=Depends(need("cameras"))):
    """Try a camera address before adding it: shows one picture, the size and any problem in plain words."""
    return probe_source(source)


@app.get("/api/readiness")
def readiness(u=Depends(need("view"))):
    """A go-live checklist: what is ready and what is still missing, each with where to fix it."""
    s = settings(); cl = list(cams.values()); scene = [c for c in cl if c.role == "scene" and not c.is_file]; desk = [c for c in cl if c.role == "desk"]
    gs = guards()
    def item(key, title, ok, detail, fix="", level="need"): return {"key": key, "title": title, "ok": bool(ok), "detail": detail, "fix": fix, "level": level}
    live_ok = [c for c in cl if c.status.get("state") != "offline" and c.last_ok]      # a camera still learning its normal view does work
    zoned = [c for c in scene if c.zones or c.lines]
    out = [
        item("profile", "Site type is set to Hostel" if s["profile"] == "hostel" else f"Site type is {PROFILES.get(s['profile'], {}).get('label', s['profile'])}", s["profile"] == "hostel" or s["profile"] != "control_room", "The site type sets the starting limits for loitering and bags." , "#setup/site", "want"),
        item("cams", f"{len(live_ok)} of {len(cl)} cameras are working", cl and len(live_ok) == len(cl), "Add each real camera and press Test connection first." if not cl else "Cameras that are offline raise a camera alert.", "#setup/cameras"),
        item("real", "At least one real (not uploaded) camera", scene or [c for c in desk if not c.is_file], "Recorded clips are only for testing.", "#setup/cameras", "want"),
        item("zones", f"Zones drawn on {len(zoned)} of {len(scene)} real scene cameras", bool(scene) and len(zoned) == len(scene), "Draw restricted areas, the gate line and the after-hours area on each camera.", "#setup/cameras"),
        item("keys", "Key areas marked for tamper detection", any(c.key_areas for c in cl), "Mark the parts of the view that must never be covered.", "#setup/cameras", "want"),
        item("desk", "A desk camera for Staff Watch", desk, "Point one camera at the operator's desk.", "#setup/cameras", "want"),
        item("guards", f"{len(gs)} guard{'' if len(gs) == 1 else 's'} added", gs, "Guards are who the system dispatches.", "#setup/people"),
        item("cover", "Every camera is covered by a guard", cl and (s.get("mode") == "solo" and gs or all(any(c.name in (g.get('cams') or []) for g in gs) for c in scene)), "Alerts go only to guards who cover the camera.", "#setup/people"),
        item("phones", "Every guard can sign in to the CamGuard app", gs and all(g.get("username") for g in gs), "Give each guard an app account and set the username on their profile.", "#setup/people"),
        item("duty", "Duty officer phone is set", s.get("duty_phone"), "Shown on the duty page.", "#setup/site", "want"),
        item("watch", "Someone is told if CamGuard stops", bool(s["watch_url"] and beat.ok), "A switched-off computer cannot warn anyone, so a free outside service does it.", "#setup/site", "want"),
        item("keep", f"Old videos are deleted after {s['keep_days']} days" if s["keep_days"] else "Old videos are deleted automatically", s["keep_days"], "Pick how many days to keep them. Cases are always kept.", "#setup/site", "want"),
        item("auto", "Automatic dispatch is on", s.get("auto_dispatch", True), "The nearest guard is alerted the moment something is raised.", "#setup/site", "want"),
        item("models", "AI models are loaded", all(os.path.isfile(f"{BASE}/weights/{w}") for w in (vision.pick(vision.PEOPLE), vision.pick(vision.POSE), "weapon.pt", vision.pick(vision.FIGHT))), "The weights folder needs yolo26s.pt (people and objects), yolo26s-pose.pt (body pose), fight.pt and weapon.pt.", "", "want"),
    ]
    need_left = [i for i in out if not i["ok"] and i["level"] == "need"]
    return {"items": out, "ready": not need_left, "missing": len(need_left), "done": sum(1 for i in out if i["ok"]), "total": len(out)}


@app.get("/api/config/export")
def config_export(u=Depends(need("settings"))):
    """Everything that makes this site this site (cameras, zones, guards, limits) in one file. No video, no passwords."""
    s = settings()
    return JSONResponse({"kind": "camguard-setup", "version": 1, "exported": time.time(), "site": {k: v for k, v in s.items() if k not in ("token", "chat", "watch_url")},
                         "cameras": [{**c.cfg(), "source": hide_password(c.source)} for c in cams.values() if not c.is_file], "guards": guards()},
                        headers={"Content-Disposition": 'attachment; filename="camguard-setup.json"'})


@app.post("/api/config/import")
async def config_import(request: Request, u=Depends(need("settings"))):
    j = await jbody(request)
    if j.get("kind") != "camguard-setup": return JSONResponse({"error": "This is not a CamGuard setup file."}, 400)
    s = settings(); add = {k: v for k, v in (j.get("site") or {}).items() if k in ("site", "profile", "duty_phone", "staff", "scene", "auto_dispatch", "mode", "onboarded", "keep_days")}
    s.update(add); jsave(SET_PATH, s)
    n = 0
    for cj in j.get("cameras") or []:
        if any(hide_password(c.source) == hide_password(cj.get("source")) for c in cams.values()): continue
        c = Cam(str(cj.get("name") or f"Camera {len(cams) + 1}")[:60], str(cj["source"]), None, cj); cams[c.id] = c; n += 1
    if isinstance(j.get("guards"), list) and j["guards"]: jsave(GUARDS_PATH, [g for g in j["guards"] if isinstance(g, dict) and g.get("name")])
    save_cams(); vault.add("config", {"action": "setup imported", "cameras_added": n, "by": u["username"]})
    return {"ok": True, "cameras_added": n, "need_password": sum("****" in str(cj.get("source")) for cj in j.get("cameras") or [])}


# ---------- site map: a floor plan or site photo with camera pins ----------
MAP_PATH = f"{DATA}/sitemap.img"


@app.post("/api/map")
async def map_upload(file: UploadFile = File(...), u=Depends(need("settings"))):
    data = await file.read()
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None: return JSONResponse({"error": "That file is not a picture. Use a JPG or PNG of the floor plan or the site."}, 400)
    if img.shape[1] > 2000: img = cv2.resize(img, (2000, int(2000 * img.shape[0] / img.shape[1])))
    open(MAP_PATH, "wb").write(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
    s = settings(); s["map_v"] = int(time.time()); s["map_ratio"] = round(img.shape[0] / img.shape[1], 4); jsave(SET_PATH, s)
    vault.add("config", {"action": "site map uploaded", "by": u["username"]}); return {"ok": True}


@app.get("/sitemap")
def map_image(u=Depends(need("view"))):
    if not os.path.isfile(MAP_PATH): return Response(status_code=404)
    return FileResponse(MAP_PATH, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.post("/api/map/pins")
async def map_pins(request: Request, u=Depends(need("settings"))):
    j = await jbody(request); s = settings()
    s["map_pins"] = {str(k)[:12]: [min(1.0, max(0.0, float(v[0]))), min(1.0, max(0.0, float(v[1])))] for k, v in (j.get("pins") or {}).items() if isinstance(v, list) and len(v) == 2}
    jsave(SET_PATH, s); return {"ok": True, "pins": s["map_pins"]}

@app.get("/stream/{cid}")
def stream(cid: str, request: Request, u=Depends(need("view"))):
    def gen():
        last = None; look = time.time() + 10; tok = request.cookies.get("cg_session", "")
        while cid in cams:
            if time.time() > look:
                look = time.time() + 10
                if not auth.user_from_token(tok) and time.time() < u["expires"]: return
            j = cams[cid].jpg
            if j is not None and j is not last:
                last = j; yield b"--f\r\nContent-Type: image/jpeg\r\n\r\n" + j + b"\r\n"
            time.sleep(0.1)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=f")


def my_cam_ids(u):
    """Camera ids a guard covers (by camera name in their guard profile)."""
    g = my_guard(u)
    names = set((g or {}).get("cams") or [])
    return {c.id for c in cams.values() if c.name in names}


@app.get("/still/{cid}")
def still(cid: str, u=Depends(need_any("view", "respond"))):
    if not has(u, "view") and cid not in my_cam_ids(u):              # a guard also sees the camera they were just sent to
        me = my_guard(u) or {}
        if not any(i.get("cam") == cid and resp.active(i) and assigned_to(u, i, me) for i in list(verifier.incidents.values())): return Response(status_code=403)
    """The latest analysed picture. The browser refreshes it a few times a second: unlike an MJPEG stream it holds no
    connection open, so a wall of 16 cameras does not hit the browser's limit of 6 connections per server."""
    c = cams.get(cid)
    if not c or c.jpg is None: return Response(status_code=404)
    return Response(c.jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/frame/{cid}")
def frame(cid: str, u=Depends(need("view"))):
    """One clean still (no drawings) for the zone editor."""
    c = cams.get(cid)
    if not c or c.raw is None: return JSONResponse({}, 404)
    return Response(cv2.imencode(".jpg", c.raw, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes(), media_type="image/jpeg")


# ---------- guards ----------
GUARDS_PATH = f"{DATA}/guards.json"
GUARD_FIELDS = ("name", "title", "phone", "radio", "shift", "zone", "status", "step", "notes", "username")


def guards(): return jload(GUARDS_PATH, [])


@app.get("/api/guards")
def list_guards(u=Depends(need("view"))): return guards()


@app.post("/api/guards")
async def save_guard(request: Request, u=Depends(need("users"))):
    f = await request.form()
    gs = guards(); gid = f.get("id") or ""
    g = next((x for x in gs if x["id"] == gid), None)
    if g is None:
        g = {"id": uuid.uuid4().hex[:8], "created": time.time()}; gs.append(g)
    for k in GUARD_FIELDS:
        if k in f: g[k] = str(f.get(k)).strip()[:200]
    if "cams" in f: g["cams"] = [x.strip() for x in str(f.get("cams")).split("\n") if x.strip()]
    g.setdefault("cams", [])
    if not g.get("name"): return JSONResponse({"error": "Give the person a name"}, 400)
    jsave(GUARDS_PATH, gs); vault.add("account", {"action": "guard saved", "guard": g["name"], "by": u["username"]}); return g


@app.delete("/api/guards/{gid}")
def delete_guard(gid: str, u=Depends(need("users"))):
    gs = guards(); g = next((x for x in gs if x["id"] == gid), None)
    if not g: return JSONResponse({"error": "No such guard"}, 404)
    jsave(GUARDS_PATH, [x for x in gs if x["id"] != gid]); vault.add("account", {"action": "guard deleted", "guard": g["name"], "by": u["username"]}); return {"ok": True}


# ---------- live state ----------
def inc_public(i, slim=False):
    """slim: a finished alert without its long history. The alert page asks for the rest when it is opened."""
    if slim:
        i = {k: v for k, v in i.items() if k not in ("timeline", "escalation", "evidence")} | {"slim": True}
        if i.get("response"): i["response"] = {k: v for k, v in i["response"].items() if k not in ("log", "checklist")}
    return {k: v for k, v in i.items() if k != "snap"} | {"cam_name": i.get("cam_name", i["cam"]), "has_snap": bool(i.get("snap"))}


def state_for(u):
    every = list(verifier.incidents.values()); s = settings()
    now_open = [i for i in every if resp.active(i) or i["status"] in ("pending_confirm", "escalating") and not (i.get("response") or {}).get("closed")]
    ids = {i["id"] for i in now_open}; done = sorted((i for i in every if i["id"] not in ids), key=lambda i: -i["t"])[:100]
    inc = order_incidents(sorted(now_open, key=lambda i: -i["t"])[:200]) + done          # an open alert is never hidden behind old ones
    return {"cams": [cam_json(c) for c in cams.values()], "events": list(events)[:60],
            "incidents": [inc_public(i, slim=i["id"] not in ids) for i in inc],
            "telegram": bool(s["token"] and s["chat"]), "telegram_bot": bool(s["token"]), "weapon_model": weapon.name, "perms": sorted(ROLES[u["role"]]["perms"]),
            "site": s["site"], "profile": s["profile"], "profile_label": PROFILES.get(s["profile"], {}).get("label", ""), "mode": s["mode"],
            "map": {"v": s.get("map_v") if os.path.isfile(MAP_PATH) else None, "ratio": s.get("map_ratio", 0.6), "pins": s.get("map_pins", {})},
            "models": {"pose": vision.pick(vision.POSE)[:-3] if not vision.MODEL_ERR.get(vision.pick(vision.POSE)) else "unavailable: " + vision.MODEL_ERR[vision.pick(vision.POSE)]},
            "to_review": sum(i["answer"] is None and i["ready"] for i in list(reviews.items.values())), "log_ok": LOG_OK["ok"], "t": time.time()}


@app.get("/api/incident/{iid}")
def incident_full(iid: int, u=Depends(need("view"))):
    i = verifier.incidents.get(iid)
    return inc_public(i) if i else JSONResponse({"error": "No such alert"}, 404)


@app.get("/api/state")
def state(u=Depends(need("view"))): return state_for(u)


@app.get("/api/live")
def live(request: Request, u=Depends(need("view"))):
    """Server-Sent Events: the same state as /api/state, pushed every second, so the page never polls."""
    def gen():
        last = None; sent = 0; end = time.time() + 3600; look = time.time() + 10; tok = request.cookies.get("cg_session", "")
        while time.time() < end:
            if time.time() > look:                                    # a disabled account stops seeing the site within seconds
                look = time.time() + 10
                if not auth.user_from_token(tok) and time.time() < u["expires"]: return
            s = json.dumps(state_for(u), default=str)
            body = s[:s.rfind(',"t":')]
            if body != last or time.time() - sent > 5: last = body; sent = time.time(); yield f"data: {s}\n\n"
            else: yield ": ping\n\n"
            time.sleep(1.0)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- incidents: evidence, decision, escalation, police ----------
UNMASK = {}        # (user id, incident id) -> expiry time


def unmasked(u, iid): return UNMASK.get((u["id"], iid), 0) > time.time()


@app.get("/snap/{iid}")
def snap(iid: int, u=Depends(need_any("view", "respond"))):
    i = verifier.incidents.get(iid)
    if not has(u, "view") and not assigned_to(u, i) and not (i and i.get("reported_by") == u["username"]): return JSONResponse({}, 403)
    p = f"{SNAP}/incident_{iid}.jpg"; b = f"{SNAP}/incident_{iid}_b.jpg"
    if not unmasked(u, iid) and os.path.exists(b): p = b
    return FileResponse(p) if os.path.exists(p) else JSONResponse({}, 404)


@app.get("/api/clip/{iid}")
def clip_meta(iid: int, u=Depends(need("view"))):
    m = jload(f"{CLIPS}/{iid}/meta.json", None)
    if not m: return JSONResponse({"error": "No clip yet" if iid in verifier.incidents else "No such incident"}, 404)
    return {**m, "unmasked": unmasked(u, iid)}


@app.get("/clip/{iid}/{n}")
def clip_frame(iid: int, n: int, u=Depends(need("view"))):
    p = f"{CLIPS}/{iid}/{n:03d}.jpg" if unmasked(u, iid) else f"{CLIPS}/{iid}/b{n:03d}.jpg"
    return FileResponse(p, headers={"Cache-Control": "private, max-age=300"}) if os.path.exists(p) else JSONResponse({}, 404)


@app.post("/api/incident/{iid}/unmask")
def unmask(iid: int, reason: str = Form(""), u=Depends(need("decide"))):
    if len(reason.strip()) < 8: return JSONResponse({"error": "Write why you need to see faces (at least a short sentence)"}, 400)
    UNMASK[(u["id"], iid)] = time.time() + 15 * 60
    vault.add("unmask", {"incident": iid, "by": u["username"], "reason": reason.strip()[:300]})
    inc = verifier.incidents.get(iid)
    if inc: inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Faces unmasked by {u['username']}: {reason.strip()[:120]}"}); save_incidents()
    return {"ok": True, "minutes": 15}


HUBS = {}


class LiveHub(escmod.Hub):
    """The escalation hub with real Telegram delivery when it is set up; SMS and calls stay simulated."""
    def __init__(self, inc, playbook):
        self.inc = inc
        super().__init__(self.log_step, playbook)

    def log_step(self, kind, data):
        if data.get("result") == "delivered" and (data.get("via") in ("sms", "call") or not settings()["token"]):
            data = {**data, "result": "delivered (simulated)"}           # the evidence log must never claim a message that was not sent
        if data.get("via") == "telegram" and not settings()["token"]: data = {**data, "via": "CamGuard app"}
        vault.add(kind, data)
        txt = data.get("result", "")
        if data.get("to"): txt = f"{data['to']} via {data.get('via', '')}: {txt}".replace(" via : ", ": ")
        self.inc.setdefault("escalation", []).append({"t": time.time(), "text": txt}); save_incidents()

    async def send(self, iid, person, channel):
        s = settings()
        if channel != "telegram" or not s["token"]: return await super().send(iid, person, channel)
        key = (iid, person, channel)                             # Telegram is real: only a message that arrived counts as delivered
        if key in self.sent: return False
        g = next((x for x in guards() if x.get("name", "").lower() == person.lower() and bot.linked(x.get("id"))), None)
        if g:
            try: await asyncio.to_thread(bot.call, "sendMessage", chat_id=bot.linked(g["id"]), text=f"BACKUP NEEDED: {self.inc['title']}. It is real. Open the guard page."); res = "delivered"
            except Exception as e: res = f"not sent: {bot.plain(e)}"
        else:
            res = await asyncio.to_thread(send_telegram, self.inc, self.inc.get("by", ""), person)
            if res == "sent to Telegram": res = "delivered"
        if res == "delivered": self.sent.add(key)
        self.log("escalation", {"incident": iid, "to": person, "via": channel, "result": res})
        return res == "delivered"


def playbook_for(kind):
    for p in playbooks():
        if kind in p.get("applies", []) or "all" in p.get("applies", []): return p
    return playbooks()[0]


def start_escalation(inc):
    pb = playbook_for(inc["kind"]); hub = LiveHub(inc, pb); HUBS[inc["id"]] = hub
    inc["status"] = "escalating"; inc["playbook"] = pb["name"]; save_incidents()
    def run():
        res = asyncio.run(hub.run(inc["id"]))
        inc["status"] = "confirmed"; inc["escalation_result"] = res; save_incidents()
    threading.Thread(target=run, daemon=True).start()



# ---------- incident response: guard dispatch, progress, verdict, close ----------
def my_guard(u):
    """The guard profile linked to this account (by username, else by full name)."""
    for g in guards():
        if g.get("username") and g["username"].lower() == u["username"].lower(): return g
    for g in guards():
        if g.get("name", "").lower() == (u.get("full_name") or "").lower(): return g
    return None


def assigned_to(u, inc, mine=None):
    if not inc or not inc.get("response") or not inc["response"].get("guard"): return False
    g = inc["response"]["guard"]; mg = my_guard(u) if mine is None else mine
    return bool((mg and mg.get("id") == g.get("id")) or (g.get("username") and g["username"].lower() == u["username"].lower()))


TG_PATH = f"{DATA}/telegram_guards.json"


def tg_press(gid, iid, stage):
    """A guard pressed a button in Telegram. Same rules as the guard page: only the guard who was sent, only while it is open."""
    inc = verifier.incidents.get(iid); g = next((x for x in guards() if str(x.get("id")) == str(gid)), None)
    r = (inc or {}).get("response")
    if not g or not r or not resp.active(inc): return "This alert is over."
    if str((r.get("guard") or {}).get("id")) != str(gid): return "Another guard was sent instead."
    return "OK. Noted." if do_stage(inc, stage, g["name"], g.get("username") or g["name"]) else "Already noted."


bot = GuardBot(lambda: settings()["token"], lambda: jload(TG_PATH, {}), lambda d: jsave(TG_PATH, d), tg_press)
threading.Thread(target=bot.run, daemon=True).start()


def tell_guard(inc, guard, text):
    """Phone app shows it at once (it polls). Telegram goes out for real when set up; SMS stays simulated."""
    r = inc["response"]; s = settings()
    inc.setdefault("escalation", []).append({"t": time.time(), "text": f"{guard['name']} via phone app: delivered"})
    inc["escalation"].append({"t": time.time(), "text": f"{guard['name']} via sms: delivered (simulated)"})
    vault.add("dispatch", {"incident": inc["id"], "to": guard["name"], "text": text[:200]})
    if s["token"] and bot.linked(guard.get("id")):
        def ring():
            snap = str(inc.get("snap") or "").replace(".jpg", "_b.jpg")                     # only the copy with blurred faces leaves the site
            waiting = lambda: resp.active(inc) and r["stage"] == "dispatched" and (r.get("guard") or {}).get("id") == guard.get("id")
            res = bot.ring(guard["id"], inc["id"], text, snap, waiting)
            inc["escalation"].append({"t": time.time(), "text": f"{guard['name']}'s phone (Telegram): {'ringing' if res == 'sent' else res}"}); save_incidents()
        threading.Thread(target=ring, daemon=True).start()
    if s["token"] and s["chat"]:
        def go():
            res = send_telegram({**inc, "detail": text}, "CamGuard (automatic)", guard["name"])
            inc["escalation"].append({"t": time.time(), "text": f"Telegram to {guard['name']}: {res}"}); save_incidents()
        threading.Thread(target=go, daemon=True).start()


def send_guard(inc, guard, by="CamGuard (automatic)"):
    r = inc["response"]; resp.dispatch(r, guard, by)
    tell_guard(inc, guard, f"GO NOW: {inc['title']} at {inc.get('cam_name', '')}. {r['brief']}")
    inc.setdefault("timeline", []).append({"t": time.time(), "what": f"{guard['name']} sent to {inc.get('cam_name', '')} by {by}"})
    event(inc.get("cam_name", ""), f"{guard['name']} sent to check: {inc['title']}", "warn", "dispatch"); save_incidents()


def stand_down(inc):
    g = (inc.get("response") or {}).get("guard")
    if g:
        inc.setdefault("escalation", []).append({"t": time.time(), "text": f"{g['name']} via phone app: stand down, normal activity"}); save_incidents()
        threading.Thread(target=bot.tell, args=(g.get("id"), f"Stand down: {inc['title']} was normal activity."), daemon=True).start()


def start_response(inc, skip=()):
    if inc.get("response"): return
    pb = playbook_for(inc["kind"])
    k = resp.klass(inc["kind"])
    sla = {"ack": int(pb.get("ack_s") or resp.SLA[k]["ack"]), "scene": int(pb.get("scene_s") or resp.SLA[k]["scene"])}
    inc["response"] = r = resp.new(inc, sla=sla, actions=pb.get("actions") or None)
    r["tried"] = list(skip)
    if settings().get("auto_dispatch", True):
        gs = guards()
        if k == "staff": gs = [g for g in gs if "supervisor" in (g.get("title", "") + g.get("notes", "")).lower()] or gs
        g = resp.pick_guard(gs, inc.get("cam_name", ""), r["tried"])
        if g: send_guard(inc, g)
        else: resp.note(r, "No guard on shift to send. The control room must act."); r["overdue"] = "ack"
    save_incidents()


def _response_watch():
    """Every 2 s: a guard who does not answer in time is replaced by the next one; nobody left means the supervisor is told."""
    while True:
        time.sleep(2)
        try:
            for inc in list(verifier.incidents.values()):
                r = inc.get("response")
                if not r or not resp.active(inc): continue
                d = resp.due(r)
                if d == "ack" and r["guard"]:
                    gname = r["guard"]["name"]
                    resp.note(r, f"No answer from {gname} in {r['sla']['ack']} s")
                    inc.setdefault("timeline", []).append({"t": time.time(), "what": f"No answer from {gname} in {r['sla']['ack']} s"})
                    nxt = resp.pick_guard(guards(), inc.get("cam_name", ""), r["tried"])
                    if nxt: send_guard(inc, nxt, "CamGuard (no answer from " + gname + ")")
                    else:
                        r["overdue"] = "ack"; r["escalated"] = True; resp.note(r, "Nobody answered: supervisor and control room alerted")
                        inc["timeline"].append({"t": time.time(), "what": "Nobody answered: supervisor and control room alerted"})
                        event(inc.get("cam_name", ""), f"No guard answered: {inc['title']}", "alert", "response")
                    save_incidents()
                elif d == "scene" and r.get("overdue") != "scene":
                    r["overdue"] = "scene"; resp.note(r, f"{r['guard']['name']} not on scene after {r['sla']['scene']} s")
                    event(inc.get("cam_name", ""), f"{r['guard']['name']} is late to {inc.get('cam_name', '')}", "warn", "response"); save_incidents()
        except Exception as e:
            print("response watch:", e)


threading.Thread(target=_response_watch, daemon=True).start()


def resp_inc(iid, u, guard_ok=True):
    inc = verifier.incidents.get(iid)
    if not inc or not inc.get("response"): raise HTTPException(404, "No such incident")
    if has(u, "dispatch") or has(u, "decide"): return inc
    if guard_ok and assigned_to(u, inc): return inc
    raise HTTPException(403, "This incident is not assigned to you")


def who(u): return u.get("full_name") or u["username"]


@app.post("/api/incident/{iid}/dispatch")
def dispatch_guard(iid: int, guard: str = Form(""), u=Depends(need("dispatch"))):
    inc = resp_inc(iid, u, False); r = inc["response"]
    if r["closed"]: return JSONResponse({"error": "This incident is closed"}, 400)
    g = next((x for x in guards() if x["id"] == guard), None)
    if not g: return JSONResponse({"error": "Pick a guard"}, 400)
    send_guard(inc, g, who(u)); return {"ok": True, "result": f"{g['name']} alerted"}


@app.post("/api/incident/{iid}/stage")
def response_stage(iid: int, stage: str = Form(""), u=Depends(need_any("dispatch", "respond"))):
    inc = resp_inc(iid, u); r = inc["response"]
    if stage not in ("acknowledged", "on_scene"): return JSONResponse({"error": "Unknown step"}, 400)
    return {"ok": True} if do_stage(inc, stage, who(u), u["username"]) else {"ok": True, "result": "already done"}


def do_stage(inc, stage, name, username):
    iid = inc["id"]
    if not resp.advance(inc["response"], stage, name): return False
    inc.setdefault("timeline", []).append({"t": time.time(), "what": f"{name}: {'on the way' if stage == 'acknowledged' else 'on scene'}"})
    if stage == "acknowledged":
        hub = HUBS.get(iid)
        if hub: hub.acked[iid] = name
    vault.add("response", {"incident": iid, "stage": stage, "by": username}); save_incidents()
    event(inc.get("cam_name", ""), f"{name} {'is on the way' if stage == 'acknowledged' else 'is on scene'}: {inc['title']}", "info", "response")
    return True


@app.get("/api/my/phone")
def my_phone(u=Depends(need("respond"))):
    g = my_guard(u)
    return {"guard": bool(g), "ready": bool(settings()["token"]), "linked": bool(g and bot.linked(g["id"]))}


@app.post("/api/my/phone")
def my_phone_link(off: str = Form(""), u=Depends(need("respond"))):
    g = my_guard(u)
    if not g: return JSONResponse({"error": "Your account has no guard profile. Ask the administrator."}, 400)
    if off: bot.unlink(g["id"]); vault.add("phone", {"guard": g["name"], "linked": False}); return {"ok": True}
    if not settings()["token"]: return JSONResponse({"error": "The administrator has not connected Telegram yet."}, 400)
    try: return {"ok": True, "link": bot.link(g["id"])}
    except Exception as e: return JSONResponse({"error": f"Telegram did not answer: {bot.plain(e)}"}, 502)


@app.post("/api/my/phone/test")
def my_phone_test(u=Depends(need("respond"))):
    g = my_guard(u)
    if not g or not bot.linked(g["id"]): return JSONResponse({"error": "Link this phone first"}, 400)
    threading.Thread(target=lambda: (time.sleep(10), bot.tell(g["id"], "TEST: this is how a CamGuard alert rings.")), daemon=True).start()
    return {"ok": True}


@app.post("/api/incident/{iid}/verdict")
def response_verdict(iid: int, real: str = Form(""), reason: str = Form(""), note: str = Form(""), u=Depends(need_any("decide", "respond"))):
    inc = resp_inc(iid, u); r = inc["response"]
    if r["verdict"]: return {"ok": True, "result": "already decided"}
    is_real = real in ("1", "true", "yes"); reason = reason.strip()[:80]; note = note.strip()[:500]
    if not is_real and not reason: return JSONResponse({"error": "Say why it was normal (pick a reason)"}, 400)
    by = who(u)
    resp.set_verdict(r, is_real, reason, note, by)
    vault.add("decision", {"incident": iid, "by": u["username"], "decision": "real" if is_real else "not real", "reason": reason, "on_scene": r["stage"] in ("on_scene", "verdict", "closed")}); teach_cameras(u["username"])
    inc["by"] = by; inc["decided_t"] = time.time()
    if not is_real:
        inc["status"] = "rejected"; inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Normal activity, said {by}: {reason}{'. ' + note if note else ''}"})
        event(inc.get("cam_name", ""), f"{inc['title']}: normal activity ({reason}), said {by}"); save_incidents()
        return {"ok": True, "result": "Closed as normal activity"}
    if inc["status"] == "pending_confirm":
        inc["status"] = "confirmed"; res = send_telegram(inc, by); inc["result"] = res
        inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Real incident, confirmed by {by}{' on scene' if r['stage'] == 'verdict' and 'on_scene' in r['t'] else ''}. Backup alerted.{' Telegram group: ' + res if res else ''}"})
        open_case(inc, u); start_escalation(inc)
    else:
        inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Real incident, said {by}"})
    event(inc.get("cam_name", ""), f"{inc['title']}: REAL incident, confirmed by {by}. Backup alerted.", "alert"); save_incidents()
    return {"ok": True, "result": "Real incident. Backup and the response plan are alerted."}


@app.post("/api/incident/{iid}/close")
def response_close(iid: int, action: str = Form(""), note: str = Form(""), u=Depends(need_any("decide", "respond"))):
    inc = resp_inc(iid, u); r = inc["response"]
    if not r["verdict"]: return JSONResponse({"error": "Say first whether it was real or normal"}, 400)
    if not action.strip(): return JSONResponse({"error": "Say what was done"}, 400)
    if not resp.close(r, action.strip()[:80], note.strip()[:500], who(u)): return {"ok": True, "result": "already closed"}
    if HUBS.get(iid): HUBS[iid].acked.setdefault(iid, who(u))      # it is over: stop calling the next person
    inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Under control, closed by {who(u)}: {action.strip()[:80]}{'. ' + note.strip()[:200] if note.strip() else ''}"})
    vault.add("response", {"incident": iid, "stage": "closed", "by": u["username"], "action": action.strip()[:80]})
    cs = cases()
    if str(iid) in cs: cs[str(iid)]["notes"].append({"t": time.time(), "by": who(u), "text": f"Closed on site: {action.strip()[:80]}. {note.strip()[:400]}"}); jsave(CASES_PATH, cs)
    event(inc.get("cam_name", ""), f"{inc['title']}: under control ({action.strip()[:60]}), closed by {who(u)}"); save_incidents()
    return {"ok": True, "result": "Closed"}


@app.post("/api/incident/{iid}/check")
def response_check(iid: int, idx: int = Form(-1), done: str = Form("1"), u=Depends(need_any("dispatch", "respond"))):
    inc = resp_inc(iid, u); resp.tick_check(inc["response"], idx, done == "1", who(u)); save_incidents(); return {"ok": True}


@app.get("/api/my/tasks")
def my_tasks(u=Depends(need_any("respond", "view"))):
    """The guard phone app: incidents sent to me that are still open, and my last few."""
    me = my_guard(u) or {}; mine = [i for i in list(verifier.incidents.values()) if assigned_to(u, i, me)]
    mine.sort(key=lambda i: -i["t"]); s = settings(); g = my_guard(u)
    month = [i for i in mine if i["t"] >= time.time() - 30 * 86400]
    def secs(i, a, b): t = (i.get("response") or {}).get("t") or {}; return t[b] - t[a] if a in t and b in t else None
    scene = [x for x in (secs(i, "dispatched", "on_scene") for i in month) if x is not None]
    missed = sum(1 for i in month for lg in (i.get("response") or {}).get("log", []) if g and lg.get("text", "").startswith("No answer from " + g.get("name", "")))
    week = []
    for d in range(6, -1, -1):
        lo = time.time() - (d + 1) * 86400; hi = lo + 86400
        xs = [x for i in month if lo <= i["t"] < hi for x in [secs(i, "dispatched", "on_scene")] if x is not None]
        week.append({"day": time.strftime("%a", time.localtime(hi - 1))[0], "scene": round(sum(xs) / len(xs)) if xs else 0})
    mycams = [{"id": c.id, "name": c.name, "state": c.status.get("state"), "text": c.status.get("text")} for c in cams.values() if g and c.name in (g.get("cams") or [])]
    allcams = [{"id": c.id, "name": c.name, "state": c.status.get("state"), "text": c.status.get("text"), "mine": c.name in ((g or {}).get("cams") or [])} for c in cams.values()]
    today = time.strftime("%Y-%m-%d")
    rounds = [{"text": "Check " + c, "done": i in ((g or {}).get("rounds") or {}).get(today, [])} for i, c in enumerate((g or {}).get("cams") or [])]
    backup = next((x["name"] for x in sorted(guards(), key=lambda x: str(x.get("step") or "9")) if g and x.get("id") != g.get("id") and x.get("status", "On shift") == "On shift"), "")
    return {"me": who(u), "username": u["username"], "role": u["role"], "guard": g, "site": s["site"], "duty_phone": s.get("duty_phone", ""),
            "active": [inc_public(i) for i in mine if resp.active(i)], "recent": [inc_public(i) for i in mine if not resp.active(i)][:20],
            "reports": [inc_public(i) for i in sorted(verifier.incidents.values(), key=lambda i: -i["t"]) if i.get("reported_by") == u["username"]][:10],
            "stats": {"answered": sum(1 for i in month if "acknowledged" in ((i.get("response") or {}).get("t") or {})), "sent": len(month),
                      "avg_scene": round(sum(scene) / len(scene)) if scene else None, "missed": missed, "week": week},
            "cams": mycams, "all_cams": allcams, "rounds": rounds, "backup": backup,
            "report_kinds": REPORT_KINDS, "real_actions": resp.REAL_ACTIONS, "false_reasons": resp.FALSE_REASONS, "t": time.time()}


REPORT_KINDS = ["Suspicious person", "Gate or door open", "Fight or argument", "Fire or smoke", "Medical help", "Something else"]


def _my_guard_or_404(u):
    gs = guards(); g = my_guard(u)
    g = next((x for x in gs if g and x["id"] == g["id"]), None)
    if not g: raise HTTPException(400, "This account is not linked to a guard profile yet")
    return gs, g


@app.post("/api/my/status")
def my_status(status: str = Form(...), u=Depends(need_any("respond", "view"))):
    """The guard's own duty switch: On shift, On break or Off shift. Guards on break are sent last; off shift, never."""
    if status not in ("On shift", "On break", "Off shift"): return JSONResponse({"error": "Unknown status"}, 400)
    gs, g = _my_guard_or_404(u); g["status"] = status; jsave(GUARDS_PATH, gs)
    event(g.get("zone") or "Guards", f"{g['name']}: {status.lower()}", "info"); return {"ok": True, "status": status}


@app.post("/api/my/round")
def my_round(idx: int = Form(...), done: str = Form("1"), u=Depends(need_any("respond", "view"))):
    """Tick a patrol round (one per covered camera) for today."""
    gs, g = _my_guard_or_404(u); today = time.strftime("%Y-%m-%d")
    r = g.setdefault("rounds", {}); r = {today: r.get(today, [])}; g["rounds"] = r
    if done == "1" and idx not in r[today]: r[today].append(idx)
    if done != "1" and idx in r[today]: r[today].remove(idx)
    jsave(GUARDS_PATH, gs); return {"ok": True}


@app.post("/api/my/report")
async def my_report(kind: str = Form(...), note: str = Form(""), where: str = Form(""), photo: UploadFile = File(None), u=Depends(need_any("respond", "view"))):
    """A guard reports something they saw. It reaches the control room as an alert to confirm, with the photo."""
    if kind not in REPORT_KINDS: return JSONResponse({"error": "Pick what it is"}, 400)
    name = who(u); g = my_guard(u); place = where.strip()[:80] or (g or {}).get("zone") or "Guard position"
    level = "likely" if kind in ("Fight or argument", "Fire or smoke", "Medical help") else "possible"
    inc = verifier.new("suspicious", f"Guard report: {kind} at {place}", level, "staff app", f"{name} reported: {note.strip()[:300] or kind}.")
    inc["cam_name"] = place; inc["reported_by"] = u["username"]; inc["timeline"] = [{"t": time.time(), "what": f"Reported from the phone by {name}"}]
    if photo is not None and photo.filename:
        data = await photo.read()
        if len(data) > 8_000_000: return JSONResponse({"error": "Photo is too large (8 MB at most)"}, 400)
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is not None:
            os.makedirs(SNAP, exist_ok=True); p = f"{SNAP}/incident_{inc['id']}.jpg"
            h, w = img.shape[:2]; k = min(1.0, 1280 / max(h, w)); img = cv2.resize(img, (int(w * k), int(h * k))) if k < 1 else img
            cv2.imwrite(p, img, [cv2.IMWRITE_JPEG_QUALITY, 85]); inc["snap"] = p
    vault.add("incident", {"id": inc["id"], "kind": "guard_report", "title": inc["title"], "by": u["username"]}); save_incidents()
    event(place, inc["title"], "alert", "report")
    return {"ok": True, "id": inc["id"]}


@app.get("/api/responses")
def responses(days: int = 7, u=Depends(need("view"))):
    since = time.time() - days * 86400
    incs = [i for i in verifier.incidents.values() if i.get("response") and i["t"] >= since]
    incs.sort(key=lambda i: -i["t"])
    return {"metrics": resp.metrics(incs), "incidents": [inc_public(i) for i in incs[:150]], "days": days,
            "real_actions": resp.REAL_ACTIONS, "false_reasons": resp.FALSE_REASONS, "stages": resp.STAGE_LABEL}


@app.post("/api/sim/drill")
def drill(cam: str = Form(""), u=Depends(need("dispatch"))):
    """A response drill: a test alert on a real camera. The guard gets it like a real one; the times are measured."""
    c = cams.get(cam) or next(iter(cams.values()), None)
    if not c: return JSONResponse({"error": "Add a camera first"}, 400)
    inc = verifier.new("drill", f"DRILL: {c.name}: person in a restricted area", "likely", c.id,
                       f"Response drill started by {who(u)}. Go to {c.name} as if it were real, then answer 'Normal activity: Test or drill'.")
    inc["drill"] = True
    c.raise_incident(inc, c.raw)
    return {"ok": True, "id": inc["id"]}

DEMO_CLIP = f"{BASE}/samples/demo/fight_demo.mp4"


@app.post("/api/sim/demo")
def demo(on: str = Form("1"), u=Depends(need("dispatch"))):
    """Panel demo: plays a CCTV clip as a camera. The detection is real; only the video source is a recording."""
    for c in [c for c in list(cams.values()) if c.demo]: cams.pop(c.id, None); c.stop = True
    if on != "1": return {"ok": True}
    if not os.path.isfile(DEMO_CLIP): return JSONResponse({"error": "The demo clip is missing: samples/demo/fight_demo.mp4"}, 400)
    c = Cam("Demo camera", DEMO_CLIP, cfg={"demo": True}); cams[c.id] = c
    event(c.name, f"Demo started by {who(u)}")
    return {"ok": True, "id": c.id}


@app.get("/api/accuracy")
def accuracy(u=Depends(need("view"))):
    """Test results saved when the fight model was trained. Shown as they are, or as missing."""
    m = jload(f"{BASE}/training/results/metrics.json", None)
    return {"fight": m, "app": jload(f"{BASE}/training/results/app_check.json", None), "loaded": fight_model.net is not None,
            "summary": jload(f"{BASE}/training/results/summary.json", None)}


# ---------- human in the loop ----------
def teach_cameras(by=""):
    """Every answer about a fight alert also counts at once for that camera, long before the next training: see fight.camera_level."""
    if not fight_model.on: return
    now = time.time(); inc = list(verifier.incidents.values()); asked = list(reviews.items.values())
    for c in list(cams.values()):
        a = [(i["t"], i["score"], verdict(i)) for i in inc if i.get("cam") == c.id and i.get("rule") == "fight" and i.get("score") is not None and verdict(i) is not None]
        a += [(i["t"], i["score"], True) for i in asked if i["cam"] == c.id and i["src"] in ("unsure", "missed") and i["answer"] == "fight"]
        new = camera_level(fight_model.level, [x for x in a if x[0] > fight_model.since], now); old = c.fight.level; c.fight.own = new if new > fight_model.level else None
        if by and abs(new - old) > .001:
            vault.add("config", {"fight_level": round(new, 2), "before": round(old, 2), "cam": c.name, "by": by})
            event(c.name, "Learned from your answers: this camera now needs a clearer fight before it raises an alert" if new > old else "This camera is watching for fights more closely again, after an answer from a person", "info", "review")


def review_public(i): return {k: v for k, v in i.items() if k not in ("times",)} | {"has_clip": bool(reviews.files(i["key"], True))}


@app.get("/api/review")
def review_get(u=Depends(need("decide"))):
    inc = list(verifier.incidents.values()); reviews.sync(inc)
    done = sorted((i for i in list(reviews.items.values()) if i["answer"]), key=lambda i: -i["answered"])[:200]
    return {"waiting": [review_public(i) for i in reviews.waiting()[:50]], "done": [review_public(i) for i in done], "counts": reviews.counts(), "score": scorecard(inc),
            "answers": ANSWERS, "save_unsure": settings()["save_unsure"], "back_s": BACK_S, "model": gate.state() if has(u, "settings") else None}


@app.get("/api/review/clip/{key}")
def review_clip(key: str, u=Depends(need("decide"))):
    it = reviews.items.get(key); n = len(reviews.files(key, True)) if it else 0
    if not n: return JSONResponse({"error": "This clip was deleted"}, 404)
    t = it["times"][:n]
    return {"frames": n, "t": t, "fps": round((n - 1) / (t[-1] - t[0]), 1) if n > 1 and t[-1] > t[0] else ANALYSE_FPS, "unmasked": False}


@app.get("/review-clip/{key}/{n}")
def review_frame(key: str, n: int, u=Depends(need("decide"))):
    f = reviews.files(key, True) if key in reviews.items else []
    return FileResponse(f[n], headers={"Cache-Control": "private, max-age=300"}) if 0 <= n < len(f) else JSONResponse({}, 404)


@app.post("/api/review/missed")
def review_missed(cam: str = Form(...), what: str = Form(...), seconds: int = Form(15), note: str = Form(""), u=Depends(need("decide"))):
    """The AI saw nothing, but a person did."""
    c = cams.get(cam)
    if not c: return JSONResponse({"error": "Pick a camera"}, 400)
    if what not in ("fight", "weapon", "other"): return JSONResponse({"error": "Say what it was"}, 400)
    if c.demo: return JSONResponse({"error": "The demo camera is not used for training"}, 400)
    now = time.time(); s = max(5, min(BACK_S, seconds)); frames = [f for f in list(c.back) if now - f[0] <= s]
    if len(frames) < 10: return JSONResponse({"error": "This camera has no recent picture to save"}, 400)
    it = reviews.add("missed", what, c.id, c.name, frames, ai="Raised no alert", answer=what, by=u.get("full_name") or u["username"], note=note.strip(), blur=vision.blur_faces, wait=False)
    vault.add("review", {"clip": it["key"], "cam": c.name, "answer": what, "missed": True, "by": u["username"]}); teach_cameras(u["username"])
    event(c.name, f"Missed event reported by {u.get('full_name') or u['username']}: {ANSWERS[what].lower()}", "warn", "review"); return {"ok": True, "key": it["key"]}


@app.post("/api/review/settings")
def review_settings(save_unsure: str = Form(...), u=Depends(need("settings"))):
    s = settings(); s["save_unsure"] = save_unsure == "1"; jsave(SET_PATH, s)
    vault.add("config", {"save_unsure": s["save_unsure"], "by": u["username"]}); return {"ok": True}


@app.post("/api/review/item/{key}")
def review_answer(key: str, answer: str = Form(...), u=Depends(need("decide"))):
    old = (reviews.items.get(key) or {}).get("answer"); it = reviews.answer(key, answer, u.get("full_name") or u["username"])
    if not it: return JSONResponse({"error": "No such clip or answer"}, 404)
    vault.add("review", {"clip": key, "answer": answer, "before": old, "by": u["username"]}); teach_cameras(u["username"]); return {"ok": True}


@app.delete("/api/review/item/{key}")
def review_delete(key: str, u=Depends(need("settings"))):
    if not reviews.remove(key): return JSONResponse({"error": "Clips of alerts are deleted with the alert"}, 400)
    vault.add("review", {"clip": key, "deleted": True, "by": u["username"]}); return {"ok": True}


@app.get("/api/review/export")
def review_export(u=Depends(need("settings"))):
    p = f"{DATA}/review/export.zip"
    with export_lock: n = reviews.export(p); data = open(p, "rb").read(); os.remove(p)
    vault.add("review_export", {"clips": n, "by": u["username"]})
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="camguard_training_{time.strftime("%Y%m%d")}.zip"', "Cache-Control": "no-store"})


export_lock = threading.Lock()


@app.post("/api/models/fight")
def model_upload(file: UploadFile = File(...), u=Depends(need("settings"))):
    data = file.file.read(200_000_001)
    if len(data) > 200_000_000: return JSONResponse({"error": "The file is too big for a fight model"}, 400)
    err = gate.upload(data, u.get("full_name") or u["username"])
    if err: return JSONResponse({"error": err}, 400)
    vault.add("model", {"what": "test started", "sha256": sha(data), "by": u["username"]}); return {"ok": True}


@app.post("/api/models/fight/{action}")
def model_action(action: str, u=Depends(need("settings"))):
    if action not in ("approve", "back"): return JSONResponse({"error": "unknown"}, 404)
    err = (gate.approve if action == "approve" else gate.back)(u.get("full_name") or u["username"])
    if err: return JSONResponse({"error": err}, 400)
    teach_cameras()
    vault.add("model", {"what": "went live" if action == "approve" else "went back", "by": u["username"]})
    event("CamGuard", "New fight model is live" if action == "approve" else "Went back to the earlier fight model", "info", "system"); return {"ok": True}


@app.post("/api/incident/{iid}/{action}")
def decide(iid: int, action: str, u=Depends(need("decide")), reason: str = Form("")):
    who = u["username"]
    inc = verifier.incidents.get(iid)
    if not inc or action not in ("confirm", "reject"): return JSONResponse({"error": "unknown"}, 404)
    if inc["status"] != "pending_confirm": return {"ok": True, "result": f"already {inc['status']}"}
    inc["by"] = u.get("full_name") or who; inc["decided_t"] = time.time()
    if action == "reject":
        inc["status"] = "rejected"; inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Marked not real by {inc['by']}"})
        r = inc.get("response")
        if r and not r["verdict"]: resp.set_verdict(r, False, reason or "Checked on video", "", inc["by"]); stand_down(inc)
        vault.add("decision", {"incident": iid, "by": who, "decision": "rejected"}); save_incidents(); teach_cameras(who)
        event(inc.get("cam_name", ""), f"{inc['title']}: marked not real by {inc['by']}"); return {"ok": True, "result": "rejected"}
    inc["status"] = "confirmed"; res = send_telegram(inc, who); inc["result"] = res
    inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Confirmed by {inc['by']}.{' Telegram group: ' + res if res else ''}"})
    vault.add("decision", {"incident": iid, "by": who, "decision": "confirmed", **({"telegram": res} if res else {})}); teach_cameras(who)
    open_case(inc, u)
    r = inc.get("response")
    if r and not r["verdict"]: resp.set_verdict(r, True, reason or "Seen on video", "", inc["by"])
    start_escalation(inc)
    event(inc.get("cam_name", ""), f"{inc['title']}: confirmed by {inc['by']}, {res}", "alert"); return {"ok": True, "result": res}


@app.post("/api/ack/{iid}")
def ack(iid: int, u=Depends(need("view"))):
    """The person who was alerted says 'I have it'. Stops the escalation moving to the next person."""
    inc = verifier.incidents.get(iid); hub = HUBS.get(iid)
    if not inc: return JSONResponse({"error": "No such incident"}, 404)
    name = u.get("full_name") or u["username"]
    if hub: hub.acked[iid] = name
    inc["acked_by"] = name; inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Acknowledged by {name}"})
    vault.add("escalation", {"incident": iid, "result": f"acknowledged by {name}"}); save_incidents()
    return {"ok": True}


@app.post("/api/police/{iid}")
def police(iid: int, u=Depends(need("decide"))):
    """E5-US4: the police step exists only after a person confirmed. Simulated (no real call)."""
    inc = verifier.incidents.get(iid)
    if not inc: return JSONResponse({"error": "No such incident"}, 404)
    if inc["status"] not in ("confirmed", "escalating"): return JSONResponse({"error": "A person must confirm the alert before the police are contacted"}, 400)
    hub = HUBS.get(iid) or LiveHub(inc, playbook_for(inc["kind"])); HUBS[iid] = hub
    sent = hub.police_alert({**inc, "title": inc["title"]}, u["username"])
    if sent: inc["police"] = {"by": u.get("full_name") or u["username"], "t": time.time()}; inc.setdefault("timeline", []).append({"t": time.time(), "what": f"Police alert sent by {inc['police']['by']} (simulated)"}); save_incidents()
    return {"ok": True, "result": "Police alert sent (simulated)" if sent else "Already sent"}


@app.post("/api/duress")
def duress(note: str = Form(""), u=Depends(need_any("view", "respond"))):
    """E5-US3: a silent signal from a staff member. No sound on their phone; the control room is alerted at once."""
    name = u.get("full_name") or u["username"]
    inc = verifier.new("duress", f"Silent duress signal from {name}", "confirmed", "staff app", f"{name} pressed the silent duress button{': ' + note.strip()[:120] if note.strip() else ''}.")
    inc["cam_name"] = "Staff app"; inc["timeline"] = [{"t": time.time(), "what": f"Duress pressed by {name}"}]
    vault.add("incident", {"id": inc["id"], "kind": "duress", "title": inc["title"], "level": "confirmed", "by": u["username"]}); save_incidents()
    event("Staff app", inc["title"], "alert", "duress")
    g = my_guard(u)
    if g: inc["cam_name"] = f"{name}'s position" + (f" ({g.get('zone')})" if g.get("zone") else "")
    start_response(inc, skip=[g["id"]] if g else [])
    return {"ok": True, "id": inc["id"]}


# ---------- Staff Watch ----------
@app.get("/api/staffwatch")
def staffwatch(u=Depends(need("view"))):
    now = time.time(); desks = []
    for c in cams.values():
        if c.role != "desk": continue
        if not has(u, "staff") and c.operator.lower() not in (u["username"].lower(), (u.get("full_name") or "").lower()): continue
        desks.append({"id": c.id, "name": c.name, "operator": c.operator, "state": c.status.get("state"), **c.desk.view(now)})
    rows = [r for r in shiftlog.rows() if has(u, "staff") or r["operator"].lower() in (u["username"].lower(), (u.get("full_name") or "").lower())]
    return {"desks": desks, "report": rows, "limits": profile_cfg("staff"), "all": has(u, "staff")}


@app.post("/api/staffwatch/{cid}/ack")
def staff_ack(cid: str, u=Depends(need("view"))):
    c = cams.get(cid)
    if not c or c.role != "desk": return JSONResponse({"error": "No such desk"}, 404)
    was = c.desk.ack()
    if was: event(c.name, f"{u.get('full_name') or u['username']} answered the nudge", "info", "staff")
    return {"ok": True}


# ---------- cases (E6) ----------
CASES_PATH = f"{DATA}/cases.json"


def cases(): return jload(CASES_PATH, {})


def open_case(inc, u):
    cs = cases(); k = str(inc["id"])
    if k not in cs:
        cs[k] = {"id": inc["id"], "status": "open", "opened": time.time(), "opened_by": u.get("full_name") or u["username"], "notes": []}
        jsave(CASES_PATH, cs); vault.add("case", {"incident": inc["id"], "action": "opened", "by": u["username"]})


@app.get("/api/cases")
def list_cases(u=Depends(need("audit"))):
    out = []
    for k, c in cases().items():
        inc = verifier.incidents.get(int(k), {"title": f"Incident #{k}", "level": "", "kind": "", "t": c["opened"], "cam_name": ""})
        out.append({**c, "title": inc["title"], "level": inc.get("level"), "kind": inc.get("kind"), "t": inc.get("t"), "cam_name": inc.get("cam_name", "")})
    return sorted(out, key=lambda x: -x["opened"])


@app.get("/api/cases/{iid}")
def get_case(iid: int, u=Depends(need("audit"))):
    c = cases().get(str(iid)); inc = verifier.incidents.get(iid)
    if not c or not inc: return JSONResponse({"error": "No such case"}, 404)
    full = casemod.build_case(vault, inc)
    probs = verify_files(vault, SNAP, iid) + verify_clips(iid)
    return {"case": c, "incident": inc_public(inc), "records": [{"t": r["t"], "kind": r["kind"], "data": r["data"], "hash": r["hash"]} for r in full["timeline"]],
            "chain": full["chain"], "problems": probs, "clip": jload(f"{CLIPS}/{iid}/meta.json", None), "unmasked": unmasked(u, iid)}


@app.post("/api/cases/{iid}")
def update_case(iid: int, note: str = Form(""), status: str = Form(""), u=Depends(need("decide"))):
    cs = cases(); c = cs.get(str(iid))
    if not c: return JSONResponse({"error": "No such case"}, 404)
    who = u.get("full_name") or u["username"]
    if note.strip(): c["notes"].append({"t": time.time(), "by": who, "text": note.strip()[:1000]})
    if status in ("open", "closed"): c["status"] = status
    jsave(CASES_PATH, cs); vault.add("case", {"incident": iid, "action": "note" if note.strip() else f"status {status}", "by": u["username"]})
    return c


@app.get("/api/cases/{iid}/report", response_class=HTMLResponse)
def case_report(iid: int, u=Depends(need("audit"))):
    """E6-US4: a draft report for police or insurance. Opens as a printable page (Print, then Save as PDF)."""
    c = cases().get(str(iid)); inc = verifier.incidents.get(iid)
    if not c or not inc: return HTMLResponse("No such case", 404)
    e = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    probs = verify_files(vault, SNAP, iid) + verify_clips(iid); chain = vault.verify()
    ok = chain["ok"] and not probs; s = settings(); meta = jload(f"{CLIPS}/{iid}/meta.json", {})
    ts = lambda t: time.strftime("%d %b %Y, %H:%M:%S", time.localtime(t))
    tl = "".join(f"<tr><td>{ts(x['t'])}</td><td>{e(x['what'])}</td></tr>" for x in inc.get("timeline", []))
    esc_ = "".join(f"<li>{ts(x['t'])}: {e(x['text'])}</li>" for x in inc.get("escalation", []))
    notes = "".join(f"<li><b>{e(n['by'])}</b>, {ts(n['t'])}: {e(n['text'])}</li>" for n in c["notes"])
    frames = "".join(f'<img src="/clip/{iid}/{n}">' for n in range(0, meta.get("frames", 0), max(1, meta.get("frames", 0) // 4)))[:2000] if meta else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Incident report #{iid}</title><style>
body{{font:14px/1.55 system-ui,sans-serif;color:#111;max-width:820px;margin:32px auto;padding:0 24px}}h1{{font-size:22px;margin:0}}
.m{{color:#555}}table{{border-collapse:collapse;width:100%;margin:8px 0 18px}}td,th{{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top}}
.b{{display:inline-block;padding:3px 10px;border-radius:99px;font-weight:700;background:{'#e6f4ea' if ok else '#fde8e8'};color:{'#1e6b34' if ok else '#9b1c1c'}}}
.g img{{width:24%;margin-right:1%;border-radius:6px}}h2{{font-size:15px;margin:22px 0 6px;text-transform:uppercase;letter-spacing:.05em;color:#444}}
@media print{{button{{display:none}}}}</style></head><body>
<button onclick="print()" style="float:right;padding:8px 14px">Print or save as PDF</button>
<h1>Incident report #{iid}: {e(inc['title'])}</h1><p class="m">{e(s['site'])} · Draft prepared by CamGuard AI on {ts(time.time())} for review before it is sent.</p>
<table><tr><th>Type</th><td>{e(inc['kind'].replace('_', ' '))}</td><th>Grade</th><td>{e(inc['level'])}</td></tr>
<tr><th>Camera</th><td>{e(inc.get('cam_name', ''))}</td><th>Detected</th><td>{ts(inc['t'])}</td></tr>
<tr><th>Decision</th><td>{e(inc['status'].replace('_', ' '))}{' by ' + e(inc.get('by', '')) if inc.get('by') else ''}</td><th>Police</th><td>{'Alerted by ' + e(inc['police']['by']) if inc.get('police') else 'Not contacted'}</td></tr></table>
<h2>Summary</h2><p>{e(inc['detail'])}</p>
<h2>Timeline</h2><table>{tl or '<tr><td>No entries</td></tr>'}</table>
{f'<h2>Who was alerted</h2><ul>{esc_}</ul>' if esc_ else ''}
{f'<h2>Clip frames (faces blurred)</h2><div class="g">{frames}</div>' if frames else ''}
{f'<h2>Investigator notes</h2><ul>{notes}</ul>' if notes else ''}
<h2>Integrity</h2><p><span class="b">{'Passed' if ok else 'Failed'}</span> The evidence log ({chain.get('records', '?')} records) is hash-chained{', and the clip hash ' + meta.get('sha256', '')[:16] + '... matches' if meta and ok else ''}. {'' if ok else 'Problems: ' + e(probs or chain)}</p>
</body></html>"""


# ---------- playbooks (E5) ----------
PB_PATH = f"{DATA}/playbooks.json"


def default_playbooks():
    gs = sorted([g for g in guards() if g.get("step") in ("1", "2", "3")], key=lambda g: g["step"])
    steps = [{"who": g["name"], "channels": ["telegram", "sms", "call"], "ack_seconds": 30} for g in gs] or \
            [{"who": "Duty guard", "channels": ["telegram", "sms", "call"], "ack_seconds": 30}, {"who": "Shift supervisor", "channels": ["telegram", "call"], "ack_seconds": 30}, {"who": "Security manager", "channels": ["call", "sms"], "ack_seconds": 60}]
    A, S_ = resp.ACTIONS, resp.SLA
    return [{"id": "threat", "name": "Threat on site", "applies": ["robbery", "duress"], "steps": steps, "police": {"after_confirm": True, "automatic": False},
             "ack_s": S_["threat"]["ack"], "scene_s": S_["threat"]["scene"], "actions": A["threat"]},
            {"id": "suspicious", "name": "Suspicious activity", "applies": ["suspicious", "drill"], "steps": steps[:2], "police": {"after_confirm": True, "automatic": False},
             "ack_s": S_["suspicious"]["ack"], "scene_s": S_["suspicious"]["scene"], "actions": A["suspicious"]},
            {"id": "camera", "name": "Camera problem", "applies": ["camera_tamper", "video_fake", "camera_offline"], "steps": steps[:2], "police": {"after_confirm": False, "automatic": False},
             "ack_s": S_["camera"]["ack"], "scene_s": S_["camera"]["scene"], "actions": A["camera"]},
            {"id": "staff", "name": "Control-room staff", "applies": ["staff"], "steps": [{"who": "Shift supervisor", "channels": ["telegram", "call"], "ack_seconds": 60}], "police": {"after_confirm": False, "automatic": False},
             "ack_s": S_["staff"]["ack"], "scene_s": S_["staff"]["scene"], "actions": A["staff"]}]


def playbooks():
    p = jload(PB_PATH, None)
    return p if p else default_playbooks()


@app.get("/api/playbooks")
def get_playbooks(u=Depends(need("view"))): return playbooks()


@app.post("/api/playbooks")
async def save_playbook(request: Request, u=Depends(need("playbooks"))):
    pb = await jbody(request)
    pb["steps"] = [{"who": str(s.get("who", "")).strip()[:60], "channels": [c for c in s.get("channels", []) if c in escmod.CHANNELS],
                    "ack_seconds": max(5, min(600, int(s.get("ack_seconds") or 30)))} for s in pb.get("steps", []) if str(s.get("who", "")).strip()]
    pb["police"] = {"after_confirm": bool(pb.get("police", {}).get("after_confirm")), "automatic": bool(pb.get("police", {}).get("automatic"))}
    pb["actions"] = [str(a).strip()[:120] for a in pb.get("actions", []) if str(a).strip()][:12]
    for k, lo, hi in (("ack_s", 10, 1800), ("scene_s", 30, 3600)):
        try: pb[k] = max(lo, min(hi, int(pb.get(k) or 0))) if pb.get(k) else None
        except (TypeError, ValueError): pb[k] = None
    errs = pbmod.safety_check(pb)
    if errs: return JSONResponse({"error": "This plan is not safe yet: " + "; ".join(errs), "problems": errs}, 400)
    all_pb = playbooks(); pb["id"] = pb.get("id") or uuid.uuid4().hex[:6]; pb["name"] = str(pb.get("name") or "Plan")[:60]
    pb["applies"] = [k for k in pb.get("applies", []) if k in ("robbery", "duress", "suspicious", "drill", "camera_tamper", "video_fake", "camera_offline", "staff", "all")]
    all_pb = [p for p in all_pb if p["id"] != pb["id"]] + [pb]
    jsave(PB_PATH, all_pb); vault.add("config", {"playbook": pb["name"], "by": u["username"], "steps": len(pb["steps"])})
    return pb


@app.post("/api/playbooks/dryrun")
async def dryrun(request: Request, u=Depends(need("view"))):
    pb = await jbody(request)
    return {"problems": pbmod.safety_check(pb), "steps": pbmod.dry_run(pb, {"id": 0, "title": "Example alert", "level": "confirmed"})}


# ---------- simulator (E7) ----------
SIM_PATH = f"{DATA}/benchmark.json"
SIM = {"running": False, "progress": 0}


@app.get("/api/sim")
def sim_get(u=Depends(need("view"))): return {**SIM, "last": jload(SIM_PATH, None), "clips": [c.name for c in cams.values() if c.is_file]}


@app.post("/api/sim/run")
def sim_run(trials: int = Form(5), u=Depends(need("settings"))):
    if SIM["running"]: return {"ok": True}
    paths = [c.source for c in cams.values() if c.is_file] or [p for p in (f"{BASE}/samples/cam1.mp4", f"{BASE}/samples/cam2.mp4") if os.path.exists(p)]
    if not paths: return JSONResponse({"error": "Add a recorded clip as a camera first: the benchmark builds its tests from normal video."}, 400)
    SIM.update(running=True, progress=0)
    def job():
        try:
            r = simulator.benchmark(paths[:2], trials=max(2, min(20, trials)), progress=lambda p: SIM.update(progress=p))
            if "error" not in r: jsave(SIM_PATH, r); vault.add("benchmark", {"recall": r["summary"]["camguard_recall"], "baseline": r["summary"]["baseline_recall"], "false": r["summary"]["camguard_false"], "by": u["username"]})
            else: SIM["error"] = r["error"]
        finally: SIM.update(running=False, progress=1)
    threading.Thread(target=job, daemon=True).start(); return {"ok": True}


@app.post("/api/sim/fault/{cid}")
def sim_fault(cid: str, kind: str = Form("offline"), u=Depends(need("settings"))):
    """Fault injection on a live camera: cut its video for 8 s and check that the offline alert fires."""
    c = cams.get(cid)
    if not c: return JSONResponse({"error": "No such camera"}, 404)
    src = c.source; c.source = "/nonexistent/cut.mp4"; c.is_file = False; c.last_ok = time.time() - 4
    def restore(): time.sleep(8); c.source = src; c.is_file = isinstance(src, str) and os.path.isfile(src)
    threading.Thread(target=restore, daemon=True).start()
    event(c.name, "Fault injected: video cut for 8 seconds (simulator)", "warn")
    return {"ok": True}


# ---------- settings ----------
@app.post("/api/telegram")
def set_tg(token: str = Form(""), chat: str = Form(""), off: str = Form(""), u=Depends(need("settings"))):
    s = settings(); s.update(token="" if off else token.strip() or s["token"], chat="" if off else chat.strip() or s["chat"]); jsave(SET_PATH, s); return {"ok": True}


@app.post("/api/telegram/test")
def test_tg(u=Depends(need("settings"))):
    s = settings()
    if s["token"] and not s["chat"]:
        try: return {"result": f"The bot @{bot.username()} works. Now each guard turns on their phone under Me."}
        except Exception as e: return {"result": f"The bot did not answer: {bot.plain(e)}"}
    return {"result": send_telegram({"title": "TEST message", "level": "-", "detail": "setup check", "t": time.time()}, "setup")}


@app.get("/api/site")
def get_site(u=Depends(need("view"))):
    s = settings()
    return {"site": s["site"], "profile": s["profile"], "duty_phone": s["duty_phone"], "profiles": PROFILES,
            "staff": profile_cfg("staff"), "scene": profile_cfg("scene"), "auto_dispatch": s.get("auto_dispatch", True), "mode": s["mode"], "keep_days": s["keep_days"]}


@app.post("/api/site")
async def set_site(request: Request, u=Depends(need("settings"))):
    j = await jbody(request); s = settings()
    if j.get("profile") in PROFILES: s["profile"] = j["profile"]
    if j.get("mode") in ("solo", "team"): s["mode"] = j["mode"]
    if j.get("onboarded"): s["onboarded"] = True
    for k in ("site", "duty_phone"):
        if k in j: s[k] = str(j[k]).strip()[:80]
    if "auto_dispatch" in j: s["auto_dispatch"] = bool(j["auto_dispatch"])
    if "keep_days" in j:
        try: s["keep_days"] = max(0, min(3650, int(j["keep_days"] or 0)))
        except (TypeError, ValueError): return JSONResponse({"error": "Days must be a whole number"}, 400)
    for k in ("staff", "scene"):
        if isinstance(j.get(k), dict): s[k] = {a: float(b) for a, b in j[k].items() if str(b).strip() and float(b) > 0}
    jsave(SET_PATH, s)
    if "keep_days" in j: _clean_now.set()
    for c in cams.values(): c.desk.cfg.update(profile_cfg("staff")); c.scene.cfg.update(profile_cfg("scene"))
    vault.add("config", {"site": s["site"], "profile": s["profile"], "by": u["username"]}); return get_site(u)


# ---------- is CamGuard running, and removing old videos ----------
def owners_tell(text):
    """Every administrator phone that asked for warnings, plus the group chat."""
    for k in list(jload(TG_PATH, {})):
        if k.startswith("owner:"): bot.tell(k, text)
    s = settings()
    if s["token"] and s["chat"]:
        try: bot.call("sendMessage", chat_id=s["chat"], text=text)
        except Exception: pass


def was_off(t0, t1):
    f = lambda t: time.strftime("%d %b %H:%M", time.localtime(t))
    msg = f"CamGuard was off for {upkeep.span(t1 - t0)}, from {f(t0)} to {f(t1)}. Nothing was watched in that time."
    event("CamGuard", msg, "alert", "system"); owners_tell(f"{settings()['site']}: {msg}")


beat = upkeep.Heartbeat(f"{DATA}/alive.json", lambda: settings()["watch_url"], was_off)


def clean_old(by="CamGuard (automatic)"):
    days = settings()["keep_days"]; old = upkeep.expired(list(verifier.incidents.values()), cases(), days); reviews.clean(days)
    if not old: return 0
    vault.add("expired", {"incidents": [i["id"] for i in old], "days": days, "by": by})      # logged first: a crash half way must not look like tampering
    for i in old:
        upkeep.remove_media(i["id"], SNAP, CLIPS); i["snap"] = None; i["clip"] = 0; i["media_expired"] = time.time()
        i.setdefault("timeline", []).append({"t": time.time(), "what": f"Photo and clip deleted after {days} day{'s' if days > 1 else ''}"})
    save_incidents(); event("CamGuard", f"Deleted the photos and clips of {len(old)} old alert{'s' if len(old) > 1 else ''} (over {days} day{'s' if days > 1 else ''})", "info", "system")
    return len(old)


_clean_now = threading.Event()


LOG_OK = {"ok": None}


def _log_check():
    """The home page says the evidence log is intact only because this looked."""
    while True:
        try: LOG_OK["ok"] = vault.verify()["ok"]
        except Exception: LOG_OK["ok"] = False
        time.sleep(60)


def _cleaner():
    _clean_now.wait(60)
    while True:
        try: clean_old()
        except Exception as e: print("cleaner:", type(e).__name__, e)
        _clean_now.clear(); _clean_now.wait(3600)


@app.get("/api/upkeep")
def upkeep_get(days: int = 0, u=Depends(need("settings"))):
    s = settings(); inc = list(verifier.incidents.values())
    return {"watch": bool(s["watch_url"]), "watch_ok": beat.ok, "watch_error": beat.error, "keep_days": s["keep_days"],
            "would_delete": len(upkeep.expired(inc, cases(), days)), "with_media": sum(1 for i in inc if i.get("snap") or i.get("clip")),
            "bot": bool(s["token"]), "phone": bool(bot.linked(f"owner:{u['id']}"))}


@app.post("/api/upkeep/watch")
def upkeep_watch(url: str = Form(""), off: str = Form(""), u=Depends(need("settings"))):
    s = settings(); url = url.strip()
    if off: url = ""
    elif not re.fullmatch(r"https://[^\s/@]+/\S+", url): return JSONResponse({"error": "Paste the full address. It starts with https://"}, 400)
    elif not beat.call(url): return JSONResponse({"error": beat.error}, 400)
    s["watch_url"] = url; jsave(SET_PATH, s)
    if not url: beat.call()
    vault.add("config", {"action": "outside watch " + ("on" if url else "off"), "by": u["username"]}); return {"ok": True}


@app.post("/api/upkeep/phone")
def upkeep_phone(off: str = Form(""), u=Depends(need("settings"))):
    key = f"owner:{u['id']}"
    if off: bot.unlink(key); return {"ok": True}
    if not settings()["token"]: return JSONResponse({"error": "Connect Telegram first"}, 400)
    try: return {"ok": True, "link": bot.link(key)}
    except Exception as e: return JSONResponse({"error": f"Telegram did not answer: {bot.plain(e)}"}, 502)


# ---------- camera health board ----------
@app.get("/api/health")
def health(u=Depends(need("view"))):
    now = time.localtime(); out = []
    for c in cams.values():
        h = HEALTH.get(c.name, {})
        days = []
        for d in range(6, -1, -1):
            day = time.strftime("%Y%m%d", time.localtime(time.time() - d * 86400))
            b = [v for k, v in h.items() if k.startswith(day)]
            up, tot = sum(x[0] for x in b), sum(x[1] for x in b)
            days.append({"day": day, "uptime": round(100 * up / tot, 1) if tot else None})
        hrs = [v for k, v in h.items() if k >= time.strftime("%Y%m%d%H", time.localtime(time.time() - 86400))]
        up, tot = sum(x[0] for x in hrs), sum(x[1] for x in hrs)
        incs = [i for i in verifier.incidents.values() if i.get("cam") == c.id and i["kind"] in ("camera_tamper", "video_fake", "camera_offline")]
        out.append({**cam_json(c), "uptime_24h": round(100 * up / tot, 1) if tot else None, "days": days,
                    "issues_7d": len([i for i in incs if time.time() - i["t"] < 7 * 86400]), "last_issue": max([i["t"] for i in incs], default=None)})
    return out


# ---------- accounts, roles, audit ----------
def public(u): return {**u, "role_label": ROLES[u["role"]]["label"], "perms": sorted(ROLES[u["role"]]["perms"])}


def ring_of(request):
    """Accounts already signed in on this device (like a phone's account switcher): uid -> session token."""
    out = {}
    for t in (request.cookies.get("cg_ring", "") if request else "").split():
        u = auth.user_from_token(t)
        if u: out[u["id"]] = t
    return out


def start_session(resp: Response, u, request=None):
    tok = auth.token(u["id"]); ring = ring_of(request); ring[u["id"]] = tok
    resp.set_cookie("cg_session", tok, httponly=True, samesite="strict", max_age=SESSION_HOURS * 3600)
    resp.set_cookie("cg_ring", " ".join(list(ring.values())[-5:]), httponly=True, samesite="strict", max_age=SESSION_HOURS * 3600)


@app.get("/api/accounts")
def accounts(request: Request):
    cur = auth.user_from_token(request.cookies.get("cg_session", ""))
    out = []
    for uid, t in ring_of(request).items():
        u = auth.user_from_token(t)
        out.append({"id": u["id"], "full_name": u["full_name"], "username": u["username"], "role": u["role"],
                    "role_label": ROLES[u["role"]]["label"], "current": bool(cur and cur["id"] == u["id"])})
    return out


@app.post("/api/switch")
def switch_account(request: Request, uid: int = Form(0)):
    """One tap to another account that already signed in on this device. Anyone else needs their password."""
    tok = ring_of(request).get(uid)
    if not tok: return JSONResponse({"error": "That account is not signed in on this device. Sign in with its password."}, 403)
    u = auth.user_from_token(tok); vault.add("account", {"action": "switched account", "user": u["username"]})
    r = JSONResponse({"ok": True, "role": u["role"]}); r.set_cookie("cg_session", tok, httponly=True, samesite="strict", max_age=SESSION_HOURS * 3600); return r


@app.get("/api/me")
def me(request: Request):
    u = auth.user_from_token(request.cookies.get("cg_session", ""))
    s = settings()
    return {"setup": auth.count() == 0, "user": public(u) if u else None,
            "onboarded": bool(s.get("onboarded") or cams or guards()), "mode": s["mode"],
            "roles": {k: v["label"] for k, v in ROLES.items()}}


@app.post("/api/setup")
def setup(request: Request, response: Response, username: str = Form(""), full_name: str = Form(""), password: str = Form("")):
    if auth.count() > 0: raise HTTPException(403, "Already set up")
    u, err = auth.create(username, full_name, "admin", password)
    if err: return JSONResponse({"error": err}, 400)
    vault.add("account", {"action": "first administrator created", "user": u["username"]})
    r = JSONResponse({"ok": True}); start_session(r, u, request); return r


@app.post("/api/login")
def login(request: Request, username: str = Form(""), password: str = Form("")):
    u, err = auth.login(username, password, request.client.host if request.client else "")
    if err:
        vault.add("account", {"action": "failed login", "user": username.strip().lower()[:32]})
        return JSONResponse({"error": err}, 401)
    vault.add("account", {"action": "login", "user": u["username"], "role": u["role"]})
    r = JSONResponse({"ok": True}); start_session(r, u, request); return r


@app.post("/api/logout")
def logout(request: Request):
    u = auth.user_from_token(request.cookies.get("cg_session", ""))
    if u: vault.add("account", {"action": "logout", "user": u["username"]})
    ring = ring_of(request); ring.pop(u["id"] if u else None, None)
    r = JSONResponse({"ok": True}); r.delete_cookie("cg_session")
    if ring: r.set_cookie("cg_ring", " ".join(ring.values()), httponly=True, samesite="strict", max_age=SESSION_HOURS * 3600)
    else: r.delete_cookie("cg_ring")
    return r


@app.post("/api/password")
def change_pw(request: Request, old: str = Form(""), new: str = Form(""), u=Depends(need(None))):
    err = auth.change_password(u["id"], old, new)
    if err: return JSONResponse({"error": err}, 400)
    vault.add("account", {"action": "password changed", "user": u["username"]})
    r = JSONResponse({"ok": True}); start_session(r, u, request); return r          # this device stays signed in, the others do not


@app.post("/api/password/check")
def pw_check(password: str = Form(""), username: str = Form("")):
    return {"missing": password_problems(password, username)}


@app.get("/api/users")
def users(u=Depends(need("users"))): return [public(x) for x in auth.list()]


@app.get("/api/people")
def people(u=Depends(need("view"))):
    """Names only, for choosing the operator of a desk camera."""
    return [{"username": x["username"], "full_name": x["full_name"], "role": x["role"]} for x in auth.list() if x["active"]]


@app.post("/api/users")
def add_user(username: str = Form(""), full_name: str = Form(""), role: str = Form("operator"), password: str = Form(""), u=Depends(need("users"))):
    n, err = auth.create(username, full_name, role, password)
    if err: return JSONResponse({"error": err}, 400)
    vault.add("account", {"action": "user created", "user": n["username"], "role": role, "by": u["username"]}); return {"ok": True}


@app.post("/api/users/{uid}")
def edit_user(uid: int, role: str = Form(""), active: str = Form(""), new_password: str = Form(""), u=Depends(need("users"))):
    t = auth.get(uid)
    if not t: return JSONResponse({"error": "No such user"}, 404)
    losing_admin = t["role"] == "admin" and ((role and role != "admin") or active == "0")
    if losing_admin and auth.active_admins() <= 1: return JSONResponse({"error": "At least one active administrator must remain"}, 400)
    if new_password:
        err = auth.set_password(uid, new_password)
        if err: return JSONResponse({"error": err}, 400)
    err = auth.update(uid, role or None, None if active == "" else active == "1")
    if err: return JSONResponse({"error": err}, 400)
    vault.add("account", {"action": "user changed", "user": t["username"], "role": role or t["role"], "active": active, "password_reset": bool(new_password), "by": u["username"]}); return {"ok": True}


@app.delete("/api/users/{uid}")
def del_user(uid: int, u=Depends(need("users"))):
    t = auth.get(uid)
    if not t: return JSONResponse({"error": "No such user"}, 404)
    if t["id"] == u["id"]: return JSONResponse({"error": "You cannot delete your own account"}, 400)
    if t["role"] == "admin" and auth.active_admins() <= 1: return JSONResponse({"error": "At least one active administrator must remain"}, 400)
    auth.delete(uid); bot.unlink(f"owner:{uid}"); vault.add("account", {"action": "user deleted", "user": t["username"], "by": u["username"]}); return {"ok": True}


@app.get("/api/audit")
def audit(u=Depends(need("audit"))):
    recs = vault.records()
    return {"verify": vault.verify(), "file_problems": verify_files(vault, SNAP) + verify_clips(), "total": len(recs), "records": recs[-400:][::-1]}


@app.get("/")
def index(): return FileResponse(f"{BASE}/static/index.html")


@app.get("/staff")
def staff_page(): return FileResponse(f"{BASE}/static/staff.html")


@app.get("/owner")
def owner_page(): return FileResponse(f"{BASE}/static/owner.html")


load_incidents()
load_cams(); teach_cameras()
beat.start(); threading.Thread(target=_log_check, daemon=True).start(); threading.Thread(target=_cleaner, daemon=True).start()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), timeout_graceful_shutdown=2)      # Ctrl+C stops at once even with the page open
