"""Incident response: what happens after the camera sees something.

Every alert gets a response record. The nearest guard on shift is sent at once (no waiting for the control room),
must answer within a time limit or the next guard is sent, reports "on my way" and "on scene", gives the verdict
(real incident or normal activity) and closes it with what was done. The control room can do every step too.
All functions here are pure (no I/O) so they can be unit-tested; app.py stores the record and sends the messages."""
import time

STAGES = ["detected", "dispatched", "acknowledged", "on_scene", "verdict", "closed"]
STAGE_LABEL = {"detected": "Detected", "dispatched": "Guard alerted", "acknowledged": "On the way", "on_scene": "On scene",
               "verdict": "Verdict", "closed": "Closed"}

# kind of alert -> response class
CLASS = {"robbery": "threat", "duress": "threat", "suspicious": "suspicious", "camera_tamper": "camera", "video_fake": "camera",
         "camera_offline": "camera", "staff": "staff", "drill": "suspicious"}

# seconds allowed to answer (ack) and to reach the place (scene), per class
SLA = {"threat": {"ack": 30, "scene": 120}, "suspicious": {"ack": 60, "scene": 180},
       "camera": {"ack": 120, "scene": 600}, "staff": {"ack": 60, "scene": 120}}

BRIEF = {"threat": "Possible threat. Do not approach alone. Keep distance, watch and report. Backup is being told.",
         "suspicious": "Go and check. Ask the person for ID and the reason they are there. Stay polite and keep the radio on.",
         "camera": "Go to the camera. Check the lens, cable and power. Report what you find.",
         "staff": "Go to the monitoring desk and check on the operator."}

ACTIONS = {"threat": ["Do not approach alone; wait for a second guard", "Lock the main gate", "Keep residents and staff inside",
                      "Call the police (15) once the threat is real"],
           "suspicious": ["Ask for ID and reason", "Escort the person out or to the warden", "Check the area for others"],
           "camera": ["Check lens, cable and power", "Clean or re-aim the camera", "Confirm the picture is back on screen"],
           "staff": ["Go to the desk", "Wake or replace the operator", "Write it in the shift log"]}

# some suspicious activity needs its own advice: nobody should walk up to a fight and ask for ID
BY_RULE = {"fight": {"brief": "Possible fight. Do not step in between them. Keep distance, call out loudly and wait for a second guard.",
                     "sla": {"ack": 30, "scene": 120},
                     "actions": ["Do not step in alone; wait for a second guard", "Move other people away", "Call an ambulance (1122) if anyone is hurt",
                                 "Call the police (15) if it does not stop"]},
           "unattended": {"brief": "A bag was left alone. Do not touch or move it. Keep people away and look for the owner.",
                          "sla": {"ack": 60, "scene": 180},
                          "actions": ["Do not touch or move the bag", "Keep people away from it", "Look for the owner", "Call the police (15) if no owner is found"]},
           "fall": {"brief": "Someone fell and stays down. Go there now, check if they answer and do not move them.",
                    "sla": {"ack": 30, "scene": 120},
                    "actions": ["Check if the person answers and breathes", "Call an ambulance (1122)", "Do not move the person", "Keep people back until help comes"]},
           "litter": {"brief": "Someone dropped a thing and walked away. Check the picture, speak politely and ask them to pick it up.",
                      "actions": ["Check what was dropped", "Ask the person to pick it up", "Have the place cleaned"]}}

REAL_ACTIONS = ["Person stopped and handed over", "Person sent away", "Police called", "Area secured", "Camera fixed",
                "Operator replaced", "Other"]
FALSE_REASONS = ["Resident or staff member", "Visitor with permission", "Animal, shadow or light", "Test or drill",
                 "Camera glitch", "Other"]


def klass(kind): return CLASS.get(kind, "suspicious")


def new(inc, now=None, sla=None, actions=None):
    now = now or time.time(); k = klass(inc["kind"]); own = BY_RULE.get(inc.get("rule"), {}); sla = sla or SLA[k]
    if own:
        sla = {**sla, **{n: min(sla[n], v) for n, v in own.get("sla", {}).items()}}                    # a shorter limit set by the site stays
        if not actions or list(actions) == ACTIONS[k]: actions = own["actions"]      # steps the site wrote itself stay
    return {"stage": "detected", "t": {"detected": inc.get("t", now)}, "class": k, "sla": dict(sla),
            "brief": own.get("brief") or BRIEF[k], "guard": None, "tried": [], "checklist": [{"text": a, "done": False} for a in (actions or ACTIONS[k])],
            "verdict": None, "closed": None, "overdue": None, "log": []}


def note(r, text, now=None):
    r["log"].append({"t": now or time.time(), "text": text})


def pick_guard(guards, cam_name, tried=()):
    """The next guard to send: covers this camera and is on shift first, then anyone on shift. Never one already tried."""
    pool = [g for g in guards if g.get("id") not in tried and g.get("status", "On shift") not in ("Off duty", "Off shift")]
    def score(g):
        return (0 if cam_name in (g.get("cams") or []) else 1, 0 if g.get("status", "On shift") == "On shift" else 1, str(g.get("step") or "9"))
    pool.sort(key=score)
    return pool[0] if pool else None


def dispatch(r, guard, by="CamGuard (automatic)", now=None):
    now = now or time.time()
    r["guard"] = {"id": guard.get("id"), "name": guard.get("name"), "username": guard.get("username", ""), "phone": guard.get("phone", ""), "t": now}
    if guard.get("id") and guard["id"] not in r["tried"]: r["tried"].append(guard["id"])
    r["stage"] = "dispatched"; r["t"]["dispatched"] = now; r["t"].pop("acknowledged", None); r["t"].pop("on_scene", None); r["overdue"] = None; r["escalated"] = False
    note(r, f"{guard.get('name')} sent by {by}", now)


def advance(r, stage, by, now=None):
    """Guard reports progress. Stages only move forward."""
    now = now or time.time()
    if stage not in ("acknowledged", "on_scene"): raise ValueError("unknown stage")
    if r["closed"]: return False
    if STAGES.index(stage) <= STAGES.index(r["stage"]) and r["stage"] != "detected": return False
    if stage == "on_scene" and "acknowledged" not in r["t"]: r["t"]["acknowledged"] = now
    r["t"][stage] = now
    if STAGES.index(r["stage"]) < STAGES.index(stage): r["stage"] = stage
    r["overdue"] = None
    note(r, f"{by}: {'on the way' if stage == 'acknowledged' else 'on scene'}", now)
    return True


def set_verdict(r, real, reason, note_text, by, now=None):
    now = now or time.time()
    if r["verdict"]: return False
    r["verdict"] = {"real": bool(real), "reason": reason, "note": note_text, "by": by, "t": now}
    r["t"]["verdict"] = now
    if STAGES.index(r["stage"]) < STAGES.index("verdict"): r["stage"] = "verdict"
    note(r, f"{by}: {'real incident' if real else 'normal activity'}{' (' + reason + ')' if reason else ''}", now)
    if not real: close(r, reason or "Normal activity", note_text, by, now)
    return True


def close(r, action, note_text, by, now=None):
    now = now or time.time()
    if r["closed"]: return False
    r["closed"] = {"action": action, "note": note_text, "by": by, "t": now}
    r["t"]["closed"] = now; r["stage"] = "closed"; r["overdue"] = None
    note(r, f"Closed by {by}: {action}", now)
    return True


def tick_check(r, idx, done, by, now=None):
    if 0 <= idx < len(r["checklist"]):
        r["checklist"][idx]["done"] = bool(done); r["checklist"][idx]["by"] = by
        note(r, f"{by} {'did' if done else 'unticked'}: {r['checklist'][idx]['text']}", now)


def due(r, now=None):
    """Which limit is missed now: 'ack' (guard has not answered), 'scene' (not there yet) or None."""
    now = now or time.time()
    if r["closed"] or r["verdict"] or r.get("escalated"): return None
    if r["stage"] == "dispatched" and now - r["t"]["dispatched"] > r["sla"]["ack"]: return "ack"
    if r["stage"] == "acknowledged" and now - r["t"]["dispatched"] > r["sla"]["scene"]: return "scene"
    return None


def active(inc):
    r = inc.get("response")
    return bool(r) and not r["closed"] and inc.get("status") != "rejected"


def metrics(incidents, since=0):
    """Response performance for the report page."""
    rs = [(i, i["response"]) for i in incidents if i.get("response") and i["t"] >= since]
    def avg(key_from, key_to):
        xs = [r["t"][key_to] - r["t"][key_from] for _, r in rs if key_from in r["t"] and key_to in r["t"]]
        return round(sum(xs) / len(xs), 1) if xs else None
    is_drill = lambda i: bool(i.get("drill")) or i.get("kind") == "drill"
    decided = [r for i, r in rs if r["verdict"] and not is_drill(i)]          # drills measure speed; they say nothing about false alarms
    real = [r for r in decided if r["verdict"]["real"]]
    on_time = [r for _, r in rs if "on_scene" in r["t"] and "dispatched" in r["t"]]
    on_time_ok = [r for r in on_time if r["t"]["on_scene"] - r["t"]["dispatched"] <= r["sla"]["scene"]]
    reasons, guards = {}, {}
    for r in decided:
        if not r["verdict"]["real"]: reasons[r["verdict"]["reason"] or "Other"] = reasons.get(r["verdict"]["reason"] or "Other", 0) + 1
    for _, r in rs:
        g = (r.get("guard") or {}).get("name")
        if not g: continue
        s = guards.setdefault(g, {"name": g, "sent": 0, "answered": 0, "ack_total": 0.0, "scene_total": 0.0, "scene_n": 0, "missed": 0})
        s["sent"] += 1
        if "acknowledged" in r["t"]: s["answered"] += 1; s["ack_total"] += r["t"]["acknowledged"] - r["t"]["dispatched"]
        if "on_scene" in r["t"]: s["scene_n"] += 1; s["scene_total"] += r["t"]["on_scene"] - r["t"]["dispatched"]
    for i, r in rs:
        for lg in r["log"]:
            if lg["text"].startswith("No answer from "):
                n = lg["text"][len("No answer from "):].split(" in ")[0]
                if n in guards: guards[n]["missed"] += 1
    for s in guards.values():
        s["avg_ack"] = round(s["ack_total"] / s["answered"], 1) if s["answered"] else None
        s["avg_scene"] = round(s["scene_total"] / s["scene_n"], 1) if s["scene_n"] else None
    return {"total": len(rs), "drills": sum(1 for i, _ in rs if is_drill(i)), "open": sum(1 for i, r in rs if active(i)), "decided": len(decided), "real": len(real),
            "false": len(decided) - len(real), "avg_dispatch": avg("detected", "dispatched"), "avg_ack": avg("dispatched", "acknowledged"),
            "avg_scene": avg("dispatched", "on_scene"), "avg_verdict": avg("detected", "verdict"), "avg_close": avg("detected", "closed"),
            "on_time_pct": round(100 * len(on_time_ok) / len(on_time), 1) if on_time else None,
            "reasons": sorted(reasons.items(), key=lambda x: -x[1]), "guards": sorted(guards.values(), key=lambda g: -g["sent"])}
