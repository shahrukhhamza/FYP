"""Loitering: a person who stays keeps one clock when the tracker loses them, and someone else does not take it over."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from camguard.activity import SceneWatch
from camguard.stay import differ, look

ZONE = [{"id": "z", "type": "loiter", "name": "Gate", "pts": [[0, 0], [1, 0], [1, 1], [0, 1]], "seconds": 60}]
RED, GREEN = (40, 40, 200), (60, 170, 60)


def run(who, seconds=90):
    """who(t) gives a list of (number, x, colour). Returns the times of the alerts."""
    s, out = SceneWatch("c"), []
    for k in range(int(seconds / .4)):
        t = k * .4; im = np.full((540, 960, 3), 120, np.uint8); ppl = []
        for tid, x, col in who(t): im[200:400, x:x + 80] = col; ppl.append((tid, (x, 200, x + 80, 400), None))
        out += [t for f in s.step(ppl, None, 960, 540, ZONE, [], 1000 + t, clock="12:00", looks={i: look(im, b) for i, b, _ in ppl}) if f["rule"] == "loiter"]
    return out


def test_one_alert_for_someone_who_stays(): assert [round(t) for t in run(lambda t: [(1, 300, RED)])] == [60]


def test_lost_for_some_seconds():
    assert len(run(lambda t: [] if 20 < t < 32 else [(1, 300, RED)])) == 1


def test_new_number_same_person():
    assert [round(t) for t in run(lambda t: [(1 + int(t // 15), 300, RED)])] == [60]


def test_another_person_takes_the_place():
    assert run(lambda t: [(1, 300, RED)] if t < 45 else [(2, 300, GREEN)]) == []


def test_number_moves_to_another_person():
    assert run(lambda t: [(1, 300, RED)] if t < 45 else [(1, 600, GREEN)]) == []


def test_people_passing_by():
    assert run(lambda t: [(int(t // 10), 100 + int(t % 10 * 70), RED if t // 10 % 2 else GREEN)]) == []


def test_gone_too_long_starts_again():
    assert run(lambda t: [] if 30 < t < 55 else [(1, 300, RED)]) == []


def test_look():
    im = np.zeros((100, 100, 3), np.uint8); im[:] = RED; g = im.copy(); g[:] = GREEN
    assert differ(look(im, (10, 10, 40, 90)), look(im, (50, 10, 90, 90))) < .05 < .5 < differ(look(im, (10, 10, 40, 90)), look(g, (10, 10, 40, 90)))
    assert look(im, (10, 10, 12, 14)) is None
