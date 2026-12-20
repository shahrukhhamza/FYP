"""Camera health board (F1 sub-module): uptime, offline, lens degradation over time."""
from collections import deque


class StreamWatch:
    OFFLINE_S = 3.0

    def __init__(self, cam_id):
        self.cam_id = cam_id
        self.first = None
        self.last_ok = None
        self.up_s = 0.0
        self.total_s = 0.0
        self.sharp = deque(maxlen=200)
        self.base_sharp = None

    def tick(self, now, frame_ok, sharpness=None):
        if self.first is None:
            self.first = now
        else:
            dt = now - self.prev
            self.total_s += dt
            if frame_ok:
                self.up_s += dt
        self.prev = now
        if frame_ok:
            self.last_ok = now
            if sharpness is not None:
                self.sharp.append(sharpness)
                if self.base_sharp is None and len(self.sharp) >= 50:
                    self.base_sharp = sum(self.sharp) / len(self.sharp)

    def status(self, now):
        offline = self.last_ok is None or now - self.last_ok >= self.OFFLINE_S
        degrade = False
        if self.base_sharp and len(self.sharp) >= 100:
            recent = sum(list(self.sharp)[-50:]) / 50
            degrade = recent < 0.6 * self.base_sharp
        up = round(100 * self.up_s / self.total_s, 1) if self.total_s else 100.0
        return {"cam": self.cam_id, "offline": offline, "uptime_pct": up, "lens_degraded": degrade}
