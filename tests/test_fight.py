"""Both kinds of fight model load and answer."""
import time
import numpy as np
import pytest
import torch
from camguard.fight import FightModel, FightWatch

FRAMES = [np.full((224, 224, 3), 90, np.uint8)] * 11


def test_model_in_use():
    m = FightModel(); assert m.net is not None and 0 <= m.score(FRAMES) <= 1


def test_large_model_file(tmp_path):
    from torchvision.models.video import mvit_v2_s
    net = mvit_v2_s(weights=None); net.head[1] = torch.nn.Linear(net.head[1].in_features, 2); p = str(tmp_path / "large.pt")
    torch.save({"arch": "mvit", "frames": 16, "seconds": 2.0, "size": 224, "threshold": .7, "state": {k: v.half() if v.is_floating_point() else v for k, v in net.state_dict().items()}}, p)
    m = FightModel(p); assert m.level == .7 and 0 <= m.score(FRAMES) <= 1


def test_broken_file_keeps_the_running_model(tmp_path):
    m = FightModel(); before = m.score(FRAMES); (tmp_path / "x.pt").write_bytes(b"no model")
    assert not m.load(str(tmp_path / "x.pt")) and m.score(FRAMES) == before


def test_a_camera_learns_from_answers():
    from camguard.fight import camera_level as level
    no = lambda s, t=1000: (t, s, False)
    assert level(.48, [no(.7)], 2000) == .48                                                    # one answer can be a wrong click
    assert level(.48, [no(.7), no(.6)], 2000) == pytest.approx(.62)
    assert level(.48, [no(.95), no(.97)], 2000) == .8                                           # clear fights always raise an alert
    assert level(.48, [no(.7), no(.7), (1000, .66, True)], 2000) == pytest.approx(.64)          # never above a real fight on this camera
    assert level(.48, [no(.7), no(.7), (1500, None, True)], 2000) == .48                        # it missed a fight: start again
    assert level(.48, [no(.7), no(.7)], 1000 + 90 * 86400) == .48                               # old answers fade


def test_answers_reach_the_camera(server, sign_in):
    from types import SimpleNamespace as N
    w = FightWatch(server.fight_model); server.cams["cx"] = N(id="cx", name="Hall", fight=w)
    try:
        for n in range(2):
            i = server.verifier.new("suspicious", "Hall: Possible fight", "likely", "cx", "test"); i.update(rule="fight", score=.7, cam_name="Hall", t=time.time() + 1)
            assert sign_in("admin").post(f"/api/incident/{i['id']}/reject").status_code == 200
            assert w.level == (server.fight_model.level if n == 0 else pytest.approx(.72))
    finally: del server.cams["cx"]
