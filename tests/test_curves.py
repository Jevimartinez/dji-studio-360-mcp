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


def test_basic_tab_recovers_when_its_switch_has_scrolled_out(monkeypatch):
    from types import SimpleNamespace

    events = []
    image = SimpleNamespace(getpixel=lambda pt: (55 if pt[0] < 1480 else 30, 0, 0))
    st = SimpleNamespace(s=.4, shot=lambda: image, wheel=lambda *args: events.append(args))
    check = {"role": "CheckBox", "name": "Basic correction", "box": (1430, 215, 1546, 243)}
    monkeypatch.setattr(curves.ui, "controls", lambda _: [(check, None)] if events else [])
    monkeypatch.setattr(curves.ui, "_header", lambda _: (1409, 0, 1705, 79))
    monkeypatch.setattr(curves.ui, "inspector", lambda *a: None)
    monkeypatch.setattr(curves.ui, "editor", lambda *a: ())
    monkeypatch.setattr(curves.time, "sleep", lambda _: None)
    assert curves.tab(st, 1, "basic")["status"] == "verified"
    assert events == [(1449, 259, 8)]
