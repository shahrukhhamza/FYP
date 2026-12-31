"""Camera integrity checks (rule based, OpenCV). One CameraMonitor per camera."""
from collections import deque
import cv2
import numpy as np

W, H = 320, 180
TYPES = ["blackout", "cover", "blur", "move", "glare"]
WINDOW, VOTE_LIKELY, VOTE_CONFIRMED = 10, 6, 9
WARMUP = 25


def apply_tamper(frame, mode):
    """Test harness only: fake a tampering on a clean frame."""
    if mode == "blackout":
        return (frame * 0.03).astype(np.uint8)
    if mode == "cover":
        out = np.full_like(frame, 70)
        return cv2.add(out, np.random.randint(0, 4, frame.shape, np.uint8))
    if mode == "blur":
        return cv2.GaussianBlur(frame, (0, 0), 9)
    if mode == "move":
        m = np.float32([[1, 0, 55], [0, 1, 28]])
        return cv2.warpAffine(frame, m, (frame.shape[1], frame.shape[0]), borderMode=cv2.BORDER_REFLECT)
    if mode == "glare":
        return cv2.addWeighted(frame, 0.35, np.full_like(frame, 255), 0.65, 0)
    return frame


class CameraMonitor:
    def __init__(self, cam_id):
        self.cam_id = cam_id
        self.key_areas = {}          # name -> (x, y, w, h) in the 320x180 analysis frame
        self.reset()

    def reset(self):
        self.n = 0
        self.ref = None
        self.base_lap = None
        self.votes = {t: deque(maxlen=WINDOW) for t in TYPES}
        self.active = set()
        self.area_votes = {}
        self.ref_std = {}

    def again(self):
        """The same clip starts over: the normal view stays, only the last few pictures are forgotten."""
        for q in self.votes.values(): q.clear()
        self.area_votes = {}

    def analyse(self, bgr):
        g = cv2.cvtColor(cv2.resize(bgr, (W, H)), cv2.COLOR_BGR2GRAY)
        mean, std = float(g.mean()), float(g.std())
        sat = float((g >= 250).mean())
        lap = float(cv2.Laplacian(g, cv2.CV_64F).var())
        shift, resp, corr = 0.0, 0.0, 1.0
        gb = cv2.GaussianBlur(g, (0, 0), 6).astype(np.float32)
        if self.ref is not None:
            rb = cv2.GaussianBlur(self.ref, (0, 0), 6).astype(np.float32)
            a, b = gb - gb.mean(), rb - rb.mean()
            corr = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))   # layout similarity with the normal view
        if self.ref is not None:
            (dx, dy), resp = cv2.phaseCorrelate(np.float32(self.ref), np.float32(g))
            shift = float(np.hypot(dx, dy))
        flags = {
            "blackout": mean < 25,
            # lost detail + layout gone (hand, cloth, paper, tape) = cover; lost detail but layout kept = blur
            "cover": (25 <= mean <= 180 and std < 14) or (self.base_lap is not None and lap < 0.3 * self.base_lap and corr < 0.3 and mean >= 25),
            "blur": std >= 14 and self.base_lap is not None and lap < 0.3 * self.base_lap and corr >= 0.3,
            "move": self.ref is not None and shift > 12 and resp > 0.05,
            "glare": sat > 0.45 or mean > 180,
        }
        self.n += 1
        clean = not any(flags.values())
        if self.n <= WARMUP and clean:
            self.ref = g.copy() if self.n == WARMUP else self.ref
            self.base_lap = lap if self.base_lap is None else 0.9 * self.base_lap + 0.1 * lap
        elif clean and self.base_lap:
            self.base_lap = 0.98 * self.base_lap + 0.02 * lap
        for t in TYPES:
            self.votes[t].append(1 if flags[t] else 0)
        counts = {t: sum(self.votes[t]) for t in TYPES}
        blocked = []
        if self.ref is not None:
            for name, (x, y, w, h) in self.key_areas.items():
                if name not in self.ref_std:
                    self.ref_std[name] = float(self.ref[y:y + h, x:x + w].std()) + 1e-6
                low = float(g[y:y + h, x:x + w].std()) < 0.35 * self.ref_std[name] and not flags["blackout"]
                q = self.area_votes.setdefault(name, deque(maxlen=WINDOW)); q.append(1 if low else 0)
                if sum(q) >= VOTE_LIKELY: blocked.append(name)
        warming = self.n <= WARMUP
        return {
            "warming": warming,
            "metrics": {"brightness": round(mean, 1), "contrast": round(std, 1),
                        "sharpness": round(lap, 1), "layout_corr": round(corr, 2), "shift_px": round(shift, 1), "saturated": round(sat, 3)},
            "flags": flags, "votes": counts, "blocked_areas": blocked,
        }

    def level(self, tamper_type, votes):
        v = votes[tamper_type]
        if v >= VOTE_CONFIRMED: return "confirmed"
        if v >= VOTE_LIKELY: return "likely"
        if v >= 4: return "possible"
        return None
