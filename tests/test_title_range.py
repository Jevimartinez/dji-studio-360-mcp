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


def layered():
    project = data()
    track = project["tracks"][1]
    track["clips"].append(dict(deepcopy(track["clips"][0]), clip_id="later", timeline=[5, 7]))
    project["tracks"].append(dict(type=3, clips=[dict(deepcopy(track["clips"][0]), clip_id="above")]))
    return project


def test_identical_text_needs_unique_id():
    project = layered()
    assert tr.titles.title(project, "above") is project["tracks"][2]["clips"][0]
    for key in (None, "missing", "video"):
        with pytest.raises(gui.StudioError):
            tr.titles.title(project, key)
    project["tracks"][2]["clips"][0]["clip_id"] = "later"
    with pytest.raises(gui.StudioError):
        tr.titles.title(project, "later")


@pytest.mark.parametrize("fault", [None, "extra", "missing", "cut", "border", "ruler"])
def test_match_every_title_strip_before_selecting(fault):
    image = Image.new("RGB", (550, 210), (25, 25, 26))
    draw = ImageDraw.Draw(image)
    teal = (10, 155, 131)
    rows = [[("a", 0, 60), ("b", 60, 120)], [("c", 30, 90)]]
    draw.rectangle((84, 95, 203, 113), fill=teal)
    draw.rectangle((204, 95, 323, 113), fill=teal)
    draw.rectangle((202, 95, 206, 95), fill=teal if fault == "cut" else "black")
    if fault != "missing":
        draw.rectangle((144, 63, 263, 81), fill=teal, outline="white", width=2)
    if fault == "extra":
        draw.rectangle((360, 95, 420, 113), fill=teal)
    if fault == "border":
        draw.line((84, 95, 203, 95), fill="white")
    draw.line((184, 20, 184, 150), fill=(223, 223, 223))
    if fault:
        with pytest.raises(gui.StudioError):
            tr.strips(image, 130, rows, 55 if fault == "ruler" else 50, 184)
    else:
        bounds, selected = tr.strips(image, 130, rows, 50, 184)
        assert selected == ["c"]
        assert bounds["b"] == (204, 324, (264, 105))
        assert bounds["c"] == (144, 264, (204, 73))


def test_scoped_inspector_edits_do_not_accept_sibling_changes():
    from dji360 import title_color

    before = layered()
    after = deepcopy(before)
    tr.titles.title(after, "above")["text_style"]["bold"] = True
    assert tr.titles.formatted(before, after, "bold", True, "above")
    assert not tr.titles.formatted(before, after, "bold", True, "later")
    tr.titles.title(after, "later")["text"] = "changed"
    assert not tr.titles.formatted(before, after, "bold", True, "above")
    after = deepcopy(before)
    tr.titles.title(after, "later")["text_style"]["color"] = [0, 1, 0]
    assert title_color.accepted(before, after, "color", (0, 255, 0), "later")
    tr.titles.title(after, "above")["text_style"]["color"] = [0, 1, 0]
    assert not title_color.accepted(before, after, "color", (0, 255, 0), "later")


def test_remove_one_segment_or_empty_track_preserves_siblings():
    before = layered()
    after = tr.titles.without(before, "later")
    assert [c["clip_id"] for c in tr.titles.items(after)] == ["title", "above"]
    assert tr.titles.without(after, "above") == data()
    assert before == layered()


def test_timing_checks_neighbors_only_on_the_same_layer():
    before = layered()
    assert tr.plan(before, "above", "move", 60, 150, 90, 30) == (90, 180)
    assert tr.plan(before, "later", "split", 150, 210, 180, 30) == ((150, 180), (180, 210))
    for action, frame in [("start", 149), ("move", 0), ("split", 150), ("split", 210)]:
        with pytest.raises(ValueError):
            tr.plan(before, "later", action, 150, 210, frame, 30)


@pytest.mark.parametrize("fault", [None, "sibling", "text", "style", "font", "edge", "track", "extra"])
def test_split_verifies_both_title_nodes_and_copied_filters(fault):
    old = {"data": {"nodes": [
        dict(id="track", __type__="Track", clips=[dict(id="a", e=3000000)]),
        dict(id="a", __type__="TextClip", parent_id="track", time_range=[0, 3000000], resource_asset="font",
             text="ABC", filters=[dict(k="TextBasicFilter", v="fa")]),
        dict(id="font", __type__="Asset", ref_nodes=["a"]),
        dict(id="fa", __type__="TextBasicFilter", parent_id="a", bold=True),
        dict(id="video", __type__="VideoClip", speed=1),
    ]}}
    new = deepcopy(old)
    nodes = new["data"]["nodes"]
    nodes[0]["clips"] = [dict(id="a", e=1000000), dict(id="b", s=1000000, e=3000000)]
    nodes[1]["time_range"] = [0, 1000000]
    nodes[2]["ref_nodes"].append("b")
    nodes.append(dict(nodes[1], id="b", time_range=[1000000, 3000000], filters=[dict(k="TextBasicFilter", v="fb")]))
    nodes.append(dict(nodes[3], id="fb", parent_id="b"))
    if fault == "sibling":
        nodes[4]["speed"] = 2
    if fault == "text":
        nodes[5]["text"] = "D"
    if fault == "style":
        nodes[6]["bold"] = False
    if fault == "font":
        nodes[2]["ref_nodes"].pop()
    if fault == "edge":
        nodes[5]["time_range"][0] += 1
    if fault == "track":
        nodes[0]["clips"][1]["s"] += 1
    if fault == "extra":
        nodes.append(dict(id="extra", __type__="Track"))
    assert tr.split_id(old, new, "a", 30, 30) == ("b" if fault is None else None)
