from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from dji360 import beauty, draft, gui, image_controls, level_controls as levels


@pytest.mark.parametrize("section,field,percent,actual", [
    ("basic", "exposure", 75, 51), ("basic", "blacks", 50, 0), ("basic", "vignette", 0, -100),
    ("beauty", "tan", 25, -49), ("beauty", "head", 75, 75), ("beauty", "smooth", 39, 39),
    ("beauty", "eyes", 0, 0), ("beauty", "chin", 0, -100), ("beauty", "mouth", 100, 100),
])
def test_native_track_rounds_to_whole_pixels(section, field, percent, actual):
    target = beauty.target if section == "beauty" else image_controls.basic_target
    before = (draft.beauty_values if section == "beauty" else draft.basic_values)({})
    goal = target(before, "slider", None, field, percent)
    assert goal == {**before, field: actual}
    assert target(goal, "reset_field", None, field) == before


@pytest.mark.parametrize("field", [*draft.BEAUTY, *draft.BASIC_FIELDS])
def test_label_reset_preserves_every_other_level(field):
    for names, target in [(draft.BEAUTY, beauty.target), (draft.BASIC_FIELDS, image_controls.basic_target)]:
        if field in names:
            before = {"enabled": True, **dict.fromkeys(names, 33)}
            assert target(before, "reset_field", None, field) == {**before, field: 0}
            assert before[field] == 33


@pytest.mark.parametrize("action,field,pct,values", [
    ("slider", "brightness", None, None), ("slider", "brightness", True, None),
    ("slider", "brightness", 0.5, None), ("slider", "brightness", 101, None),
    ("slider", "brightness", -1, None), ("slider", "enabled", 25, None),
    ("slider", None, 25, None), ("slider", "brightness", 25, {}),
    ("reset_field", "brightness", 0, None), ("reset_field", None, None, None),
    ("reset_field", "unknown", None, None), ("reset_field", "brightness", None, {"brightness": 1}),
    ("set", "brightness", None, {"brightness": 5}), ("reset", None, 10, None),
])
@pytest.mark.parametrize("target", [beauty.target, image_controls.basic_target])
def test_reject_ambiguous_controls(target, action, field, pct, values):
    with pytest.raises(ValueError):
        target({"enabled": True}, action, values, field, pct)
    with pytest.raises(ValueError):
        target({"enabled": False}, "reset_field", None, "brightness")


@pytest.mark.parametrize("section,x", [("basic", 1722), ("beauty", 1773)])
def test_click_matches_a_single_visible_label_and_the_correct_track(monkeypatch, section, x):
    st = Mock(hwnd=11)
    st.rel.return_value = (435, 80, 1623, 614)
    slider = {"enabled": True, "box": (x, 297, 1864, 309)}
    label = {"role": "Button", "enabled": True, "box": (1644, 295, 1710, 310)}
    controls = [(label, SimpleNamespace(ClassName="QQuickText"))]
    monkeypatch.setattr(levels.ui, "controls", lambda _: controls)
    levels.operate(st, section, slider, None)
    assert st._send.call_args_list == [call(11, 1677, 302), call(11, 1677, 302, 0x203, 0x202)]
    st.reset_mock()
    levels.operate(st, section, slider, 100)
    st._send.assert_called_once_with(11, 1858, 303)
    st.reset_mock()
    for bad in (dict(slider, enabled=False), dict(slider, box=(x, 640, 1864, 652)),
                dict(slider, box=(x+1, 297, 1864, 309))):
        with pytest.raises(gui.StudioError):
            levels.operate(st, section, bad, None)
    controls.extend(controls)
    with pytest.raises(gui.StudioError):
        levels.operate(st, section, slider, None)
    controls.clear()
    with pytest.raises(gui.StudioError):
        levels.operate(st, section, slider, 0)
    st._send.assert_not_called()
