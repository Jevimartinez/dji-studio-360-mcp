from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import titles


def fixture():
    video = {"type": 1, "clips": [{"clip_id": "video", "timeline": [0, 3]}]}
    title = {"type": "TextClip", "clip_id": "title", "timeline": [0, 3], "text": "Default text",
             "text_style": {"color": [1, 1, 1], "stroke_color": [0, 0, 0, 0], "font_size": 90}}
    return {"tracks": [video, {"type": 3, "clips": [title]}], "markers": []}


def test_add_requires_default_text_at_confirmed_cut():
    after = fixture()
    before = deepcopy(after)
    before["tracks"].pop()
    assert titles.added(before, after, 0)
    assert not titles.added(before, after, 3)
    after["tracks"][0]["clips"][0]["timeline"] = [0, 4]
    assert not titles.added(before, after, 0)
    assert not titles.added(before, before, 0)


@pytest.mark.parametrize("i,preset", list(enumerate(titles.get_args(titles.Preset))))
def test_preset_requires_both_colors_and_unchanged_content(i, preset):
    before, after = fixture(), fixture()
    color, stroke = titles.COLORS[i]
    item = titles.title(after)
    style = item["text_style"]
    style.update(color=[v/255 for v in color], stroke_color=[v/255 for v in stroke]+[int(i != 0)],
                 stroke_width=64 if i else 0)
    assert titles.styled(before, after, preset)
    item["text"] = "unexpected"
    assert not titles.styled(before, after, preset)
    item["text"] = "Default text"
    style["stroke_color"][0] += .2
    assert not titles.styled(before, after, preset)


@pytest.mark.parametrize("action,text,preset", [
    ("add", "", None), ("edit", " ", None), ("preset", None, None), ("add", "x", "pink"),
    ("edit", "x"*201, None), ("edit", "a\tb", None), ("remove", "text", None), ("preset", None, "invalid"),
])
def test_bad_request_stops_before_interaction(action, text, preset):
    with pytest.raises(ValueError):
        titles.change(None, 1, action, "id", text, preset)


def test_selection_requires_title_color_and_horizontal_edges():
    im = Image.new("RGB", (200, 200))
    draw = ImageDraw.Draw(im)
    draw.rectangle((78, 65, 185, 83), fill="blue", outline="white")
    assert not titles.title_outline(im, 100, 100)
    draw.rectangle((78, 65, 185, 83), fill=(10, 155, 131), outline="white")
    assert titles.title_outline(im, 100, 100)
    assert not titles.title_outline(im, 100, 115)


@pytest.mark.parametrize("setting,enabled,value", [
    ("bold", None, 1), ("stroke", None, None), ("left", True, None), ("right", None, 2),
    ("font_size", None, 0), ("stroke_width", None, 65), ("opacity", None, 101), ("scale", None, 49),
    ("stroke_opacity", None, None), ("color", None, None),
])
def test_bad_format_request_stops_before_ui(setting, enabled, value):
    with pytest.raises(ValueError):
        titles.format_title(None, 1, "id", setting, enabled, value)


def test_native_stroke_units_and_unchanged_title():
    old, new = fixture(), fixture()
    item = titles.title(new)
    style = item["text_style"]
    style["stroke_color"][3] = 166/255
    assert titles.formatted(old, new, "stroke", True)
    assert titles.formatted(old, new, "stroke_opacity", 65)
    assert not titles.formatted(old, new, "stroke_opacity", 64)
    old = deepcopy(new)
    style["stroke_width"] = 36
    assert titles.formatted(old, new, "stroke_width", 18)
    item["text"] = "Modified"
    assert not titles.formatted(old, new, "stroke_width", 18)


def test_omitted_alignment_is_left_and_disabled_flags_are_absent():
    old, new = fixture(), fixture()
    style = titles.title(new)["text_style"]
    style.update(align=1, bold=True)
    assert titles.formatted(old, new, "center", True) is False
    style.pop("bold")
    assert titles.formatted(old, new, "center", True)
    assert titles.formatted(new, old, "left", True)
    assert not titles.formatted(new, old, "right", True)


def test_title_scale_requires_both_dimensions():
    old, new = fixture(), fixture()
    titles.title(old)["transform"] = {"scale_x": 100, "scale_y": 100}
    titles.title(new)["transform"] = {"scale_x": 120, "scale_y": 100}
    assert not titles.formatted(old, new, "scale", 120)
    titles.title(new)["transform"]["scale_y"] = 120
    assert titles.formatted(old, new, "scale", 120)


@pytest.mark.parametrize("event", ["ok", "clipped", "shifted", "wrong_value", "stroke", "duplicate"])
def test_scrolled_title_requires_both_anchors_and_visible_slider(monkeypatch, event):
    from unittest.mock import Mock

    item = titles.title(fixture())
    item["transform"] = {"scale_x": 100}
    st = Mock()
    st.rel.return_value = (435, 80, 1623, 480 if event == "clipped" else 614)
    stroke = dict(id="strokeCheckBox", role="CheckBox", box=(1644, 330, 1707, 358),
                  enabled=True, checked=event == "stroke")
    slider = dict(role="Slider", enabled=True, value=101 if event == "wrong_value" else 100,
                  box=(1711, 526 if event == "shifted" else 525, 1828, 549))
    controls = [stroke, slider] + ([slider] if event == "duplicate" else [])
    monkeypatch.setattr(titles.ui, "controls", lambda _: [(i, None) for i in controls])
    if event == "ok":
        assert titles.lower_origin(st, item) == (1644, -180)
    else:
        with pytest.raises(titles.gui.StudioError):
            titles.lower_origin(st, item)


@pytest.mark.parametrize("y", [90, 657, 658, 813])
def test_title_control_must_clear_the_timeline_toolbar(y):
    from unittest.mock import Mock

    st = Mock()
    st.rel.return_value = (435, 80, 1623, 614)
    if y == 657:
        titles.visible_row(st, y)
    else:
        with pytest.raises(titles.gui.StudioError):
            titles.visible_row(st, y)


def test_add_chooses_first_free_track_and_honors_explicit_layer():
    before = fixture()
    before["tracks"][0]["clips"][0]["timeline"] = [0, 10]
    assert titles.insertion(before, "video", 30, 90, None) == (0, 90, 1)
    assert titles.insertion(before, "video", 30, 0, None) == (0, 0, 2)
    assert titles.insertion(before, "video", 30, 120, 2) == (0, 120, 2)
    assert titles.insertion(before, "video", 30, None, 2) == (0, 0, 2)
    for frame, layer in [(89, 1), (-1, 2), (211, 2), (0, 3), (0, 0), (False, None), (120, True)]:
        with pytest.raises(ValueError):
            titles.insertion(before, "video", 30, frame, layer)
    with pytest.raises(ValueError):
        titles.insertion(before, "title", 30, 0, 2)
    with pytest.raises(ValueError):
        titles.change(None, 1, "edit", "title", text="test", layer=1)


@pytest.mark.parametrize("layer", [1, 2])
def test_added_title_matches_layer_interval_and_all_existing_clips(layer):
    before = fixture()
    before["tracks"][0]["clips"][0]["timeline"] = [0, 8]
    after = deepcopy(before)
    other = deepcopy(titles.title(before))
    other.update(clip_id="next", timeline=[4, 7])
    if layer == 1:
        after["tracks"][1]["clips"].append(other)
    else:
        after["tracks"].append(dict(type=3, clips=[other]))
    assert titles.inserted(before, after, 4, layer) == "next"
    assert titles.inserted(before, after, 4, 3-layer) is None
    assert titles.inserted(before, after, 3, layer) is None
    after["tracks"][1]["clips"][0]["text"] = "Changed"
    assert titles.inserted(before, after, 4, layer) is None
