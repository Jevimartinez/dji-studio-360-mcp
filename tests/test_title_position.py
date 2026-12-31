from copy import deepcopy

import pytest

from dji360 import draft, gui, title_position as pos, titles


def doc():
    return {"data": {"nodes": [
        dict(id="root", __type__="Draft", tracks=["v", "track"]),
        dict(id="v", __type__="Track", type=1, clips=[dict(id="shot", e=8000000)]),
        dict(id="shot", __type__="PanoramaVideo"),
        dict(id="track", __type__="Track", type=3, clips=[dict(id="title", e=3000000)]),
        dict(id="title", __type__="TextClip", text="Hello", filters=[dict(k="TransformFilter", v="transform")]),
        dict(id="transform", __type__="TransformFilter", parent_id="title", scale_x=1., scale_y=1.),
    ]}}


@pytest.mark.parametrize("index,command", list(enumerate(draft.TITLE_ALIGNMENT)))
def test_title_canvas_alignment_uses_native_metadata_and_protects_the_other_axis(index, command):
    old = doc()
    current = deepcopy(old)
    nodes = current["data"]["nodes"]
    nodes[4].update(metadata_id="align")
    nodes.append(dict(id="align", __type__="Metadata", parent_id="title", entries={"clip.lastAlign": index}))
    axis = "translate_x" if index < 3 else "translate_y"
    nodes[5][axis] = .7*(index%3-1)
    item = titles.title(draft.summarize(current))
    assert pos.matches(item, command, None)
    assert not pos.matches(item, draft.TITLE_ALIGNMENT[index-1], None)
    assert pos.protected(old, "title", command) == pos.protected(current, "title", command)
    nodes[5]["translate_y" if index < 3 else "translate_x"] = 1e-10
    assert pos.protected(old, "title", command) != pos.protected(current, "title", command)


@pytest.mark.parametrize("fault", ["wrong_parent", "missing", "extra", "bool", "index", "duplicate"])
def test_title_position_rejects_unexpected_or_unowned_metadata(fault):
    original = doc()
    nodes = original["data"]["nodes"]
    nodes[4].update(metadata_id="align")
    meta = dict(id="align", __type__="Metadata", parent_id="title", entries={"clip.lastAlign": 1})
    if fault != "missing":
        nodes.append(meta)
    if fault == "wrong_parent":
        meta["parent_id"] = "shot"
    if fault == "extra":
        meta["entries"]["unknown"] = True
    if fault in ("bool", "index"):
        meta["entries"]["clip.lastAlign"] = True if fault == "bool" else 6
    if fault == "duplicate":
        nodes.append(meta)
    with pytest.raises(gui.StudioError):
        pos.protected(original, "title", "x")


@pytest.mark.parametrize("setting,value", [
    ("x", -1921), ("y", 1081), ("rotate", -181), ("rotate", None), ("rotate", True),
    ("align_left", 0), ("reset_transform", 100), ("x", 1.5),
])
def test_bad_position_argument_precedes_any_ui_action(setting, value):
    with pytest.raises(ValueError):
        titles.format_title(None, 1, "id", setting, value=value)


def test_reset_preserves_title_style_text_and_every_video_node():
    old, new = doc(), doc()
    new["data"]["nodes"][5].update(translate_x=.13, translate_y=.27, rotation=15., scale_x=1.1, scale_y=1.1)
    keep = pos.protected(old, "title", "reset_transform")
    assert pos.protected(new, "title", "reset_transform") == keep
    for i in (2, 4, 5):
        changed = deepcopy(new)
        changed["data"]["nodes"][i]["unexpected"] = True
        assert pos.protected(changed, "title", "reset_transform") != keep
