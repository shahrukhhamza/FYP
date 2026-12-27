"""How long each person has stayed in a zone.

The tracker often loses a standing person for some seconds, gives them a new number when someone walks past, or gives their
number to someone else. Counting by number alone would start again each time, or go on with the wrong person. So a stay goes on
when the clothes look the same and either the number is the same or the person is where the last one was lost."""
import cv2
import numpy as np

SAME_ID, NEW_ID, CLEAR = 0.32, 0.24, 0.18            # largest difference in clothes: same number, new number close by, new number a bit further away


def look(frame, box):
    """The colours of the upper and the lower clothes, or None when the person is too small. Compare two with differ()."""
    x0, y0, x1, y1 = box; w, h = x1 - x0, y1 - y0; out = []
    for a, b in ((.15, .46), (.5, .87)):
        c = frame[max(0, int(y0 + a * h)):max(0, int(y0 + b * h)), max(0, int(x0 + .2 * w)):max(0, int(x0 + .8 * w))]
        if c.shape[0] < 3 or c.shape[1] < 3: return None
        c = cv2.cvtColor(cv2.resize(c, (14, 16), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB); c[..., 1:] = np.clip(c[..., 1:], 88, 167)      # very bright colours count as the brightest group
        g = cv2.calcHist([c], [0, 1, 2], None, (4, 8, 8), [0, 256, 88, 168, 88, 168])
        for ax in range(3):                          # neighbouring colours count half, so a small change of light does not matter
            g = np.pad(g, [(1, 1) if i == ax else (0, 0) for i in range(3)]); n = g.shape[ax]
            g = np.take(g, range(1, n - 1), ax) + .5 * (np.take(g, range(0, n - 2), ax) + np.take(g, range(2, n), ax))
        out.append(g.ravel() / max(1e-6, g.sum()))
    return np.sqrt(np.concatenate(out) / 2)


def differ(a, b):
    """0 for the same colours, 1 for nothing in common."""
    return max(0.0, 1.0 - float(a @ b)) ** .5


class StayWatch:
    def __init__(self, gap_s=20.0, share=0.5):
        self.gap_s, self.share = gap_s, share
        self.stays = []                              # {"id", "ids", "pos", "tall", "since", "last", "seen", "looks"}
        self.before = None

    def step(self, people, now):
        """people: list of (id, (x, y) of the feet, height, look or None). Returns (stay, seconds) for everyone who is in sight now."""
        dt = min(2.0, now - self.before) if self.before is not None else 0.0; self.before = now
        self.stays = [s for s in self.stays if now - s["last"] <= self.gap_s]
        pairs = []
        for i, (tid, pos, tall, lk) in enumerate(people):
            for j, s in enumerate(self.stays):
                far = float(np.hypot(pos[0] - s["pos"][0], pos[1] - s["pos"][1])) / max(1.0, (tall + s["tall"]) / 2)
                d = min((differ(lk, o) for o in s["looks"]), default=.2) if lk is not None else .2
                if tid == s["id"]: ok = d < SAME_ID
                else: ok = 0.6 < tall / max(1.0, s["tall"]) < 1.7 and (d < NEW_ID and far < .6 or d < CLEAR and far < 1.2)
                if ok: pairs.append((d + (0 if tid == s["id"] else .1 + .1 * far), i, j))
        done, used = set(), set()
        for _, i, j in sorted(pairs):
            if i in done or j in used: continue
            done.add(i); used.add(j); tid, pos, tall, lk = people[i]; s = self.stays[j]
            s["ids"].add(tid); s.update(id=tid, pos=pos, tall=tall, last=now); s["seen"] += dt
            if lk is not None and len(s["looks"]) < 4 and now - s["looked"] >= 2: s["looks"].append(lk); s["looked"] = now      # only the first looks, or it drifts to other people
        for i, (tid, pos, tall, lk) in enumerate(people):
            if i not in done: self.stays.append({"id": tid, "ids": {tid}, "pos": pos, "tall": tall, "since": now, "last": now, "seen": 0.0, "looks": [lk] if lk is not None else [], "looked": now, "told": False})
        return [(s, now - s["since"]) for s in self.stays if s["last"] == now and s["seen"] >= self.share * (now - s["since"])]
