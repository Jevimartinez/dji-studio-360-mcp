"""Smart Tracking split verification across both visible and hidden portions."""
from copy import deepcopy

import pytest

from dji360 import gui, timeline, tracking_cut as cut


def fixture():
    groups = [{"id": name, "type": 2, "samples": 4, "source_in": i, "source_out": i+1}
              for i, name in enumerate(("a", "b"))]
    shot = dict(clip_id="left", timeline=[0, 2], file="shot.osv", type="PanoramaVideo",
                speed_type=0, speed=1, view_mode="free view", source_in=0, source_out=2,
                keyframe_groups=groups, keyframes=[])
    before = {"markers": [], "tracks": [{"id": "v", "type": 1, "clips": [shot]}]}
    nodes = [{"id": "left", "__type__": "PanoramaVideo", "freedom_kfs_id": "view"},
             {"id": "view", "parent_id": "left", "__type__": "PanoramaViewKeyframes",
              "group_refs": [{"g": g["id"], "ss": g["source_in"]*1000000, "se": g["source_out"]*1000000}
                             for g in groups]}]
    for i, g in enumerate(groups):
        nodes.append({"id": g["id"], "parent_id": "view", "__type__": "PanoramaKeyframeGroup",
                      "keyframes": [{"p": i*1000000+j*250000, "e": 3, "v": [0, j/10, 0, 60, 1]}
                                    for j in range(4)]})
    return before, {"data": {"nodes": nodes}}


def duplicate(before, doc):
    expected, _ = timeline.video_plan(before, "split", "left", 2, 4, False)
    after = deepcopy(expected)
    right = timeline.tracks(after)[0][1]
    right["clip_id"] = "right"
    saved = deepcopy(doc)
    nodes = saved["data"]["nodes"]
    for node in deepcopy(nodes):
        for key in ("id", "parent_id", "freedom_kfs_id"):
            if key in node:
                node[key] = "right" if node[key] == "left" else node[key]+"2"
        for ref in node.get("group_refs", []):
            ref["g"] += "2"
        nodes.append(node)
    for group in right["keyframe_groups"]:
        group["id"] += "2"
    return expected, after, saved


def test_cut_intersects_visible_groups_and_preserves_hidden_copies():
    before, doc = fixture()
    shot = timeline.tracks(before)[0][0]
    a, b = cut.portions(shot, 2, 4)
    assert (a["left_range"], a["right_range"]) == ((0, 2), (2, 4))
    assert (b["left_range"], b["right_range"]) == (None, (4, 8))
    assert cut.portions(shot, 4, 4)[0]["right_range"] is None
    expected, after, saved = duplicate(before, doc)
    left, right = timeline.tracks(after)[0]
    assert cut.visible(left, left["keyframe_groups"][1], 4) is None
    assert cut.visible(right, right["keyframe_groups"][0], 4) == (2, 4)
    old = cut.snapshot(doc, before, 0)
    ids = {n["id"] for n in doc["data"]["nodes"]}
    assert cut.verified(expected, after, 0, 4, old, saved, ids)
    assert not cut.verified(expected, after, 0, 4, old, saved, ids | {"a2"})


@pytest.mark.parametrize("change", ["left", "hidden", "easing", "time", "alias", "reference",
                                    "owner", "missing", "duration", "metadata"])
def test_cut_rejects_mismatched_copies(change):
    before, doc = fixture()
    expected, after, saved = duplicate(before, doc)
    nodes = saved["data"]["nodes"]
    right = timeline.tracks(after)[0][1]
    if change == "left":
        nodes[3]["keyframes"][1]["v"][0] += .1
    elif change == "hidden":
        nodes[6]["keyframes"][1]["v"][1] += .1
    elif change == "easing":
        nodes[7]["keyframes"][2]["e"] = 1
    elif change == "time":
        nodes[7]["keyframes"][2]["p"] += 1
    elif change == "alias":
        right["keyframe_groups"][0]["id"] = "a"
    elif change == "reference":
        nodes[5]["group_refs"][0]["ss"] += 1
    elif change == "owner":
        nodes[6]["parent_id"] = "view"
    elif change == "missing":
        nodes.pop()
    elif change == "duration":
        right["source_in"] += .25
    elif change == "metadata":
        right["speed"] = 2
    assert not cut.verified(expected, after, 0, 4, cut.snapshot(doc, before, 0), saved,
                            {n["id"] for n in doc["data"]["nodes"]})


def test_cut_uses_only_visible_keys_and_wraps_angles():
    import math
    before, doc = fixture()
    _, after, saved = duplicate(before, doc)
    paths = {n["id"]: n for n in saved["data"]["nodes"] if n["__type__"] == "PanoramaKeyframeGroup"}
    paths["a"]["keyframes"][1]["v"][1] = math.radians(179)
    paths["a2"]["keyframes"][2]["v"][1] = math.radians(-178)
    join, = cut.joins(after, 0, paths, 4)
    assert cut.joins(after, 1, paths, 4) == [join]
    assert join["continuous_source"] and join["same_source"] and join["timeline_frame"] == 2
    assert join["previous_group"] == "a" and join["next_group"] == "a2"
    assert join["delta"]["yaw"] == 3
    right = timeline.tracks(after)[0][1]
    right["file"] = "elsewhere.osv"
    assert not cut.joins(after, 1, paths, 4)[0]["continuous_source"]


@pytest.mark.parametrize("change", ["transition", "gap", "flat", "speed", "missing", "ambiguous", "inactive"])
def test_cut_with_no_reliable_pair_reports_no_delta(change):
    before, doc = fixture()
    _, after, saved = duplicate(before, doc)
    paths = {n["id"]: n for n in saved["data"]["nodes"] if n["__type__"] == "PanoramaKeyframeGroup"}
    left, right = timeline.tracks(after)[0]
    if change == "transition":
        left["transition_out"] = {"duration": .5}
    elif change == "gap":
        right["timeline"][0] += .25
    elif change == "flat":
        left["type"] = "VideoClip"
    elif change == "speed":
        right["speed"] = 2
    elif change == "missing":
        paths["a"]["keyframes"].pop(1)
    elif change == "ambiguous":
        paths["a2"]["keyframes"].append(paths["a2"]["keyframes"][2])
    elif change == "inactive":
        right["keyframe_groups"][0]["source_in"] = .75
    assert cut.joins(after, 0, paths, 4) == []


def test_hidden_join_not_reported_and_duplicate_group_ids_refused():
    from dji360 import native

    before, doc = fixture()
    _, after, _ = duplicate(before, doc)
    left, right = timeline.tracks(after)[0]
    pose = dict(yaw=0, pitch=0, fov=60, roll=0, distortion=1, t=1)
    left["keyframe_groups"][0]["last"] = pose
    left["keyframe_groups"][1]["first"] = pose
    assert native.tracking_joins(left, 4) == []
    right["keyframe_groups"][0]["id"] = "a"
    with pytest.raises(gui.StudioError):
        native.paths_on_track(after)


def test_guard_unrelated_groups_and_bad_samples():
    before, doc = fixture()
    shot = timeline.tracks(before)[0][0]
    with pytest.raises(ValueError):
        timeline.video_plan(before, "trim_left", "left", 2, 4, False)
    shot["keyframe_groups"][0]["type"] = 3
    with pytest.raises(ValueError):
        timeline.video_plan(before, "split", "left", 2, 4, False)
    shot["keyframe_groups"][0]["type"] = 2
    doc["data"]["nodes"][2]["keyframes"][2]["p"] = 0
    with pytest.raises(gui.StudioError):
        cut.snapshot(doc, before, 0)
