from copy import deepcopy

import pytest

from dji360 import gui, move_layers as ml
from tests.test_mixed_layers import project


def sample():
    data = project()
    nodes = {}
    for track in data["tracks"]:
        links = []
        tid = track["id"]
        nodes[tid] = dict(id=tid, clips=links)
        for c in track["clips"]:
            cid = c["clip_id"]
            start, end = [round(t*1e6) for t in c["timeline"]]
            links.append({"id": cid, "e": end, **({"s": start} if start else {})})
            nodes[cid] = dict(id=cid, __type__=c["type"], parent_id=tid, time_range=[start, end])
    return data, nodes


@pytest.mark.parametrize("ids,start,target", [
    (["first", "second"], 30, [30, 120]), (["id", "sound"], 0, [0, 135]),
])
def test_shift_verified_in_both_track_and_clip_references(ids, start, target):
    data, nodes = sample()
    p = ml.plan(data, nodes, ids, start, 30)
    assert p["ranges"] == {key: target for key in ids}
    assert (data, nodes) == sample()
    after = deepcopy(nodes)
    for cid in ids:
        clip = after[cid]
        left, right = [round(t/30*1e6) for t in target]
        clip["time_range"] = [left, right]
        after[clip["parent_id"]]["clips"] = [{"id": cid, "e": right, **({"s": left} if left else {})}]
    assert ml.verified(nodes, after, p, 30)
    for key in ("v", "first", "second", "id", "sound", "upper", "music"):
        bad = deepcopy(after)
        bad[key]["unexpected"] = True
        assert not ml.verified(nodes, bad, p, 30)
    bad = deepcopy(after)
    bad[ids[0]]["time_range"][0] += 1
    assert not ml.verified(nodes, bad, p, 30)
    after.pop(ids[0])
    assert not ml.verified(nodes, after, p, 30)


@pytest.mark.parametrize("ids,frame", [
    ([], 0), (["first"], 30), (["v", "first"], 30), (["first", "sound"], 60),
    (["second", "first"], 30), (["id", "sound"], -1), (["id", "sound"], True),
    (["id", "sound"], 766), (["id", "id"], 30), (["id", "unknown"], 30),
])
def test_invalid_groups_refused(ids, frame):
    with pytest.raises(ValueError):
        ml.plan(*sample(), ids, frame, 30)


def test_same_row_neighbor_blocks_move_even_when_other_row_is_free():
    data, nodes = sample()
    c = data["tracks"][1]["clips"][0]
    data["tracks"][1]["clips"].append(dict(c, clip_id="next", timeline=[5, 9]))
    nodes["lower"]["clips"].append(dict(id="next", s=5000000, e=9000000))
    nodes["next"] = dict(id="next", parent_id="lower", __type__="TextClip", time_range=[5000000, 9000000])
    ids = ["first", "second"]
    assert ml.plan(data, nodes, ids, 60, 30)["offset"] == 60
    with pytest.raises(ValueError, match="neighbors"):
        ml.plan(data, nodes, ids, 61, 30)
    nodes["first"]["time_range"][1] -= 1
    with pytest.raises(gui.StudioError):
        ml.plan(data, nodes, ids, 60, 30)


def test_different_start_frames_preserve_relative_offset():
    data, nodes = sample()
    data["tracks"][3]["clips"][0]["timeline"] = [2, 5]
    nodes["second"]["time_range"] = [2000000, 5000000]
    nodes["upper"]["clips"][0].update(s=2000000, e=5000000)
    p = ml.plan(data, nodes, ["first", "second"], 15, 30)
    assert p["ranges"] == {"first": [15, 105], "second": [75, 165]}
