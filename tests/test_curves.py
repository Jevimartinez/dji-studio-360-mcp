import pytest

from dji360 import curves


def flat():
    return {"enabled": True, **{ch: [[0, 0], [1, 1]] for ch in curves.CHANNELS}}


def test_cubic_uses_relative_handles():
    line = [[[0, 0], [0, 0], [1/3, 1/3]], [[1, 1], [-1/3, -1/3], [0, 0]]]
    assert curves.sample(line, .33) == pytest.approx(.33, abs=1e-6)
    line[0][2][1] = 2/3
    assert curves.sample(line, .5) == pytest.approx(.625, abs=1e-6)
    assert curves.sample([], .2) == .2


def test_link_and_separate_channel_edits():
    linked = curves.plan(flat(), "add", "linked", .5, .64, None)
    assert all(linked[c][1] == [.5, .64] for c in "yrgb")
    red = curves.plan(linked, "move", "r", .5, .42, 1)
    assert red["g"][1] == [.5, .64] and red["r"][1] == [.5, .42]
    with pytest.raises(ValueError):
        curves.plan(red, "add", "linked", .25, .6, None)
    assert curves.plan(red, "reset_all", "linked", None, None, None) == flat()
    actual = curves.plan(red, "move", "r", .501, .424, 1)
    assert curves.close_to(actual, red) and not curves.close_to(actual, linked)


@pytest.mark.parametrize("cmd,x,y,index", [
    ("add", 0, .3, None), ("add", .5, -1, None), ("move", .5, .5, 0),
    ("move", .5, .5, 1), ("reset", None, None, None), ("select", .2, None, None)])
def test_bad_curve_operations(cmd, x, y, index):
    with pytest.raises(ValueError):
        curves.plan(flat(), cmd, "linked", x, y, index)
