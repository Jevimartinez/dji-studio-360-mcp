from types import SimpleNamespace

import pytest

from dji360 import gui, image_controls as image


@pytest.mark.parametrize("setting,value", [
    ("deflicker", True), ("stitching", "default"), ("chromatic_correction", 1),
    ("composition_correction", "off"), ("spherical_correction", None), ("unknown", False)])
def test_wrong_type(setting, value):
    with pytest.raises(ValueError):
        image.validate(setting, value)


@pytest.mark.parametrize("bottom,notches", [(True, -8), (False, 8)])
def test_scroll_inside_inspector_and_recheck(monkeypatch, bottom, notches):
    events = []
    st = SimpleNamespace(by_id=lambda _: None, rel=lambda _: (435, 80, 1409, 568),
                         wheel=lambda *args: events.append(args))
    player = SimpleNamespace(scale=1, check=lambda: events.append("check"))
    monkeypatch.setattr(image.time, "sleep", lambda _: None)
    monkeypatch.setattr(image.ui, "_header", lambda _: (1409, 0, 1705, 79))
    image.scroll_image(st, player, bottom=bottom)
    assert events == ["check", (1449, 324, notches), "check"]


def test_image_controls_match_by_combo_and_switch_layout(monkeypatch):
    items = [({"role": "ComboBox", "box": (2071, 387, 2255, 411), "name": "Desactivado"}, None)]
    for y, checked in ((184, True), (364, True), (484, True), (517, False), (550, False), (629, True)):
        items.append(({"role": "CheckBox", "box": (2231, y-7, 2255, y+7), "checked": checked},
                      SimpleNamespace(ClassName="LightBaseSwitch_QML")))
    st = SimpleNamespace(by_id=lambda _: None, rel=lambda _: (435, 80, 1978, 774))
    monkeypatch.setattr(image.ui, "controls", lambda _: items)
    combo, toggles = image.group(st, 1)
    for setting, value in (("deflicker", "off"), ("stitching", "optical_flow"),
                           ("chromatic_correction", True), ("composition_correction", False),
                           ("spherical_correction", True)):
        image.validate(setting, value)
        assert image.matches(combo, toggles, setting, value)
    # A partially clipped switch cannot be used for a verified edit.
    st.rel = lambda _: (435, 80, 1978, 632)
    with pytest.raises(gui.StudioError):
        image.group(st, 1)
    st.rel = lambda _: (435, 80, 1978, 774)
    items[4][0]["checked"] = True
    with pytest.raises(gui.StudioError):
        image.group(st, 1)
    items.pop()
    with pytest.raises(gui.StudioError):
        image.group(st, 1)


def test_panel_requires_opt_in_and_matching_selection_on_mixed_video(monkeypatch):
    clips = [{"type": "VideoClip", "clip_id": "a"}, {"type": "PanoramaVideo", "clip_id": "b"}]
    player = SimpleNamespace(scale=1, running=lambda: False)
    monkeypatch.setattr(image, "Player", lambda *args: player)
    monkeypatch.setattr(image.draft, "load", lambda pid: (None, None))
    monkeypatch.setattr(image.draft, "summarize", lambda doc: {"tracks": [{"type": 1, "clips": clips}]})
    opened = []
    monkeypatch.setattr(image.ui, "inspector", lambda st, pid, section: opened.append(section))

    def selection(st, rows, scale, *, allow_flat, overlay_bottom=None):
        if not allow_flat:
            raise gui.StudioError("OSV only")
        return [], [0]

    monkeypatch.setattr(image.framing, "selection", selection)
    with pytest.raises(gui.StudioError, match="OSV only"):
        image.image_panel(None, 1, "a")
    with pytest.raises(gui.StudioError, match="select"):
        image.image_panel(None, 1, "b", "adjust", allow_flat=True)
    assert not opened
    assert image.image_panel(None, 1, "a", "adjust", allow_flat=True)[3] == 0
    assert opened == ["adjust"]


def neutral():
    return dict(scale_x=100, scale_y=100, proportional=True, translate_x=0, translate_y=0, rotation=0)


def test_native_transform_math():
    before = neutral()
    target = image.transform_target(before, [16, 9], "scale", 75)
    assert target["scale_x"] == target["scale_y"] == 75
    x = image.transform_target(target, [16, 9], "x", 120)
    assert x["translate_x"] == .0625
    y = image.transform_target(x, [16, 9], "y", -55)
    assert y["translate_y"] == pytest.approx(55/1080)
    rotated = image.transform_target(y, [16, 9], "rotate", 30)
    assert rotated["rotation"] == 30
    assert image.transform_target(rotated, [16, 9], "reset", None) == before


@pytest.mark.parametrize("action,value", [("height", 120), ("width", 40), ("rotate", 181),
                                          ("top", 1), ("x", 1921), ("scale", 0), ("scale", True)])
def test_bad_transform_parameters(action, value):
    with pytest.raises(ValueError):
        image.transform_target(neutral(), [9, 16], action, value)


@pytest.mark.parametrize("button,axis,offset", [
    ("left", "x", -.35), ("center_x", "x", 0), ("right", "x", .35),
    ("top", "y", -.45), ("center_y", "y", 0), ("bottom", "y", .45)])
def test_position_from_native_alignment(button, axis, offset):
    before = dict(neutral(), proportional=False, scale_x=65, scale_y=55)
    result = image.transform_target(before, [16, 9], button, None)
    assert result["translate_"+axis] == pytest.approx(offset)


def test_basic_levels_match_panel_units_and_signs():
    saved = image.draft.basic_values({"blacks": -.17, "vignette": .23, "exposure": .11, "disable": True})
    assert saved["blacks"] == 17 and saved["vignette"] == -23 and saved["exposure"] == 11
    with pytest.raises(ValueError):
        image.basic_target(saved, "set", {"tint": 1})
    enabled = image.basic_target(saved, "enable", None)
    assert enabled["blacks"] == 17 and enabled["enabled"]
    result = image.basic_target(enabled, "set", {"whites": 100, "temperature": -100})
    assert result["temperature"] == -100 and result["whites"] == 100
    assert result["exposure"] == 11
    assert image.basic_target(result, "reset", None) == image.draft.basic_values({})


@pytest.mark.parametrize("values", [{}, None, {"unknown": 2}, {"blacks": False}, {"exposure": 101}, {"tint": .1}])
def test_bad_basic_values(values):
    with pytest.raises(ValueError):
        image.basic_target(image.draft.basic_values({}), "set", values)


def basic_panel(monkeypatch, offset):
    items = [({"role": "Slider", "box": (1583, 635, 1659, 659)}, SimpleNamespace(ClassName="LightSlider_QML"))]
    if offset < 240:
        items.append(({"role": "CheckBox", "name": "Corrección básica", "enabled": True, "checked": True,
                       "box": (1430, 215-offset, 1546, 243-offset)}, None))
    y = 283-offset
    for i, name in enumerate(image.draft.BASIC_FIELDS):
        if i:
            y += 75 if i in (7, 11) else 28
        items.append(({"role": "Slider", "enabled": True, "value": i, "box": (1508, y, 1650, y+12)},
                      SimpleNamespace(ClassName="LightCenterSlider_QML")))
    monkeypatch.setattr(image.ui, "controls", lambda _: items)
    return SimpleNamespace(s=.4, by_id=lambda _: None, rel=lambda _: (435, 80, 1409, 568)), items


@pytest.mark.parametrize("offset", [0, 144, 271])
def test_basic_read_clipped_rows_and_ignore_zoom(monkeypatch, offset):
    st, items = basic_panel(monkeypatch, offset)
    assert image.read_levels(st) == {"enabled": True, **dict(zip(image.draft.BASIC_FIELDS, range(13)))}
    if offset == 271:
        with pytest.raises(gui.StudioError):
            image.correction(st)
    items[-1][0]["enabled"] = False
    with pytest.raises(gui.StudioError):
        image.read_levels(st)
    items[-1][0]["enabled"] = True
    items[-1][0]["box"] = items[-2][0]["box"]
    with pytest.raises(gui.StudioError):
        image.read_levels(st)


def test_basic_scroll_stops_before_entering_a_number(monkeypatch):
    st, _ = basic_panel(monkeypatch, 0)
    events = []
    player = SimpleNamespace(scale=1, check=lambda: None)

    def wheel(x, y, n):
        assert (x, y, n) == (1449, 324, -1)
        events.append(n)
        basic_panel(monkeypatch, 72*len(events))

    st.wheel = wheel
    monkeypatch.setattr(image.time, "sleep", lambda _: None)
    assert image.basic_field(st, player, "vignette", lambda: None) == (1672, 575)
    assert events == [-1, -1]
    st.wheel = lambda *args: None
    basic_panel(monkeypatch, 0)
    with pytest.raises(gui.StudioError, match="reveal"):
        image.basic_field(st, player, "vignette", lambda: None)


@pytest.mark.parametrize("offset,count", [(0, 3), (216, 3), (244, 2), (272, 1)])
def test_basic_below_expanded_log_style(monkeypatch, offset, count):
    st, items = basic_panel(monkeypatch, offset-148)
    for y in (237, 265, 293)[-count:]:
        items.append(({"role": "Slider", "enabled": False, "value": 0, "box": (1500, y-offset, 1650, y+12-offset)},
                      SimpleNamespace(ClassName="LightCenterSlider_QML")))
    assert image.read_levels(st) == {"enabled": True, **dict(zip(image.draft.BASIC_FIELDS, range(13)))}
    items[-1][0]["box"] = (1508, 293-offset, 1650, 305-offset)
    with pytest.raises(gui.StudioError, match="sliders above"):
        image.read_levels(st)


@pytest.mark.parametrize("ratio", [[16, 9], [9, 16], [1, 1], [4, 3], [3, 4]])
@pytest.mark.parametrize("x,y", [(324, -216), (-1920, 1080), (1920, -1080), (-1, 1), (0, 0)])
def test_inspector_position_is_independent_of_player_pixels(ratio, x, y):
    initial = dict(neutral(), rotation=5, scale_x=75, scale_y=75)
    first = image.transform_target(initial, ratio, "x", x)
    second = image.transform_target(first, ratio, "y", y)
    assert first == dict(initial, translate_x=x/1920)
    assert second == dict(first, translate_y=-y/1080)


@pytest.mark.parametrize("ratio", [None, [9, 16, 0], [1, 2], [True, 1], [16., 9], "16:9"])
def test_inspector_refuses_unknown_position_units(ratio):
    for axis in ("x", "y"):
        with pytest.raises(ValueError, match="ratio"):
            image.transform_target(neutral(), ratio, axis, 10)


@pytest.mark.parametrize("axis,other", [("translate_x", "translate_y"), ("translate_y", "translate_x")])
def test_position_preserves_other_transform_fields_at_saved_precision(axis, other):
    shot = dict(id="shot", __type__="PanoramaVideo", filters=[dict(k="TransformFilter", v="transform")])
    transform = dict(id="transform", __type__="TransformFilter", parent_id="shot", scale_x=.99999999)
    song = dict(id="sound", __type__="AudioClip", gain=.001)
    doc = {"data": {"nodes": [shot, transform, song]}}

    def checked():
        return image.protected_nodes(doc, ["shot"], axis)

    baseline = checked()
    transform[axis] = .2
    assert checked() == baseline
    transform[other] = .00000001
    assert checked() != baseline
    del transform[other]
    transform["scale_x"] = 1.
    assert checked() != baseline
    shot["filters"] = []
    with pytest.raises(gui.StudioError, match="transform"):
        checked()


@pytest.mark.parametrize("action,values,changes", [
    ("status", None, None),
    ("set", {"vignette": -12, "contrast": 2, "exposure": 7}, ["exposure", "vignette"]),
    ("set", {"contrast": 2}, []),
    ("disable", None, ["enabled"]),
    ("reset", None, list(image.draft.BASIC_FIELDS)[1:]),
])
def test_basic_status_and_preview_recheck_live_levels_without_writing(monkeypatch, action, values, changes):
    from unittest.mock import Mock
    from dji360 import curves

    st, _ = basic_panel(monkeypatch, 0)
    before = image.read_levels(st)
    clips = [{"clip_id": "clip", "basic": before.copy()}]
    summary = {"tracks": [{"type": 1, "clips": clips}]}
    player = Mock(scale=1)
    edit = Mock()
    edit.check.return_value = summary
    monkeypatch.setattr(image, "image_panel", Mock(return_value=(player, summary, clips, 0)))
    monkeypatch.setattr(image, "PictureEdit", Mock(return_value=edit))
    monkeypatch.setattr(curves, "tab", Mock())
    monkeypatch.setattr(image, "scroll_image", Mock())
    monkeypatch.setattr(image.draft, "backup", Mock(side_effect=AssertionError))
    monkeypatch.setattr(image, "enter_number", Mock(side_effect=AssertionError))

    def read():
        return image.adjust(st, 1, "clip", action, values, preview=changes is not None)

    result = read()
    assert result["basic"] == before == clips[0]["basic"]
    if changes is None:
        assert result == {"clip_id": "clip", "status": "verified", "basic": before}
    else:
        assert result["status"] == "preview"
        assert result["changed_fields"] == changes
        assert result["target"] == image.basic_target(before, action, values)
    edit.check.return_value = {"tracks": []}
    with pytest.raises(gui.StudioError):
        read()
    edit.check.return_value = summary
    monkeypatch.setattr(image, "read_levels", Mock(side_effect=[before, dict(before, contrast=-7)]))
    with pytest.raises(gui.StudioError):
        read()


@pytest.mark.parametrize("preview,values", [(True, None), (False, {}), (False, {"exposure": 1})])
def test_basic_status_rejects_edit_requests_before_opening(preview, values):
    with pytest.raises(ValueError):
        image.adjust(None, 1, "clip", "status", values, preview=preview)


@pytest.mark.parametrize("offset", [0, 144, 271])
def test_basic_compact_section_headers_are_consistent(monkeypatch, offset):
    st, items = basic_panel(monkeypatch, offset)
    levels = items[-13:]
    for i, (row, _) in enumerate(levels):
        x, y, right, bottom = row["box"]
        delta = 15*(1+int(i >= 7)+int(i >= 11))
        row["box"] = x, y-delta, right, bottom-delta
    assert image.read_levels(st) == {"enabled": True, **dict(zip(image.draft.BASIC_FIELDS, range(13)))}
    for row, _ in levels[11:]:
        x, y, right, bottom = row["box"]
        row["box"] = x, y+15, right, bottom+15
    with pytest.raises(gui.StudioError, match="layout"):
        image.read_levels(st)
