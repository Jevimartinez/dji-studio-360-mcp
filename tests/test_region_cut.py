"""Camera View keys are stored in source time even when Split hides them."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import gui, timeline, tracking_cut as cut


def camera():
    shot = dict(clip_id="left", timeline=[2, 10], file="shot.osv", type="PanoramaVideo",
                speed_type=0, speed=1, view_mode="camera view", source_in=16, source_out=24,
                keyframe_groups=[], keyframes=[], dashboard={"id": "panel", "linked": True})
    summary = {"markers": [], "tracks": [{"id": "v", "type": 1, "clips": [shot]}]}
    nodes = [
        dict(id="left", __type__="PanoramaVideo", view_type=2, viewing_kfs_id="key", freedom_kfs_id="free",
             filters=[dict(k="CustomRenderFilter", v="panel")]),
        dict(id="key", __type__="PanoramaViewKeyframes", parent_id="left", view_type=2, group_refs=[]),
        dict(id="free", __type__="PanoramaViewKeyframes", parent_id="left", keyframes=[dict(p=100)]),
        dict(id="panel", __type__="CustomRenderFilter", parent_id="left", custom_data="layout"),
    ]
    for name, a, b, frames in [("one", 16, 17, [16]), ("two", 17, 23, [18, 20, 22])]:
        keys = [dict(t=t-16, yaw=t/10, ease=3) for t in frames]
        shot["keyframe_groups"].append(dict(id=name, type=3, source_in=a, source_out=b,
                                            samples=len(frames), keyframes=keys,
                                            first=keys[0].copy(), last=keys[-1].copy()))
        nodes[1]["group_refs"].append(dict(g=name, ss=a*1000000, se=b*1000000, kt=3))
        nodes.append(dict(id=name, __type__="PanoramaKeyframeGroup", type=3, parent_id="key",
                          source_start=a*1000000, source_end=b*1000000,
                          keyframes=[dict(p=t*1000000, v=[0, .1, 0, 60, .6], e=3) for t in frames]))
    return summary, {"data": {"nodes": nodes}}


def split():
    before, doc = camera()
    snapshot = cut.snapshot(doc, before, 0)
    expected, _ = timeline.video_plan(before, "split", "left", 180, 30, True)
    after = deepcopy(expected)
    right = timeline.tracks(after)[0][1]
    right["clip_id"] = "left2"
    right["dashboard"]["id"] = "panel2"
    for g in right["keyframe_groups"]:
        g["id"] += "2"
    saved = deepcopy(doc)
    for n in deepcopy(doc["data"]["nodes"]):
        for k in ("id", "parent_id", "viewing_kfs_id", "freedom_kfs_id"):
            if k in n:
                n[k] += "2"
        for item in n.get("filters", []):
            item["v"] += "2"
        for ref in n.get("group_refs", []):
            ref["g"] += "2"
        saved["data"]["nodes"].append(n)
    return expected, after, 0, 30, snapshot, saved, {n["id"] for n in doc["data"]["nodes"]}


def test_split_on_key_keeps_one_key_region_and_all_hidden_control_points():
    args = split()
    assert cut.verified(*args)
    a, b = cut.region_portions(args[0], 0, "split", 30)
    assert a["left"] == dict(visible_range=(60, 90), visible_frames=[60], hidden_count=0)
    assert a["right"] == dict(visible_range=None, visible_frames=[], hidden_count=1)
    assert b["left"] == dict(visible_range=(90, 180), visible_frames=[120], hidden_count=2)
    assert b["right"] == dict(visible_range=(180, 270), visible_frames=[180, 240], hidden_count=1)


@pytest.mark.parametrize("problem", ["timing", "easing", "hidden_pose", "link", "inactive", "dashboard", "owner", "relative"])
def test_split_verifier_rejects_mismatched_copies(problem):
    args = split()
    by = {n["id"]: n for n in args[5]["data"]["nodes"]}
    if problem == "timing":
        by["two2"]["keyframes"][1]["p"] += 1
    elif problem == "easing":
        by["two"]["keyframes"][2]["e"] = 1
    elif problem == "hidden_pose":
        by["one2"]["keyframes"][0]["v"][0] += .000001
    elif problem == "link":
        by["key2"]["group_refs"][0]["g"] = "one"
    elif problem == "inactive":
        by["free2"]["keyframes"][0]["p"] += 1
    elif problem == "relative":
        timeline.tracks(args[1])[0][1]["keyframe_groups"][1]["keyframes"][1]["t"] += .25
    elif problem == "dashboard":
        by["panel2"]["custom_data"] = "different"
    else:
        by["two2"]["parent_id"] = "key"
    assert not cut.verified(*args)


@pytest.mark.parametrize("command,magnet,span,frames", [
    ("trim_left", True, (60, 150), [60, 120]),
    ("trim_left", False, (180, 270), [180, 240]),
    ("trim_right", False, (90, 180), [120]),
])
def test_trim_reports_visible_region_and_checks_key_times(command, magnet, span, frames):
    before, doc = camera()
    expected, i = timeline.video_plan(before, command, "left", 180, 30, magnet)
    a, b = cut.region_portions(expected, i, command, 30)
    assert b["retained"] == dict(visible_range=span, visible_frames=frames, hidden_count=3-len(frames))
    assert a["retained"]["hidden_count"] == int(command == "trim_left")
    original = cut.snapshot(doc, before, i)
    actual = deepcopy(expected)
    assert cut.trim_verified(expected, actual, i, 30, original, doc)
    key = timeline.tracks(actual)[0][0]["keyframe_groups"][1]["keyframes"][1]
    key["t"] += .001
    assert cut.trim_verified(expected, actual, i, 30, original, doc)
    key["t"] += .001
    assert not cut.trim_verified(expected, actual, i, 30, original, doc)


@pytest.mark.parametrize("problem", ["owner", "time", "mode", "foreign", "bad_ref", "duplicate", "type"])
def test_camera_cut_previews_never_select_and_reject_unverified_regions(monkeypatch, problem):
    before, doc = camera()
    player = Mock(fps=30, scale=1)
    player.running.return_value = False
    player.frame.return_value = 180
    st = Mock()
    monkeypatch.setattr(timeline, "Player", lambda *_: player)
    monkeypatch.setattr(timeline.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(timeline.draft, "summarize", lambda _: before)
    monkeypatch.setattr(timeline, "switches", lambda *_: (None, {"magnet": True}))
    preview = timeline.edit(st, 1, "split", 180, preview=True)
    assert len(preview["regions"]) == 2 and "tracking" not in preview
    shot, channel, _, _, one, two = doc["data"]["nodes"]
    if problem == "owner":
        one["parent_id"] = "free"
    elif problem == "time":
        two["keyframes"][-1]["p"] = two["source_end"]
    elif problem == "mode":
        shot["view_type"] = 1
    elif problem == "foreign":
        channel["parent_id"] = "foreign"
    elif problem == "bad_ref":
        channel["group_refs"][0]["ss"] -= 1
    elif problem == "duplicate":
        two["keyframes"][1]["p"] = two["keyframes"][0]["p"]
    else:
        two["type"] = 2
    with pytest.raises(gui.StudioError):
        timeline.edit(st, 1, "split", 180, preview=True)
    assert not st.mock_calls


@pytest.mark.parametrize("index,edge,old,new,expected", [
    (0, "start", 90, 105, (105, 270)),
    (1, "end", 270, 255, (90, 255)),
])
def test_region_edge_can_move_when_the_other_edge_is_hidden(index, edge, old, new, expected):
    from dji360 import region_range

    _, after, *_ = split()
    clip = timeline.tracks(after)[0][index]
    gid = clip["keyframe_groups"][1]["id"]
    _, current, desired = region_range.plan(clip, gid, edge, old, new, 30)
    assert current == (90, 270) and desired == expected
    for invalid_edge, actual, destination in [("start", 90, 121), ("end", 270, 240)]:
        with pytest.raises(ValueError):
            region_range.plan(clip, gid, invalid_edge, actual, destination, 30)
    with pytest.raises(ValueError):
        region_range.plan(clip, gid, edge, old, 59 if index == 0 else 301, 30)
    with pytest.raises(ValueError):
        region_range.plan(clip, gid, "end" if index == 0 else "start", 270 if index == 0 else 90, 175, 30)


def test_handle_guard_preserves_other_edges_hidden_keys_and_neighboring_regions():
    from dji360 import region_range

    _, after, _, _, _, doc, _ = split()
    clip = timeline.tracks(after)[0][1]
    expected = region_range.protected(doc, clip, "two2", "end")
    current = deepcopy(doc)
    by = {n["id"]: n for n in current["data"]["nodes"]}
    by["two2"]["source_end"] -= 500000
    with pytest.raises(gui.StudioError):
        region_range.protected(current, clip, "two2", "end")
    by["key2"]["group_refs"][1]["se"] -= 500000
    assert region_range.protected(current, clip, "two2", "end") == expected
    for gid in ("two", "one2", "two2"):
        by[gid]["keyframes"][0]["p"] += 1
        assert region_range.protected(current, clip, "two2", "end") != expected
        by[gid]["keyframes"][0]["p"] -= 1
    by["two2"]["source_start"] += 1000
    by["key2"]["group_refs"][1]["ss"] += 1000
    assert region_range.protected(current, clip, "two2", "end") != expected


def test_camera_reset_binds_hidden_keys_and_protects_the_other_half():
    from dji360 import native, tracking_reset as reset

    _, after, _, _, _, doc, _ = split()
    clip = timeline.tracks(after)[0][1]
    groups = native.originals(doc, clip["keyframe_groups"])
    state = reset.camera_state(doc, clip)
    _, info = reset.region_plan(1, after, groups, "left2", 240, 30, protected=state)
    a, b = info["groups"]
    assert a["visible_range"] is None and a["hidden_count"] == 1
    assert b["key_frames"] == [120, 180, 240] and b["visible_frames"] == [180, 240]
    assert b["hidden_count"] == 1 and info["region_keys"] == 4
    expected = reset.camera_state(doc, clip, removing=True)
    cleared = deepcopy(doc)
    cleared["data"]["nodes"] = [n for n in cleared["data"]["nodes"] if n["id"] not in groups]
    by = {n["id"]: n for n in cleared["data"]["nodes"]}
    by["key2"].pop("group_refs")
    assert reset.camera_state(cleared, clip, cleared=True) == expected
    by["one"]["keyframes"][0]["p"] += 1
    assert reset.camera_state(cleared, clip, cleared=True) != expected
    foreign = next(n for n in doc["data"]["nodes"] if n["id"] == "free")
    foreign["group_refs"] = [{"g": "two2"}]
    with pytest.raises(gui.StudioError, match="shared"):
        reset.camera_state(doc, clip)


def test_reset_of_completely_hidden_regions_is_read_only():
    from dji360 import native, tracking_reset as reset

    before, doc = camera()
    after, i = timeline.video_plan(before, "trim_left", "left", 275, 30, True)
    clip = timeline.tracks(after)[0][i]
    groups = native.originals(doc, clip["keyframe_groups"])
    _, result = reset.region_plan(1, after, groups, "left", 62, 30)
    assert not result["can_reset"] and "expected_revision" not in result
    assert "hidden" in result["reason"]
    assert sum(g["hidden_count"] for g in result["groups"]) == 4
    assert all(g["visible_range"] is None for g in result["groups"])


def test_layered_animation_only_unlocks_easing_in_the_selected_region():
    from dji360 import framing

    _, doc = camera()

    def protected():
        return framing.animation_channels(doc, ["left"], layered=True, group_id="two")

    original = protected()
    doc = deepcopy(doc)
    nodes = timeline.history_nodes(doc)
    nodes["two"]["keyframes"][0]["e"] = 1
    assert protected() == original
    nodes["one"]["keyframes"][0]["e"] = 1
    assert protected() != original
    nodes["two"]["parent_id"] = "free"
    with pytest.raises(gui.StudioError, match="Camera View"):
        protected()


def test_region_key_guard_preserves_hidden_free_view_and_dashboard():
    from dji360 import regions

    summary, doc = camera()
    shot = timeline.tracks(summary)[0][0]
    state = regions.camera_state(doc, shot, removing=True)
    saved = deepcopy(doc)
    nodes = timeline.history_nodes(saved)
    nodes["two"]["keyframes"].pop()
    shot["keyframe_groups"][1]["keyframes"].pop()
    shot["keyframe_groups"][1]["samples"] -= 1
    assert regions.camera_state(saved, shot, removing=True) == state
    for target, key in [("panel", "custom_data"), ("free", "keyframes")]:
        changed = deepcopy(saved)
        timeline.history_nodes(changed)[target].pop(key)
        assert regions.camera_state(changed, shot, removing=True) != state


def test_region_edit_rejects_changes_to_surviving_references():
    from dji360 import regions

    summary, doc = camera()
    shot = timeline.tracks(summary)[0][0]
    saved = deepcopy(doc)
    timeline.history_nodes(saved)["key"]["group_refs"][0]["kt"] = 1
    assert regions.key_state(doc, shot, {"one", "two"}) != regions.key_state(saved, shot, {"one", "two"})
    assert regions.key_state(doc, shot, {"two"}) == regions.key_state(saved, shot, {"two"})
