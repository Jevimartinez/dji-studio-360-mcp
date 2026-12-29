from unittest.mock import Mock

import pytest

from dji360 import gui, tracking_curve as curve
from tests.test_tracking_time import fixture


def scene():
    _, clip, _, paths = fixture()
    clip.pop("speed")
    clip.update(speed_type=3, curve_type=5, timeline=[3., 12.233],
                curve_speeds=[dict(t=t, rate=v) for t, v in [(0, .5), (1.6, .5), (4, 4), (6.4, .5), (8, .5)]])
    return clip, paths


def cursor(t):
    return dict(source_seconds=t, pixel_tolerance_seconds=.03125)


@pytest.mark.parametrize("time,group", [(0, "a"), (1, "a"), (3, "a"), (5.03125, "b"), (7.5, "b")])
def test_use_native_cursor_relative_to_source_in_not_timeline_time(time, group):
    clip, paths = scene()
    window = curve.identify(clip, group, paths, 30, cursor(time))
    assert window.details()["sample_index"] is None
    assert window.details()["source_range"] == ([16, 20] if group == "a" else [20, 24])
    assert window.radius > .03125+4/30
    assert window.first <= (time % 4)*30 <= window.last


@pytest.mark.parametrize("time,group", [(1, "b"), (3.85, "a"), (4, "b"), (4.046875, "b"),
                                       (7.99, "b"), (8, "b"), (8.5, "b"), (5, "a")])
def test_reject_crossings_wrong_paths_and_extrapolation(time, group):
    clip, paths = scene()
    with pytest.raises(gui.StudioError):
        curve.identify(clip, group, paths, 30, cursor(time))


@pytest.mark.parametrize("bad", ["missing", "ambiguous", "duplicate", "timestamp", "moving_lens", "trim", "wrong_type"])
def test_verify_every_active_sample_and_path(bad):
    clip, paths = scene()
    obs = cursor(5)
    keys = paths["b"]["keyframes"]
    if bad == "missing":
        obs = None
    elif bad == "ambiguous":
        obs["pixel_tolerance_seconds"] = 1
    elif bad == "duplicate":
        clip["keyframe_groups"][0]["id"] = "b"
    elif bad == "timestamp":
        keys[35]["p"] += 500
    elif bad == "moving_lens":
        keys[94]["v"][3] += .2
    elif bad == "trim":
        clip["keyframe_groups"][1].update(source_in=21, active_samples=90)
    else:
        clip["keyframe_groups"][1]["type"] = 1
    with pytest.raises(gui.StudioError):
        curve.identify(clip, "b", paths, 30, obs)


@pytest.mark.parametrize("text,expected", [
    ("4.10", 4.1), ("−2.3°", -2.3), ("-0.50", -.5), ("+100,1", 100.1),
    ("4.12", None), ("120", None), ("-1.0x", None), ("10.0 5.0", None),
])
def test_degree_recognition(text, expected):
    assert curve.number(text) == expected


def test_reject_disagreement_and_ignore_misreadings_outside_recorded_angles():
    st = Mock()
    st.ocr.side_effect = [[(v, ())] for v in ("-1.50", "-7.50", "-1.50", "-7.5°")]
    assert curve.angle(st, None, (10, 10), "pitch", -8, -7) == -7.5
    st.ocr.side_effect = [[(v, ())] for v in ("-7.5°", "-7.6°")]
    with pytest.raises(gui.StudioError):
        curve.angle(st, None, (10, 10), "pitch", -8, -7)


@pytest.mark.parametrize("change", ["scale", "audio", "time", "pitch", "sibling", "speed", "yaw"])
def test_verify_every_node_outside_the_selected_axis(change):
    from copy import deepcopy
    from tests.test_tracking_input import scene as sample_scene

    doc, summary = sample_scene()
    group = summary["tracks"][0]["clips"][0]["keyframe_groups"][0]
    window = curve.Window(group, "jump", .04, .02, 0, 1)
    before = window.protected(doc, "c", ("yaw",))
    saved = deepcopy(doc)
    nodes = saved["data"]["nodes"]
    keys = nodes[3]["keyframes"]
    if change == "scale":
        nodes[5]["scale_x"] -= 1e-8
    elif change == "audio":
        nodes[4]["gain"] += .001
    elif change == "time":
        keys[1]["p"] += 1
    elif change == "pitch":
        keys[0]["v"][0] += 1e-8
    elif change == "sibling":
        nodes[1]["keyframes"][0]["v"][1] -= .1
    elif change == "speed":
        nodes.append(dict(id="s", __type__="SourceRangeFilter"))
    else:
        for key in keys:
            key["v"][1] += .1
    assert window.unchanged(before, saved, "c", ("yaw",)) == (change == "yaw")


@pytest.mark.parametrize("stale", ["frame", "draft", "selection", None])
def test_refresh_selection_after_undo_before_reading_cursor(monkeypatch, stale):
    clip, paths = scene()
    doc, _, summary, _ = fixture()
    speed = doc["data"]["nodes"][1]
    speed.update(speed_type=3, curve_type=5, curve_speeds=[{"position": 16000000}, {"position": 24000000}])
    summary["tracks"][0]["clips"] = [clip]
    player = Mock(scale=1, fps=30)
    player.running.return_value = False
    player.frame.return_value = 240
    selected, events = ["osv"], []

    def select(st, pid, ids, soundtrack):
        events.append(ids)
        selected[:] = ids
        if not ids and stale == "frame":
            player.frame.return_value = 241
        if not ids and stale == "selection":
            selected.append("osv")

    def graph(*args):
        events.append("speed")
        return {"frame": 240, "cursor": cursor(5.03)}

    monkeypatch.setattr(curve.draft, "load", lambda pid: (None, {} if stale == "draft" and events else doc))
    monkeypatch.setattr(curve.draft, "summarize", lambda doc: summary)
    monkeypatch.setattr(curve.native, "originals", lambda *args: paths)
    monkeypatch.setattr(curve.native, "tracking_channels", lambda *args: None)
    monkeypatch.setattr(curve.framing, "video_selection", lambda *args: (None, [0] if selected else []))
    monkeypatch.setattr(curve.framing, "select_ids", select)
    monkeypatch.setattr(curve.speed_graph, "change", graph)
    monkeypatch.setattr(curve.ui, "inspector", lambda st, pid, tab: events.append(tab))
    monkeypatch.setattr(curve.view, "panel_point", lambda *args: None)
    if stale:
        with pytest.raises(gui.StudioError):
            curve.locate(Mock(), player, doc, clip, "b", 240)
        assert events == [[]]
    else:
        window = curve.locate(Mock(), player, doc, clip, "b", 240)
        assert window.seconds == 5.03
        assert events == [[], ["osv"], "speed", "video"]


def test_tight_crop_can_confirm_a_negative_decimal_after_a_drag():
    st = Mock()
    st.ocr.side_effect = [[] for _ in range(8)] + [[("-4.20", ())], [("−4.2°", ())]]
    assert curve.angle(st, None, (10, 10), "pitch", -4.7, -3.7) == -4.2


@pytest.mark.parametrize("case", ["ok", "conflict", "caption_only", "two_words", "out_of_range"])
def test_negative_degree_needs_caption_context_but_never_reads_caption_as_value(case):
    st = Mock()
    x, y = 1815, 478
    results = iter(["-4.10", "-4.20"] if case == "conflict" else ["-4.10"]*4)

    def ocr(box, scale, *, image, words=False):
        if not words:
            return []
        assert box == (x-18, y-11, x+53, y+37)
        row = [("-4.00", (x-15, y+16, x+26, y+28))]
        if case != "caption_only":
            value = "-8.10" if case == "out_of_range" else next(results)
            row.append((value, (x-14, y-5, x+11, y+6)))
        if case == "two_words":
            row.append(("4", (x+15, y-5, x+22, y+6)))
        return row

    st.ocr.side_effect = ocr
    if case == "ok":
        assert curve.angle(st, None, (1644, 186), "pitch", -4.7, -3.7) == -4.1
    else:
        with pytest.raises(gui.StudioError):
            curve.angle(st, None, (1644, 186), "pitch", -4.7, -3.7)
