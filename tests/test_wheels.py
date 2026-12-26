import pytest

from dji360 import draft, wheels


def test_retain_adjacent_wheels_and_channels():
    saved = draft.wheel_values({"lift_r": .119999997, "gamma_b": -.25})
    assert saved["lift"]["r"] == .12
    changed = wheels.target(saved, "set", "lift", {"g": -.07})
    assert changed["lift"]["r"] == .12 and changed["lift"]["g"] == -.07
    assert saved["lift"]["g"] == 0
    off = wheels.target(changed, "disable", None, None)
    with pytest.raises(ValueError):
        wheels.target(off, "set", "lift", {"r": .01})
    assert wheels.target(off, "enable", None, None) == changed
    reset = wheels.target(changed, "reset", "lift", None)
    assert reset["gamma"]["b"] == -.25 and reset["lift"]["r"] == 0
    assert wheels.target(reset, "reset_all", None, None) == draft.wheel_values({})


@pytest.mark.parametrize("cmd,name,values", [
    ("set", None, {"r": .25}), ("set", "lift", {}), ("reset", None, None),
    ("reset_all", "lift", None), ("disable", None, {"g": 1}),
    ("set", "gain", {"b": 1.01}), ("set", "gain", {"y": 0}),
    ("set", "lift", {"r": .123}), ("set", "gain", {"g": True}),
    ("set", "offset", {"r": float('nan')})])
def test_bad_commands(cmd, name, values):
    with pytest.raises(ValueError):
        wheels.target(draft.wheel_values({}), cmd, name, values)


@pytest.mark.parametrize("command", ["set", "reset", "reset_all", "tint", "saturation", "luminance"])
def test_primary_edits_never_land_on_log_controls(monkeypatch, command):
    from unittest.mock import Mock

    clip = {"wheels": draft.wheel_values({})}
    monkeypatch.setattr(wheels.image_controls, "image_panel", Mock(return_value=(Mock(), {}, [clip], 0)))
    monkeypatch.setattr(wheels.image_controls, "PictureEdit", Mock())
    monkeypatch.setattr(wheels.curves, "tab", Mock())
    monkeypatch.setattr(wheels, "panel", lambda st: ({"checked": True}, {"name": "Log"}))
    backup = Mock()
    monkeypatch.setattr(draft, "backup", backup)
    with pytest.raises(wheels.gui.StudioError, match="Select Primary"):
        wheels.change(Mock(), 1, "clip", command, "lift", {"r": .11})
    backup.assert_not_called()


def test_arc_and_tint_drags_use_relative_distances():
    assert wheels.gesture("tint", "gamma", {"x": 20, "y": -10}) == (58, 20, -10)
    assert wheels.gesture("saturation", "gain", {"up": -12}) == (11, 0, 12)
    assert wheels.gesture("luminance", "lift", {"up": 30}) == (105, 0, -30)
    for values in ({"x": 0}, {"x": 31}, {"x": -31}, {"y": .3}, {"x": True}, {"other": 1}):
        with pytest.raises(ValueError):
            wheels.gesture("tint", "offset", values)
    base = draft.wheel_values({})["lift"]
    assert wheels.moved(base, {**base, "y": .12}, "luminance", -30)
    assert not wheels.moved(base, {**base, "y": .12}, "luminance", 30)
    assert not wheels.moved(base, {**base, "s": .12, "b": .03}, "saturation", -30)
    assert wheels.moved(base, {**base, "r": .12, "b": -.03}, "tint", -30)
    assert not wheels.moved(base, base, "tint", 30)
