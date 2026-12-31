from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import gui, tracking_handoff as handoff


def example(mode="free view"):
    groups = [{"id": name, "type": 2, "samples": 120, "source_in": t, "source_out": t+4,
               "first": {"t": t-16}, "last": {"t": t-12.033}} for name, t in (("a", 16), ("b", 20))]
    clip = dict(clip_id="shot", type="PanoramaVideo", timeline=[3, 11], source_in=16,
                view_mode=mode, keyframes=[], keyframe_groups=groups)
    return {"tracks": [{"type": 1, "id": "video", "clips": [clip]}]}


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
@pytest.mark.parametrize("group,frame,end", [("a", 150, 210), ("b", 270, 330)])
def test_stop_at_next_path_or_shot_end(mode, group, frame, end):
    original = example(mode)
    idx, limits, available, ids = handoff.plan(original, "shot", group, frame, 30)
    assert original == example(mode)
    assert idx == 0 and limits == (end-120, end) and ids == ["a", "b"]
    assert available == {"start_frame": frame, "end_frame": end, "frames": end-frame}


@pytest.mark.parametrize("frame", [90, 91, 209, 210, 260, 150.0])
def test_keep_two_frames_both_sides(frame):
    with pytest.raises(ValueError):
        handoff.plan(example(), "shot", "a", frame, 30)


@pytest.mark.parametrize("case", ["gap", "duplicate", "keys", "beauty", "rate", "movement", "overlap"])
def test_block_unsafe_preparation(case):
    summary = example()
    clip = summary["tracks"][0]["clips"][0]
    a, b = clip["keyframe_groups"]
    if case == "gap":
        a["source_out"] -= 1
    elif case == "duplicate":
        b["id"] = "a"
    elif case == "keys":
        clip["keyframes"] = [{"t": 1}]
    elif case == "beauty":
        clip["beauty"] = {"enabled": True, next(iter(handoff.draft.BEAUTY)): 1}
    elif case == "rate":
        clip["speed"] = 2
    elif case == "movement":
        b["type"] = 1
    else:
        b["source_in"] -= 1
    with pytest.raises((ValueError, gui.StudioError)):
        handoff.plan(summary, "shot", "a", 150, 30)


def test_inactive_samples_and_other_nodes_must_match(monkeypatch):
    before = {"data": {"nodes": [dict(id="a", parent_id="owner", source_end=20000000, keyframes=[1, 2, 3]),
                                 dict(id="owner", __type__="PanoramaViewKeyframes",
                                      group_refs=[dict(g="a", se=20000000)]),
                                 dict(id="other", value=8)]}}
    after = deepcopy(before)
    after["data"]["nodes"][0]["source_end"] = 18000000
    after["data"]["nodes"][1]["group_refs"][0]["se"] = 18000000
    after["data"]["nodes"].reverse()
    trimmed = example()
    trimmed["tracks"][0]["clips"][0]["keyframe_groups"][0]["source_out"] = 18
    monkeypatch.setattr(handoff.draft, "summarize", lambda doc: trimmed)
    args = ("a", "shot", 150, 30, dict(start_frame=150, end_frame=210, frames=60), ["a", "b"])
    handoff.verify_saved(before, after, *args)
    for i, key, value in [(0, "value", 7), (2, "keyframes", [1, 2]), (1, "group_refs", [])]:
        wrong = deepcopy(after)
        wrong["data"]["nodes"][i][key] = value
        with pytest.raises(gui.StudioError):
            handoff.verify_saved(before, wrong, *args)


@pytest.fixture
def editor(monkeypatch):
    state = Mock()
    state.doc = {"revision": 1}
    player = state.player
    player.frame.return_value = 150
    player.fps = 30
    player.scale = 1
    player.running.return_value = False
    state.st.player.return_value = [(1, 2, 3, 4)]
    monkeypatch.setattr(handoff, "Player", lambda *args: player)
    monkeypatch.setattr(handoff.draft, "load", lambda pid: (None, state.doc))
    monkeypatch.setattr(handoff.draft, "summarize", lambda doc: example())
    monkeypatch.setattr(handoff.native, "originals", Mock())
    monkeypatch.setattr(handoff.native, "tracking_channels", Mock())
    monkeypatch.setattr(handoff.framing, "video_selection", lambda *args: (["box"], [0]))
    monkeypatch.setattr(handoff.framing, "osv_header", Mock())
    monkeypatch.setattr(handoff.ranges, "geometry", lambda *args: (84, 486, 84, 285, 870, True))
    monkeypatch.setattr(handoff.ranges, "change", state.change)
    state.change.return_value = {"status": "verified", "backup": "backup"}
    monkeypatch.setattr(handoff, "verify_saved", state.verify)
    monkeypatch.setattr(handoff.native, "smart_track", state.track)
    state.args = (state.st, 42, "shot", "a", 150)
    preview, image = handoff.prepare(*state.args)
    assert preview["status"] == "preview" and image is None
    state.change.assert_not_called()
    state.token = preview["expected_revision"]
    return state


@pytest.mark.parametrize("reason", ["doc", "viewer", "position", "playing", "missing"])
def test_stale_preview_never_trims(editor, reason):
    if reason == "doc":
        editor.doc["revision"] += 1
    elif reason == "viewer":
        editor.st.player.return_value = [(1, 2, 4, 5)]
    elif reason == "position":
        editor.player.frame.return_value = 151
    elif reason == "playing":
        editor.player.running.return_value = True
    else:
        editor.token = None
    with pytest.raises(gui.StudioError):
        handoff.prepare(*editor.args, editor.token, True)
    editor.change.assert_not_called()


@pytest.mark.parametrize("black", [False, True])
def test_preparation_returns_bound_arguments_and_restore_action(editor, black):
    info = {"available_range": dict(start_frame=150, end_frame=210, frames=60)}
    if not black:
        info["expected_preview"] = "bound"
    editor.track.return_value = info, "image"
    result, image = handoff.prepare(*editor.args, editor.token, True)
    assert result["status"] == "prepared" and image == "image"
    assert result["restore_range"] == dict(project_id=42, clip_id="shot", group_id="a", edge="end",
                                            expected_frame=150, frame=210)
    args = dict(project_id=42, clip_id="shot", expected_frame=150, expected_groups=["a", "b"],
                expected_end_frame=210)
    if black:
        assert result["retry_preview"] == args and "smart_track" not in result
    else:
        assert result["smart_track"] == dict(args, expected_preview="bound")
    editor.change.assert_called_once_with(editor.st, 42, "shot", "a", "end", 210, 150,
                                          expected_doc=editor.doc)


@pytest.mark.parametrize("when", ["verification", "capture"])
def test_report_moved_edge_even_when_preview_fails(editor, when):
    failure = gui.StudioError("failed")
    if when == "verification":
        editor.verify.side_effect = failure
    else:
        editor.track.side_effect = failure
    result, image = handoff.prepare(*editor.args, editor.token, True)
    assert result["backup"] == "backup" and "Do not trim again" in result["warning"]
    assert image is None and "smart_track" not in result
    if when == "verification":
        assert result["status"] == "unconfirmed" and "restore_range" not in result
        editor.track.assert_not_called()
    else:
        assert result["status"] == "prepared" and "restore_range" in result
    editor.change.assert_called_once()


def test_handoff_preserves_title_and_sound_rows():
    summary = example()
    summary["tracks"].extend([
        dict(id="t", type=3, clips=[dict(type="TextClip", clip_id="caption")]),
        dict(id="a", type=2, clips=[dict(type="AudioClip", clip_id="voice", audio=dict(extracted=False))]),
    ])
    original = deepcopy(summary)
    assert handoff.plan(summary, "shot", "a", 150, 30)[2]["end_frame"] == 210
    assert summary == original
    summary["tracks"][2]["clips"][0]["clip_id"] = "caption"
    with pytest.raises(gui.StudioError, match="unique"):
        handoff.plan(summary, "shot", "a", 150, 30)
