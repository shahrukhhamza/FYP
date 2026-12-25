"""The speed check decides which models a computer uses."""
import json
from camguard import vision
from tools import speed_check


def test_slow_computer_uses_small_models(tmp_path, monkeypatch):
    monkeypatch.delenv("CAMGUARD_LIGHT", raising=False); monkeypatch.setattr(vision, "SPEED", str(tmp_path / "speed.json"))
    assert vision.pick(vision.POSE) == vision.POSE[0]                       # never checked: the accurate ones
    (tmp_path / "speed.json").write_text(json.dumps({"light": True})); assert vision.pick(vision.POSE) == vision.POSE[-1]
    monkeypatch.setenv("CAMGUARD_LIGHT", "0"); assert vision.pick(vision.POSE) == vision.POSE[0]
    monkeypatch.delenv("CAMGUARD_LIGHT"); (tmp_path / "speed.json").write_text("broken"); assert vision.pick(vision.POSE) == vision.POSE[0]


def test_camera_count():
    assert speed_check.cameras({"pose": 40, "people": 40, "weapon": 30, "fight": 100}) == 2
    assert speed_check.cameras({"pose": 400, "people": 400, "weapon": 300, "fight": 1000}) == 0
