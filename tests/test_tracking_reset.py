from copy import deepcopy
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import draft, gui, tracking_reset as reset


def fixture():
    groups = [{"id": gid, "type": 2, "source_in": t, "source_out": t+1,
               "samples": 3, "active_samples": 2 if gid == "left" else 3}
              for gid, t in [("left", 10), ("right", 11)]]
    clip = {"clip_id": "test", "timeline": [2, 4], "source_in": 10, "type": "PanoramaVideo",
            "speed": 1, "view_mode": "free view", "keyframe_groups": groups, "keyframes": [],
            "beauty": draft.beauty_values({"disable": True})}
    before = {"tracks": [{"type": 1, "id": "film", "clips": [
        {"clip_id": "other", "timeline": [0, 2], "type": "VideoClip"}, clip]},
        {"type": 2, "id": "audio", "clips": [{"clip_id": "sound", "type": "AudioClip",
         "audio": {"extracted": False}, "timeline": [0, 5]}]}], "markers": []}
    nodes = {g["id"]: {"id": g["id"], "type": 2, "__type__": "PanoramaKeyframeGroup",
                        "keyframes": [{"p": i} for i in range(3)]} for g in groups}
    return before, nodes


def cleared(before):
    after = deepcopy(before)
    clip = after["tracks"][0]["clips"][1]
    del clip["keyframe_groups"]
    clip["static_view"] = {"t": 0, "yaw": 0, "pitch": 0, "roll": 0, "fov": 60, "distortion": 1, "ease": 0}
    return after


def test_preview_includes_trimmed_samples_and_binds_every_path():
    before, nodes = fixture()
    idx, result = reset.plan(1, before, nodes, "test", 7, 3)
    assert idx == 1 and result["recorded_samples"] == 6
    assert [(g["start_frame"], g["end_frame"], g["active_samples"]) for g in result["groups"]] == [
        (6, 9, 2), (9, 12, 3)]
    for pid, frame in [(2, 7), (1, 8)]:
        other = reset.plan(pid, before, nodes, "test", frame, 3)[1]
        assert result["expected_revision"] != other["expected_revision"]
    for gid in nodes:
        changed = deepcopy(nodes)
        changed[gid]["keyframes"][1]["p"] += 1
        other = reset.plan(1, before, changed, "test", 7, 3)[1]
        assert result["expected_revision"] != other["expected_revision"]


@pytest.mark.parametrize("problem", ["empty", "wrong_type", "duplicate", "key", "beauty", "speed",
                                     "stale", "missing", "count", "wrong_clip"])
def test_reject_ambiguous_or_mixed_paths(problem):
    before, nodes = fixture()
    clip = before["tracks"][0]["clips"][1]
    groups = clip["keyframe_groups"]
    if problem == "empty":
        groups.clear()
    elif problem == "wrong_type":
        groups[0]["type"] = 1
    elif problem == "duplicate":
        groups[0]["id"] = "right"
    elif problem == "key":
        clip["keyframes"].append({"t": 0})
    elif problem == "beauty":
        clip["beauty"]["smooth"] = 20
    elif problem == "speed":
        clip["speed_type"] = 3
    elif problem == "stale":
        nodes["right"]["type"] = 3
    elif problem == "missing":
        del nodes["right"]
    elif problem == "count":
        nodes["left"]["keyframes"].pop()
    with pytest.raises(gui.StudioError):
        reset.plan(1, before, nodes, "other" if problem == "wrong_clip" else "test", 7, 3)


def test_require_default_view_no_residual_nodes_and_no_other_edits():
    before, nodes = fixture()
    after = cleared(before)
    saved = {"data": {"nodes": []}}
    assert reset.verified(before, after, 1, saved)
    assert not reset.verified(before, after, 1, {"data": {"nodes": [nodes["right"]]}})
    target = after["tracks"][0]["clips"][1]
    target["beauty"]["enabled"] = True
    assert reset.verified(before, after, 1, saved)
    for field in ("yaw", "pitch", "roll", "distortion", "fov"):
        target["static_view"][field] += 1
        assert not reset.verified(before, after, 1, saved)
        target["static_view"][field] -= 1
    for row in [0, 1]:
        bad = deepcopy(after)
        bad["tracks"][row]["clips"][0]["timeline"] = [0, 1]
        assert not reset.verified(before, bad, 1, saved)
    target["keyframe_groups"] = before["tracks"][0]["clips"][1]["keyframe_groups"][:1]
    assert not reset.verified(before, after, 1, saved)


def camera_fixture():
    before, nodes = fixture()
    clip = before["tracks"][0]["clips"][1]
    clip["view_mode"] = "camera view"
    for i, g in enumerate(clip["keyframe_groups"]):
        g.update(type=3, samples=2, keyframes=[{"t": i}, {"t": i+.5}])
        g.pop("active_samples")
        nodes[g["id"]].update(type=3, keyframes=[{"p": (10+i)*1000000+offset, "v": [0.1]}
                                               for offset in (0, 500000)])
    return before, nodes


def test_camera_reset_lists_absolute_times_and_checks_unrounded_poses():
    before, nodes = camera_fixture()
    idx, result = reset.region_plan(1, before, nodes, "test", 35, 10)
    assert idx == 1 and result["scope"] == "all_regions_on_clip" and result["region_keys"] == 4
    assert result["groups"] == [
        dict(group_id="left", start_frame=20, end_frame=30, key_frames=[20, 25]),
        dict(group_id="right", start_frame=30, end_frame=40, key_frames=[30, 35])]
    nodes["left"]["keyframes"][0]["v"][0] += .00001
    assert reset.region_plan(1, before, nodes, "test", 35, 10)[1]["expected_revision"] != result["expected_revision"]
    after = deepcopy(before)
    del after["tracks"][0]["clips"][1]["keyframe_groups"]
    assert reset.verified(before, after, idx, {"data": {"nodes": []}})
    assert not reset.verified(before, after, idx, {"data": {"nodes": [nodes["left"]]}})
    after["tracks"][1]["clips"][0]["timeline"] = [0, 4]
    assert not reset.verified(before, after, idx, {"data": {"nodes": []}})


@pytest.mark.parametrize("problem", ["empty", "speed", "mode", "free_key", "type", "node_type", "missing",
                                     "overlap", "count", "moved", "boundary", "duplicate", "wrong_clip"])
def test_camera_reset_rejects_uncertain_scope(problem):
    before, nodes = camera_fixture()
    clip = before["tracks"][0]["clips"][1]
    groups = clip["keyframe_groups"]
    if problem == "empty":
        groups.clear()
        nodes.clear()
    elif problem == "speed":
        clip["speed"] = 2
    elif problem == "mode":
        clip["view_mode"] = "free view"
    elif problem == "free_key":
        clip["keyframes"].append({"t": 1})
    elif problem == "type":
        groups[0]["type"] = 2
    elif problem == "node_type":
        nodes["right"]["type"] = 2
    elif problem == "missing":
        del nodes["left"]
    elif problem == "overlap":
        groups[0]["source_out"] += .5
    elif problem == "count":
        groups[1]["samples"] += 1
    elif problem == "moved":
        nodes["right"]["keyframes"][1]["p"] += 100000
    elif problem == "boundary":
        groups[0]["source_out"] = 10.5
    elif problem == "duplicate":
        groups[1]["id"] = "left"
    with pytest.raises(gui.StudioError):
        reset.region_plan(1, before, nodes, "other" if problem == "wrong_clip" else "test", 35, 10)


def test_camera_preview_and_stale_confirmation_never_click(monkeypatch):
    st, player, _ = editor(monkeypatch)
    before, nodes = camera_fixture()
    player.fps = 10
    player.frame.return_value = 35
    monkeypatch.setattr(reset.draft, "load", lambda _: (None, {"data": {"nodes": list(nodes.values())}}))
    monkeypatch.setattr(reset.draft, "summarize", lambda _: deepcopy(before))
    preview = reset.change(st, 1, "test", 35, camera=True)
    assert preview["status"] == "preview"
    nodes["left"]["keyframes"][1]["v"][0] += .00001
    for token in (None, preview["expected_revision"]):
        with pytest.raises(ValueError, match="expected_revision"):
            reset.change(st, 1, "test", 35, token, True, camera=True)
    reset.ui.inspector.assert_not_called()
    reset.draft.backup.assert_not_called()
    st._send.assert_not_called()


def movement_fixture():
    before, nodes = camera_fixture()
    shot = before["tracks"][0]["clips"][1]
    shot.update(view_mode="free view", keyframes=[{"t": .8}])
    for g in shot["keyframe_groups"]:
        g.update(type=1, movement={"preset": "push"}, first=g["keyframes"][0], last=g["keyframes"][-1])
        g["source_out"] -= .5
        nodes[g["id"]]["type"] = 1
        nodes[g["id"]]["keyframes"][-1]["p"] -= 1
    channel = {"group_refs": [{"g": "left"}, {"g": "right"}], "keyframes": [{"p": 10800000, "v": [0.1]}]}
    return before, nodes, channel


def test_movement_preview_lists_every_group_and_manual_frame():
    before, nodes, channel = movement_fixture()
    idx, report = reset.movement_plan(1, before, nodes, channel, "test", 28, 10)
    assert idx == 1 and report["manual_frames"] == [28]
    assert [g["key_frames"] for g in report["groups"]] == [[20, 25], [30, 35]]
    assert [g["preset"] for g in report["groups"]] == ["push", "push"]
    nodes["left"]["keyframes"][0]["v"][0] += .00001
    assert reset.movement_plan(1, before, nodes, channel, "test", 28, 10)[1]["expected_revision"] != report["expected_revision"]


@pytest.mark.parametrize("problem", ["empty", "wrong", "mixed", "orphan", "duplicate", "moved",
                                     "speed", "beauty", "manual", "overlap", "missing"])
def test_movement_reset_refuses_unaccounted_keys(problem):
    before, nodes, channel = movement_fixture()
    shot = before["tracks"][0]["clips"][1]
    if problem == "empty":
        shot.pop("keyframe_groups")
        nodes.clear()
        channel["group_refs"].clear()
    elif problem == "wrong":
        shot["clip_id"] = "other"
    elif problem == "mixed":
        shot["keyframe_groups"][0]["type"] = 2
    elif problem == "orphan":
        channel["group_refs"].append({"g": "other"})
    elif problem == "duplicate":
        channel["group_refs"][0]["g"] = "right"
    elif problem == "moved":
        nodes["left"]["keyframes"][0]["p"] += 100000
    elif problem == "speed":
        shot["speed"] = 2
    elif problem == "beauty":
        shot["beauty"]["smooth"] = 1
    elif problem == "manual":
        channel["keyframes"].clear()
    elif problem == "overlap":
        channel["keyframes"][0]["p"] = 10500000
        shot["keyframes"][0]["t"] = .5
    elif problem == "missing":
        nodes.pop("left")
    with pytest.raises(gui.StudioError):
        reset.movement_plan(1, before, nodes, channel, "test", 28, 10)


def test_movement_reset_checks_raw_manual_keys_before_click(monkeypatch):
    st, player, _ = editor(monkeypatch)
    before, nodes, channel = movement_fixture()
    player.fps = 10
    player.frame.return_value = 28
    monkeypatch.setattr(reset.draft, "load", lambda _: (None, {"data": {"nodes": list(nodes.values())}}))
    monkeypatch.setattr(reset.draft, "summarize", lambda _: deepcopy(before))
    monkeypatch.setattr(reset.native, "free_channel", lambda *_: deepcopy(channel))
    preview = reset.change(st, 1, "test", 28, movements=True)
    assert preview["status"] == "preview"
    channel["keyframes"][0]["v"][0] += .00001
    for token in (None, preview["expected_revision"]):
        with pytest.raises(ValueError, match="expected_revision"):
            reset.change(st, 1, "test", 28, token, True, movements=True)
    reset.draft.backup.assert_not_called()
    reset.ui.inspector.assert_not_called()
    st._send.assert_not_called()


def test_movement_reset_checks_empty_channel_and_no_dangling_links(monkeypatch):
    before, _, channel = movement_fixture()
    after = cleared(before)
    after["tracks"][0]["clips"][1]["keyframes"] = []
    doc = {"data": {"nodes": []}}
    monkeypatch.setattr(reset.native, "free_channel", lambda *_: channel)
    assert not reset.verified(before, after, 1, doc, movements=True)
    channel.clear()
    assert reset.verified(before, after, 1, doc, movements=True)
    doc["data"]["nodes"].append({"ref_nodes": ["right"]})
    assert not reset.verified(before, after, 1, doc, movements=True)


def test_check_arrow_before_reset():
    icon = Image.new("L", (19, 19), 32)
    assert not reset.arrow(icon)
    draw = ImageDraw.Draw(icon)
    draw.arc((3, 2, 15, 15), 200, 520, fill=170, width=2)
    draw.rectangle((3, 3, 6, 6), fill=170)
    assert reset.arrow(icon)
    draw.point((9, 8), fill=180)
    assert not reset.arrow(icon)
    assert not reset.arrow(Image.new("L", (19, 19), 230))


def editor(monkeypatch):
    before, nodes = fixture()
    doc = {"data": {"nodes": list(nodes.values())}}
    st, player = Mock(), Mock(scale=1, fps=3)
    player.running.return_value = False
    player.frame.return_value = 7
    st.dialogs.return_value = []
    st.overlay.return_value = None
    monkeypatch.setattr(reset, "Player", lambda *_: player)
    monkeypatch.setattr(reset.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(reset.draft, "summarize", lambda _: deepcopy(before))
    monkeypatch.setattr(reset.draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(reset.ui, "inspector", Mock())
    monkeypatch.setattr(reset.framing, "video_selection", Mock(return_value=([], [1])))
    monkeypatch.setattr(reset, "reset_point", Mock(return_value=(100, 100)))
    monkeypatch.setattr(reset.time, "sleep", lambda _: None)
    return st, player, nodes


def test_preview_and_missing_or_stale_revision_cannot_click(monkeypatch):
    st, player, nodes = editor(monkeypatch)
    plan = reset.change(st, 1, "test", 7)
    assert plan["status"] == "preview"
    nodes["left"]["keyframes"][1]["p"] += 1
    for token in (None, plan["expected_revision"]):
        with pytest.raises(ValueError, match="expected_revision"):
            reset.change(st, 1, "test", 7, token, True)
    player.frame.return_value = 8
    with pytest.raises(gui.StudioError):
        reset.change(st, 1, "test", 7)
    reset.ui.inspector.assert_not_called()
    reset.draft.backup.assert_not_called()
    st._send.assert_not_called()


def test_selection_change_after_first_click_prevents_retry(monkeypatch):
    st, _, _ = editor(monkeypatch)
    token = reset.change(st, 1, "test", 7)["expected_revision"]
    st._send.side_effect = lambda *a, **k: setattr(reset.framing.video_selection, "return_value", ([], [0]))
    with pytest.raises(gui.StudioError):
        reset.change(st, 1, "test", 7, token, True)
    reset.draft.backup.assert_called_once()
    st._send.assert_called_once()
