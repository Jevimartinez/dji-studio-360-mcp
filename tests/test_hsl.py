import pytest

from dji360 import draft, hsl


def test_native_swatch_order_and_units():
    presets = [{"preset": 4+i, "hsl": [(12+i)/100, -.13, .14]} for i in range(8)]
    saved = draft.hsl_values({"presets": presets})
    assert saved["enabled"]
    assert saved["colors"]["red"] == {"hue": 12, "saturation": -13, "lightness": 14}
    assert [color["hue"] for color in saved["colors"].values()] == list(range(12, 20))
    changed = hsl.target(saved, "set", "cyan", {"saturation": 90})
    assert changed["colors"]["cyan"]["saturation"] == 90
    assert saved["colors"]["cyan"]["saturation"] == -13
    off = hsl.target(changed, "disable", None, None)
    assert off["colors"] == changed["colors"] and not off["enabled"]
    with pytest.raises(ValueError):
        hsl.target(off, "set", "green", {"hue": 20})
    reset = hsl.target(changed, "reset", "cyan", None)
    assert reset["colors"]["cyan"] == dict.fromkeys(draft.HSL_FIELDS, 0)
    assert reset["colors"]["blue"] == saved["colors"]["blue"]
    assert hsl.target(changed, "reset_all", None, None) == draft.hsl_values({})


@pytest.mark.parametrize("cmd,color,values", [
    ("select", None, None), ("set", "red", {}), ("reset", None, None),
    ("reset_all", "green", None), ("disable", None, {"hue": 1}),
    ("set", "blue", {"hue": 101}), ("set", "red", {"unknown": 1}),
    ("set", "red", {"lightness": 2.5}), ("set", "green", {"saturation": True})])
def test_bad_hsl_actions(cmd, color, values):
    with pytest.raises(ValueError):
        hsl.target(draft.hsl_values({}), cmd, color, values)
