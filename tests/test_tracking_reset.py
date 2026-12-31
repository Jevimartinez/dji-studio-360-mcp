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


def locked_paths():
    before, paths = fixture()
    clip = before["tracks"][0]["clips"][1]
    clip.update(view_mode="direction lock", timeline=[2, 5], keyframes=[{"t": 2.333}])
    for group in paths.values():
        group["parent_id"] = "lock"
    channel = {"__type__": "PanoramaViewKeyframes", "id": "lock", "parent_id": "test", "view_type": 1,
               "group_refs": [{"g": "left"}, {"g": "right"}],
               "keyframes": [{"p": 12333333, "v": [0., .1, 0., 60., 1.]}]}
    nodes = [{"__type__": "PanoramaVideo", "id": "test", "view_type": 1, "dir_lock_kfs_id": "lock",
              "dir_lock_view_id": "pose", "freedom_kfs_id": "free"},
             {"__type__": "PanoramaViewData", "id": "pose", "parent_id": "test", "view_type": 1},
             {"__type__": "PanoramaViewKeyframes", "id": "free", "parent_id": "test"},
             channel, *paths.values()]
    return before, clip, paths, channel, {"data": {"nodes": nodes}}


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_tracking_reset_lists_all_keys_and_binds_their_exact_values(mode):
    before, clip, paths, channel, doc = locked_paths()
    if mode == "free view":
        clip["view_mode"] = mode
        shot, pose, inactive = doc["data"]["nodes"][:3]
        shot.update(view_type=0, freedom_kfs_id="lock", freedom_view_id="pose", dir_lock_kfs_id="free")
        shot.pop("dir_lock_view_id")
        inactive["view_type"] = 1
        del pose["view_type"]
        del channel["view_type"]
    idx, result = reset.plan(1, before, paths, "test", 7, 3, channel=channel)
    assert result["scope"] == "all_tracking_and_manual_keys_on_clip"
    assert result["manual_frames"] == [13] and result["recorded_samples"] == 6
    channel["keyframes"][0]["v"][1] += .000001
    changed = reset.plan(1, before, paths, "test", 7, 3, channel=channel)[1]
    assert result["expected_revision"] != changed["expected_revision"]
    expected = reset.native.tracking_channels(doc, clip, paths, keys=True, offset=True)
    cleared_doc = deepcopy(doc)
    nodes = cleared_doc["data"]["nodes"]
    del nodes[4:]
    after = cleared(before)
    after["tracks"][0]["clips"][1]["keyframes"] = []
    assert not reset.verified(before, after, idx, cleared_doc)
    del nodes[3]["group_refs"]
    del nodes[3]["keyframes"]
    assert reset.verified(before, after, idx, cleared_doc)
    assert reset.native.tracking_channels(cleared_doc, clip, offset=True) == expected
    nodes[2]["keyframes"] = [{"p": 1}]
    assert reset.native.tracking_channels(cleared_doc, clip, offset=True) != expected


@pytest.mark.parametrize("problem", ["extra_ref", "wrong_time", "foreign", "covered"])
def test_locked_reset_rejects_mismatched_paths_and_keys(problem):
    before, clip, paths, channel, doc = locked_paths()
    if problem == "extra_ref":
        channel["group_refs"].append({"g": "extra"})
    elif problem == "wrong_time":
        channel["keyframes"][0]["p"] += 500000
    elif problem == "foreign":
        paths["left"]["parent_id"] = "free"
    else:
        clip["keyframes"][0]["t"] = 1
        channel["keyframes"][0]["p"] = 11000000
    with pytest.raises(gui.StudioError):
        reset.plan(1, before, paths, "test", 7, 3, channel=channel)


def audio_nodes():
    return [dict(id="audio", __type__="Track"), dict(id="sound", __type__="AudioClip", parent_id="audio")]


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
        dict(group_id="left", start_frame=20, end_frame=30, key_frames=[20, 25],
             visible_range=(20, 30), visible_frames=[20, 25], hidden_count=0),
        dict(group_id="right", start_frame=30, end_frame=40, key_frames=[30, 35],
             visible_range=(30, 40), visible_frames=[30, 35], hidden_count=0)]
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
    refs = []
    for i, node in enumerate(nodes.values()):
        start = (10+i)*1000000
        node.update(parent_id="key", source_start=start, source_end=start+1000000)
        refs.append(dict(g=node["id"], ss=start, se=start+1000000))
    doc = {"data": {"nodes": [
        dict(id="test", __type__="PanoramaVideo", view_type=2, viewing_kfs_id="key"),
        dict(id="key", parent_id="test", __type__="PanoramaViewKeyframes", view_type=2, group_refs=refs),
        *nodes.values(), *audio_nodes()]}}
    monkeypatch.setattr(reset.draft, "load", lambda _: (None, doc))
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
    for n in nodes.values():
        n["parent_id"] = "active"
    doc = {"data": {"nodes": [
        {"id": "test", "__type__": "PanoramaVideo", "freedom_kfs_id": "active", "freedom_view_id": "view"},
        {"id": "view", "__type__": "PanoramaViewData", "parent_id": "test"},
        dict(channel, id="active", __type__="PanoramaViewKeyframes", parent_id="test"),
        *nodes.values(), *audio_nodes()]}}
    monkeypatch.setattr(reset.draft, "load", lambda _: (None, doc))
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
    for node in nodes.values():
        node["parent_id"] = "channel"
    doc = {"data": {"nodes": [
        {"id": "test", "__type__": "PanoramaVideo", "freedom_kfs_id": "channel", "freedom_view_id": "view"},
        {"id": "view", "parent_id": "test", "__type__": "PanoramaViewData"},
        {"id": "channel", "__type__": "PanoramaViewKeyframes", "parent_id": "test",
         "group_refs": [{"g": "left"}, {"g": "right"}]}, *nodes.values(), *audio_nodes()]}}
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


def test_manual_key_change_after_reset_preview_does_not_click(monkeypatch):
    st, _, _ = editor(monkeypatch)
    before, _, _, channel, doc = locked_paths()
    doc["data"]["nodes"].extend(audio_nodes())
    monkeypatch.setattr(reset.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(reset.draft, "summarize", lambda _: deepcopy(before))
    preview = reset.change(st, 1, "test", 7)
    assert preview["manual_frames"] == [13]
    channel["keyframes"][0]["v"][1] += .000001
    with pytest.raises(ValueError, match="expected_revision"):
        reset.change(st, 1, "test", 7, preview["expected_revision"], True)
    reset.ui.inspector.assert_not_called()
    reset.draft.backup.assert_not_called()
    st._send.assert_not_called()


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


def test_title_metadata_change_invalidates_reset_before_click(monkeypatch):
    from dji360 import title_range

    st, _, _ = editor(monkeypatch)
    doc = reset.draft.load(1)[1]
    summary = reset.draft.summarize(doc)
    summary["tracks"].append(dict(id="text", type=3, clips=[dict(clip_id="caption", type="TextClip")]))
    doc["data"]["nodes"].extend([
        dict(id="text", __type__="Track"), dict(id="caption", __type__="TextClip", parent_id="text"),
        dict(id="format", __type__="TextBasicFilter", parent_id="caption", opacity=1.),
    ])
    monkeypatch.setattr(reset.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(reset.draft, "summarize", lambda _: deepcopy(summary))
    monkeypatch.setattr(title_range, "locate", lambda *_: (None, None, None, ["test"], [], None))
    preview = reset.change(st, 1, "test", 7)
    assert preview["recorded_samples"] == 6 and len(preview["groups"]) == 2
    doc["data"]["nodes"][-1]["opacity"] -= .000001
    with pytest.raises(ValueError, match="expected_revision"):
        reset.change(st, 1, "test", 7, preview["expected_revision"], True)
    reset.draft.backup.assert_not_called()
    st._send.assert_not_called()


def test_camera_reset_on_title_and_audio_timeline():
    before, nodes = camera_fixture()
    before["tracks"].append(dict(id="text", type=3, clips=[
        dict(type="TextClip", clip_id="caption", timeline=[2., 4.])]))
    idx, result = reset.region_plan(1, before, nodes, "test", 35, 10)
    assert idx == 1 and result["can_reset"] and result["region_keys"] == 4
    before["tracks"][-1]["clips"][0]["timeline"][1] = 3.8
    changed = reset.region_plan(1, before, nodes, "test", 35, 10)[1]
    assert changed["expected_revision"] != result["expected_revision"]
    before["tracks"][1]["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError, match="independent"):
        reset.region_plan(1, before, nodes, "test", 35, 10)
