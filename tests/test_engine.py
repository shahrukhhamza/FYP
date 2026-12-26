"""The fast engine must give the same answers as the normal one, and the app must work without it."""
import cv2, numpy as np, pytest
from camguard import vision
from camguard.fight import FightModel


def pictures(n=11):
    cap = cv2.VideoCapture(f"{vision.BASE}/samples/demo/fight_demo.mp4"); return [cap.read()[1] for _ in range(n)]


@pytest.mark.skipif(not vision.intel(), reason="the fast engine is not used on this computer")
def test_same_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "SPEED", str(tmp_path / "speed.json")); f = pictures(); small = [cv2.resize(x, (224, 224)) for x in f]
    look = lambda: vision.yolo("yolo26s.pt").predict(f[5], imgsz=480, conf=.4, classes=[0], verbose=False)[0].boxes.data.numpy()
    m, fast = FightModel(), look(); assert m.fast is not None and not [k for k in vision.MODEL_ERR if k.startswith("fast")]
    monkeypatch.setenv("CAMGUARD_ENGINE", "torch"); n, slow = FightModel(), look(); assert n.fast is None
    assert abs(m.score(small) - n.score(small)) < .02
    assert len(fast) == len(slow) and np.abs(fast[:, :4] - slow[:, :4]).max(initial=0) < 4


def test_falls_back_when_conversion_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "SPEED", str(tmp_path / "x" / "speed.json")); monkeypatch.setattr(vision, "intel", lambda: True)
    (tmp_path / "x").write_text("a file where the folder should be"); m = vision.yolo("yolov8n.pt")
    assert m is not None and "fast yolov8n.pt" in vision.MODEL_ERR; vision.MODEL_ERR.pop("fast yolov8n.pt")
