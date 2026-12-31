from copy import deepcopy

import pytest

from dji360 import gui, remove_layers as rm
from tests.test_move_layers import sample


def scene():
    data, nodes = sample()
    nodes["project"] = dict(id="project", __type__="Draft", tracks=[t["id"] for t in data["tracks"]])
    for t in data["tracks"]:
        nodes[t["id"]].update(__type__="Track", type=t["type"], parent_id="project")
    nodes["face"] = dict(id="face", __type__="Asset", ref_nodes=["first", "second"])
    nodes["file"] = dict(id="file", __type__="Asset", ref_nodes=["id", "sound"])
    nodes["style"] = dict(id="style", __type__="TextBasicFilter", parent_id="first")
    nodes["meta"] = dict(id="meta", __type__="Metadata", parent_id="style")
    return data, nodes


@pytest.mark.parametrize("ids,deleted,asset", [
    (["first", "second"], ["lower", "upper"], "face"),
    (["id", "sound"], ["music", "effects"], "file"),
])
def test_delete_group_keeps_files_and_every_survivor(ids, deleted, asset):
    data, nodes = scene()
    result, info = rm.plan(data, nodes, ids)
    assert info["removed_track_ids"] == deleted
    assert info["clip_ids"] == ids
    assert result["project"]["tracks"] == [t for t in nodes["project"]["tracks"] if t not in deleted]
    assert result[asset] == dict(id=asset, __type__="Asset")
    removed = set(deleted+ids)
    if "first" in ids:
        removed.update(["style", "meta"])
    assert nodes.keys()-result.keys() == removed
    for key in result.keys()-{asset, "project"}:
        assert result[key] == nodes[key]
    assert (data, nodes) == scene()


def test_partially_used_row_and_shared_asset_survive():
    data, nodes = scene()
    data["tracks"][1]["clips"].append(dict(clip_id="keep", type="TextClip", timeline=[5, 6]))
    nodes["lower"]["clips"].append(dict(id="keep", s=5000000, e=6000000))
    nodes["keep"] = dict(id="keep", __type__="TextClip", parent_id="lower", time_range=[5000000, 6000000])
    nodes["face"]["ref_nodes"].append("keep")
    result, info = rm.plan(data, nodes, ["first", "second"])
    assert info["removed_track_ids"] == ["upper"]
    assert result["lower"]["clips"] == nodes["lower"]["clips"][1:]
    assert result["keep"] == nodes["keep"]
    assert result["face"]["ref_nodes"] == ["keep"]


@pytest.mark.parametrize("ids", [[], ["first"], ["first", "sound"], ["v", "first"],
                                 ["second", "first"], ["sound", "sound"], ["id", "absent"]])
def test_never_delete_video_unknown_or_mixed_groups(ids):
    with pytest.raises(ValueError):
        rm.plan(*scene(), ids)


def test_wrong_owner_and_changed_selection_refused():
    data, nodes = scene()
    nodes["first"]["parent_id"] = "upper"
    with pytest.raises(gui.StudioError):
        rm.plan(data, nodes, ["first", "second"])
    data["markers"] = [dict(scope="timeline", seconds=3)]
    with pytest.raises(ValueError):
        rm.plan(data, nodes, ["id", "sound"])
