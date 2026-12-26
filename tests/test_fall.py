"""Falling down: upright, then flat on the floor within about three seconds, and staying there."""
from camguard.fall import FallWatch


def person(x, y, tilt="up", size=100, wide=None):
    """A person with the shoulders at x, y. up: standing; flat: lying to the right; bent: upper body forward, legs standing."""
    dx, dy = {"up": (0, size), "flat": (size, 5), "bent": (size * .9, size * .4)}[tilt]
    k = [[x, y, 0.0] for _ in range(17)]
    for i in (5, 6): k[i] = [x, y, .9]
    for i in (11, 12): k[i] = [x + dx, y + dy, .9]
    box = {"up": (x - 40, y - 40, x + 40, y + 260), "flat": (x - 40, y - 30, x + 260, y + 50), "bent": (x - 20, y - 20, x + 120, y + 200)}[tilt]
    return (1, box, k)


def play(*parts):
    w = FallWatch(); t = 0; out = 0
    for people, seconds in parts:
        for _ in range(round(seconds / .4)): out += len(w.step(people, t)); t += .4
    return out


def test_a_fall_is_reported_once(): assert play(([person(300, 200)], 4), ([person(350, 420, "flat")], 20)) == 1


def test_a_fall_counts_when_the_person_is_lost_on_the_floor(): assert play(([person(300, 200)], 4), ([person(350, 420, "flat")], .8), ([], 6)) == 1


def test_getting_up_again_is_not_reported(): assert play(([person(300, 200)], 4), ([person(350, 420, "flat")], 1.2), ([person(350, 200)], 6)) == 0


def test_bending_down_is_not_a_fall(): assert play(([person(300, 200)], 4), ([person(300, 260, "bent")], 8)) == 0


def test_someone_who_already_lies_there_is_not_a_fall(): assert play(([person(350, 420, "flat")], 30)) == 0


def test_lying_down_on_a_bed_is_not_a_fall(): assert play(([person(300, 300)], 4), ([person(330, 400, "flat")], 20)) == 0
