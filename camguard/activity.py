"""Suspicious activity for hostels, Safe City streets and site perimeters.

Zones and lines are drawn per camera in Setup, in 0..1 units of the picture, so they survive a resolution change.
  restricted  anyone inside is reported
  curfew      anyone inside during the zone's hours (for example 23:00-06:00) is reported
  loiter      someone who stays inside longer than loiter_s is reported (see stay.py)
  entry       two different people entering within 3 s is reported as possible tailgating
  boundary    (a line along the top of a wall or fence) a person whose hips or knees rise above it is climbing
Fights: the trained model in fight.py. Without its file: two people close together with fast arm movement for about 2 s.
Unattended object: a bag, backpack or suitcase that stays still with nobody near it for unattended_s.
Other objects, and bags the model does not recognise: left_objects() in litter.py.

Every rule reports at most once per person per zone (or once per object), so one event never floods the queue.
"""
import time
from collections import defaultdict, deque
import numpy as np
from .stay import StayWatch
from .vision import in_poly, line_y_at, in_window

DEFAULTS = {"loiter_s": 60, "unattended_s": 60, "fight_s": 2.0, "tailgate_s": 3.0}
FAR_S = 20
BAGS = {24: "backpack", 26: "handbag", 28: "suitcase"}
TITLE = {"restricted": "Person in restricted area", "curfew": "Person in area after hours", "loiter": "Loitering",
         "entry": "Possible tailgating", "climb": "Climbing a wall or fence", "fight": "Possible fight",
         "unattended": "Unattended bag"}
LEVEL = {"restricted": "likely", "curfew": "likely", "loiter": "possible", "entry": "possible", "climb": "likely",
         "fight": "likely", "unattended": "likely"}


def far_people(near, far, names):
    """Adds the people the pose model missed, usually because they are far from the camera.
    near: (id, box, keypoints) from the pose model; far: (id, box) from the person detector. Keypoints are None for added people.
    names: two dicts kept per camera. They give a person one id in both models, so nobody is reported twice."""
    by_pose, by_det = names
    if len(by_pose) + len(by_det) > 5000: by_pose.clear(); by_det.clear()
    out, extra = [], []
    match = {}
    for d, b in far:
        best = max(near, key=lambda p: _overlap(p[1], b), default=None)
        if best is not None and _overlap(best[1], b) > 0.5: match[best[0]] = d
        else: extra.append((d, b))
    for p, b, kp in near:
        d = match.get(p)
        if p not in by_pose: by_pose[p] = by_det.get(d, f"p{p}")
        if d is not None: by_det.setdefault(d, by_pose[p])
        out.append((by_pose[p], b, kp))
    used = {i for i, _, _ in out}
    for d, b in extra:
        n = by_det.setdefault(d, f"d{d}")
        if n not in used: out.append((n, b, None))
    return out


def _overlap(a, b):
    """Shared area divided by the smaller box: 1.0 when one box is inside the other."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    return w * h / max(1.0, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


class SceneWatch:
    def __init__(self, cam_id, cfg=None):
        self.cam_id = cam_id
        self.cfg = {**DEFAULTS, **(cfg or {})}
        self.first_seen = defaultdict(dict)          # zone id -> track id -> time first seen inside
        self.stays = defaultdict(StayWatch)          # loitering zone id -> how long each person has been there
        self.reported = set()                        # (rule, zone, track)
        self.entries = defaultdict(deque)            # zone id -> deque of (t, track) entering
        self.inside_prev = defaultdict(set)
        self.wrists = defaultdict(lambda: deque(maxlen=8))   # track -> (t, wrist points)
        self.zone_hit = {}                           # zone id -> last time anyone was inside
        self.fight_since = None
        self.climb_since = {}
        self.bags = {}                               # track -> {"pos", "since", "still_since"}
        self.marks = []                              # boxes to draw for the last frame

    def step(self, people, bags, w, h, zones, lines, now, clock=None, fight_rule=True, looks=None):
        """people: list of (track_id, box, kp); bags: list of (track_id, box, cls), or None when bags were not looked for this frame.
        looks: {track_id: stay.look(...)}, used to keep counting for a loitering person who gets a new number. Returns list of findings."""
        clock = clock or time.strftime("%H:%M")
        out, self.marks = [], []
        feet = {tid: ((b[0] + b[2]) / 2 / w, b[3] / h) for tid, b, _ in people}
        far = {tid for tid, _, kp in people if kp is None}
        for z in zones:
            zt, zid, pts = z.get("type"), z.get("id"), z.get("pts", [])
            if zt not in ("restricted", "curfew", "loiter", "entry"): continue
            inside = {tid for tid, p in feet.items() if in_poly(p, pts)}
            active = zt != "curfew" or in_window(z.get("start"), z.get("end"), clock)
            for tid in inside: self.first_seen[zid].setdefault(tid, now)
            for tid in list(self.first_seen[zid]):
                if tid not in inside: del self.first_seen[zid][tid]
            if zt in ("restricted", "curfew") and active:
                for tid in sorted(inside, key=str):
                    # a far person can get a new id from the tracker, so far people share one report per zone until it is quiet for FAR_S
                    if tid in far and now - self.zone_hit.get(zid, -1e9) < FAR_S: self.reported.add((zt, zid, tid))
                    out += self._once(zt, zid, tid, f"{TITLE[zt]}: {z.get('name', zt)}")
                if inside: self.zone_hit[zid] = now
            if zt == "loiter":
                lim = float(z.get("seconds") or self.cfg["loiter_s"])
                here = [(tid, ((b[0] + b[2]) / 2, b[3]), b[3] - b[1], (looks or {}).get(tid)) for tid, b, _ in people if tid in inside]
                for st, sec in self.stays[zid].step(here, now):
                    if sec >= lim and not st["told"]:
                        st["told"] = True
                        out.append({"rule": "loiter", "title": f"Loitering for over {int(lim)} s: {z.get('name', 'zone')}", "level": LEVEL["loiter"], "zone": zid})
            if zt == "entry":
                q = self.entries[zid]
                for tid in inside - self.inside_prev[zid] - far: q.append((now, tid))      # counting pairs needs steady ids
                while q and now - q[0][0] > self.cfg["tailgate_s"]: q.popleft()
                if len({t for _, t in q}) >= 2:
                    out += self._once("entry", zid, f"{int(now // 10)}", f"Two people entered together: {z.get('name', 'entry')}")
            self.inside_prev[zid] = inside
        for ln in lines:                                 # climbing: hips or knees above the wall-top line
            pts = ln.get("pts", [])
            if len(pts) != 2: continue
            for tid, b, kp in people:
                up = False
                for j in (11, 12, 13, 14):
                    if kp is not None and kp[j][2] > 0.35:
                        ly = line_y_at(pts, kp[j][0] / w)
                        if ly is not None and kp[j][1] / h < ly: up = True
                key = (ln.get("id"), tid)
                if up:
                    self.climb_since.setdefault(key, now)
                    if now - self.climb_since[key] >= 1.0:
                        out += self._once("climb", ln.get("id"), tid, f"Climbing over {ln.get('name', 'the boundary')}"); self.marks.append(b)
                else: self.climb_since.pop(key, None)
        if fight_rule: out += self._fight(people, now)          # off when the trained fight model is loaded
        if bags is not None: out += self._unattended(people, bags, w, h, now)
        return out

    def _once(self, rule, zone, tid, title):
        k = (rule, zone, tid)
        if k in self.reported: return []
        self.reported.add(k)
        if len(self.reported) > 5000: self.reported = set(list(self.reported)[-2000:])
        return [{"rule": rule, "title": title, "level": LEVEL[rule], "zone": zone}]

    def _fight(self, people, now):
        speed = {}
        for tid, b, kp in people:
            if kp is None: continue
            pts = [(kp[j][0], kp[j][1]) for j in (9, 10) if kp[j][2] > 0.35]
            if not pts: continue
            q = self.wrists[tid]; q.append((now, np.mean(pts, axis=0), b[3] - b[1]))
            if len(q) >= 3:
                dt = q[-1][0] - q[0][0]
                if dt > 0: speed[tid] = float(np.linalg.norm(q[-1][1] - q[0][1])) / dt / max(1.0, q[-1][2])
        close = False
        ps = [(tid, b) for tid, b, _ in people]
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)):
                (ta, a), (tb, b) = ps[i], ps[j]
                ca, cb = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                width = max(a[2] - a[0], b[2] - b[0])
                if abs(ca[0] - cb[0]) < 1.2 * width and abs(ca[1] - cb[1]) < 0.5 * max(a[3] - a[1], b[3] - b[1]) \
                        and max(speed.get(ta, 0), speed.get(tb, 0)) > 1.2:
                    close = True; self.marks += [a, b]
        if close:
            self.fight_since = self.fight_since or now
            if now - self.fight_since >= self.cfg["fight_s"]:
                return self._once("fight", "scene", f"{int(self.fight_since)}", "Possible fight: fast arm movement between people close together")
        else: self.fight_since = None
        return []

    def _unattended(self, people, bags, w, h, now):
        out, seen = [], set()
        for tid, b, cls in bags:
            seen.add(tid)
            c = np.array([(b[0] + b[2]) / 2 / w, (b[1] + b[3]) / 2 / h])
            s = self.bags.get(tid)
            if s is None or np.linalg.norm(c - s["pos"]) > 0.03:
                self.bags[tid] = {"pos": c, "still_since": now, "name": BAGS.get(cls, "bag")}; continue
            near = any(np.linalg.norm(c - np.array([(p[0] + p[2]) / 2 / w, p[3] / h])) < 0.18 for _, p, _ in people)
            if near: s["still_since"] = now
            elif now - s["still_since"] >= self.cfg["unattended_s"]:
                out += self._once("unattended", "scene", tid, f"Unattended {s['name']} for over {int(self.cfg['unattended_s'])} s"); self.marks.append(b)
        for tid in list(self.bags):
            if tid not in seen and now - self.bags[tid]["still_since"] > 10: del self.bags[tid]
        return out
