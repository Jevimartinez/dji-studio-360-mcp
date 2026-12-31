import pytest

from dji360 import draft, gui, native
from dji360.labels import matches


def test_normalized_player_box_uses_image_bounds():
    assert native.rectangle([0, 0, 1, 1], (100, 50, 900, 500)) == (100, 50, 899, 499)
    assert native.rectangle([0.25, 0.25, 0.75, 0.75], (0, 0, 801, 401)) == (200, 100, 600, 300)


@pytest.mark.parametrize("box", [[0, 0, 0, 1], [1, 1, 0, 0], [0, -1, 1, 1], [0, 0, 2, 1],
                                 [0, 0, 0.001, 1], [0, 0, float("nan"), 1], []])
def test_bad_box_cannot_click(box):
    with pytest.raises(ValueError):
        native.rectangle(box, (0, 0, 800, 450))


def test_never_select_delete():
    assert matches("smart", "@Seguimientointeligente")
    assert not matches("smart", "Eliminar seguimiento inteligente")
    assert not matches("smart", "Delete Smart Tracking")
    assert matches("start", "Iniciar se...")


def test_smart_button_accepts_dimmed_icon_only_on_the_same_control():
    from unittest.mock import Mock

    st = Mock()
    panel = (1979, 80, 2275, 774)
    point = (2137, 597)
    label = ("@Seguimientointeligente", (2050, 590, 2204, 604))
    st.ocr.return_value = [label]
    assert native._same_smart_button(st, panel, point)
    for wrong in [(2150, 597), (2137, 602), (2050, 597)]:
        assert not native._same_smart_button(st, panel, wrong)
    for lines in [[label, label], [], [("Eliminar seguimiento inteligente", label[1])]]:
        st.ocr.return_value = lines
        assert not native._same_smart_button(st, panel, point)


def test_native_group_survives_summary(monkeypatch):
    spec = draft.ClipSpec("C:/dummy.OSV", 1, 2, [])
    cid, nodes = draft._clip_nodes(spec, "track", 0, 1000000, 1000000, 2000000, "asset", None)
    channel = next(n for n in nodes if n["id"] == nodes[-1]["freedom_kfs_id"])
    channel["group_refs"] = [{"g": "group", "ss": 1000000, "se": 2000000, "kt": 2}]
    nodes.extend([
        {"__type__": "Draft", "id": "draft", "tracks": ["track"]},
        {"__type__": "Track", "id": "track", "clips": [{"id": cid, "e": 1000000}]},
        {"__type__": "PanoramaKeyframeGroup", "id": "group", "type": 2, "parent_id": channel["id"],
         "keyframes": [{"p": 1000000}, {"p": 2000000}]},
    ])
    monkeypatch.setattr(draft, "load", lambda pid: (None, {"data": {"nodes": nodes}}))
    clip = native.single_clip(1)
    group = clip["keyframe_groups"][0]
    assert group["samples"] == 2 and group["last"]["t"] == 1
    assert group["source_in"] == 1 and group["source_out"] == 2
    assert group["active_samples"] == 1
    assert "active_indices" not in group and "visible_indices" not in group
    detail = draft.summarize({"data": {"nodes": nodes}}, include_tracking_indices=True)
    indexed = detail["tracks"][0]["clips"][0]["keyframe_groups"][0]
    assert indexed == dict(group, active_indices=[0, 0], visible_indices=[0, 0])
    assert group["active_first"]["t"] == group["active_last"]["t"] == 0
    assert "static_view" not in clip
    nodes[-2]["clips"].append({"id": cid, "e": 2000000})
    with pytest.raises(gui.StudioError, match="one Free View"):
        native.single_clip(1)


def test_camera_movement_needs_a_linked_template_asset():
    spec = draft.ClipSpec("C:/dummy.OSV", 1, 6, [])
    cid, nodes = draft._clip_nodes(spec, "track", 0, 5000000, 1000000, 6000000, "asset", None)
    channel = next(n for n in nodes if n["id"] == nodes[-1]["freedom_kfs_id"])
    channel["group_refs"] = [{"g": "group", "ss": 1000000, "se": 5000000, "kt": 1}]
    nodes.extend([
        {"__type__": "Draft", "id": "draft", "tracks": ["track"]},
        {"__type__": "Track", "id": "track", "clips": [{"id": cid, "e": 5000000}]},
        {"__type__": "PanoramaKeyframeGroup", "id": "group", "type": 1, "asset_id": "template",
         "keyframes": [{"p": 1000000}, {"p": 5000000}]},
        {"__type__": "Asset", "id": "template", "type": 15, "locator": "Camera_360_05",
         "name": "Push In", "ref_nodes": ["group"]},
    ])

    def group():
        return draft.summarize({"data": {"nodes": nodes}})["tracks"][0]["clips"][0]["keyframe_groups"][0]

    assert group()["movement"] == {"preset": "Camera_360_05", "name": "Push In"}
    assert [k["t"] for k in group()["keyframes"]] == [0, 4]
    nodes[-1]["ref_nodes"] = ["other"]
    assert "movement" not in group()


def two_shots():
    return {"tracks": [{"type": 1, "id": "video", "clips": [
        {"clip_id": name, "timeline": [n, n+1], "type": "PanoramaVideo",
         "view_mode": "free view", "keyframes": [{"t": 0}]} for n, name in enumerate("ab")]}]}


def test_tracking_preview_warns_only_for_a_black_player():
    from PIL import Image

    image = Image.new("RGB", (10, 10))
    assert "dji_snapshot" in native.preview_warning(image)["preview_warning"]
    image.putpixel((1, 2), (0, 0, 1))
    assert not native.preview_warning(image)


def test_locked_tracking_only_excludes_one_owned_group():
    clip = {"clip_id": "c", "view_mode": "direction lock"}
    channel = {"__type__": "PanoramaViewKeyframes", "id": "k", "parent_id": "c", "view_type": 1}
    inactive = dict(channel, id="f", view_type=0)
    nodes = [{"__type__": "PanoramaVideo", "id": "c", "view_type": 1, "dir_lock_kfs_id": "k",
              "dir_lock_view_id": "v", "freedom_kfs_id": "f"},
             {"__type__": "PanoramaViewData", "id": "v", "view_type": 1, "parent_id": "c"},
             channel, inactive]
    doc = {"data": {"nodes": nodes}}
    before = native.locked_channels(doc, clip)
    group = {"__type__": "PanoramaKeyframeGroup", "id": "g", "parent_id": "k", "type": 2}
    nodes.append(group)
    channel["group_refs"] = [{"g": "g", "ss": 0, "se": 100}]
    assert native.locked_channels(doc, clip, "g") == before
    assert native.locked_channels(doc, clip) != before
    inactive["keyframes"] = [{"p": 0}]
    assert native.locked_channels(doc, clip, "g") != before
    inactive["group_refs"] = [{"g": "g"}]
    with pytest.raises(gui.StudioError, match="tracking group"):
        native.locked_channels(doc, clip, "g")
    del inactive["group_refs"]
    group["parent_id"] = "f"
    with pytest.raises(gui.StudioError, match="tracking group"):
        native.locked_channels(doc, clip, "g")


def test_last_lock_removal_uses_the_playhead_pose_in_source_time():
    clip = {"view_mode": "direction lock", "timeline": [3, 5], "source_in": 21, "keyframe_groups": [{}]}
    sample = {"p": 21833333, "v": [-.04379177, .10152125, 0, 60, 1]}
    group = {"keyframes": [sample]}
    pose = native.removal_pose(clip, group, 115, 30)
    assert (pose["yaw"], pose["pitch"], pose["t"], pose["ease"]) == (5.82, -2.51, 0, 0)
    with pytest.raises(gui.StudioError, match="playhead pose"):
        native.removal_pose(clip, group, 114, 30)
    group["keyframes"].append(sample)
    with pytest.raises(gui.StudioError, match="playhead pose"):
        native.removal_pose(clip, group, 115, 30)
    clip["keyframe_groups"].append({})
    assert native.removal_pose(clip, group, 115, 30) is None


def test_locked_tracking_requires_explicit_support_from_callers():
    summary = two_shots()
    clip = summary["tracks"][0]["clips"][1]
    clip["view_mode"] = "direction lock"
    with pytest.raises(gui.StudioError, match="Free View"):
        native.tracking_target(summary, 30, 30, "b", 30, True)
    assert native.tracking_target(summary, 30, 30, "b", 30, True, direction_lock=True) == (1, clip)
    with pytest.raises(gui.StudioError, match="changed"):
        native.tracking_target(summary, 30, 30, "b", 31, True, direction_lock=True)
    clip["view_mode"] = "camera view"
    with pytest.raises(gui.StudioError, match="Direction Lock"):
        native.tracking_target(summary, 30, 30, "b", 30, True, direction_lock=True)


def test_tracking_selects_clip_after_cut():
    assert native.tracking_target(two_shots(), 30, 30, None, None, False)[0] == 1
    assert native.tracking_target(two_shots(), 30, 30, "b", 30, True)[0] == 1
    for target, frame in [(None, 30), ("b", None), (None, None)]:
        with pytest.raises(ValueError):
            native.tracking_target(two_shots(), 30, 30, target, frame, True)
    for target, frame in [("a", 30), ("b", 29)]:
        with pytest.raises(gui.StudioError):
            native.tracking_target(two_shots(), 30, 30, target, frame, True)


@pytest.mark.parametrize("fields", [
    {"keyframe_groups": [{"type": 2}]}, {"keyframes": [{}, {}]}, {"speed_type": 3},
    {"speed": 2}, {"view_mode": "camera view"}, {"type": "VideoClip"}])
def test_reject_unsafe_tracking_targets(fields):
    old = two_shots()
    old["tracks"][0]["clips"][0].update(fields)
    with pytest.raises(gui.StudioError):
        native.tracking_target(old, 0, 30, "a", 0, True)


def test_tracking_guard_compares_other_shots():
    old, new = two_shots(), two_shots()
    clips = new["tracks"][0]["clips"]
    groups = [{"type": 2, "samples": 90}]
    clips[1].update(keyframe_groups=groups, keyframes=[])
    assert native.tracked(old, new, 1) == groups
    assert native.tracked(old, new, 0) is None
    clips[0]["keyframes"] = []
    assert native.tracked(old, new, 1) is None


def test_track_protects_active_beauty_edits():
    old, new = two_shots(), two_shots()
    old["tracks"][0]["clips"][0]["beauty"] = draft.beauty_values({"smooth": .4})
    with pytest.raises(gui.StudioError, match="Beauty"):
        native.tracking_target(old, 0, 30, "a", 0, True)
    old["tracks"][0]["clips"][0]["beauty"] = draft.beauty_values({})
    groups = [{"type": 2, "samples": 30}]
    after = new["tracks"][0]["clips"][0]
    after.update(keyframe_groups=groups, beauty=draft.beauty_values({"disable": True}))
    assert native.tracked(old, new, 0) == groups
    assert not after["beauty"]["enabled"]
    after["beauty"]["smooth"] = 1
    assert native.tracked(old, new, 0) is None


def test_next_tracking_save_can_restore_empty_beauty_filter():
    old, new = two_shots(), two_shots()
    a, b = old["tracks"][0]["clips"]
    c, d = new["tracks"][0]["clips"]
    groups = [{"type": 2, "samples": 30}]
    a.update(keyframe_groups=groups, beauty=draft.beauty_values({"disable": True}))
    b.update(beauty=draft.beauty_values({}))
    c.update(keyframe_groups=groups, beauty=draft.beauty_values({}))
    d.update(keyframe_groups=groups, beauty=draft.beauty_values({"disable": True}))
    assert native.tracked(old, new, 1) == groups
    assert native.beauty_changes(old, new) == [{"clip_id": "a", "enabled": True}, {"clip_id": "b", "enabled": False}]
    c["beauty"]["tan"] = 1
    assert native.tracked(old, new, 1) is None


def test_removal_requires_single_matching_group():
    old, new = two_shots(), two_shots()
    clip = old["tracks"][0]["clips"][1]
    clip["source_in"] = 2
    group = {"id": "test", "type": 2, "samples": 30, "source_in": 2, "source_out": 3}
    clip.update(keyframe_groups=[group], keyframes=[])
    assert native.removal_target(old, 30, 30, "b", "test") == (1, clip)
    for cid, gid in [("a", "test"), ("b", "wrong")]:
        with pytest.raises(gui.StudioError):
            native.removal_target(old, 30, 30, cid, gid)
    assert not native.removed(old, new, 1)
    new["tracks"][0]["clips"][1].update(static_view={"yaw": 40}, keyframes=[], source_in=2)
    assert native.removed(old, new, 1)
    new["tracks"][0]["clips"][0]["keyframes"] = []
    assert not native.removed(old, new, 1)
    clip["beauty"] = draft.beauty_values({"disable": True, "smooth": .4})
    with pytest.raises(gui.StudioError, match="Beauty"):
        native.removal_target(old, 30, 30, "b", "test")
    del clip["beauty"]
    clip["keyframe_groups"].append(group)
    with pytest.raises(gui.StudioError):
        native.removal_target(old, 30, 30, "b", "test")


def test_delete_button_distinct_from_start():
    assert matches("remove smart", "Eliminar seguimiento inteligente")
    assert not matches("remove smart", "Seguimiento inteligente")
    assert not matches("remove smart", "Smart Tracking")


def test_single_shot_tracking_opens_video_from_another_panel(monkeypatch):
    clips = [{"clip_id": "only", "type": "PanoramaVideo"}]
    player = type("Player", (), {"pid": 42, "scale": 1})()
    calls = []
    monkeypatch.setattr(native.framing, "select_ids", lambda st, pid, ids, **kw: calls.append((pid, ids[0])))
    monkeypatch.setattr(native.framing, "video_selection", lambda *args: ([], [0]))
    monkeypatch.setattr(native.ui, "inspector", lambda st, pid, tab: calls.append((pid, tab)))
    native.tracking_panel(None, player, {"tracks": [{"type": 1, "id": "video", "clips": clips}]}, 0)
    assert calls == [(42, "only"), (42, "video")]


def test_multi_shot_tracking_requires_the_selected_shot(monkeypatch):
    player = type("Player", (), {"pid": 42, "scale": 1})()
    monkeypatch.setattr(native.framing, "video_selection", lambda *args: ([], [0]))
    with pytest.raises(gui.StudioError, match="Select"):
        native.tracking_panel(None, player, two_shots(), 1)


def partial_track():
    clip = {"clip_id": "c", "type": "PanoramaVideo", "view_mode": "free view", "timeline": [3, 11],
            "source_in": 16, "source_out": 24, "keyframes": [], "keyframe_groups": [
                {"id": "later", "type": 2, "samples": 120, "source_in": 20, "source_out": 24}]}
    return {"tracks": [{"type": 1, "id": "video", "clips": [clip]}]}


def test_tracking_prefix_requires_exact_group_ids_and_a_free_frame():
    summary = partial_track()
    idx, clip = native.tracking_target(summary, 90, 30, "c", 90, True, ["later"])
    assert idx == 0 and native.open_range(clip, 90, 30, ["later"]) == 210
    for ids in (None, [], ["wrong"], ["later", "other"]):
        with pytest.raises(gui.StudioError):
            native.tracking_target(summary, 90, 30, "c", 90, True, ids)
    for position in (209, 210, 240, 329):
        with pytest.raises(gui.StudioError):
            native.tracking_target(summary, position, 30, "c", position, True, ["later"])
    clip["keyframe_groups"][0]["type"] = 1
    with pytest.raises(gui.StudioError):
        native.tracking_target(summary, 90, 30, "c", 90, True, ["later"])


def test_require_matching_start_and_preserve_every_other_range():
    before, after = partial_track(), partial_track()
    groups = after["tracks"][0]["clips"][0]["keyframe_groups"]
    early = {"id": "new", "type": 2, "samples": 120, "source_in": 16, "source_out": 20}
    groups.insert(0, early)
    interval = (90, 210, 30)
    assert native.tracked(before, after, 0, interval) == [early]
    assert not native.tracked(before, after, 0, (91, 210, 30))
    early["source_out"] = 21
    assert not native.tracked(before, after, 0, interval)
    early["source_out"] = 20
    groups[1]["samples"] -= 1
    assert not native.tracked(before, after, 0, interval)


def test_tracking_guard_captures_intermediate_samples():
    from copy import deepcopy

    group = {"__type__": "PanoramaKeyframeGroup", "id": "later", "keyframes": [{}, {"p": 42}, {}]}
    doc = {"data": {"nodes": [group]}}
    groups = [{"id": "later"}]
    original = native.originals(deepcopy(doc), groups)
    group["keyframes"][1]["p"] = 43
    assert original != native.originals(doc, groups)
    with pytest.raises(gui.StudioError):
        native.originals(doc, [{"id": "other"}])


def test_tracking_join_wraps_yaw_and_uses_timeline_frame():
    pose = dict(yaw=179, pitch=-10, roll=1, fov=60, distortion=1, t=3.967)
    a = dict(id="early", type=2, source_in=16, source_out=20, last=pose)
    b = dict(id="late", type=2, source_in=20, source_out=24, first=dict(pose, t=4, yaw=-179, pitch=-12))
    clip = {"timeline": [3, 11], "keyframe_groups": [b, a]}
    join, = native.tracking_joins(clip, 30)
    assert join["timeline_frame"] == 210
    assert join["delta"] == {"yaw": 2, "pitch": -2, "roll": 0, "fov": 0, "distortion": 0}
    b["source_in"] = 20.25
    assert not native.tracking_joins(clip, 30)


def test_removal_follows_exact_active_range_at_cut():
    from copy import deepcopy

    summary = partial_track()
    clip = summary["tracks"][0]["clips"][0]
    groups = clip["keyframe_groups"]
    groups.insert(0, {"type": 2, "id": "early", "source_in": 16, "source_out": 20, "samples": 120})
    assert native.removal_target(summary, 209, 30, "c", "early")[0] == 0
    assert native.removal_target(summary, 210, 30, "c", "later")[0] == 0
    with pytest.raises(gui.StudioError, match="under the playhead"):
        native.removal_target(summary, 210, 30, "c", "early")
    after = deepcopy(summary)
    remaining = after["tracks"][0]["clips"][0]["keyframe_groups"]
    remaining.pop(0)
    assert native.removed(summary, after, 0, "early")
    assert not native.removed(summary, after, 0, "later")
    remaining[0]["samples"] -= 1
    assert not native.removed(summary, after, 0, "early")
    groups[0]["source_out"] = 20.25
    with pytest.raises(gui.StudioError, match="under the playhead"):
        native.removal_target(summary, 210, 30, "c", "later")


def test_removal_rejects_a_gap_even_on_a_single_range():
    summary = partial_track()
    with pytest.raises(gui.StudioError, match="under the playhead"):
        native.removal_target(summary, 120, 30, "c", "later")
    assert native.removal_target(summary, 215, 30, "c", "later")[0] == 0


def test_preview_only_offers_unoccupied_forward_interval():
    clip = partial_track()["tracks"][0]["clips"][0]
    clip["keyframe_groups"].append({"id": "early", "type": 2, "samples": 120,
                                    "source_in": 16, "source_out": 19})
    available = native.available_range(clip, 180, 30)
    assert available == {"start_frame": 180, "end_frame": 210, "frames": 30}
    native.confirm_range(available, 210)
    for end in (209, 211, True):
        with pytest.raises(gui.StudioError, match="expected_end_frame"):
            native.confirm_range(available, end)
    for frame in (89, 179, 209, 210, 330):
        assert native.available_range(clip, frame, 30) is None
    clip["keyframe_groups"].clear()
    assert native.available_range(clip, 180, 30)["end_frame"] == 330
    assert native.available_range(clip, 329, 30) is None
    clip["speed"] = 2
    assert native.available_range(clip, 180, 30) is None


@pytest.mark.parametrize("timestamps,end,missing", [
    ([0, 1, 2, 3], 4, 0), ([-1, 0, 1, 2, 3, 4], 4, 0),
    ([0, 1, 1, 3], 4, 1), ([0, 1], 2, 2), ([0, 1, 2, 3], 2, 2),
])
def test_distinct_frame_coverage_ignores_trimmed_samples(timestamps, end, missing):
    clip = partial_track()["tracks"][0]["clips"][0]
    group = {"id": "bridge", "source_in": 19, "source_out": 19+end/30}
    node = {"id": "bridge", "__type__": "PanoramaKeyframeGroup",
            "keyframes": [{"p": 19000000+round(i*1e6/30)} for i in timestamps]}
    interval = {"start_frame": 180, "end_frame": 184, "frames": 4}
    report = native.coverage({"data": {"nodes": [node]}}, clip, group, interval, 30)
    assert report["complete"] == (missing == 0)
    assert report["sampled_frames"] == 4-missing
    assert report["missing_frames"] == missing
    assert report["saved_end_frame"] == 180+end


@pytest.mark.parametrize("count,stop,duplicate,key,open_tail", [
    (65, 65, False, False, True), (65, 65, True, False, False),
    (65, 65, False, True, False), (89, 89, False, False, False),
    (64, 65, False, False, False), (90, 90, False, False, False),
])
def test_partial_tracking_only_offers_a_confirmed_unoccupied_tail(count, stop, duplicate, key, open_tail):
    clip = partial_track()["tracks"][0]["clips"][0]
    group = {"id": "early", "type": 2, "samples": count, "active_samples": count,
             "source_in": 17, "source_out": 17+stop/30}
    clip.update(view_mode="direction lock", keyframes=[{"t": 3.9}] if key else [])
    clip["keyframe_groups"].insert(0, group)
    keys = [{"p": 17000000+round(i*1e6/30)} for i in range(count)]
    if duplicate:
        keys[5] = keys[4]
    node = {"id": "early", "__type__": "PanoramaKeyframeGroup", "keyframes": keys}
    requested = {"start_frame": 120, "end_frame": 210, "frames": 90}
    report = native.coverage({"data": {"nodes": [node]}}, clip, group, requested, 30)
    if open_tail:
        assert report["remaining_range"] == {"start_frame": 185, "end_frame": 210, "frames": 25}
    else:
        assert "remaining_range" not in report


def test_multi_group_delete_requires_expanded_highlight_and_interior_playhead():
    initial = (84, 484, 234, 284, 1075, False)
    active = (*initial[:5], True)
    limits = (90, 120)
    native.confirm_selection(initial, active, limits, 105)
    for rect, frame in [(initial, 105), (active, 90), (active, 120), (active, 92),
                         ((84, 484, 84, 234, 1075, True), 105)]:
        with pytest.raises(gui.StudioError, match="highlighted"):
            native.confirm_selection(initial, rect, limits, frame)


def scored_mixed_shots():
    project = two_shots()
    visual = project["tracks"][0]
    visual.update(id="main", type=1, muted=False)
    visual["clips"][0] = {"type": "VideoClip", "timeline": [0, 1], "clip_id": "flat"}
    project["tracks"].append({"id": "music", "type": 2, "muted": False, "clips": [
        {"type": "AudioClip", "timeline": [0, 2], "clip_id": "audio", "audio": {"extracted": False}}]})
    return project


def mixed_layers(count):
    from copy import deepcopy

    state = scored_mixed_shots()
    for i in range(1, count):
        extra = deepcopy(state["tracks"][1])
        extra["id"] = f"music-{i}"
        extra["clips"][0]["clip_id"] = f"audio-{i}"
        state["tracks"].append(extra)
    return state


@pytest.mark.parametrize("count", [1, 3])
def test_tracking_in_a_mixed_project_preserves_the_whole_soundtrack(count):
    old, new = mixed_layers(count), mixed_layers(count)
    assert native.tracking_target(old, 30, 30, "b", 30, True)[0] == 1
    with pytest.raises(gui.StudioError):
        native.tracking_target(old, 15, 30, "flat", 15, True)
    groups = [{"id": "sample", "type": 2, "samples": 30}]
    new["tracks"][0]["clips"][1].update(keyframe_groups=groups, keyframes=[])
    assert native.tracked(old, new, 1) == groups
    restored = mixed_layers(count)
    restored["tracks"][0]["clips"][1].update(keyframes=[], static_view={"yaw": 20})
    assert native.removed(new, restored, 1, "sample")
    new["tracks"][-1]["muted"] = True
    assert native.tracked(old, new, 1) is None
    assert not native.removed(new, restored, 1, "sample")
    old["tracks"][-1]["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError):
        native.tracking_target(old, 30, 30, "b", 30, True)


@pytest.mark.parametrize("count", [1, 3])
def test_perspective_change_allows_only_the_target_view_channel(count):
    from dji360 import framing

    old, new = mixed_layers(count), mixed_layers(count)
    shot = new["tracks"][0]["clips"][1]
    shot.update(view_mode="camera view", keyframes=[])
    assert framing.perspective_changed(old, new, ["b"], "camera view")
    for ids in (["flat"], ["flat", "b"], ["other"]):
        assert not framing.perspective_changed(old, new, ids, "camera view")
    shot["source_in"] = 2
    assert not framing.perspective_changed(old, new, ["b"], "camera view")
    shot.pop("source_in")
    new["tracks"][-1]["clips"][0]["timeline"][1] = 1
    assert not framing.perspective_changed(old, new, ["b"], "camera view")
    assert framing.osv_header((92, 40, 104, 54), old["tracks"][0]["clips"]) == (106, 40, 118, 54)


def test_video_selection_rejects_highlighted_audio(monkeypatch):
    from types import SimpleNamespace
    from dji360 import framing

    monkeypatch.setattr(framing, "selection", lambda *a, **k: ([(92, 40, 104, 54)], [0]))
    monkeypatch.setattr(framing.timeline, "check_pair", lambda *a: None)
    monkeypatch.setattr(framing, "audio_bands", lambda *a: [((150, 150), False), ((300, 150), True)])
    with pytest.raises(gui.StudioError, match="Deselect the independent audio track"):
        framing.video_selection(SimpleNamespace(shot=lambda: None), scored_mixed_shots(), 1)


@pytest.mark.parametrize("event", ["visible", "hidden", "stale", "missing"])
def test_tracking_reveals_button_only_on_an_unchanged_video_panel(monkeypatch, event):
    from unittest.mock import Mock
    from dji360 import image_controls

    point = (1772, 308)
    find = Mock(side_effect=[point if event == "visible" else None, None if event == "missing" else point])
    scroll, guard = Mock(), Mock()
    monkeypatch.setattr(native, "_find", find)
    monkeypatch.setattr(image_controls, "scroll_image", scroll)
    panel = (1624, 80, 1920, 624)
    if event == "stale":
        guard.side_effect = [None, gui.StudioError("changed")]
    if event in ("stale", "missing"):
        with pytest.raises(gui.StudioError, match="changed|not visible"):
            native.tracking_button("studio", "player", panel, guard)
    else:
        assert native.tracking_button("studio", "player", panel, guard) == point
    if event == "visible":
        scroll.assert_not_called()
        guard.assert_not_called()
    else:
        scroll.assert_called_once_with("studio", "player", bottom=True)
        assert guard.call_count == 2
    assert find.call_count == (1 if event in ("visible", "stale") else 2)


@pytest.mark.parametrize("event", ["short", "tall", "stale", "narrow", "offset"])
def test_tracking_delete_region_checks_panel_and_scroll(monkeypatch, event):
    from unittest.mock import Mock
    from dji360 import image_controls

    st, player, guard, scroll = Mock(), Mock(scale=1), Mock(), Mock()
    st.rel.return_value = (435, 80, 1623, 614 if event == "tall" else 474)
    left = 1620 if event == "offset" else 1623
    edge = 1860 if event == "narrow" else 1919
    monkeypatch.setattr(native.ui, "_header", lambda _: (left, 36, edge, 79))
    monkeypatch.setattr(native.framing, "switches", lambda _: {"rocksteady": {"box": (1644, 186, 1736, 205)}})
    monkeypatch.setattr(image_controls, "scroll_image", scroll)
    if event == "short":
        assert native.removal_region(st, player, guard) == (1686, 288, 1913, 325)
        scroll.assert_called_once_with(st, player, bottom=True)
        assert guard.call_count == 2
    elif event == "tall":
        assert native.removal_region(st, player, guard) == (1686, 578, 1913, 615)
        scroll.assert_not_called()
    else:
        if event == "stale":
            guard.side_effect = [None, gui.StudioError("changed")]
        with pytest.raises(gui.StudioError):
            native.removal_region(st, player, guard)
        assert scroll.call_count == int(event == "stale")


@pytest.mark.parametrize("event", ["ignored", "saved", "dialog", "overlay", "label", "selection", "late_save"])
def test_tracking_delete_rechecks_the_exact_path_before_a_second_press(monkeypatch, event):
    from unittest.mock import Mock

    button = (1782, 308)
    st, guard = Mock(), Mock()
    st.overlay.side_effect = [None, event == "overlay", None]
    st.dialogs.side_effect = [[], [object()] if event == "dialog" else [], []]
    doc = {"nodes": ["path"]}
    changed = {"nodes": []}
    states = [doc, changed if event == "saved" else doc, changed if event == "late_save" else doc]
    monkeypatch.setattr(native.draft, "load", Mock(side_effect=[(None, d) for d in states]))
    monkeypatch.setattr(native, "_find", Mock(side_effect=[button, None if event == "label" else button]))
    monkeypatch.setattr(native.time, "sleep", lambda _: None)
    if event == "selection":
        guard.side_effect = [None, gui.StudioError("selection")]
        with pytest.raises(gui.StudioError, match="selection"):
            native.press_removal(st, 1, (), button, doc, guard)
    else:
        native.press_removal(st, 1, (), button, doc, guard)
    assert st._send.call_count == (2 if event == "ignored" else 1)
    assert guard.call_count == (2 if event in ("ignored", "selection", "late_save") else 1)


def layered_shot():
    video = two_shots()["tracks"][0]
    video["clips"] = video["clips"][:1]
    audio = dict(type="AudioClip", clip_id="mic", audio={"extracted": False})
    title = dict(type="TextClip", clip_id="caption")
    return dict(tracks=[video, dict(id="text", type=3, clips=[title]),
                        dict(id="sound", type=2, clips=[audio])])


def test_layered_tracking_requires_confirmed_video_and_independent_sound():
    old = layered_shot()
    for target, frame in [(None, 0), ("a", None), (None, None)]:
        with pytest.raises(ValueError):
            native.tracking_target(old, 0, 30, target, frame, True, titles=True)
    idx, clip = native.tracking_target(old, 0, 30, "a", 0, True, titles=True)
    assert idx == 0 and clip["clip_id"] == "a"
    clip.update(keyframes=[], source_in=0, keyframe_groups=[
        dict(id="g", type=2, samples=30, source_in=0, source_out=1)])
    assert native.removal_target(old, 0, 30, "a", "g") == (idx, clip)
    old["tracks"][2]["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError, match="independent"):
        native.removal_target(old, 0, 30, "a", "g")


@pytest.mark.parametrize("selection", [["caption"], ["a", "mic"], [], ["a"]])
def test_layered_tracking_does_not_replace_a_selected_title(monkeypatch, selection):
    from unittest.mock import Mock
    from dji360 import title_range

    monkeypatch.setattr(title_range, "locate", lambda *_: (None, None, None, selection, [], None))
    inspector = Mock()
    monkeypatch.setattr(native.ui, "inspector", inspector)
    player = Mock(pid=8, scale=1)
    if selection == ["a"]:
        native.tracking_panel(None, player, layered_shot(), 0)
        inspector.assert_called_once_with(None, 8, "video")
    else:
        with pytest.raises(gui.StudioError):
            native.tracking_panel(None, player, layered_shot(), 0)
        inspector.assert_not_called()


def test_tracking_compares_unrounded_layer_fields_and_assets():
    from copy import deepcopy

    summary = layered_shot()
    nodes = [
        dict(id="text", __type__="Track"), dict(id="sound", __type__="Track"),
        dict(id="caption", __type__="TextClip", parent_id="text"),
        dict(id="mic", __type__="AudioClip", parent_id="sound"),
        dict(id="font", __type__="Asset"),
        dict(id="format", __type__="TextBasicFilter", parent_id="caption"),
        dict(id="gain", __type__="AudioBasicFilter", parent_id="mic"),
        dict(id="path", __type__="PanoramaKeyframeGroup"),
    ]
    doc = dict(data=dict(nodes=nodes))
    keep = native.tracking_layers(doc, summary)
    for i, n in enumerate(nodes):
        changed = deepcopy(doc)
        changed["data"]["nodes"][i]["value"] = .00001
        assert (native.tracking_layers(changed, summary) == keep) == (n["id"] == "path")
    nodes[2]["parent_id"] = "missing"
    with pytest.raises(gui.StudioError):
        native.tracking_layers(doc, summary)
    nodes.append(nodes[3])
    with pytest.raises(gui.StudioError):
        native.tracking_layers(doc, summary)


def test_extra_terminal_pose_is_recorded_but_not_part_of_the_visible_range():
    spec = draft.ClipSpec("C:/dummy.OSV", 20, 24, [])
    cid, nodes = draft._clip_nodes(spec, "track", 0, 4000000, 20000000, 24000000, "asset", None)
    channel = next(n for n in nodes if n["id"] == nodes[-1]["freedom_kfs_id"])
    channel["group_refs"] = [dict(g="g", ss=20000000, se=24000000, kt=2)]
    keys = [dict(p=20000000+round(i*1e6/30)) for i in range(120)] + [dict(p=23999967)]
    nodes.extend([
        dict(__type__="Draft", id="draft", tracks=["track"], draft_settings="settings"),
        dict(__type__="DraftSettings", id="settings", fps=[30, 1]),
        dict(__type__="Track", id="track", clips=[dict(id=cid, e=4000000)]),
        dict(__type__="PanoramaKeyframeGroup", id="g", type=2, parent_id=channel["id"], keyframes=keys),
    ])
    doc = dict(data=dict(nodes=nodes))
    summary = draft.summarize(doc, include_tracking_indices=True)
    clip = summary["tracks"][0]["clips"][0]
    group, = clip["keyframe_groups"]
    assert group["samples"] == 121 and group["active_samples"] == 120
    assert group["visible_indices"] == group["active_indices"] == [0, 119]
    assert group["last"]["t"] == 4 and group["active_last"]["t"] == pytest.approx(3.967, abs=.001)
    available = dict(start_frame=0, end_frame=120, frames=120)
    report = native.coverage(doc, clip, group, available, 30)
    assert report["complete"] and report["terminal_sample_us"] == 23999967
    assert report["sampled_frames"] == 120 and report["missing_frames"] == 0
    keys.pop(45)
    assert not native.coverage(doc, clip, group, available, 30)["complete"]
    keys.pop(-2)
    assert draft.tracking_sample_stop(keys, 20000000, 24000000, 30) == 24000000


@pytest.mark.parametrize("view", ["free view", "direction lock"])
@pytest.mark.parametrize("last", [True, False])
def test_remove_tracking_keeps_manual_keys(view, last):
    from copy import deepcopy

    old = partial_track()
    clip = old["tracks"][0]["clips"][0]
    clip.update(view_mode=view, keyframes=[dict(t=2.5, yaw=3.7, ease=1), dict(t=3.5, yaw=.8, ease=3)])
    if not last:
        clip["keyframe_groups"].append(dict(id="early", type=2, source_in=16, source_out=18, samples=60))
    assert native.removal_target(old, 220, 30, "c", "later")[0] == 0
    assert native.removal_pose(clip, {}, 220, 30) is None
    changed = deepcopy(old)
    after = changed["tracks"][0]["clips"][0]
    after["keyframe_groups"].pop(0)
    if last:
        del after["keyframe_groups"]
    assert native.removed(old, changed, 0, "later")
    after["keyframes"][0]["ease"] = 3
    assert not native.removed(old, changed, 0, "later")
    del after["keyframes"][:]
    after["static_view"] = {"yaw": 3.7}
    assert not native.removed(old, changed, 0, "later")
    clip["keyframes"][1]["t"] = 4
    with pytest.raises(gui.StudioError, match="outside Smart Tracking"):
        native.removal_target(old, 220, 30, "c", "later")
