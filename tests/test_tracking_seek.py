"""Smart Tracking sample navigation, including skipped frames and refreshed graph positions."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import gui, tracking_seek as seek
from tests.test_tracking_curve import scene
from tests.test_tracking_time import fixture


@pytest.mark.parametrize("rate,gid,index,frame", [
    (1, "b", 0, 210), (1, "a", 119, 209), (2, "a", 60, 120),
    (.5, "b", 60, 450), (1.25, "b", 5, 190), (1.5, "a", 27, 108),
])
def test_constant_seek_round_trip_in_an_offset_clip(rate, gid, index, frame):
    doc, clip, summary, paths = fixture(rate)
    assert seek.constant_frame(doc, summary, clip, paths, gid, index, 30) == frame


@pytest.mark.parametrize("rate,index", [(2, 1), (1.5, 11), (4, 119), (1.25, 16)])
def test_refuse_a_sample_that_falls_between_presentation_frames(rate, index):
    doc, clip, summary, paths = fixture(rate)
    with pytest.raises(gui.StudioError, match="between timeline"):
        seek.constant_frame(doc, summary, clip, paths, "a", index, 30)


@pytest.mark.parametrize("index", [-1, 120, 1.0, False, None])
def test_index_is_zero_based_and_never_uses_negative_indexing(index):
    clip, paths = scene()
    with pytest.raises(ValueError):
        seek.sample_time(clip, paths, "a", index)


def test_handles_keep_original_indices_and_exclude_inactive_keys():
    clip, paths = scene()
    clip["keyframe_groups"][0].update(source_in=17, source_out=19, active_samples=60)
    assert seek.sample_time(clip, paths, "a", 30) == 17000000
    for gid, index in [("a", 29), ("a", 90), ("wrong", 30)]:
        with pytest.raises(gui.StudioError):
            seek.sample_time(clip, paths, gid, index)


def setup_editor(monkeypatch, curve=False):
    doc, clip, summary, paths = fixture(2)
    if curve:
        clip, paths = scene()
        summary["tracks"][0]["clips"] = [clip]
        doc["data"]["nodes"][1].update(speed_type=3, curve_type=5,
            curve_speeds=[dict(position=16000000), dict(position=24000000)])
    player = Mock(scale=1, fps=30)
    player.running.return_value = False
    frame = [90]
    player.frame.side_effect = lambda: frame[0]
    player.move.side_effect = lambda f: frame.__setitem__(0, f)
    monkeypatch.setattr(seek, "Player", lambda *args: player)
    monkeypatch.setattr(seek.framing, "video_selection", Mock(return_value=(None, [0])))
    monkeypatch.setattr(seek.draft, "load", Mock(return_value=(None, doc)))
    monkeypatch.setattr(seek.draft, "summarize", lambda d: summary)
    monkeypatch.setattr(seek.native, "tracking_channels", Mock())
    monkeypatch.setattr(seek.native, "originals", Mock(return_value=paths))
    monkeypatch.setattr(seek.tracking_view, "change", Mock(return_value={"status": "verified"}))
    return player, frame, doc


@pytest.mark.parametrize("case", ["ok", "playing", "moved", "other_clip", "draft", "missed", "skipped"])
def test_verify_stale_context_and_never_retry_a_seek(monkeypatch, case):
    player, frame, doc = setup_editor(monkeypatch)
    if case == "playing":
        player.running.return_value = True
    if case == "moved":
        frame[0] = 91
    if case == "other_clip":
        seek.framing.video_selection.return_value = None, []
    if case == "draft":
        seek.draft.load.side_effect = [(None, doc)]*2+[(None, {"other": True})]
    if case == "missed":
        player.move.side_effect = None
    if case == "ok":
        result = seek.seek(None, 1, "osv", "b", 60, 90)
        assert result["sample_index"] == 60 and result["exact_sample"]
        assert result["source_time_us"] == 22000000 and frame == [180]
    else:
        with pytest.raises(gui.StudioError):
            seek.seek(None, 1, "osv", "b", 61 if case == "skipped" else 60, 90)
    assert player.move.call_count == int(case in ("ok", "missed"))


@pytest.mark.parametrize("case", ["ok", "edge", "wrong_cursor", "stale", "end", "missed", "window", "saved"])
def test_curve_seek_requires_a_fresh_inside_path_cursor(monkeypatch, case):
    player, frame, doc = setup_editor(monkeypatch, True)

    def graph(*args, before_seek):
        before_seek()
        assert args[3:] == ("seek", None, 6., None)
        frame[0] = 290
        return dict(previous_frame=89 if case == "stale" else 90, frame=290, at_clip_end=case == "end",
                    cursor=dict(source_seconds=5 if case == "wrong_cursor" else 6, pixel_tolerance_seconds=.03125))
    monkeypatch.setattr(seek.speed_graph, "change", Mock(side_effect=graph))

    def refresh(*args):
        if case == "saved":
            changed = deepcopy(doc)
            changed["extra"] = True
            seek.draft.load.return_value = None, changed
        return dict(status="verified", frame=290, sample_index=None, source_cursor=dict(
            seconds=6.2 if case == "missed" else 6.03, margin_seconds=.166,
            sample_window=[61, 70] if case == "window" else [55, 67]))
    seek.tracking_view.change.side_effect = refresh
    if case == "ok":
        result = seek.seek(None, 1, "osv", "b", 60, 90)
        assert not result["exact_sample"] and result["sample_index"] is None
        assert result["requested_sample_index"] == 60 and result["requested_source_time_us"] == 22000000
        assert result["frame"] == 290 and result["previous_frame"] == 90
    else:
        with pytest.raises(gui.StudioError):
            seek.seek(None, 1, "osv", "b", 0 if case == "edge" else 60, 90)
    assert seek.speed_graph.change.call_count == int(case != "edge")
    player.move.assert_not_called()


@pytest.mark.parametrize("start,stop,source,active,visible", [
    (0, 400, [0, 400], [0, 3], [0, 3]),
    (100, 300, [0, 400], [1, 2], [1, 2]),
    (100, 300, [200, 400], [1, 2], [2, 2]),
    (0, 300, [0, 200], [0, 2], [0, 1]),
    (0, 200, [200, 400], [0, 1], None),
    (100, 200, [0, 100], [1, 1], None),
    (1, 100, [0, 400], None, None),
])
def test_recorded_indices_do_not_restart_at_a_handle_or_a_split(start, stop, source, active, visible):
    frames = [{}, {"p": 100}, {"p": 200}, {"p": 300}]
    assert seek.draft.tracking_indices(frames, start, stop, source) == {
        "active_indices": active, "visible_indices": visible}


@pytest.mark.parametrize("positions", [[0, 0], [1, 3, 2], [1, None], [True, 1]])
def test_never_suggest_indices_for_ambiguous_tracking_times(positions):
    with pytest.raises(ValueError):
        seek.draft.tracking_indices([{"p": p} for p in positions], 0, 400, [0, 400])


@pytest.mark.parametrize("linked", [False, True])
def test_sample_seek_over_two_audio_layers_checks_the_lower_row(monkeypatch, linked):
    player, frame, doc = setup_editor(monkeypatch)
    summary = seek.draft.summarize(doc)
    for i in range(2):
        clip = dict(type="AudioClip", clip_id=f"audio-{i}", audio={"extracted": linked and i == 1})
        summary["tracks"].append(dict(id=f"track-{i}", type=2, clips=[clip]))
    if linked:
        with pytest.raises(gui.StudioError, match="independent"):
            seek.seek(None, 1, "osv", "b", 60, 90)
        player.move.assert_not_called()
    else:
        result = seek.seek(None, 1, "osv", "b", 60, 90)
        assert result["sample_index"] == 60 and result["exact_sample"]
        assert frame == [180]


@pytest.mark.parametrize("selected", [["osv"], ["osv", "caption"], ["music"], []])
def test_layered_seek_requires_only_the_osv(monkeypatch, selected):
    from dji360 import title_range

    player, frame, doc = setup_editor(monkeypatch)
    summary = seek.draft.summarize(doc)
    summary["tracks"].extend([
        dict(id="t", type=3, clips=[dict(clip_id="caption", type="TextClip")]),
        dict(id="a", type=2, clips=[dict(clip_id="music", type="AudioClip", audio=dict(extracted=False))]),
    ])
    locate = Mock(return_value=(None, None, None, selected, [], None))
    monkeypatch.setattr(title_range, "locate", locate)
    if selected == ["osv"]:
        result = seek.seek(None, 1, "osv", "b", 60, 90)
        assert result["sample_index"] == 60 and frame == [180]
        assert locate.call_count >= 3
    else:
        with pytest.raises(gui.StudioError):
            seek.seek(None, 1, "osv", "b", 60, 90)
        player.move.assert_not_called()


def test_extra_end_pose_is_retained_but_not_seekable():
    doc, clip, summary, paths = fixture(1)
    group = clip["keyframe_groups"][1]
    group["samples"] += 1
    keys = paths["b"]["keyframes"]
    keys.append(dict(keys[-1], p=23999967))
    assert seek.constant_frame(doc, summary, clip, paths, "b", 119, 30) == 329
    with pytest.raises(gui.StudioError, match="active"):
        seek.constant_frame(doc, summary, clip, paths, "b", 120, 30)
    assert len(keys) == 121
    keys[-1]["p"] = 23998000
    with pytest.raises(gui.StudioError, match="one saved sample"):
        seek.constant_frame(doc, summary, clip, paths, "b", 119, 30)
