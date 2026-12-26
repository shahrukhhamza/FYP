"""Littering: a small new thing on the ground that a person left behind. Drawn pictures, no camera and no AI model."""
import cv2
import numpy as np
from camguard.litter import LitterWatch

ALL = [[(0, 0), (1, 0), (1, 1), (0, 1)]]


def film(thing=None, zones=ALL, leaves=True, light=None, before=None):
    """A person walks in, stands at x=300 from second 20 to 26 and walks out. `thing` draws on the ground from second 24 on. Returns what was reported."""
    rnd = np.random.default_rng(1); floor = np.full((360, 640, 3), 120, np.uint8); floor = cv2.add(floor, rnd.integers(0, 12, floor.shape, np.uint8)); w = LitterWatch(); got = []
    for n in range(75):
        t = n * .8; im = floor.copy(); people = []
        if before and t < 24: before(im)
        if thing and t >= 24: thing(im)
        if light and t >= 24: light(im)
        x = 300 if 20 <= t < 26 or (t >= 26 and not leaves) else 60 + (t - 12) * 30 if 12 <= t < 20 else 300 + (t - 26) * 40 if t >= 26 else None
        if x is not None and x < 640: im[140:300, int(x - 25):int(x + 25)] = (60, 40, 90); people = [(x - 25, 140, x + 25, 300)]
        got += w.step(im, people, zones, t)
    return got


def bottle(im): cv2.rectangle(im, (292, 288), (300, 306), (30, 200, 230), -1)


def test_a_dropped_bottle_is_reported_once():
    got = film(bottle); assert len(got) == 1 and abs(got[0][0] - 292) < 5 and abs(got[0][3] - 306) < 5


def test_nothing_when_the_person_stays(): assert not film(bottle, leaves=False)


def test_nothing_without_a_thing(): assert not film()


def test_a_soft_shadow_is_not_a_thing():
    def shade(im): m = np.zeros(im.shape[:2], np.float32); cv2.circle(m, (300, 300), 14, 1, -1); m = cv2.GaussianBlur(m, (31, 31), 0); im[:] = (im * (1 - .5 * m[..., None])).astype(np.uint8)
    assert not film(light=shade)


def test_picking_a_thing_up_is_not_littering(): assert not film(before=bottle)


def test_only_inside_the_zone(): assert not film(bottle, zones=[[(0, 0), (.2, 0), (.2, 1), (0, 1)]]) and not film(bottle, zones=[])


def test_lights_switched_on_is_not_littering():
    def bright(im): im[:] = cv2.add(im, np.full_like(im, 60))
    assert not film(light=bright)


def test_littering_gets_its_own_advice():
    from camguard import response
    r = response.new({"kind": "suspicious", "rule": "litter", "t": 0}); assert "pick it up" in r["brief"] and r["sla"] == response.SLA["suspicious"]
