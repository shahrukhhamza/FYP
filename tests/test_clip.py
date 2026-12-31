"""Uploaded clips: turned the right way up, watched from the first second and on every repeat, and Check a file looks for weapons."""
import os, shutil, subprocess
import cv2
import numpy as np
import pytest
from camguard.clip import Clip, fit


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """film(turn) is a one-second clip with a red corner at the top left as stored, and a note to turn it."""
    if not shutil.which("ffmpeg"): pytest.skip("needs ffmpeg")
    d = tmp_path_factory.mktemp("clips"); a = str(d / "a.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=640x360:r=25:d=2,drawbox=0:0:200:120:red:fill", "-pix_fmt", "yuv420p", a], check=True)

    def make(turn):
        if not turn: return a
        b = str(d / f"{turn}.mp4")
        if not os.path.exists(b) and subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", str(turn), "-i", a, "-c", "copy", b]).returncode: pytest.skip("this ffmpeg cannot write the note")
        return b
    return make


@pytest.mark.parametrize("turn,size,red", [(0, (360, 640), (9, 9)), (90, (640, 360), (-9, 9)), (180, (360, 640), (-9, -9)), (270, (640, 360), (9, -9))])
def test_turned_as_the_file_says(film, turn, size, red):
    c = Clip(film(turn)); f = c.read()[1]; assert f.shape[:2] == size and f[red][2] > 200 > 60 > f[red][1]
    assert c.grab() and c.retrieve()[1].shape[:2] == size
    c.set(cv2.CAP_PROP_POS_FRAMES, 0); assert c.read()[1].shape[:2] == size


def test_long_side_is_limited():
    assert fit(np.zeros((1920, 1080, 3), np.uint8)).shape == (960, 540, 3) and fit(np.zeros((480, 640, 3), np.uint8)).shape == (480, 640, 3)


class Pretend:
    """Stands in for the weapon model: sees a weapon in the pictures where `when` says so."""
    def __init__(self, server, monkeypatch, when):
        self.n = 0; monkeypatch.setattr(server.weapon, "model", object()); monkeypatch.setattr(server.weapon, "detect", lambda f, full=None: self.see(when))

    def see(self, when):
        self.n += 1; return [{"label": "gun", "conf": .8, "box": [100, 100, 140, 130]}] if when(self.n) else []


@pytest.mark.parametrize("when,found,words", [(lambda n: True, True, "found at"), (lambda n: n == 2, False, "too briefly"), (lambda n: False, False, "No weapon found")])
def test_check_a_file_looks_for_weapons_in_videos(server, sign_in, film, monkeypatch, when, found, words):
    Pretend(server, monkeypatch, when)
    r = sign_in("admin").post("/api/check", files={"file": ("phone.mp4", open(film(90), "rb"), "video/mp4")}).json()
    assert r["kind"] == "video" and r["weapon_found"] is found and words in r["weapon"] and ("image" in r) == (words != "No weapon found")
    assert not [k for k in server.weapon.votes if k.startswith("check")]


def quiet(server, monkeypatch, path):
    """A camera whose thread does not run, so the test feeds it."""
    monkeypatch.setattr(server.Cam, "run", lambda s: None); c = server.Cam("Clip", path); c.models = lambda: None; c.fight.m = type("Off", (), {"net": None, "level": 1})(); monkeypatch.setattr(c, "raise_incident", lambda *a: None); return c


def test_a_weapon_in_the_first_seconds_counts(server, monkeypatch, film):
    Pretend(server, monkeypatch, lambda n: True); c = quiet(server, monkeypatch, film(0)); f = Clip(film(0)).read()[1]
    for n in range(8): c.analyse(f.copy(), 1000 + n * .2)
    assert c.mon.n < 25 and c.status["text"] == "Possible weapon"


def test_a_weapon_is_not_hidden_by_another_status(server, monkeypatch, film):
    c = quiet(server, monkeypatch, film(0)); monkeypatch.setattr(server.weapon, "model", None); c.weapon_seen = 1000; f = Clip(film(0)).read()[1]
    assert c.analyse_scene(f, 1001, "tamper", "Tamper: move", []) == ("tamper", "Possible weapon. Tamper: move")
    assert c.analyse_scene(f, 1001, "warn", "Possible move", [])[1] == "Possible weapon" and c.analyse_scene(f, 1010, "ok", "Normal", []) == ("ok", "Normal")


def test_a_repeat_keeps_the_normal_view():
    from camguard.detector import CameraMonitor
    m = CameraMonitor("x"); f = np.random.default_rng(1).integers(0, 255, (360, 640, 3), np.uint8)
    for _ in range(30): r = m.analyse(f)
    assert not r["warming"]; m.again(); assert not m.analyse(f)["warming"] and m.ref is not None and sum(m.votes["move"]) == 0
