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
        for key in ("id", "parent_id", "freedom_kfs_id", "dir_lock_kfs_id", "dir_lock_view_id"):
            if key in node:
                node[key] = "right" if node[key] == "left" else node[key]+"2"
        for item in node.get("filters", []):
            item["v"] += "2"
        for ref in node.get("group_refs", []):
            ref["g"] += "2"
        nodes.append(node)
    for group in right.get("keyframe_groups", []):
        group["id"] += "2"
    return expected, after, saved


def locked_cut():
    before, doc = fixture()
    shot, keys, *groups = doc["data"]["nodes"]
    clip = timeline.tracks(before)[0][0]
    clip.update(view_mode="direction lock", dashboard={"id": "panel", "linked": True})
    shot.update(view_type=1, dir_lock_kfs_id="view", dir_lock_view_id="pose", freedom_kfs_id="inactive",
                filters=[{"k": "CustomRenderFilter", "v": "panel"}])
    keys["view_type"] = 1
    for g in groups:
        g["type"] = 2
    doc["data"]["nodes"].extend([
        {"id": "pose", "parent_id": "left", "__type__": "PanoramaViewData", "view_type": 1,
         "view_offset": [0, 0, 0, 0, 0]},
        {"id": "inactive", "parent_id": "left", "__type__": "PanoramaViewKeyframes",
         "keyframes": [{"p": 250000, "e": 3}]},
        {"id": "panel", "parent_id": "left", "__type__": "CustomRenderFilter", "custom_data": "layout"}])
    expected, after, saved = duplicate(before, doc)
    right = timeline.tracks(after)[0][1]
    right["dashboard"]["id"] = "panel2"
    return before, doc, expected, after, saved


def test_single_track_split_without_id_uses_the_same_path_checks(monkeypatch):
    from unittest.mock import Mock

    before, doc, _, _, _ = locked_cut()
    st = Mock()
    player = Mock(fps=4, scale=1)
    player.running.return_value = False
    player.frame.return_value = 2
    monkeypatch.setattr(timeline, "Player", lambda *_: player)
    monkeypatch.setattr(timeline.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(timeline.draft, "summarize", lambda _: before)
    monkeypatch.setattr(timeline, "switches", lambda *_: (None, {"magnet": True}))
    preview = timeline.edit(st, 1, "split", 2, preview=True)
    assert preview["clip_id"] == "left" and preview["tracking"][0]["right_range"] == (2, 4)
    doc["data"]["nodes"][2]["parent_id"] = "elsewhere"
    with pytest.raises(gui.StudioError, match="ownership"):
        timeline.edit(st, 1, "split", 2, preview=True)
    st.click.assert_not_called()


def test_direction_lock_cut_checks_both_visible_ranges_and_all_linked_copies():
    before, doc, expected, after, saved = locked_cut()
    snapshot = cut.snapshot(doc, before, 0)
    ids = {n["id"] for n in doc["data"]["nodes"]}
    assert cut.verified(expected, after, 0, 4, snapshot, saved, ids)
    assert not cut.verified(expected, after, 0, 4, snapshot, saved, ids | {"pose2"})
    assert not cut.verified(expected, after, 0, 4, snapshot, saved, ids | {"panel2"})
    assert timeline.tracks(expected)[0][1]["dashboard"]["id"] == "panel"
    clip = timeline.tracks(before)[0][0]
    for command in ("trim_left", "trim_right"):
        planned, i = timeline.video_plan(before, command, "left", 2, 4, False)
        assert cut.trim_verified(planned, planned, i, 4, snapshot, doc)
    clip["dashboard"]["linked"] = False
    with pytest.raises(ValueError):
        timeline.video_plan(before, "split", "left", 2, 4, False)


@pytest.mark.parametrize("problem", ["pose", "timing", "layout", "original", "alias", "missing", "extra",
                                     "mode", "foreign", "unlinked", "duplicate"])
def test_locked_cut_rejects_changes_outside_visible_path(problem):
    before, doc, expected, after, saved = locked_cut()
    snapshot = cut.snapshot(doc, before, 0)
    ids = {n["id"] for n in doc["data"]["nodes"]}
    nodes = saved["data"]["nodes"]
    by_id = {n["id"]: n for n in nodes}
    if problem == "pose":
        by_id["pose2"]["view_offset"][1] = .01
    elif problem == "timing":
        by_id["inactive2"]["keyframes"][0]["p"] += 1
    elif problem == "layout":
        by_id["panel2"]["custom_data"] = "new layout"
    elif problem == "original":
        by_id["panel"]["custom_data"] = "new layout"
    elif problem == "alias":
        by_id["right"]["freedom_kfs_id"] = "inactive"
    elif problem == "missing":
        nodes.remove(by_id["inactive2"])
    elif problem == "extra":
        nodes.append(dict(by_id["pose2"], id="extra"))
    elif problem == "mode":
        by_id["right"]["view_type"] = 0
    elif problem == "foreign":
        by_id["panel2"]["parent_id"] = "left"
    elif problem == "unlinked":
        timeline.tracks(after)[0][1]["dashboard"]["id"] = "panel"
    else:
        nodes.append(deepcopy(by_id["panel2"]))
    assert not cut.verified(expected, after, 0, 4, snapshot, saved, ids)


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
    shot["keyframe_groups"][0]["type"] = 3
    with pytest.raises(ValueError):
        timeline.video_plan(before, "trim_left", "left", 2, 4, False)
    with pytest.raises(ValueError):
        timeline.video_plan(before, "split", "left", 2, 4, False)
    shot["keyframe_groups"][0]["type"] = 2
    doc["data"]["nodes"][2]["keyframes"][2]["p"] = 0
    with pytest.raises(gui.StudioError):
        cut.snapshot(doc, before, 0)


def manual_cut(tracked=False):
    before, doc, *_ = locked_cut()
    shot = timeline.tracks(before)[0][0]
    channel = doc["data"]["nodes"][1]
    if not tracked:
        shot.pop("keyframe_groups")
        channel.pop("group_refs")
        doc["data"]["nodes"] = [node for node in doc["data"]["nodes"]
                                if node["__type__"] != "PanoramaKeyframeGroup"]
    else:
        shot["keyframe_groups"][0]["source_in"] = .5
        channel["group_refs"][0]["ss"] = 500000
    times = (0, .25) if tracked else (-.25, 0, .5, 1.75, 2)
    shot["keyframes"] = [dict(t=t, yaw=0, pitch=0, roll=0, fov=60, distortion=1, ease=3) for t in times]
    channel["keyframes"] = [dict(p=round(t*1e6), v=[0, 0, 0, 60, 1], e=3) for t in times]
    return before, doc


@pytest.mark.parametrize("tracked", [True, False])
def test_manual_split_preview_and_copy_on_a_key(monkeypatch, tracked):
    from unittest.mock import Mock

    before, doc = manual_cut(tracked)
    original = deepcopy(before)
    expected, after, saved = duplicate(before, doc)
    left, right = timeline.tracks(after)[0]
    right["dashboard"]["id"] = "panel2"
    assert before == original
    assert [k["t"] for k in right["keyframes"]] == [k["t"]-.5 for k in left["keyframes"]]
    snapshot = cut.snapshot(doc, before, 0)
    ids = {n["id"] for n in doc["data"]["nodes"]}
    assert cut.verified(expected, after, 0, 4, snapshot, saved, ids)
    st = Mock()
    player = Mock(fps=4, scale=1)
    player.running.return_value = False
    player.frame.return_value = 2
    monkeypatch.setattr(timeline, "Player", lambda *_: player)
    monkeypatch.setattr(timeline.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(timeline.draft, "summarize", lambda _: before)
    monkeypatch.setattr(timeline, "switches", lambda *_: (None, {"magnet": True}))
    preview = timeline.edit(st, 1, "split", 2, preview=True)
    assert ("tracking" in preview) == tracked
    assert preview["manual_keys"] == ({
        "left": {"visible_frames": [0, 1], "hidden_count": 0},
        "right": {"visible_frames": [], "hidden_count": 2},
    } if tracked else {
        "left": {"visible_frames": [0], "hidden_count": 4},
        "right": {"visible_frames": [2, 7], "hidden_count": 3},
    })
    st.click.assert_not_called()


@pytest.mark.parametrize("problem", ["hidden", "original", "rounded", "relative", "lens", "omitted", "extra"])
def test_split_rejects_lost_or_changed_manual_keys(problem):
    before, doc = manual_cut()
    expected, after, saved = duplicate(before, doc)
    right = timeline.tracks(after)[0][1]
    right["dashboard"]["id"] = "panel2"
    nodes = {n["id"]: n for n in saved["data"]["nodes"]}
    keys = nodes["view2"]["keyframes"]
    if problem == "hidden":
        keys[0]["e"] = 2
    elif problem == "original":
        nodes["view"]["keyframes"][-1]["v"][1] = .01
    elif problem == "rounded":
        keys[-1]["p"] += 1
    elif problem == "relative":
        right["keyframes"][2]["t"] += .25
    elif problem == "lens":
        right["keyframes"][-1]["fov"] = 61
    elif problem == "omitted":
        right["keyframes"].pop()
    else:
        keys.append(deepcopy(keys[0]))
    assert not cut.verified(expected, after, 0, 4, cut.snapshot(doc, before, 0), saved,
                            {n["id"] for n in doc["data"]["nodes"]})


@pytest.mark.parametrize("cmd,magnet,visible", [("trim_left", True, [0, 5]), ("trim_left", False, [2, 7]),
                                                 ("trim_right", False, [0]), ("trim_right", True, [0])])
def test_trim_preserves_hidden_keys_dashboard_and_independent_soundtrack(cmd, magnet, visible):
    before, doc = manual_cut()
    before["tracks"].append({"type": 2, "id": "music", "clips": [
        {"type": "AudioClip", "clip_id": "audio", "timeline": [0, 2], "audio": {"extracted": False}}]})
    snapshot = cut.snapshot(doc, before, 0)
    expected, i = timeline.video_plan(before, cmd, "left", 2, 4, magnet)
    assert cut.manual_portions(expected, i, cmd, 4) == {
        "retained": {"visible_frames": visible, "hidden_count": 5-len(visible)}}
    after = deepcopy(expected)
    assert cut.trim_verified(expected, after, i, 4, snapshot, doc)
    for node in ("inactive", "panel", "view", "pose"):
        saved = deepcopy(doc)
        next(n for n in saved["data"]["nodes"] if n["id"] == node)["changed"] = True
        assert not cut.trim_verified(expected, after, i, 4, snapshot, saved)
    timeline.tracks(after)[1][0]["timeline"][0] += .25
    assert not cut.trim_verified(expected, after, i, 4, snapshot, doc)


@pytest.mark.parametrize("problem", ["missing", "order", "not_finite", "fractional"])
def test_preview_rejects_invalid_manual_channel(problem):
    before, doc = manual_cut()
    keys = doc["data"]["nodes"][1]["keyframes"]
    if problem == "missing":
        keys.pop()
    elif problem == "order":
        keys.reverse()
    elif problem == "not_finite":
        keys[1]["v"][2] = float("nan")
    else:
        keys[2]["p"] += .25
    with pytest.raises(gui.StudioError):
        cut.snapshot(doc, before, 0)


@pytest.mark.parametrize("cmd,magnet,spans,shift", [
    ("trim_left", True, [(0, 2), (2, 6)], .5),
    ("trim_left", False, [(2, 4), (4, 8)], .5),
    ("trim_right", True, [(0, 2), None], 0),
    ("trim_right", False, [(0, 2), None], 0),
])
def test_tracked_trim_projects_remaining_ranges_and_preserves_every_sample(cmd, magnet, spans, shift):
    before, doc, *_ = locked_cut()
    shot = timeline.tracks(before)[0][0]
    for g in shot["keyframe_groups"]:
        g["first"] = dict(t=g["source_in"], yaw=1)
        g["last"] = dict(t=g["source_out"]-.25, yaw=2)
    original = cut.snapshot(doc, before, 0)
    expected, i = timeline.video_plan(before, cmd, "left", 2, 4, magnet)
    retained = timeline.tracks(expected)[0][i]
    assert cut.retained(retained, 4) == [
        dict(group_id=name, recorded_samples=4, retained_range=span)
        for name, span in zip(("a", "b"), spans)]
    assert retained["keyframe_groups"][0]["first"]["t"] == -shift
    assert retained["keyframe_groups"][1]["last"]["t"] == 1.75-shift
    after = deepcopy(expected)
    assert cut.trim_verified(expected, after, i, 4, original, doc)
    for group in ("a", "b"):
        saved = deepcopy(doc)
        node = next(n for n in saved["data"]["nodes"] if n["id"] == group)
        node["keyframes"][1]["v"][1] += .000001
        assert not cut.trim_verified(expected, after, i, 4, original, saved)
    timeline.tracks(after)[0][0]["keyframe_groups"][0]["first"]["t"] += .25
    assert not cut.trim_verified(expected, after, i, 4, original, doc)


@pytest.mark.parametrize("cmd,kept", [("trim_left", (0, 1)), ("trim_right", (2, 3))])
def test_mixed_tracking_and_manual_trim(cmd, kept):
    before, doc = manual_cut(tracked=True)
    original = cut.snapshot(doc, before, 0)
    expected, i = timeline.video_plan(before, cmd, "left", 3, 4, True)
    info = cut.manual_portions(expected, i, cmd, 4)["retained"]
    assert info["visible_frames"] == ([] if cmd == "trim_left" else [0, 1])
    assert info["hidden_count"] == (2 if cmd == "trim_left" else 0)
    assert cut.retained(timeline.tracks(expected)[0][i], 4)[0]["retained_range"] == kept
    assert cut.trim_verified(expected, expected, i, 4, original, doc)
