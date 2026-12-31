"""Recorded clips, the right way up.

A phone held upright saves its video lying on its side, with a note in the file that says how to turn it. OpenCV leaves that note
to the program, so without this every upright phone clip is watched sideways and the models find little in it."""
import cv2

LONG = 960                                           # the longest side the app works with
TURN = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def fit(frame):
    """Not larger than the app needs. The long side counts, so an upright clip is not twice as much work."""
    h, w = frame.shape[:2]; k = LONG / max(h, w)
    return cv2.resize(frame, (round(w * k), round(h * k))) if k < 1 else frame


class Clip:
    """A cv2.VideoCapture for files, with the pictures turned as the file says."""
    def __init__(self, path):
        self.cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG)                  # other readers do not tell how the clip was held
        if not self.cap.isOpened(): self.cap = cv2.VideoCapture(path)
        self.cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)                    # never turned twice, whatever this OpenCV does by itself
        self.turn = TURN.get(int(round(self.cap.get(cv2.CAP_PROP_ORIENTATION_META) or 0)) % 360)

    def _up(self, got):
        ok, f = got
        return ok, cv2.rotate(f, self.turn) if ok and self.turn is not None else f

    def read(self): return self._up(self.cap.read())
    def retrieve(self): return self._up(self.cap.retrieve())
    def grab(self): return self.cap.grab()
    def get(self, p): return self.cap.get(p)
    def set(self, p, v): return self.cap.set(p, v)
    def isOpened(self): return self.cap.isOpened()
    def release(self): self.cap.release()
