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
