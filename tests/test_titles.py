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
