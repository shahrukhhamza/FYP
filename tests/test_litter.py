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


def test_a_left_bag_is_reported_after_a_minute():
    from camguard.litter import left_objects
    floor = cv2.add(np.full((360, 640, 3), 120, np.uint8), np.random.default_rng(1).integers(0, 12, (360, 640, 3), np.uint8)); got = {}
    for name, comes_back in (("left", False), ("fetched", True)):
        w = left_objects(); got[name] = []
        for n in range(150):
            t = n * .8; im = floor.copy(); people = []; gone = comes_back and t > 60
            if t >= 24 and not gone: cv2.rectangle(im, (310, 262), (345, 302), (40, 40, 45), -1); cv2.rectangle(im, (310, 278), (345, 282), (118, 124, 122), -1)      # a stripe with the colour of the floor
            x = 300 if 20 <= t < 26 or comes_back and 56 < t < 64 else None
            if x: im[140:300, 275:325] = (60, 40, 90); people = [(275, 140, 325, 300)]
            got[name] += [(t, b) for b in w.step(im, people, ALL, t, wait=60)]
    assert len(got["left"]) == 1 and 84 <= got["left"][0][0] < 92 and not got["fetched"]
