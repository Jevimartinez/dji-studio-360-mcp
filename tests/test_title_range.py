from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, title_range as tr
from tests.test_titles import fixture


def data():
    project = fixture()
    project["tracks"][0]["clips"][0].update(type="PanoramaVideo", timeline=[0, 8])
    project["tracks"][1]["clips"][0]["timeline"] = [2, 5]
    return project


@pytest.mark.parametrize("action,frame,expected", [
    ("move", 0, (0, 90)), ("move", 150, (150, 240)), ("start", 70, (70, 150)),
    ("start", 0, (0, 150)), ("end", 240, (60, 240)), ("end", 120, (60, 120)),
])
def test_title_duration_can_expand_or_shrink(action, frame, expected):
    project = data()
    assert tr.plan(project, "title", action, 60, 150, frame, 30) == expected
    assert project == data()


@pytest.mark.parametrize("action,start,end,frame", [
    ("move", 61, 150, 0), ("end", 60, 151, 240), ("move", 60, 150, 151),
    ("move", 60, 150, -1), ("start", 60, 150, 150), ("end", 60, 150, 60),
    ("start", 60, 150, False), ("unknown", 60, 150, 100),
])
def test_title_refuses_stale_or_invalid_timing(action, start, end, frame):
    with pytest.raises(ValueError):
        tr.plan(data(), "title", action, start, end, frame, 30)


@pytest.mark.parametrize("fault", [None, "track", "clip", "other", "text", "extra"])
def test_match_both_saved_intervals_and_preserve_every_other_node(fault):
    old = {"data": {"nodes": [
        dict(id="track", type=3, clips=[dict(id="title", s=2000000, e=5000000)]),
        dict(id="title", __type__="TextClip", parent_id="track", time_range=[2000000, 5000000], text="A"),
        dict(id="video", speed=1),
    ]}}
    new = deepcopy(old)
    nodes = new["data"]["nodes"]
    nodes[0]["clips"] = [dict(id="title", e=3000000)]
    nodes[1]["time_range"] = [0, 3000000]
    if fault == "track":
        nodes[0]["clips"][0]["s"] = 1
    if fault == "clip":
        nodes[1]["time_range"][1] -= 1
    if fault == "other":
        nodes[2]["speed"] = 1.00000001
    if fault == "text":
        nodes[1]["text"] = "B"
    if fault == "extra":
        nodes.append(dict(id="extra"))
    assert tr.verified(old, new, "title", (0, 90), 30) == (fault is None)


@pytest.mark.parametrize("selected", [False, True])
def test_title_geometry_verifies_both_outlines_and_the_ruler(selected):
    image = Image.new("RGB", (550, 210), (25, 25, 26))
    draw = ImageDraw.Draw(image)
    draw.rectangle((184, 65, 333, 83), fill=(10, 155, 131), outline="white" if selected else None, width=2)
    draw.line((250, 20, 250, 150), fill=(223, 223, 223))
    assert tr.band(image, 100, 60, 150, 100, 250) == ((184, 334, (259, 75)), selected)
    with pytest.raises(gui.StudioError):
        tr.band(image, 100, 60, 150, 100, 265)
    draw.line((184, 65, 333, 65), fill="black" if selected else "white")
    with pytest.raises(gui.StudioError):
        tr.band(image, 100, 60, 150, 100, 250)
