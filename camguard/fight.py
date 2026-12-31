"""Fight detection with a trained video model, made by training/train_fight_v2.py.

Two files can be there: weights/fight_large.pt (MViT-v2, more accurate, about twice the time) and weights/fight.pt (S3D). The large
one is used unless the speed check found this computer too slow for it.

weights/fight_second.pt is a second S3D from a later training, with more ordinary CCTV in it. The two make different mistakes, so when
the first one sees anything at all the second is asked too, and the average counts. A model that the site trained itself runs alone.

The model looks at about two seconds of movement, not one picture. It runs about once a second and only while two or
more people are in view. One window over the alarm level is not enough: two of the last three must agree.
All cameras share one model and one worker thread, so the video never waits for it. If the file is missing, the
older arm-movement rule in activity.py stays in charge."""
import os, threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import cv2
import numpy as np
from .vision import BASE, FIGHT, MODEL_ERR, intel, pick

MEAN, STD = np.array((0.43216, 0.394666, 0.37645), np.float32), np.array((0.22803, 0.22145, 0.216989), np.float32)      # S3D; MViT uses .45 and .225
PIC_S = 0.17                    # about five pictures a second, as in training
GAP_S = 3.0                     # a busy computer often pauses for about a second; that must not wipe what was already seen
HOLE_S = 0.9                    # two seconds with a longer hole look like a sudden jump, so they are not judged
SECOND_FROM, TOGETHER = 0.1, 0.55      # below this score the second model is not asked (they could hardly reach the level); alarm level for their average
UNSURE = 0.6                    # from this share of the alarm level a moment is worth asking a person about
HIGHEST = 0.8                   # guards' answers can raise a camera's alarm level this far. Most real fights score above 0.9
TAUGHT_DAYS = 60                # older answers no longer count: the camera or the place may have changed
AGAIN_S = 20                    # a fight that stops for this long and starts again is a new alert
def camera_level(base, answers, now):
    """A camera's own alarm level, from what people said about its fight alerts. answers: (time, score, real) per alert.
    Two alerts marked "not real" raise it to just above the weaker of the two best scores, so one wrong click changes nothing.
    It never rises above a score that was a real fight here, and a fight the camera missed (score None) starts it again from the base."""
    answers = [a for a in answers if now - a[0] < TAUGHT_DAYS * 86400]
    start = max((t for t, s, real in answers if real and s is None), default=0)
    wrong = sorted((s for t, s, real in answers if not real and s is not None and t > start), reverse=True)
    if len(wrong) < 2: return base
    real = min((s for t, s, r in answers if r and s is not None), default=1.0)
    return max(base, min(wrong[1] + .02, HIGHEST, real - .02))


class FightModel:
    def __init__(self, path=None):
        self.net = self.fast = self.second = None; self.pool = ThreadPoolExecutor(1, thread_name_prefix="fight"); self.load(path)

    @property
    def on(self): return self.net is not None

    def load(self, path=None):
        """Keeps the model that is running when the new file cannot be read. Returns whether it worked."""
        own, path = bool(path), path or f"{BASE}/weights/{pick(FIGHT)}"
        if not os.path.isfile(path): MODEL_ERR["fight.pt"] = "weight file missing"; return False
        try:
            import torch
            from torchvision.models.video import mvit_v2_s, s3d
            c = torch.load(path, map_location="cpu", weights_only=True); large = c.get("arch") == "mvit"
            if large: net = mvit_v2_s(weights=None); net.head[1] = torch.nn.Linear(net.head[1].in_features, 2)
            else: net = s3d(weights=None); net.classifier[1] = torch.nn.Conv3d(1024, 2, kernel_size=1)
            net.load_state_dict({k: v.float() if v.is_floating_point() else v for k, v in c["state"].items()})
            self.dev = "cuda" if torch.cuda.is_available() else "cpu"
            self.since = os.path.getmtime(path)
            self.frames, self.seconds, self.size, self.level = c["frames"], c["seconds"], c["size"], c["threshold"]
            self.mean, self.std = (np.float32(.45), np.float32(.225)) if large else (MEAN, STD)
            self.fast = self.convert(net.eval(), torch) if intel() else None
            self.torch, self.net = torch, net.eval().to(self.dev, memory_format=torch.channels_last_3d); MODEL_ERR.pop("fight.pt", None); self.second = None
            more = f"{BASE}/weights/fight_second.pt"
            if not own and os.path.basename(path) == "fight.pt" and os.path.isfile(more):
                m = FightModel(more)
                if m.on and (m.frames, m.seconds, m.size) == (self.frames, self.seconds, self.size): self.second, self.level, self.since = m, TOGETHER, max(self.since, m.since)
            return True
        except Exception as e:
            if self.net is None: MODEL_ERR["fight.pt"] = type(e).__name__
            return False

    def convert(self, net, torch):
        """The same model for Intel's engine, or None if that does not work here."""
        try:
            import openvino as ov
            x = torch.zeros(1, 3, self.frames, self.size, self.size)
            if hasattr(torch.jit, "trace"): m = ov.convert_model(net, example_input=x, input=[tuple(x.shape)])
            else: m = ov.convert_model(torch.export.export(net, (x,)))                    # newer PyTorch has no tracing any more
            f = ov.compile_model(m, "CPU", {"PERFORMANCE_HINT": "LATENCY", "INFERENCE_PRECISION_HINT": "f32"}); f(x.numpy()); return f
        except Exception as e: MODEL_ERR["fast fight.pt"] = type(e).__name__; return None

    def swap(self, path=None):
        """Changes the running model between two windows, on the same thread that scores them."""
        return self.pool.submit(self.load, path).result()

    def score(self, frames):
        """0..1: how much this window of BGR frames looks like a fight."""
        s = self._score(frames)
        if self.second is None: return s
        return (s + self.second.score(frames)) / 2 if s >= SECOND_FROM else s / 2

    def _score(self, frames):
        pick = [frames[i] for i in np.linspace(0, len(frames) - 1, self.frames).round().astype(int)]
        x = (np.stack(pick)[..., ::-1].astype(np.float32) / 255 - self.mean) / self.std
        if self.fast is not None:
            r = self.fast(np.ascontiguousarray(x.transpose(3, 0, 1, 2)[None]))[0][0]; return float(1 / (1 + np.exp(r[0] - r[1])))
        with self.torch.inference_mode():
            return float(self.net(self.torch.from_numpy(x.transpose(3, 0, 1, 2)[None].copy()).to(self.dev, memory_format=self.torch.channels_last_3d)).softmax(1)[0, 1])


class FightWatch:
    """One per camera: keeps the last two seconds and decides when to raise the alert."""
    def __init__(self, model):
        self.m = model; self.lock = threading.Lock(); self.buf = deque(); self.votes = deque(maxlen=3); self.job = None
        self.next = 0.0; self.crowd = -99.0; self.last_hit = -99.0; self.score = 0.0
        self.own = None                         # this camera's alarm level, when people's answers changed it
        self.close = None                       # (time, score) of a window that nearly raised an alert, see unsure()

    @property
    def on(self): return self.m.net is not None

    @property
    def level(self): return max(self.m.level, self.own or 0)

    def see(self, frame, t):
        """Every camera picture passes here, also while the other checks are busy, so a slow computer leaves no holes."""
        with self.lock:
            if self.buf:
                gap = t - self.buf[-1][0]
                if gap < PIC_S: return
                if gap > GAP_S: self.buf.clear(); self.votes.clear()                # the video stopped for a while: start again
        small = cv2.resize(frame, (self.m.size, self.m.size), interpolation=cv2.INTER_AREA)
        with self.lock:
            self.buf.append((t, small))
            while t - self.buf[0][0] > self.m.seconds: self.buf.popleft()

    def cut(self):
        """The video jumped, for example a clip that starts over: a window across the jump would look like sudden movement."""
        with self.lock: self.buf.clear(); self.votes.clear()

    def window(self):
        """The last two seconds, or None when they are not complete."""
        with self.lock: b = list(self.buf)
        if len(b) < 2 or b[-1][0] - b[0][0] < self.m.seconds * .8: return None
        return [f for _, f in b] if max(y[0] - x[0] for x, y in zip(b, b[1:])) <= HOLE_S else None

    def step(self, frame, people, now):
        """people: how many are in view now. Returns True once when a fight starts."""
        self.see(frame, now)
        if people >= 2: self.crowd = now
        start = False
        if self.job is not None and self.job.done():
            try: self.score = self.job.result()
            except Exception as e: self.score = 0.0; MODEL_ERR["fight.pt"] = type(e).__name__
            self.job = None; self.votes.append(self.score >= self.level)
            if self.score >= self.m.level * UNSURE and (self.close is None or self.score > self.close[1]): self.close = (self.close[0] if self.close else now, self.score)
            if sum(self.votes) >= 2:
                start = now - self.last_hit > AGAIN_S; self.last_hit = now
        if now - self.crowd > 2.0: self.votes.clear(); self.score = 0.0
        elif self.job is None and now >= self.next:
            w = self.window()
            if w: self.next = now + 1.0; self.job = self.m.pool.submit(self.m.score, w)
        return start

    def unsure(self, now):
        """The highest score of a moment that looked partly like a fight but raised no alert. Asked once, four seconds later."""
        if self.close is None or now - self.close[0] < 4: return None
        s = self.close[1]; self.close = None
        return None if now - self.last_hit < AGAIN_S else s
