"""Posture tracking: hands-up and kneel/crouch, judged per tracked person.
A person is 'kneeling' only if their body height dropped well below THEIR OWN standing height
(seen earlier) and the thigh is short. A shopkeeper who always sits is never flagged."""
from collections import defaultdict, deque
import numpy as np

class PostureTracker:
    def __init__(self, model, drop=0.65, min_stand=5, win=10, need=8, hu_need=4):
        self.m, self.drop, self.min_stand, self.win, self.need, self.hu_need = model, drop, min_stand, win, need, hu_need
        self.hist = defaultdict(lambda: deque(maxlen=200))   # id -> body heights while standing
        self.flags = defaultdict(lambda: {"hands_up": deque(maxlen=win), "kneel": deque(maxlen=win)})

    def _stand_ref(self, h):
        return float(np.percentile(h, 80)) if len(h) >= self.min_stand else None

    def step(self, frame):
        """returns {'hands_up': bool, 'kneel': bool} for sustained posture of any person."""
        r = self.m.track(frame, persist=True, verbose=False, conf=0.3, device="cpu")[0]
        out = {"hands_up": False, "kneel": False}
        if r.boxes is None or r.boxes.id is None or r.keypoints is None:
            return out
        ids = r.boxes.id.int().cpu().tolist(); kps = r.keypoints.data.cpu().numpy(); bb = r.boxes.xyxy.cpu().numpy()
        for i, k, b in zip(ids, kps, bb):
            ok = lambda *p: all(x[2] > 0.4 for x in p)
            nose, ls, rs, lw, rw, lh, rh, lk, rk = k[0], k[5], k[6], k[9], k[10], k[11], k[12], k[13], k[14]
            h = float(b[3] - b[1]); f = self.flags[i]
            sh_y = (ls[1] + rs[1]) / 2   # both wrists above the shoulder line (the nose test missed most real clips: overhead camera, head tilted)
            hu = bool(lw[2] > 0.3 and rw[2] > 0.3 and ls[2] > 0.3 and rs[2] > 0.3 and lw[1] < sh_y and rw[1] < sh_y)
            f["hands_up"].append(hu)
            ref = self._stand_ref(self.hist[i])
            kn = False
            if ok(ls, rs, lh, rh, lk, rk):
                torso = abs((lh[1]+rh[1])/2 - (ls[1]+rs[1])/2) + 1e-6
                thigh = abs((lk[1]+rk[1])/2 - (lh[1]+rh[1])/2)
                short_thigh = thigh < 0.35 * torso
                kn = bool(ref is not None and h < self.drop * ref and short_thigh)
                if not short_thigh and h > 0.85 * (ref or h): self.hist[i].append(h)
            elif ref is None and ok(ls, rs):
                self.hist[i].append(h)
            f["kneel"].append(kn)
        for f in self.flags.values():
            for key, need in (("hands_up", self.hu_need), ("kneel", self.need)):
                if sum(f[key]) >= need: out[key] = True
        return out
