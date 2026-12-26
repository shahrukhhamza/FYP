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
