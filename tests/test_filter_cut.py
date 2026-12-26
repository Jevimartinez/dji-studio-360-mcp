"""Exact EffectFilter and StyleFilter preservation at native timeline cuts."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import filter_cut as cut, framing, gui, timeline


def fixture(fields=("effect", "filter"), command="split", flat=False, enabled=True):
    kind = "VideoClip" if flat else "PanoramaVideo"
    clip = dict(clip_id="left", type=kind, file="test.mp4" if flat else "test.osv",
                timeline=[0, 8], source_in=16, source_out=24, speed=1, speed_type=0)
    before = {"markers": [], "tracks": [dict(type=1, id="video", clips=[clip])]}
    shot = dict(id="left", __type__=kind, filters=[])
    root = dict(id="root", __type__="Draft", assets=[])
    nodes = [root, shot]
    doc = {"data": {"nodes": nodes}}
    for field in fields:
        node_type, code = cut.KINDS[field]
        aid = field + "_asset"
        root["assets"].append(aid)
        shot["filters"].append({"k": node_type, "v": field})
        node = dict(id=field, __type__=node_type, parent_id="left", resource_asset=aid,
                    layer=-1, local_range=[0, 0], disable=not enabled)
        if field == "effect":
            node["effect_params"] = {"style_factor": .6}
        else:
            node["factor"] = .4000000000000001
        nodes.extend([node, dict(id=aid, __type__="Asset", type=code, ref_nodes=[field], locator=field)])
        clip[field] = dict(id=field, linked=True, enabled=enabled)
    expected, _ = timeline.video_plan(before, command, "left", 120, 30, True)
    after, saved = deepcopy(expected), deepcopy(doc)
    if command == "split":
        right = after["tracks"][0]["clips"][1]
        right["clip_id"] = "right"
        new = saved["data"]["nodes"]
        new.append(dict(id="right", __type__=kind, filters=[]))
        by = {n["id"]: n for n in new}
        for field in fields:
            fid = field + "_copy"
            right[field]["id"] = fid
            new.append(dict(by[field], id=fid, parent_id="right"))
            by["right"]["filters"].append({"k": by[field]["__type__"], "v": fid})
            by[field + "_asset"]["ref_nodes"].insert(0, fid)
    return before, doc, expected, after, saved


def check(case, command="split"):
    before, doc, expected, after, saved = case
    protected = cut.snapshot(doc, before)
    old_ids = {n["id"] for n in doc["data"]["nodes"]}
    return cut.resolve(expected, after, 0, command, protected, saved, old_ids)


@pytest.mark.parametrize("fields", [("effect",), ("filter",), ("filter", "effect")])
@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("flat", [True, False])
def test_split_maps_fresh_ids_without_changing_shared_assets(fields, enabled, flat):
    case = fixture(fields, flat=flat, enabled=enabled)
    initial = deepcopy(case)
    adjusted, copied = check(case)
    assert case == initial
    assert copied == {"right_" + k + "_id": k + "_copy" for k in fields}
    assert timeline.video_verified(adjusted, case[3], 30)
    case[3]["tracks"][0]["clips"][1]["timeline"][1] = 9
    assert not timeline.video_verified(adjusted, case[3], 30)


@pytest.mark.parametrize("command", ["trim_left", "trim_right"])
def test_trim_preserves_every_filter_node(command):
    case = fixture(command=command)
    assert check(case, command) == (case[2], {})
    case[-1]["data"]["nodes"][2]["layer"] = 0
    assert check(case, command) is None


@pytest.mark.parametrize("target,field,value", [
    ("effect_copy", "effect_params", {"style_factor": .61}),
    ("effect_copy", "parent_id", "left"), ("effect_copy", "local_range", [0, 1]),
    ("effect", "disable", True), ("filter_copy", "factor", .4),
    ("effect_asset", "ref_nodes", ["effect"]), ("filter_asset", "type", 6),
    ("filter_asset", "ref_nodes", ["filter", "filter_copy", "filter"]),
    ("filter_asset", "locator", "other"), ("root", "assets", ["filter_asset"]),
    ("right", "filters", []), ("left", "filters", [{"k": "StyleFilter", "v": "filter_copy"}]),
])
def test_split_refuses_unrelated_or_inexact_copies(target, field, value):
    case = fixture()
    by = {n["id"]: n for n in case[-1]["data"]["nodes"]}
    by[target][field] = value
    assert check(case) is None


def test_rejects_reuse_of_an_existing_unrelated_id():
    case = fixture()
    case[1]["data"]["nodes"].append({"__type__": "Other", "id": "effect_copy"})
    assert check(case) is None


def test_preview_auto_targets_filtered_flat_shot_and_rejects_duplicate_links(monkeypatch):
    before, doc, *_ = fixture(flat=True)
    st = Mock()
    player = Mock(fps=30, scale=1)
    player.running.return_value = False
    player.frame.return_value = 120
    monkeypatch.setattr(timeline, "Player", lambda *_: player)
    monkeypatch.setattr(timeline.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(timeline.draft, "summarize", lambda _: before)
    monkeypatch.setattr(timeline, "switches", lambda *_: (None, {"magnet": True}))
    monkeypatch.setattr(framing, "select_ids", Mock())
    preview = timeline.edit(st, 1, "split", 120, preview=True)
    assert preview["clip_id"] == "left" and preview["tracks"] == [[(0, 120), (120, 240)]]
    assert preview["effect_id"] == "effect" and preview["filter_id"] == "filter"
    assert "right_filter_id" not in preview
    doc["data"]["nodes"][1]["filters"] *= 2
    with pytest.raises(gui.StudioError):
        timeline.edit(st, 1, "split", 120)
    framing.select_ids.assert_not_called()
    st.click.assert_not_called()
