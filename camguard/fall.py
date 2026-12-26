"""Falling down, from the body points of the pose model. No training of its own.

A fall is: someone whose upper body was upright, and within about three seconds the shoulders drop by more than an arm's length and the
body lies flat. Then they stay down for `down_s` seconds. Bending or picking something up does not lie flat, and lying down on a bed or a
bench drops the shoulders less, because the person sat there before.
It does not use person numbers: trackers often give someone a new number in the middle of a fall."""
from collections import deque
import numpy as np

SURE = .3
DROP = 1.3               # shoulders, in lengths of the upper body


def torso(k):
    """Middle of the shoulders, length of the upper body and its angle from upright in degrees. None when it can not be seen."""
    if max(k[5][2], k[6][2]) < SURE or max(k[11][2], k[12][2]) < SURE: return None
    mid = lambda a, b: (np.asarray(k[a][:2]) * k[a][2] + np.asarray(k[b][:2]) * k[b][2]) / (k[a][2] + k[b][2])
    s = mid(5, 6); d = mid(11, 12) - s
    return float(s[0]), float(s[1]), float(np.hypot(*d)), float(np.degrees(np.arctan2(abs(d[0]), d[1])))


class FallWatch:
    def __init__(self, down_s=3.0): self.down_s = down_s; self.up = deque(); self.down = []

    def step(self, people, now):
        """people: list of (id, box, body points). Returns the boxes of people who fell and stayed down, each once."""
        while self.up and now - self.up[0][0] > 3.4: self.up.popleft()
        self.down = [d for d in self.down if now - d["seen"] < self.down_s + 4]; out = []; stand = []
        for _, b, k in people:
            q = torso(k) if k is not None else None
            if q is None: continue
            x, y, size, tilt = q; wide = (b[2] - b[0]) / max(1.0, b[3] - b[1])
            if wide < 1.1 and (tilt < 35 or (tilt < 65 and b[3] - y > 1.7 * size)): stand.append((now, x, y, size, b[3] - y)); continue
            if tilt < 50 and wide < 1.4: continue                                                        # leaning, or falling towards the camera when it is wide
            old = next((d for d in self.down if abs(d["x"] - x) + abs(d["y"] - y) < 2.5 * max(d["size"], size)), None)
            if old: old.update(seen=now, x=x, y=y, box=b)
            elif any(now - t > .3 and abs(x - x2) < 2.5 * max(size, s2) and y - y2 > DROP * s2 and (wide > 1.1 or b[3] - y < .4 * low) for t, x2, y2, s2, low in self.up):
                self.down.append({"x": x, "y": y, "size": size, "t": now, "seen": now, "box": b, "told": False})
        for d in self.down:                                                                              # got up again: not reported
            if any(abs(d["x"] - x) < 1.5 * d["size"] and foot + y > d["y"] and y < d["y"] - .5 * d["size"] for _, x, y, _, foot in stand): d["told"] = True
        self.up.extend(stand)
        for d in self.down:                                                                              # the pose model often loses people on the floor, so they need not be seen all the time
            if not d["told"] and now - d["t"] >= self.down_s: d["told"] = True; out.append(d["box"])
        return out
