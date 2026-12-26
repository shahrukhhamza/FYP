"""Hands raised: forearms up and hands apart. Drinking or holding a phone is not that."""
from camguard.posture import hands_up


def person(**move):
    k = [[100, 40, .9] for _ in range(17)]
    for i, p in {5: (120, 80), 6: (80, 80), 7: (125, 115), 8: (75, 115), 9: (125, 150), 10: (75, 150), 11: (112, 160), 12: (88, 160)}.items(): k[i] = [*p, .9]
    for name, p in move.items(): k[int(name[1:])] = [*p, .9]
    return k


def test_hands_beside_the_face_count():
    assert hands_up(person(p7=(145, 115), p8=(55, 115), p9=(140, 70), p10=(60, 70)))


def test_wrists_a_little_below_the_shoulders_count():
    assert hands_up(person(p7=(145, 125), p8=(55, 125), p9=(142, 92), p10=(58, 92)))


def test_arms_down_do_not_count():
    assert not hands_up(person())


def test_drinking_with_both_hands_does_not_count():
    assert not hands_up(person(p7=(130, 100), p8=(70, 100), p9=(105, 55), p10=(95, 55)))


def test_reaching_over_a_counter_does_not_count():
    assert not hands_up(person(p7=(160, 85), p8=(40, 85), p9=(200, 75), p10=(0, 75)))


def test_a_hidden_wrist_does_not_count():
    k = person(p7=(145, 115), p8=(55, 115), p9=(140, 70), p10=(60, 70)); k[9][2] = .1
    assert not hands_up(k)
