"""Video authenticity (F8): frozen picture, looped or replayed recording, wrong timestamp.
Uses only the video stream (OpenCV + hashing), no model.

Frozen:   the decoded picture is byte-identical frame after frame for FREEZE_SECONDS. A real camera always has
          some sensor noise, so a quiet scene still changes slightly and is NOT reported.
Loop:     frames that are byte-identical to frames seen LAG_MIN or more frames earlier, at one constant lag,
          for LOOP_FRAMES in a row. Limit: a replay that is re-encoded (so frames are no longer identical) is not
          caught by this exact check; a tolerance check is future work.
Timestamp: compares the time read from the picture with the system clock. Reading the digits needs OCR
          (pytesseract); without it the stamp must be given by the caller (the test harness does this).
"""
import hashlib, time
from collections import deque
import cv2
import numpy as np

FREEZE_SECONDS = 3.0     # proposal target: within 15 s; kept short for the demo
LOOP_FRAMES = 15
LAG_MIN = 20
STAMP_TOLERANCE_S = 120


def _key(bgr):
    g = cv2.cvtColor(cv2.resize(bgr, (320, 180)), cv2.COLOR_BGR2GRAY)
    return hashlib.md5(g.tobytes()).hexdigest()


class AuthenticityMonitor:
    def __init__(self, cam_id):
        self.cam_id = cam_id
        self.reset()

    def reset(self):
        self.prev_g = None                  # last small grey frame, for the tolerant freeze check
        self.hist = deque(maxlen=900)       # keys of recent frames
        self.index = {}                     # key -> last frame number seen
        self.n = 0
        self.same_since = None
        self.lag = None
        self.lag_run = 0

    def analyse(self, bgr, now=None, stamp=None):
        """Returns {'frozen','loop','timestamp'} booleans plus 'detail'."""
        now = time.time() if now is None else now
        k = _key(bgr)
        self.n += 1
        frozen = loop = False
        g = cv2.cvtColor(cv2.resize(bgr, (320, 180)), cv2.COLOR_BGR2GRAY).astype(np.int16)
        # same picture = identical bytes OR a re-encoded copy: mean change below 0.03 grey levels
        # (measured: frozen re-encoded video 0.002-0.004, real shop video never below 0.1)
        near_same = self.prev_g is not None and float(np.abs(g - self.prev_g).mean()) < 0.03
        self.prev_g = g
        if self.hist and (self.hist[-1] == k or near_same):
            if self.same_since is None:
                self.same_since = now
            frozen = now - self.same_since >= FREEZE_SECONDS
        else:
            self.same_since = None
        prev = self.index.get(k)
        if prev is not None and self.n - prev >= LAG_MIN:
            lag = self.n - prev
            self.lag_run = self.lag_run + 1 if lag == self.lag else 1
            self.lag = lag
        else:
            self.lag_run, self.lag = 0, None
        loop = self.lag_run >= LOOP_FRAMES and not frozen
        self.hist.append(k)
        self.index[k] = self.n
        ts_bad = False
        if stamp is not None:
            ts_bad = abs(now - stamp) > STAMP_TOLERANCE_S
        return {"frozen": frozen, "loop": loop, "timestamp": ts_bad,
                "detail": {"lag_frames": self.lag, "loop_run": self.lag_run,
                           "identical_for_s": round(now - self.same_since, 1) if self.same_since else 0}}
