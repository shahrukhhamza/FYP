"""Staff Watch: is the person at the monitoring desk awake and doing the job?

One DeskWatch per desk camera. Each analysed frame gives the people seen (YOLOv8 pose keypoints) and the phones
seen (YOLOv8 COCO class 'cell phone'). From that we judge one of these states for the operator:

  attentive   at the desk, face up, eyes open, looking at the screens
  away        nobody in the desk area
  asleep      eyes closed or head down on the desk
  phone       a phone in the operator's hands
  looking     head turned away from the screens

A state only counts once it has lasted its limit (for example 20 s asleep), so a blink or a quick glance never
raises anything. Then: first a NUDGE on the operator's own screen; if the state is still there after the
grace time, an ESCALATION to the supervisor. Every second is added to the shift report.
"""
import time
from collections import deque
from .vision import in_poly, haar_eyes_open
from . import eyes

DEFAULTS = {"sleep_s": 20, "away_s": 60, "phone_s": 20, "look_s": 30, "grace_s": 20}
STATES = ("attentive", "away", "asleep", "phone", "looking")
LABEL = {"attentive": "Attentive", "away": "Away from desk", "asleep": "Eyes closed or head down",
         "phone": "Using a phone", "looking": "Not facing the screens", "starting": "Starting"}
LIMIT = {"away": "away_s", "asleep": "sleep_s", "phone": "phone_s", "looking": "look_s"}


def judge(people, phones, bgr, zone=None, w=1, h=1):
    """Returns (raw_state, operator_box, eyes_open or None). people: list of (box, kp). phones: list of boxes. zone in 0..1 units."""
    best = None
    for box, kp in people:
        cx, cy = (box[0] + box[2]) / 2 / w, (box[1] + box[3]) / 2 / h
        if zone and not in_poly((cx, cy), zone): continue
        area = (box[2] - box[0]) * (box[3] - box[1])
        if best is None or area > best[2]: best = (box, kp, area)
    if best is None: return "away", None, None
    box, kp, _ = best
    nose, le, re_, ls, rs = kp[0], kp[1], kp[2], kp[5], kp[6]
    bh = max(1.0, box[3] - box[1])
    for p in phones:                                     # a phone held inside the operator's upper body
        px, py = (p[0] + p[2]) / 2, (p[1] + p[3]) / 2
        if box[0] <= px <= box[2] and box[1] <= py <= box[1] + bh * 0.85: return "phone", box, None
    shoulders = ls[2] > 0.4 and rs[2] > 0.4
    if shoulders:
        sh_y = (ls[1] + rs[1]) / 2; sw = abs(ls[0] - rs[0]) + 1e-6
        face_gone = max(nose[2], le[2], re_[2]) < 0.3
        head_down = nose[2] > 0.3 and nose[1] > sh_y - 0.08 * sw
        if face_gone or head_down: return "asleep", box, None
        if nose[2] > 0.4 and abs(nose[0] - (ls[0] + rs[0]) / 2) > 0.55 * sw: return "looking", box, None
    eo = eyes.eyes_open(bgr, kp) if eyes.ready() else haar_eyes_open(bgr, kp)
    return ("closed_eyes" if eo is False else "attentive"), box, eo


class DeskWatch:
    def __init__(self, cam_id, cfg=None):
        self.cam_id = cam_id
        self.cfg = {**DEFAULTS, **(cfg or {})}
        self.state, self.since = "starting", time.time()
        self.cand, self.cand_since = None, None
        self.eyes = deque(maxlen=15)                     # recent eye judgements (True = closed)
        self.nudge = None                                # {"state", "t"} while a nudge is open
        self.escalated = False
        self.last_tick = None
        self.box = None
        self.eyes_seen = None                            # last time open eyes were found: the eye check is only
                                                         # trusted for a camera that can actually see this operator's eyes

    def step(self, people, phones, bgr, now, zone=None):
        raw, self.box, eo = judge(people, phones, bgr, zone, bgr.shape[1], bgr.shape[0])
        if eo: self.eyes_seen = now
        trusted = self.eyes_seen is not None and now - self.eyes_seen < 300
        self.eyes.append(raw == "closed_eyes" and trusted)
        if raw == "closed_eyes":                         # eyes closed in most recent looks = asleep, else a blink
            raw = "asleep" if sum(self.eyes) >= 0.7 * self.eyes.maxlen else "attentive"
        # the raw state must hold for 2 s before it replaces the current one (stops flicker)
        if raw != self.cand: self.cand, self.cand_since = raw, now
        if raw != self.state and now - self.cand_since >= 2.0:
            self.state, self.since = raw, self.cand_since
        events = []
        dur = now - self.since
        if self.state in LIMIT and dur >= self.cfg[LIMIT[self.state]]:
            if self.nudge is None:
                self.nudge = {"state": self.state, "t": now}; events.append(("nudge", self.state, dur))
            elif not self.escalated and now - self.nudge["t"] >= self.cfg["grace_s"]:
                self.escalated = True; events.append(("escalate", self.state, dur))
        elif self.state == "attentive" and self.nudge is not None:
            events.append(("recovered", self.nudge["state"], now - self.nudge["t"]))
            self.nudge, self.escalated = None, False
        return events

    def ack(self):
        """Operator pressed 'I'm here'. The nudge closes; if the state goes on, it starts counting again."""
        was = self.nudge
        self.nudge, self.escalated = None, False
        self.since = time.time()
        return was

    def view(self, now):
        return {"state": self.state, "label": LABEL.get(self.state, self.state), "for_s": round(now - self.since),
                "nudge": self.nudge, "escalated": self.escalated, "limits": self.cfg}


class ShiftLog:
    """Seconds spent in each state per operator per day, plus nudges and escalations. Saved to JSON by the app."""
    def __init__(self, data=None):
        self.d = data or {}

    def _row(self, day, desk, operator):
        k = f"{day}|{desk}"
        r = self.d.setdefault(k, {"day": day, "desk": desk, "operator": operator, "nudges": 0, "escalations": 0,
                                  **{s: 0.0 for s in STATES}})
        r["operator"] = operator or r["operator"]
        return r

    def add(self, day, desk, operator, state, secs):
        if state in STATES: self._row(day, desk, operator)[state] += secs

    def count(self, day, desk, operator, what):
        self._row(day, desk, operator)[what] += 1

    def rows(self, days=7):
        out = sorted(self.d.values(), key=lambda r: (r["day"], r["desk"]), reverse=True)
        keep = sorted({r["day"] for r in out}, reverse=True)[:days]
        res = []
        for r in out:
            if r["day"] not in keep: continue
            total = sum(r[s] for s in STATES) or 1
            res.append({**r, "attention_pct": round(100 * r["attentive"] / total, 1), "watched_s": round(total)})
        return res
