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


@pytest.mark.parametrize("command", ["set", "reset", "tint", "saturation", "luminance"])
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


@pytest.mark.parametrize("name", draft.LOG_WHEELS)
def test_log_levels_and_individual_reset(name):
    initial = draft.wheel_values({"midtone_y": -.06, "offset_b": .14, "shadow_s": .08}, draft.LOG_WHEELS)
    changed = wheels.target(initial, "set", name, {"g": -.25, "r": .19}, draft.LOG_WHEELS)
    assert changed[name] == dict(initial[name], g=-.25, r=.19)
    reset = wheels.target(changed, "reset", name, None, draft.LOG_WHEELS)
    assert reset == {**initial, name: dict.fromkeys("rgbsy", 0)}
    assert wheels.gesture("tint", name, {"x": 12}, draft.LOG_WHEELS) == (58, 12, 0)
    assert wheels.gesture("luminance", name, {"up": -12}, draft.LOG_WHEELS) == (105, 0, 12)
    assert wheels.target(changed, "reset_all", None, None, draft.LOG_WHEELS) == draft.wheel_values({}, draft.LOG_WHEELS)


@pytest.mark.parametrize("command", ["set", "reset", "tint", "saturation", "luminance"])
def test_log_offset_cannot_land_on_primary_offset(monkeypatch, command):
    from unittest.mock import Mock

    clip = {"wheels": draft.wheel_values({}), "log_wheels": draft.wheel_values({}, draft.LOG_WHEELS)}
    monkeypatch.setattr(wheels.image_controls, "image_panel", Mock(return_value=(Mock(), {}, [clip], 0)))
    monkeypatch.setattr(wheels.image_controls, "PictureEdit", Mock())
    monkeypatch.setattr(wheels.curves, "tab", Mock())
    monkeypatch.setattr(wheels, "panel", lambda st: ({"checked": True}, {"name": "Principal"}))
    monkeypatch.setattr(draft, "backup", Mock())
    with pytest.raises(wheels.gui.StudioError, match="Select Log"):
        wheels.change(Mock(), 1, "clip", command, "offset", {"r": .11}, "log")
    draft.backup.assert_not_called()


@pytest.mark.parametrize("command", ["primary", "log", "enable", "disable", "reset_all", "status"])
def test_group_and_status_commands_refuse_partial_scope(command):
    with pytest.raises(ValueError):
        wheels.change(None, 1, "clip", command, None, None, "log")
    with pytest.raises(ValueError):
        wheels.change(None, 1, "clip", command, "offset", None)


@pytest.mark.parametrize("names,invalid", [(draft.LOG_WHEELS, "lift"), (draft.WHEELS, "shadow")])
def test_wheel_names_must_match_mode(names, invalid):
    before = draft.wheel_values({}, names)
    with pytest.raises(ValueError):
        wheels.target(before, "set", invalid, {"r": .1}, names)
    with pytest.raises(ValueError):
        wheels.gesture("tint", invalid, {"x": 13}, names)


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 2])
@pytest.mark.parametrize("dx,dy,value", [(0, 0, 153), (5, -9, 235), (-22, 10, 235)])
def test_tint_handle_tracks_current_color_even_when_off_center(scale, dx, dy, value):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (240, 240), (30, 55, 120))
    draw = ImageDraw.Draw(image)
    x, y = 120+round(dx*scale), 120+round(dy*scale)
    radius = round(2.5*scale)
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=(value,)*3)
    assert wheels.tint_handle(image, (120, 120), scale) == (x, y)
    draw.ellipse((147, 147, 153, 153), fill="white")
    with pytest.raises(wheels.gui.StudioError):
        wheels.tint_handle(image, (120, 120), scale)


def test_tint_handle_rejects_missing_marker_and_cropped_wheel():
    from PIL import Image

    image = Image.new("RGB", (120, 120), (45, 50, 180))
    with pytest.raises(wheels.gui.StudioError):
        wheels.tint_handle(image, (60, 60), 1)
    with pytest.raises(wheels.gui.StudioError):
        wheels.tint_handle(image, (20, 20), 1)


@pytest.mark.parametrize("command", ["enable", "disable", "reset_all"])
def test_header_actions_verify_both_modes_even_on_a_log_only_grade(monkeypatch, command):
    from copy import deepcopy
    from types import SimpleNamespace
    from unittest.mock import Mock

    disabled = command == "enable"
    clip = {"wheels": draft.wheel_values({"disable": disabled}),
            "log_wheels": draft.wheel_values({"disable": disabled, "offset_r": -.23}, draft.LOG_WHEELS)}
    clips = [clip]
    initial = {"tracks": [{"clips": clips}]}
    saved = deepcopy(initial)
    result = saved["tracks"][0]["clips"][0]
    for key in ("wheels", "log_wheels"):
        result[key]["enabled"] = command != "disable"
    if command == "reset_all":
        result["log_wheels"]["offset"]["r"] = 0

    st, edit = Mock(), Mock()
    edit.read.return_value = deepcopy(initial)
    # The native checkbox can be ready long before the draft catches up.
    # A reset must still send only one click, even after several stale reads.
    def delayed_save(_):
        if (st.click.called or st._send.called) and edit.read.call_count >= 4:
            edit.read.return_value = saved

    monkeypatch.setattr(wheels.time, "sleep", delayed_save)
    fake = (SimpleNamespace(scale=1), initial, clips, 0)
    monkeypatch.setattr(wheels.image_controls, "image_panel", Mock(return_value=fake))
    monkeypatch.setattr(wheels.image_controls, "PictureEdit", Mock(return_value=edit))
    monkeypatch.setattr(wheels.curves, "tab", Mock())
    check = {"checked": not disabled, "box": (1430, 128, 1575, 156)}

    def panel(_):
        enabled = result["wheels"]["enabled"] if st.click.called or st._send.called else not disabled
        return dict(check, checked=enabled), {"name": "Registro"}

    monkeypatch.setattr(wheels, "panel", panel)
    monkeypatch.setattr(draft, "backup", Mock(return_value="backup"))
    response = wheels.change(st, 1, "clip", command, None, None)
    assert response["status"] == "verified" and response["mode"] == "log"
    assert response["wheels"] == result["wheels"]
    assert response["log_wheels"] == result["log_wheels"]
    assert st.click.call_count + st._send.call_count == 1
    assert wheels.image_controls.PictureEdit.call_args.args[-1] == "both_wheels"


@pytest.mark.parametrize("stale_mode", [False, True])
def test_retry_only_an_individual_reset_after_rechecking_mode_and_levels(monkeypatch, stale_mode):
    from copy import deepcopy
    from types import SimpleNamespace
    from unittest.mock import Mock

    clip = {"wheels": draft.wheel_values({"offset_b": .31}),
            "log_wheels": draft.wheel_values({"offset_b": -.21}, draft.LOG_WHEELS)}
    clips = [clip]
    original = {"tracks": [{"clips": clips}]}
    saved = deepcopy(original)
    saved["tracks"][0]["clips"][0]["log_wheels"]["offset"]["b"] = 0
    st, edit = Mock(), Mock()
    edit.read.return_value = deepcopy(original)
    check = {"checked": True, "box": (1430, 128, 1575, 156)}

    def panel(_):
        return check, {"name": "Primary" if stale_mode and st._send.called else "Log"}

    def reset(*args, **kwargs):
        if st._send.call_count == 2:
            edit.read.return_value = saved

    st._send.side_effect = reset
    fake = (SimpleNamespace(scale=1), original, clips, 0)
    monkeypatch.setattr(wheels.image_controls, "image_panel", Mock(return_value=fake))
    monkeypatch.setattr(wheels.image_controls, "PictureEdit", Mock(return_value=edit))
    monkeypatch.setattr(wheels.curves, "tab", Mock())
    monkeypatch.setattr(wheels, "panel", panel)
    monkeypatch.setattr(draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(wheels.time, "sleep", Mock())
    if stale_mode:
        with pytest.raises(wheels.gui.StudioError):
            wheels.change(st, 1, "clip", "reset", "offset", None, "log")
        assert st._send.call_count == 1
    else:
        response = wheels.change(st, 1, "clip", "reset", "offset", None, "log")
        assert response["status"] == "verified" and response["log_wheels"]["offset"]["b"] == 0
        assert st._send.call_count == 2 and clip["wheels"]["offset"]["b"] == .31
    st.click.assert_not_called()
