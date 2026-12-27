from copy import deepcopy
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dji360 import gui, multiview, multiview_angle as angle

PANES = [(100, y, 344, y+137) for y in (100, 242, 384, 526)]


def test_overlays_are_matched_to_renderers_by_position(monkeypatch):
    controls = [SimpleNamespace(Name="multiView_"+kind, NativeWindowHandle=10*i+j, ProcessId=123,
                                AutomationId="playerOverlay" if kind == "overlay" else "", box=box)
                for i, box in enumerate(PANES) for j, kind in enumerate(("overlay", "render"), 1)]
    st = SimpleNamespace(children=lambda: controls[::-1], rel=lambda c: c.box)
    player = SimpleNamespace(state=(0, 123))
    monkeypatch.setattr(multiview, "inspect", lambda *_: ([], PANES))
    monkeypatch.setattr(gui._user32, "IsWindowVisible", lambda _: True)
    assert multiview.pane_windows(st, player) == [(box, 10*i+1, 10*i+2) for i, box in enumerate(PANES)]
    for name, value in [("Name", "editor_overlay"), ("ProcessId", 1), ("AutomationId", ""),
                        ("box", PANES[2]), ("NativeWindowHandle", 2)]:
        old = getattr(controls[0], name)
        setattr(controls[0], name, value)
        with pytest.raises(gui.StudioError):
            multiview.pane_windows(st, player)
        setattr(controls[0], name, old)


def fixture(tracked):
    clip = dict(type="PanoramaVideo", view_mode="free view", clip_id="osv", timeline=[0, .3],
                speed=1, source_in=1., keyframes=[], keyframe_groups=[])
    samples = [dict(p=1000000+100000*i, e=3, v=[0, .1*i, 0, 60., 1.]) for i in range(3)]
    channel = dict(id="channel", keyframes=[])
    paths = {}
    if tracked:
        clip["keyframe_groups"] = [dict(id="track", type=2, source_in=1., source_out=1.3,
                                        samples=3, active_samples=3)]
        paths["track"] = dict(id="track", keyframes=samples)
    else:
        clip["keyframes"] = [dict(t=i/10) for i in range(3)]
        channel["keyframes"] = samples
    return {"tracks": [{"type": 1, "clips": [clip]}]}, paths, channel, None


def plan(original, pane=1, group="track"):
    return angle.plan(7, original, "osv", group, 0, 10, pane, PANES)[1]


@pytest.mark.parametrize("pane,yaw", [(1, 0), (2, 180), (3, -90), (4, 90)])
def test_whole_path_verification_and_yaw_wrap(pane, yaw):
    original = fixture(True)
    result = plan(original, pane)
    assert result["scope"] == "whole_tracking_group" and not result["already_set"]
    updated = deepcopy(original)
    for k in updated[1]["track"]["keyframes"]:
        k["v"][1] += math.radians(yaw if yaw != 180 else -180)
        k["v"][4] = .6
    assert angle.verified(original, updated, 0, result, 10)
    assert plan(updated, pane)["already_set"]
    updated[1]["track"]["keyframes"][2]["v"][1] += .2
    assert not angle.verified(original, updated, 0, result, 10)


def test_manual_key_checks_neighbor_and_interpolation():
    original = fixture(False)
    result = plan(original, 3, None)
    assert result["scope"] == "manual_key"
    updated = deepcopy(original)
    key, second, _ = updated[2]["keyframes"]
    key["v"] = [0., -math.pi/2, 0., 60., .6]
    assert angle.verified(original, updated, 0, result, 10)
    key["e"] = 5
    assert not angle.verified(original, updated, 0, result, 10)
    key["e"] = 3
    second["p"] += 1
    assert not angle.verified(original, updated, 0, result, 10)


def test_read_the_locked_channel_and_refuse_unknown_or_camera_view_shots(monkeypatch):
    summary, _, keys, _ = fixture(False)
    clip = summary["tracks"][0]["clips"][0]
    clip["view_mode"] = "direction lock"
    locked = dict(keys, __type__="PanoramaViewKeyframes", view_type=1, parent_id="osv")
    doc = {"data": {"nodes": [
        dict(id="osv", __type__="PanoramaVideo", view_type=1, dir_lock_kfs_id="channel",
             dir_lock_view_id="pose", freedom_kfs_id="other"),
        dict(id="other", __type__="PanoramaViewKeyframes", parent_id="osv"),
        dict(id="pose", __type__="PanoramaViewData", parent_id="osv", view_type=1), locked]}}
    monkeypatch.setattr(angle.draft, "summarize", lambda _: summary)
    assert angle.saved(doc, "osv")[2] == locked
    with pytest.raises(gui.StudioError):
        angle.saved(doc, "missing")
    clip["view_mode"] = "camera view"
    with pytest.raises(gui.StudioError):
        angle.saved(doc, "osv")


def test_guard_group_identity_and_lens_limits():
    original = fixture(True)
    for group in (None, "other"):
        with pytest.raises(gui.StudioError):
            plan(original, group=group)
    original[1]["track"]["keyframes"][-1]["v"][4] = .1
    with pytest.raises(gui.StudioError, match="limits"):
        plan(original)


@pytest.mark.parametrize("pane", [False, 0, 5, 1.5])
def test_bad_pane_numbers(pane):
    with pytest.raises(ValueError):
        angle.target(pane)


def test_stale_preview_and_wrong_selection_never_send_input(monkeypatch):
    st = Mock()
    player = Mock(scale=1, fps=10, box=(0, 800, 1000, 804))
    player.running.return_value = False
    player.frame.return_value = 0
    original = fixture(True)
    windows = [(b, i, 100+i) for i, b in enumerate(PANES, 1)]
    monkeypatch.setattr(angle, "Player", lambda *_: player)
    monkeypatch.setattr(angle.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(angle, "saved", lambda *_: original)
    monkeypatch.setattr(multiview, "pane_windows", lambda *_: windows)
    selected = [0]
    monkeypatch.setattr(angle.framing, "video_selection", lambda *a, **k: ([], selected))
    st._capture.return_value.size = (244, 137)
    st._capture.return_value.getbbox.return_value = None
    drag = Mock()
    monkeypatch.setattr(angle.player_drag, "drag", drag)
    args = st, 7, "osv", "track", 0
    result, image = angle.choose(*args, 1)
    assert result["status"] == "preview" and image.size == (244, 137)
    assert "black" in result["preview_warning"]
    revision = result["expected_revision"]
    with pytest.raises(gui.StudioError, match="expected_revision"):
        angle.choose(*args, 2, revision, True)
    selected.clear()
    with pytest.raises(gui.StudioError, match="selected shot"):
        angle.choose(*args, 1, revision, True)
    drag.assert_not_called()


@pytest.mark.parametrize("tracked", [True, False])
def test_direction_lock_reads_the_current_pose_without_offering_edits(monkeypatch, tracked):
    original = fixture(tracked)
    original[0]["tracks"][0]["clips"][0]["view_mode"] = "direction lock"
    player = Mock(scale=1, fps=10, box=(0, 800, 1000, 804))
    player.running.return_value = False
    player.frame.return_value = 0
    st, drag, backup = Mock(), Mock(), Mock()
    st._capture.return_value.size = (244, 137)
    monkeypatch.setattr(angle, "Player", lambda *_: player)
    monkeypatch.setattr(angle.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(angle.draft, "backup", backup)
    monkeypatch.setattr(angle, "saved", lambda *_: original)
    monkeypatch.setattr(angle.player_drag, "drag", drag)
    windows = [(b, i, 100+i) for i, b in enumerate(PANES, 1)]
    monkeypatch.setattr(multiview, "pane_windows", lambda *_: windows)
    monkeypatch.setattr(angle.framing, "video_selection", lambda *a, **k: ([], [0]))
    args = st, 7, "osv", "track" if tracked else None, 0, 3
    result, _ = angle.choose(*args)
    assert result["scope"] == "preview_only" and not result["can_apply"]
    assert result["previous_view"]["yaw"] == 0
    assert not {"target", "expected_revision", "already_set"}.intersection(result)
    assert ("dji_tracking_view" if tracked else "dji_view") in result["reason"]
    for token, confirm in [(None, True), ("stale", True), ("stale", False)]:
        with pytest.raises(gui.StudioError, match="Direction Lock"):
            angle.choose(*args, token, confirm)
    if tracked:
        with pytest.raises(gui.StudioError):
            plan(original, group="other")
    drag.assert_not_called()
    backup.assert_not_called()
    st._capture.assert_called_once_with(103)


def static_fixture(pane=None):
    summary, _, _, _ = fixture(False)
    clip = summary["tracks"][0]["clips"][0]
    clip.update(keyframes=[], static_view={"yaw": 0.0, "distortion": 1.0})
    shot = dict(id="osv", __type__="PanoramaVideo", freedom_kfs_id="keys", freedom_view_id="pose")
    keys = dict(id="keys", __type__="PanoramaViewKeyframes", parent_id="osv")
    pose = dict(id="pose", __type__="PanoramaViewData", parent_id="osv", view_param=[0, 0, 0, 60, 1],
                view_offset=[0, 0, 0, 0, 0])
    nodes = [shot, pose, dict(id="audio", __type__="AudioClip", volume=.123456), keys]
    if pane is not None:
        shot["metadata_id"] = "meta"
        nodes.append(dict(id="meta", __type__="Metadata", parent_id="osv",
                          entries={"clip.multiAngleIndex": str(pane-1)}))
        yaw = angle.ANGLES[pane-1]
        pose["view_offset"] = [0, math.radians(yaw), 0, 0, -.4]
        clip["static_view"] = {"yaw": yaw, "distortion": .6}
    return summary, {}, keys, angle.static_state({"data": {"nodes": nodes}}, clip, keys)


@pytest.mark.parametrize("pane", [1, 2, 3, 4])
def test_unkeyed_angle_requires_a_whole_shot_preview_and_exact_pose(pane):
    old = static_fixture()
    result = plan(old, pane, None)
    assert result["scope"] == "whole_shot" and result["timeline"] == [0, .3]
    assert not result["already_set"] and result["target"] == angle.target(pane)
    new = static_fixture(pane)
    assert angle.verified(old, new, 0, result, 10)
    assert plan(new, pane, None)["already_set"]
    new[3]["sample"]["v"][1] += .00001
    assert not angle.verified(old, new, 0, result, 10)
    assert not plan(new, pane, None)["already_set"]


@pytest.mark.parametrize("field", ["index", "audio", "metadata", "base", "channel"])
def test_verify_only_the_angle_and_static_offset(field):
    old, new = static_fixture(), static_fixture(3)
    result = plan(old, 3, None)
    if field == "index":
        new[3]["angle"] = "1"
    elif field == "audio":
        new[3]["protected"]["audio"]["volume"] += .000001
    elif field == "metadata":
        new[3]["protected"]["osv"]["metadata_id"] = "unrelated"
    elif field == "base":
        new[3]["protected"]["pose"]["view_param"][0] += .00001
    else:
        new[2]["keyframes"] = [{"p": 1000000}]
    assert not angle.verified(old, new, 0, result, 10)
    assert plan(old, 3, None)["expected_revision"] != plan(new, 3, None)["expected_revision"]


def test_unkeyed_direction_lock_is_read_only():
    old = static_fixture()
    old[0]["tracks"][0]["clips"][0]["view_mode"] = "direction lock"
    result = plan(old, 4, None)
    assert result["scope"] == "preview_only" and not result["can_apply"]
    assert "expected_revision" not in result and "target" not in result
    with pytest.raises(gui.StudioError):
        plan(old, 4, "foreign")


@pytest.mark.parametrize("bad", ["duplicate", "owner", "hidden_keys", "hidden_group", "metadata", "pose"])
def test_static_channel_rejects_ambiguous_or_unreadable_nodes(bad):
    summary, _, channel, state = static_fixture()
    clip = summary["tracks"][0]["clips"][0]
    nodes = list(state["protected"].values())
    shot, pose, _, keys = nodes
    if bad == "duplicate":
        nodes.append(shot)
    elif bad == "owner":
        pose["parent_id"] = "elsewhere"
    elif bad == "hidden_keys":
        keys["keyframes"] = [{"p": -1}]
    elif bad == "hidden_group":
        keys["group_refs"] = [{"g": "track"}]
    elif bad == "metadata":
        shot["metadata_id"] = "missing"
    else:
        pose["view_offset"] = [0, math.nan, 0, 0, 0]
    with pytest.raises(gui.StudioError):
        angle.static_state({"data": {"nodes": nodes}}, clip, channel)


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
@pytest.mark.parametrize("frames,expected", [([0, 2], (10, 12)), ([-1, 2], (None, 12)), ([0, 3], (10, None))])
def test_between_keys_returns_visible_neighbors_in_absolute_frames(mode, frames, expected):
    original = fixture(False)
    clip = original[0]["tracks"][0]["clips"][0]
    del clip["keyframe_groups"]
    clip.update(view_mode=mode, timeline=[1, 1.3], keyframes=[{"t": f/10} for f in frames])
    original[2]["keyframes"] = [{"p": 1000000+f*100000} for f in frames]
    _, result = angle.plan(7, original, "osv", None, 11, 10, 1, PANES)
    assert result["scope"] == "preview_only" and not result["can_apply"]
    assert (result["previous_key_frame"], result["next_key_frame"]) == expected
    assert "dji_timeline" in result["reason"]
    assert not {"previous_view", "target", "expected_revision", "already_set"}.intersection(result)


def test_tracking_gap_hides_keys_across_tracking_intervals():
    original = fixture(False)
    clip = original[0]["tracks"][0]["clips"][0]
    clip.update(timeline=[0, .8], keyframe_groups=[dict(id="track", type=2, source_in=1.3, source_out=1.5)])
    _, result = angle.plan(7, original, "osv", None, 6, 10, 1, PANES)
    assert result["scope"] == "preview_only" and not result["can_apply"]
    assert result["previous_key_frame"] is result["next_key_frame"] is None
    assert "dji_tracking_keyframe" in result["reason"]
    with pytest.raises(gui.StudioError, match="Smart Tracking"):
        angle.plan(7, original, "osv", None, 4, 10, 1, PANES)


def camera_fixture():
    summary, _, _, _ = fixture(False)
    clip = summary["tracks"][0]["clips"][0]
    clip.update(view_mode="camera view", timeline=[5, 5.3], keyframes=[],
                keyframe_groups=[dict(id="r", type=3, source_in=.8, source_out=1.2, samples=2,
                                      keyframes=[dict(t=-.1), dict(t=.1)])])
    channel = dict(id="camera", __type__="PanoramaViewKeyframes", view_type=2, parent_id="osv",
                   group_refs=[dict(g="r", ss=800000, se=1200000)])
    region = dict(id="r", __type__="PanoramaKeyframeGroup", parent_id="camera", type=3,
                  source_start=800000, source_end=1200000,
                  keyframes=[dict(p=t, v=[0, .1, 0, 60., .6]) for t in (900000, 1100000)])
    shot = dict(id="osv", __type__="PanoramaVideo", view_type=2, viewing_kfs_id="camera")
    return summary, {"data": {"nodes": [shot, channel, region]}}


@pytest.mark.parametrize("frame", [50, 51, 52])
def test_camera_side_pane_reports_visible_region_and_only_an_exact_saved_pose(monkeypatch, frame):
    summary, doc = camera_fixture()
    monkeypatch.setattr(angle.draft, "summarize", lambda _: summary)
    original = angle.saved(doc, "osv")
    _, result = angle.plan(7, original, "osv", None, frame, 10, 4, PANES)
    assert result["scope"] == "preview_only" and not result["can_apply"]
    assert not {"target", "expected_revision", "already_set"}.intersection(result)
    if frame < 52:
        assert result["group_id"] == "r" and result["visible_range"] == (50, 52)
        assert result["visible_frames"] == [51] and result["hidden_count"] == 1
        assert angle.plan(7, original, "osv", "r", frame, 10, 4, PANES)[1] == result
    else:
        assert result["group_id"] is None and not result["visible_frames"]
        with pytest.raises(gui.StudioError, match="region"):
            angle.plan(7, original, "osv", "r", frame, 10, 4, PANES)
    if frame == 51:
        assert result["previous_view"]["yaw"] == 5.7
        assert "dji_view" in result["reason"]
    else:
        assert "previous_view" not in result and "dji_region_keyframe" in result["reason"]


def test_camera_read_rejects_mismatched_shot_region_or_saved_key_time(monkeypatch):
    summary, doc = camera_fixture()
    monkeypatch.setattr(angle.draft, "summarize", lambda _: summary)
    original = angle.saved(doc, "osv")
    for clip, group in [("other", None), ("osv", "other")]:
        with pytest.raises(gui.StudioError):
            angle.plan(7, original, clip, group, 51, 10, 4, PANES)
    doc["data"]["nodes"][-1]["keyframes"][1]["p"] -= 100000
    with pytest.raises(gui.StudioError, match="times"):
        angle.plan(7, angle.saved(doc, "osv"), "osv", "r", 51, 10, 4, PANES)


def test_discard_thumbnail_if_the_frame_changes_during_capture(monkeypatch):
    st = Mock()
    player = Mock(scale=1, fps=10, box=(0, 800, 1000, 804))
    player.running.return_value = False
    player.frame.side_effect = [0, 0, 1]
    original = static_fixture()
    windows = [(b, i, 100+i) for i, b in enumerate(PANES, 1)]
    monkeypatch.setattr(angle, "Player", lambda *_: player)
    monkeypatch.setattr(angle.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(angle, "saved", lambda *_: original)
    monkeypatch.setattr(multiview, "pane_windows", lambda *_: windows)
    monkeypatch.setattr(angle.framing, "video_selection", lambda *a, **k: ([], [0]))
    st._capture.return_value.size = (244, 137)
    with pytest.raises(gui.StudioError, match="preview again"):
        angle.choose(st, 7, "osv", None, 0, 1)
    st._capture.assert_called_once_with(101)


def motion_fixture(monkeypatch):
    def sample(position):
        return dict(p=position, v=[0, .8, 0, 80., .35], e=3)

    def summary(doc):
        _, keys, group = doc["data"]["nodes"][:3]
        manual = [angle.draft._kf_out(k, 16000000) for k in keys["keyframes"]]
        linked = [angle.draft._kf_out(k, 16000000) for k in group["keyframes"]]
        path = dict(id="move", type=1, samples=2, movement=dict(preset="Camera_360_05"),
                    keyframes=linked, first=linked[0], last=linked[-1], source_in=16.033333, source_out=20.033333)
        clip = dict(type="PanoramaVideo", view_mode="free view", clip_id="osv", timeline=[3, 9],
                    speed=1, source_in=16., keyframes=manual, keyframe_groups=[path])
        return {"tracks": [{"type": 1, "clips": [clip]}]}

    monkeypatch.setattr(angle.draft, "summarize", summary)
    return {"data": {"nodes": [
        dict(id="osv", __type__="PanoramaVideo", freedom_kfs_id="keys", metadata_id="meta"),
        dict(id="keys", __type__="PanoramaViewKeyframes", parent_id="osv", keyframes=[sample(16000000)],
             group_refs=[dict(g="move", kt=1, ss=16033333, se=20033333)]),
        dict(id="move", __type__="PanoramaKeyframeGroup", parent_id="keys", type=1,
             source_start=16033333, source_end=20033333, keyframes=[sample(16033333), sample(20033332)]),
        dict(id="meta", __type__="Metadata", parent_id="osv", entries={"clip.fovChanged": "1"}),
        dict(id="music", __type__="AudioClip", volume=1.)]}}


@pytest.mark.parametrize("frame,group,owner,index", [(90, None, 1, 0), (91, "move", 2, 0), (211, "move", 2, 1)])
def test_movement_angle_is_an_individual_pose(monkeypatch, frame, group, owner, index):
    doc = motion_fixture(monkeypatch)
    before = angle.saved(doc, "osv")
    idx, result = angle.plan(7, before, "osv", group, frame, 30, 3, PANES)
    assert result["scope"] == ("movement_key" if group else "manual_key")
    assert result["can_apply"] and not result["already_set"]
    updated = deepcopy(doc)
    nodes = updated["data"]["nodes"]
    nodes[owner]["keyframes"][index]["v"] = [0, -math.pi/2, 0, 60., .6]

    def verified():
        return angle.verified(before, angle.saved(updated, "osv"), idx, result, 30)

    assert not verified()
    nodes[3]["entries"]["clip.multiAngleIndex"] = "2"
    assert verified()
    again = angle.plan(7, angle.saved(updated, "osv"), "osv", group, frame, 30, 3, PANES)[1]
    assert again["already_set"] and again["expected_revision"] != result["expected_revision"]
    other = nodes[3-owner]["keyframes"][0]
    target = nodes[owner]["keyframes"][index]
    for obj, field, wrong in [(nodes[4], "volume", .99), (nodes[3]["entries"], "clip.fovChanged", "0"),
                              (target, "p", target["p"]+1), (target, "e", 4), (other, "p", other["p"]+1),
                              (target, "v", [0, -math.pi/2, 0, 60., .61])]:
        previous = obj[field]
        obj[field] = wrong
        assert not verified()
        obj[field] = previous
    nodes[2]["keyframes"][1-index]["v"][1] += .000001
    assert not verified()


@pytest.mark.parametrize("frame,group", [(90, "move"), (91, None), (211, "other"), (135, "move")])
def test_movement_pane_requires_the_exact_owner(monkeypatch, frame, group):
    before = angle.saved(motion_fixture(monkeypatch), "osv")
    with pytest.raises(gui.StudioError, match="group_id"):
        angle.plan(7, before, "osv", group, frame, 30, 1, PANES)


@pytest.mark.parametrize("frame,prev,next_frame", [(135, 91, 211), (212, 211, None)])
def test_movement_pane_between_keys_is_read_only(monkeypatch, frame, prev, next_frame):
    before = angle.saved(motion_fixture(monkeypatch), "osv")
    _, result = angle.plan(7, before, "osv", None, frame, 30, 1, PANES)
    assert not result["can_apply"] and "expected_revision" not in result
    assert (result["previous_key_frame"], result["previous_group_id"]) == (prev, "move")
    assert (result["next_key_frame"], result["next_group_id"]) == (next_frame, "move" if next_frame else None)


@pytest.mark.parametrize("issue", ["overlap", "shared", "duration", "owner", "duplicate", "missing", "alias", "metadata"])
def test_movement_pane_rejects_ambiguous_keys(monkeypatch, issue):
    doc = motion_fixture(monkeypatch)
    nodes = doc["data"]["nodes"]
    if issue == "overlap":
        nodes[1]["keyframes"][0]["p"] += 33333
    elif issue == "shared":
        nodes.append(dict(nodes[1], id="inactive"))
    elif issue == "duration":
        nodes[1]["group_refs"][0]["se"] -= 1
    elif issue == "owner":
        nodes[2]["parent_id"] = "other"
    elif issue == "alias":
        nodes[0]["dir_lock_kfs_id"] = "keys"
    elif issue == "metadata":
        nodes[4]["metadata_id"] = "meta"
    elif issue == "duplicate":
        nodes[1]["keyframes"] *= 2
    else:
        nodes[1]["group_refs"].clear()
    with pytest.raises(gui.StudioError):
        angle.plan(7, angle.saved(doc, "osv"), "osv", "move", 91, 30, 1, PANES)
