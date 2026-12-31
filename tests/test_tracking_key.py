from copy import deepcopy
import math
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import gui, tracking_key as key


def sample(f):
    return {"p": 1000000+f*100000, "e": 3, "v": [0, math.radians(.94), 0, 60., 1.]}


def timeline(frames):
    groups = [{"id": name, "type": 2, "source_in": a, "source_out": b}
              for name, a, b in [("early", 1.1, 1.3), ("late", 1.6, 1.9)]]
    clip = {"clip_id": "test", "timeline": [3., 4.], "source_in": 1., "view_mode": "free view", "speed": 1,
            "keyframe_groups": groups, "keyframes": [{"t": f/10} for f in frames]}
    return {"tracks": [{"clips": [clip]}, {"clips": [{"timeline": [0, 5]}]}]}, {
        "id": "channel", "keyframes": [sample(f) for f in frames], "group_refs": ["early", "late"]}


def target(summary):
    return summary["tracks"][0]["clips"][0]


@pytest.mark.parametrize("frame,interval", [(30, (30, 31)), (33, (33, 36)), (35, (33, 36)), (39, (39, 40))])
@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_untracked_frames_before_between_and_after_ranges(frame, interval, mode):
    clip = dict(target(timeline([])[0]), view_mode=mode)
    assert key.gap(clip, frame, 10) == interval


@pytest.mark.parametrize("frame", [29, 31, 32, 36, 38, 40])
@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_refuse_active_frames_and_frames_off_shot(frame, mode):
    with pytest.raises(gui.StudioError):
        key.gap(dict(target(timeline([])[0]), view_mode=mode), frame, 10)


def test_refuse_non_tracking_groups_and_speed_changes():
    clip = target(timeline([])[0])
    for bad in (dict(clip, speed=2), dict(clip, speed_type=3), dict(clip, view_mode="camera view"),
                dict(clip, keyframe_groups=[]), dict(clip, keyframe_groups=[{"type": 1}])):
        with pytest.raises(gui.StudioError):
            key.gap(bad, 34, 10)


def test_duplicate_poses_at_one_frame_are_ambiguous():
    summary, data = timeline([4, 4])
    with pytest.raises(gui.StudioError):
        key.at_frame(data, target(summary), 34, 10)


def test_one_key_at_exact_frame_and_all_other_data_preserved():
    before, old = timeline([3, 5])
    after, new = timeline([3, 4, 5])
    assert key.verified(before, after, 0, old, new, "add", 34, 10)
    assert key.verified(after, before, 0, new, old, "remove", 34, 10)
    assert not key.verified(before, after, 0, old, new, "add", 33, 10)
    for problem in ("neighbor", "timing", "audio", "tracking", "refs"):
        bad, data = deepcopy(after), deepcopy(new)
        if problem == "neighbor":
            data["keyframes"][2]["v"][1] += .000001
        elif problem == "timing":
            data["keyframes"][0]["p"] += 1
        elif problem == "audio":
            bad["tracks"][1]["clips"][0]["timeline"][1] += .5
        elif problem == "tracking":
            target(bad)["keyframe_groups"][0]["source_out"] -= .05
        elif problem == "refs":
            data["group_refs"].pop()
        assert not key.verified(before, bad, 0, old, data, "add", 34, 10)


def test_change_only_the_requested_pose_channel():
    summary, old = timeline([3, 4])
    new = deepcopy(old)
    sample_key = new["keyframes"][1]
    sample_key["v"][1] = math.radians(2.9)
    assert key.verified(summary, summary, 0, old, new, "adjust", 34, 10, "yaw", 2.9)
    assert not key.verified(summary, summary, 0, old, new, "adjust", 34, 10, "yaw", 3.9)
    sample_key["e"] = 4
    assert not key.verified(summary, summary, 0, old, new, "adjust", 34, 10, "yaw", 2.9)
    sample_key["e"] = 3
    sample_key["v"][3] += .5
    assert not key.verified(summary, summary, 0, old, new, "adjust", 34, 10, "yaw", 2.9)


@pytest.mark.parametrize("color,center,expected", [("white", "#333333", "add"),
                                                   ("white", "#666666", "remove"),
                                                   ("#f22443", "#efa2ae", "remove"),
                                                   ("#f22443", "#efa2ae", "add")])
def test_inspector_diamond_requires_the_expected_center(color, center, expected):
    icon = Image.new("RGB", (24, 24), "#202020")
    draw = ImageDraw.Draw(icon)
    draw.polygon([(12, 6), (18, 12), (12, 18), (6, 12)], fill=color)
    draw.line((10, 11, 14, 11), fill=center, width=2)
    if expected == "add":
        draw.line((12, 9, 12, 14), fill=center, width=2)
    assert key.diamond(icon, (12, 12)) == expected
    draw.line((10, 11, 14, 11), fill=color, width=2)
    with pytest.raises(gui.StudioError):
        key.diamond(icon, (12, 12))


def test_channel_requires_an_unambiguous_free_view_link():
    shot = {"id": "clip", "__type__": "PanoramaVideo", "freedom_kfs_id": "channel"}
    ch = {"id": "channel", "__type__": "PanoramaViewKeyframes"}
    doc = {"data": {"nodes": [shot, ch]}}
    assert key.native.free_channel(doc, "clip") is ch
    doc["data"]["nodes"].append(ch)
    with pytest.raises(gui.StudioError):
        key.native.free_channel(doc, "clip")


@pytest.mark.parametrize("frames", [[], [-2], [10], [-2, 10]])
def test_preview_only_and_refresh_stale_selection(monkeypatch, frames):
    before, old = timeline(frames)
    clip = target(before)
    clip["type"] = "PanoramaVideo"
    before["tracks"] = before["tracks"][:1]
    before["tracks"][0].update(type=1, id="video")
    doc = {"data": {"nodes": [
        {"id": "test", "__type__": "PanoramaVideo", "freedom_kfs_id": "channel"},
        {**old, "__type__": "PanoramaViewKeyframes"},
        *[{"id": g["id"], "__type__": "PanoramaKeyframeGroup"} for g in clip["keyframe_groups"]]]}}
    st, player = Mock(), Mock(scale=1, fps=10)
    player.running.return_value = False
    player.frame.return_value = 34
    monkeypatch.setattr(key, "Player", lambda *_: player)
    monkeypatch.setattr(key.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(key.draft, "summarize", lambda _: deepcopy(before))
    monkeypatch.setattr(key.draft, "backup", Mock())
    monkeypatch.setattr(key.framing, "video_selection", Mock(return_value=([], [0])))
    select = Mock()
    monkeypatch.setattr(key.framing, "select_ids", select)
    monkeypatch.setattr(key.ui, "inspector", Mock())
    plan = key.change(st, 1, "test", 34, "add", preview=True)
    assert plan["status"] == "preview" and plan["gap"] == [33, 36] and plan["view"] is None
    with pytest.raises(ValueError):
        key.change(st, 1, "test", 34, "remove")
    select.assert_not_called()
    select.side_effect = lambda *a, **k: setattr(player.frame, "return_value", 35)
    with pytest.raises(gui.StudioError):
        key.change(st, 1, "test", 34, "add")
    select.assert_called_once()
    key.ui.inspector.assert_not_called()
    key.draft.backup.assert_not_called()
    st._send.assert_not_called()


@pytest.mark.parametrize("index", [0, -1])
def test_gap_edit_requires_exact_hidden_key_copies(index):
    before, old = timeline([-2, 10])
    after, new = timeline([-2, 4, 10])
    assert key.verified(before, after, 0, old, new, "add", 34, 10)
    new["keyframes"][index]["p"] += 1
    assert not key.verified(before, after, 0, old, new, "add", 34, 10)


def test_indeterminate_red_diamond_is_not_a_delete_button():
    icon = Image.new("RGB", (24, 24), "#202020")
    draw = ImageDraw.Draw(icon)
    draw.polygon([(12, 6), (18, 12), (12, 18), (6, 12)], fill="#f22443")
    draw.line((10, 11, 14, 11), fill="#efa2ae", width=2)
    draw.point((12, 10), fill="#efa2ae")
    with pytest.raises(gui.StudioError):
        key.diamond(icon, (12, 12))


def test_player_drag_changes_one_pose_with_the_requested_direction_and_no_lens_edits():
    summary, old = timeline([3, 5])
    new = deepcopy(old)
    args = summary, summary, 0, old, new, "drag", 33, 10
    keyframe = new["keyframes"][0]
    keyframe["v"][1] += .2
    keyframe["v"][0] -= .1
    assert key.verified(*args, drag=(60, -20))
    for delta in [(-60, -20), (60, 20), (1, -3), (0, 0), None]:
        assert not key.verified(*args, drag=delta)
    keyframe["v"][4] -= .1
    assert not key.verified(*args, drag=(60, -20))
    keyframe["v"][4] = 1.
    new["keyframes"][1]["e"] = 1
    assert not key.verified(*args, drag=(60, -20))


def test_drag_without_group_id_is_scoped_to_the_gap_key(monkeypatch):
    from dji360 import player_drag

    before, _ = timeline([3, 5])
    target(before)["type"] = "PanoramaVideo"
    before["tracks"] = before["tracks"][:1]
    before["tracks"][0].update(type=1, id="video")
    monkeypatch.setattr(player_drag, "Player", lambda *_: Mock(fps=10))
    monkeypatch.setattr(player_drag.draft, "load", lambda _: (None, before))
    monkeypatch.setattr(player_drag.draft, "summarize", lambda doc: doc)
    change = Mock()
    monkeypatch.setattr(key, "change", change)
    player_drag.change(None, 1, "test", "reframe", 33, 60, -20)
    change.assert_called_once_with(None, 1, "test", 33, action="drag", drag=(60, -20))


def test_layered_gap_drag_requires_manual_keys_and_independent_sound(monkeypatch):
    from dji360 import player_drag

    before, _ = timeline([3, 5])
    target(before)["type"] = "PanoramaVideo"
    before["tracks"][0].update(type=1, id="video")
    before["tracks"][1] = dict(id="text", type=3, clips=[dict(type="TextClip", clip_id="caption")])
    audio = dict(type="AudioClip", clip_id="sound", audio=dict(extracted=False))
    before["tracks"].append(dict(id="audio", type=2, clips=[audio]))
    monkeypatch.setattr(player_drag, "Player", lambda *_: Mock(fps=10))
    monkeypatch.setattr(player_drag.draft, "load", lambda _: (None, before))
    monkeypatch.setattr(player_drag.draft, "summarize", lambda doc: doc)
    change = Mock()
    monkeypatch.setattr(key, "change", change)
    player_drag.change(None, 1, "test", "reframe", 33, 60, -20)
    change.assert_called_once_with(None, 1, "test", 33, action="drag", drag=(60, -20))
    audio["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError, match="independent"):
        player_drag.change(None, 1, "test", "reframe", 33, 60, -20)
    audio["audio"]["extracted"] = False
    target(before)["keyframes"] = []
    with pytest.raises(gui.StudioError, match="group"):
        player_drag.change(None, 1, "test", "reframe", 33, 60, -20)
    assert change.call_count == 1
