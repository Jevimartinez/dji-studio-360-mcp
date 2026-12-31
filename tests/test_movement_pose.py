"""Free View template edits must preserve every other key and its template link."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import framing, gui, move_key


def fixture():
    poses = [{"t": t, "yaw": 0, "pitch": 0, "roll": 0, "fov": 60, "distortion": 1, "ease": 3}
             for t in (1, 3, 5)]
    group = {"id": "g", "type": 1, "samples": 3, "movement": {"preset": "test"},
             "first": poses[0].copy(), "last": poses[-1].copy(), "keyframes": poses,
             "source_in": 17, "source_out": 21}
    shot = {"clip_id": "clip", "type": "PanoramaVideo", "view_mode": "free view", "speed": 1,
            "timeline": [8, 15], "source_in": 16, "keyframe_groups": [group],
            "keyframes": [dict(poses[0], t=0)], "stabilize": True, "horizon_correct": True}
    summary = {"tracks": [{"type": 1, "id": "picture", "clips": [shot]}]}
    node = {"id": "g", "__type__": "PanoramaKeyframeGroup", "asset_id": "preset", "type": 1,
            "keyframes": [{"p": p, "v": [0, 0, 0, 60, 1], "e": 3} for p in (17000000, 19000000, 20999999)]}
    channel = {"id": "c", "__type__": "PanoramaViewKeyframes", "group_refs": [{"g": "g", "ss": 17000000}],
               "keyframes": [{"p": 16000000, "v": [0, 0, 0, 60, 1]}]}
    doc = {"data": {"nodes": [node, channel, {"id": "clip", "__type__": "PanoramaVideo", "freedom_kfs_id": "c"}]}}
    return summary, shot, doc


@pytest.mark.parametrize("offset,index", [(30, 0), (90, 1), (150, 2)])
def test_movement_pose_at_first_middle_and_last_key(offset, index):
    summary, shot, doc = fixture()
    view = framing.pose_view(shot, "g", offset, 30)
    assert framing.key_at(view, offset, 30)["t"] == offset/30
    assert framing.movement_snapshot(doc, shot, "g", offset, 30)[1] == index
    after = deepcopy(summary)
    selected = after["tracks"][0]["clips"][0]
    key = selected["keyframe_groups"][0]["keyframes"][index]
    key["yaw"] = 10
    framing.sync_endpoints(selected, "g")
    assert framing.region_change(summary, after, 0, "g", offset, 30, key)
    selected["keyframes"][0]["ease"] = 1
    assert not framing.region_change(summary, after, 0, "g", offset, 30, key)


@pytest.mark.parametrize("case", ["wrong_id", "between", "manual", "overlap", "speed", "last", "tracking", "duplicate"])
def test_pose_target_is_one_visible_movement_key(case):
    _, shot, _ = fixture()
    if case == "overlap":
        shot["keyframes"][0]["t"] = 2
    if case == "speed":
        shot["speed_type"] = 3
    if case == "last":
        shot["timeline"][1] = 13
    if case == "tracking":
        shot["keyframe_groups"][0]["type"] = 2
    if case == "duplicate":
        shot["keyframe_groups"] *= 2
    with pytest.raises(gui.StudioError):
        framing.pose_view(shot, "other" if case == "wrong_id" else "g",
                          {"between": 60, "manual": 0, "last": 150}.get(case, 30), 30)


@pytest.mark.parametrize("case", ["neighbor", "pitch", "manual", "time", "ease", "asset", "reference", "missing"])
def test_only_requested_raw_pose_can_change(case):
    _, shot, doc = fixture()
    snapshot = framing.movement_snapshot(doc, shot, "g", 90, 30)
    current = deepcopy(move_key.nodes(doc))
    group, channel = current["g"], current["c"]
    key = group["keyframes"][1]
    key["v"][1] = .12
    assert framing.movement_pose_changed(snapshot, current, "g", "yaw")
    if case == "neighbor":
        group["keyframes"][2]["v"][0] += 1e-8
    elif case == "pitch":
        key["v"][0] += 1e-8
    elif case == "manual":
        channel["keyframes"][0]["v"][1] += 1e-8
    elif case == "time":
        key["p"] += 1
    elif case == "ease":
        key["e"] = 1
    elif case == "asset":
        group["asset_id"] = "other"
    elif case == "reference":
        channel["group_refs"][0]["ss"] -= 1
    elif case == "missing":
        current.pop("g")
    assert not framing.movement_pose_changed(snapshot, current, "g", "yaw")


def test_lens_controls_may_adjust_multiple_values():
    _, shot, doc = fixture()
    snapshot = framing.movement_snapshot(doc, shot, "g", 30, 30)
    current = deepcopy(move_key.nodes(doc))
    pose = current["g"]["keyframes"][0]["v"]
    pose[3:] = [73.5, .95]
    assert framing.movement_pose_changed(snapshot, current, "g", "zoom_minus")
    assert not framing.movement_pose_changed(snapshot, current, "g", "fov")
    pose[0] = -1.57
    assert framing.movement_pose_changed(snapshot, current, "g", "asteroid")
    assert not framing.movement_pose_changed(snapshot, current, "g", "zoom_plus")
    pose[1] = .1
    assert not framing.movement_pose_changed(snapshot, current, "g", "asteroid")


@pytest.mark.parametrize("case", ["missing", "extra", "duplicate_time", "missing_pose"])
def test_snapshot_refuses_unaccounted_raw_keys(case):
    _, shot, doc = fixture()
    raw, channel, _ = doc["data"]["nodes"]
    if case == "missing":
        channel["group_refs"].clear()
    elif case == "extra":
        channel["group_refs"].append({"g": "other"})
    elif case == "duplicate_time":
        raw["keyframes"][1]["p"] = 17000001
    elif case == "missing_pose":
        raw["keyframes"][0].pop("v")
    with pytest.raises(gui.StudioError):
        framing.movement_snapshot(doc, shot, "g", 30, 30)


def test_refuse_a_change_in_another_key_before_drag(monkeypatch):
    summary, shot, doc = fixture()
    stale = deepcopy(doc)
    stale["data"]["nodes"][0]["keyframes"][2]["v"][3] += .00001
    st, player = Mock(), Mock(scale=1, fps=30)
    st.ocr.return_value = [("Zoom", (1, 2, 3, 4))]
    player.running.return_value = False
    player.frame.return_value = 270
    controls = {"rocksteady": {"box": (20, 20, 40, 40)}}
    monkeypatch.setattr(framing, "active", Mock(return_value=(player, summary, [shot], 0, 30, controls)))
    monkeypatch.setattr(framing, "switches", lambda _: controls)
    monkeypatch.setattr(framing, "video_selection", lambda *_: ([], [0]))
    monkeypatch.setattr(framing.draft, "load", Mock(side_effect=[(None, doc), (None, stale)]))
    monkeypatch.setattr(framing.draft, "summarize", lambda _: summary)
    monkeypatch.setattr(framing.draft, "backup", Mock())
    monkeypatch.setattr(framing.ui, "_drag", Mock())
    with pytest.raises(gui.StudioError):
        framing.change(st, 1, 270, "yaw", 12, "g")
    framing.draft.backup.assert_not_called()
    framing.ui._drag.assert_not_called()


def test_repeated_numeric_input_retains_method_and_movement_identity(monkeypatch):
    from dji360 import player_zoom

    summary, shot, doc = fixture()
    doc["data"]["nodes"][1]["parent_id"] = "clip"
    st, player = Mock(), Mock(scale=1, fps=30)
    st.ocr.return_value = [("Zoom", (1, 2, 3, 4))]
    controls = {"rocksteady": {"box": (20, 20, 40, 40)}}
    monkeypatch.setattr(framing, "active", Mock(return_value=(player, summary, [shot], 0, 30, controls)))
    monkeypatch.setattr(framing.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(framing.draft, "summarize", lambda _: summary)
    monkeypatch.setattr(framing.draft, "backup", Mock())
    monkeypatch.setattr(player_zoom, "resolve", lambda *_, layers: (0, player_zoom.Target("movement_key", "g", 0)))
    result = framing.change(st, 1, 270, "fov", 60, "g", via="input")
    assert result["status"] == "unchanged" and result["via"] == "input" and result["edits"] == 0
    assert result["movement_id"] == "g" and result["frame"] == 270
    framing.draft.backup.assert_not_called()
    st.click.assert_not_called()
