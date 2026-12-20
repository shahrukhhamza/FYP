"""Verification engine: turns signals into incidents. Does NOT look at images."""
import time, itertools

_ids = itertools.count(1)
SIGNAL_W = {"weapon": 0.5, "posture": 0.4, "covered_face": 0.3, "restricted_zone": 0.3,
            "unattended_object": 0.3, "duress": 0.9, "calm": 0.0}
# context of a weapon signal: an enrolled guard is not a threat, a guard seen in poor light is kept at a lower grade
WEAPON_CONTEXT_W = {"guard": 0.0, "guard_uncertain": 0.25}
FUSION_WINDOW = 10.0


class Verifier:
    def __init__(self):
        self.signals = []          # (t, kind, cam)
        self.open_tamper = {}      # (cam,type) -> incident id
        self.open_robbery = None
        self.recent_tamper = {}    # cam -> time a tamper incident opened
        self.incidents = {}

    def new(self, kind, title, level, cam, detail):
        iid = next(_ids)
        inc = {"id": iid, "kind": kind, "title": title, "level": level, "cam": cam,
               "detail": detail, "t": time.time(), "status": "pending_confirm"}
        self.incidents[iid] = inc
        return inc

    def tamper(self, cam, ttype, level, votes, kind="camera_tamper"):
        """Called every frame. Returns a new incident dict when one opens."""
        key = (cam, ttype)
        if level in ("likely", "confirmed") and key not in self.open_tamper:
            inc = self.new(kind, f"{cam}: {ttype} detected", level, cam,
                           f"{votes} of 10 recent frames flagged {ttype}" if kind == "camera_tamper" else f"video authenticity: {ttype}")
            self.open_tamper[key] = inc["id"]
            self.recent_tamper[cam] = time.time()
            return inc
        if level is None and key in self.open_tamper:
            del self.open_tamper[key]          # episode over, can alert again
        return None

    def signal(self, kind, cam, context=None, now=None):
        now = time.time() if now is None else now
        self.signals = [s for s in self.signals if now - s[0] < FUSION_WINDOW]
        w = WEAPON_CONTEXT_W.get(context, SIGNAL_W[kind]) if kind == "weapon" and context else SIGNAL_W[kind]
        tamper_ctx = kind == "weapon" and w > 0 and now - self.recent_tamper.get(cam, -1e9) < 60
        if tamper_ctx:
            w += 0.2                               # a covered camera just before a weapon signal raises confidence
        self.signals.append((now, kind, cam, w))
        weights = {}
        for s in self.signals:
            weights[s[1]] = max(weights.get(s[1], 0), s[3])
        score = sum(weights.values())
        kinds = sorted({s[1] for s in self.signals})
        # a calm scene on another camera is listed as evidence but does not count as a second signal
        cams = sorted({s[2] for s in self.signals if s[1] != "calm" and s[3] > 0})
        if not cams:
            return None, "possible", f"signals {kinds} on {sorted({s[2] for s in self.signals})}, no threat counted"
        real_kinds = [k for k in kinds if k != "calm" and weights[k] > 0]
        independent = len(real_kinds) >= 2 or len(cams) >= 2
        level = "confirmed" if score >= 1.2 else "likely" if (score >= 0.8 and independent) or kind == "duress" \
            else "possible"
        detail = f"signals {kinds} on {cams}, score {score:.2f}"
        if tamper_ctx or any(c in self.recent_tamper and now - self.recent_tamper[c] < 60 for c in cams):
            detail += " (camera tampering shortly before: context)"
        evidence = [{"kind": s[1], "cam": s[2], "t": round(s[0], 1), "weight": round(s[3], 2)} for s in self.signals]
        if self.open_robbery and self.incidents[self.open_robbery]["status"] in ("pending_confirm", "escalating"):
            inc = self.incidents[self.open_robbery]
            inc["level"], inc["detail"], inc["evidence"] = level, detail, evidence
            return None, level, detail
        if level in ("likely", "confirmed"):
            inc = self.new("robbery", "Possible robbery", level, cams[0], detail)
            inc["evidence"] = evidence
            self.open_robbery = inc["id"]
            return inc, level, detail
        return None, level, detail


ORDER = {"confirmed": 0, "likely": 1, "possible": 2}


def order_incidents(incidents):
    """Most severe first, newest first within the same severity; rejected ones go last."""
    return sorted(incidents, key=lambda i: (i["status"] == "rejected", ORDER.get(i["level"], 3), -i["t"]))
