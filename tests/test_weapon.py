"""How the app decides that a weapon is there."""
from camguard.weapon import WeaponPlugin

HERE, FAR = [{"box": [100, 100, 130, 120]}], [{"box": [500, 300, 530, 320]}]


def test_needs_three_looks_in_the_same_place(tmp_path):
    w = WeaponPlugin(str(tmp_path))
    assert [w.vote("a", f, i) for i, f in enumerate((HERE, [], HERE, HERE))] == [False, False, False, True]
    assert not any(w.vote("b", f, i) for i, f in enumerate((HERE, FAR, HERE, FAR)))            # jumps around: not a weapon
    assert not w.vote("c", HERE, 0)                                                             # cameras are kept apart


def test_looks_more_often_after_a_sighting(tmp_path):
    w = WeaponPlugin(str(tmp_path)); assert [w.due("a", n) for n in range(4)] == [False, True, False, True]
    w.vote("a", HERE, 3); assert all(w.due("a", n) for n in range(4, 9)) and not w.due("a", 10)


def test_a_box_over_most_of_the_picture_is_not_a_weapon(tmp_path):
    import torch
    from types import SimpleNamespace as N
    from ultralytics.engine.results import Boxes
    w = WeaponPlugin(str(tmp_path)); w.kind = "custom"
    boxes = Boxes(torch.tensor([[2., 2., 950., 480., .9, 0.], [100., 100., 130., 120., .8, 0.]]), (540, 960))
    w.model = N(predict=lambda *a, **k: [N(boxes=boxes, names={0: "gun"})])
    assert [d["box"] for d in w.detect(None)] == [[100, 100, 130, 120]]


def test_sharp_clips_are_looked_at_larger():
    import numpy as np
    from camguard.weapon import SHARP, SIZE, SLOW
    asked = []

    class Box:
        cls = 0; conf = .8; xywhn = np.array([[.5, .5, .1, .1]]); xyxy = np.array([[200, 400, 240, 440]])

    class Model:
        def predict(self, f, imgsz, **k): asked.append((f.shape[0], imgsz)); return [type("R", (), {"boxes": [Box()], "names": {0: "gun"}})()]
    w = WeaponPlugin("/nowhere"); w.model, w.kind = Model(), "custom"; small, big, mid = (np.zeros((h, h // 2, 3), np.uint8) for h in (960, 1920, 1000))
    assert w.detect(small, big)[0]["box"] == [100, 200, 120, 220] and w.detect(small, mid)[0]["box"] == [200, 400, 240, 440] and w.detect(small)
    assert asked == [(1920, SHARP), (960, SIZE), (960, SIZE)]
    assert w.quick(); w.took.extend([9, SLOW * 2, SLOW * 2]); assert not w.quick(); w.took.extend([.01, .01]); assert w.quick()
