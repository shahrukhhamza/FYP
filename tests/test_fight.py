"""Both kinds of fight model load and answer."""
import numpy as np
import torch
from camguard.fight import FightModel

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
