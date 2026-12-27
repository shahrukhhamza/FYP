"""Littering: someone passes, a small new thing lies on the ground where they were, and they walk away from it.

No trained model: a wrapper or a bottle is only a few pixels on CCTV, too small to recognise. Instead the camera remembers how the ground
looks. A thing counts when all of these are true:
  new       the ground looked different before, and the new part has a clear outline of its own (light and shadows do not)
  small     against the height of the person who was there
  by them   it lies at the feet of someone who was there when it appeared
  alone     nothing else changed around it (a moved chair changes in several places)
  left      it stays still for `litter_s` seconds and nobody is near it any more
Only inside a "No littering" zone, because on a table or counter people put things down all the time.

left_objects() is the same for bags and boxes, in the whole picture: bigger, and nobody near for a minute or more. The general model
recognises few bags on CCTV, seen from above and far away, so this finds most of them."""
from collections import deque
import cv2
import numpy as np
from .vision import in_poly

WIDE = 640
DIFF = 26                # how different the ground must be, of 255
QUIET = 14               # a part that changes less than this between two looks is still


class LitterWatch:
    def __init__(self, small=.04, big=.5, join=0, diff=DIFF, late=1.5):
        # small, big: size against the height of the person; join: gap in pixels between parts of one thing; late: seconds until it may be seen after they passed
        self.ground, self.small, self.big, self.join, self.diff, self.late = None, small, big, join, diff, late

    def _start(self, im, now):
        self.ground = im.astype(np.float32); self.last = im; self.age = np.zeros(im.shape[:2], np.float32); self.t = now; self.walk = deque(); self.told = []

    def step(self, frame, people, zones, now, wait=8.0):
        """people: boxes (x0, y0, x1, y1) in pixels of the frame; zones: lists of points in 0..1. About one look a second is enough.
        Returns the boxes (pixels of the frame) of things that were just left on the ground."""
        if not zones: self.ground = None; return []
        H0, W0 = frame.shape[:2]; k = WIDE / W0; im = cv2.GaussianBlur(cv2.resize(frame, (WIDE, round(H0 * k)), interpolation=cv2.INTER_AREA), (3, 3), 0); h, w = im.shape[:2]
        if self.ground is None or self.ground.shape != im.shape or now - self.t > 10: self._start(im, now); return []
        dt, self.t = now - self.t, now; body = np.zeros((h, w), np.uint8); ppl = [[v * k for v in b] for b in people]
        for x0, y0, x1, y1 in ppl:
            m = .08 * (y1 - y0); cv2.rectangle(body, (int(x0 - m), int(y0 - m)), (int(x1 + m), int(y1 + m)), 1, -1); self.walk.append((now, x0, y0, x1, y1))
        while self.walk and now - self.walk[0][0] > wait + 25: self.walk.popleft()
        free = body == 0
        new = cv2.absdiff(im, cv2.convertScaleAbs(self.ground)).max(2) > self.diff; still = cv2.absdiff(im, self.last).max(2) < QUIET
        if (new & free).sum() > .12 * free.sum(): self._start(im, now); return []                    # light switched, or the camera moved
        self.age[free & new & still] += dt; self.age[free & ~(new & still)] = 0                         # behind a person nothing is known: keep the age
        calm = free & ~new; self.ground[calm] += .05 * (im[calm] - self.ground[calm]); self.last = im
        out = []; n, lab, st, mid = cv2.connectedComponentsWithStats(self._joined(self.age >= wait), connectivity=8)
        for i in range(1, n):
            x, y, bw, bh, area = st[i]
            if area < 12: continue
            cx, cy = mid[i]; part = lab[y:y + bh, x:x + bw] == i; old = self.age[y:y + bh, x:x + bw]; since = now - float(np.median(old[part & (old >= wait)]))
            alone = not any(j != i and st[j][4] >= max(8, .25 * area) and abs(mid[j][0] - cx) + abs(mid[j][1] - cy) < 3 * max(bw, bh) + 12 for j in range(1, n))
            keep = alone and self._thing(im, x, y, bw, bh, area, cx, cy, part, since, now)
            if keep is None: continue                                                                   # someone is still near: wait
            big = slice(max(0, y - 2), y + bh + 2), slice(max(0, x - 2), x + bw + 2)
            if keep and any(in_poly((cx / w, (y + bh) / h), z) for z in zones) and all(abs(cx - a) + abs(cy - b) > .04 * w or now - t > 600 for a, b, t in self.told):
                self.told.append((cx, cy, now)); out.append((x / k, y / k, (x + bw) / k, (y + bh) / k))
            self.ground[big] = im[big]; self.age[big] = 0                                               # judged once: now it is part of the ground
        return out

    def _joined(self, m):
        m = m.astype(np.uint8)                       # parts with the colour of the ground leave holes in a big thing
        return cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((self.join, self.join), np.uint8), borderValue=0) if self.join else m

    def _thing(self, im, x, y, bw, bh, area, cx, cy, part, since, now):
        low = y + bh; size = max(bw, bh); by = None
        for t, x0, y0, x1, y1 in self.walk:
            tall = y1 - y0
            if since - 4 <= t <= since + self.late and x0 - .4 * tall < cx < x1 + .4 * tall and y1 - .25 * tall < low < y1 + .2 * tall: by = max(by or 0, tall)
        if by is None or not self.small * by < size < self.big * by or area < .3 * bw * bh: return False
        for t, x0, y0, x1, y1 in self.walk:                                                             # the last few looks: a sitting person is not found in every one
            tall = y1 - y0
            if t > now - 5 and x0 - .6 * tall < cx < x1 + .6 * tall and y0 < low < y1 + .5 * tall: return None
        a, b = max(0, y - 3), max(0, x - 3); see = slice(a, y + bh + 3), slice(b, x + bw + 3)
        mask = np.zeros((min(im.shape[0], y + bh + 3) - a, min(im.shape[1], x + bw + 3) - b), np.uint8); mask[y - a:y - a + bh, x - b:x - b + bw] = part
        ring = cv2.morphologyEx(mask, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
        if not ring.any() or not part.any(): return False

        def edge(p):
            g = cv2.cvtColor(p, cv2.COLOR_BGR2GRAY).astype(np.float32); return float(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))[ring].mean())
        now_edge, old_edge = edge(im[see]), edge(cv2.convertScaleAbs(self.ground[see]))
        own = slice(y, y + bh), slice(x, x + bw); strong = float(cv2.absdiff(im[own], cv2.convertScaleAbs(self.ground[own])).max(2)[part].mean())
        # a soft shadow has a weak edge for how dark it is, and a thing that was taken away leaves its outline in the old picture instead
        return now_edge > max(25, strong) and now_edge > 1.3 * old_edge


def left_objects(): return LitterWatch(small=.1, big=.75, join=9, diff=20, late=4)
