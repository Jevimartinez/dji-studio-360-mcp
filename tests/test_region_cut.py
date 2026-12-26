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
