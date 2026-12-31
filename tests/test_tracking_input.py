from copy import deepcopy
import math
from unittest.mock import Mock

import pytest

from dji360 import gui, tracking_input as inp, tracking_key, tracking_view


def scene():
    def key(i):
        return dict(p=round(i*1e6/30), v=[0., math.radians(i+.2), 0., 60., .8], e=3)

    clip = dict(clip_id="c", type="PanoramaVideo", timeline=[0., .3], source_in=0., view_mode="free view",
                keyframes=[dict(t=.167)], speed=1., keyframe_groups=[
                    dict(id="g", type=2, source_in=0., source_out=.066667, samples=3, active_samples=2)])
    nodes = [
        dict(id="c", __type__="PanoramaVideo", freedom_kfs_id="ch", freedom_view_id="pose"),
        dict(id="ch", __type__="PanoramaViewKeyframes", parent_id="c", group_refs=[{"g": "g"}],
             keyframes=[key(5)]),
        dict(id="pose", __type__="PanoramaViewData", parent_id="c", view_param=key(0)["v"]),
        dict(id="g", __type__="PanoramaKeyframeGroup", parent_id="ch", type=2,
             keyframes=[key(i) for i in range(3)]),
        dict(id="audio", __type__="AudioClip", gain=.713),
        dict(id="tx", __type__="TransformFilter", scale_x=1., scale_y=1.),
    ]
    return dict(data=dict(nodes=nodes)), dict(tracks=[dict(type=1, id="video", clips=[clip])])


@pytest.mark.parametrize("setting,goal,targets", [
    ("yaw", 1.2, []), ("yaw", 2.7, [2.7]), ("pitch", -3.2, [10.8, -3.2]),
    ("roll", 167.3, [90.3, 167.3]), ("fov", 120.5, [90.5, 120.5]),
    ("distortion", .47, [.47]),
])
def test_plans_report_both_edits_and_repeated_values(setting, goal, targets):
    entry = inp.Entry(*scene(), "c", "g", 1, 30, setting, goal)
    assert entry.details()["targets"] == targets
    assert entry.details()["edits"] == len(targets)


@pytest.mark.parametrize("field,axis,goal,hidden", [
    ("yaw", 1, 179.5, math.radians(3)), ("pitch", 0, -3.2, math.radians(82)),
    ("pitch", 0, 87.6, math.radians(4)), ("fov", 3, 20.1, 59.),
    ("distortion", 4, .9, .99),
])
def test_hidden_sample_would_exceed_a_limit_even_on_first_save(field, axis, goal, hidden):
    doc, summary = scene()
    doc["data"]["nodes"][3]["keyframes"][2]["v"][axis] = hidden
    with pytest.raises(gui.StudioError, match="cross a limit"):
        inp.Entry(doc, summary, "c", "g", 1, 30, field, goal)


@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize("change", ["yaw", "hidden", "timing", "easing", "pitch", "manual", "audio", "ratio", "path"])
def test_verify_every_raw_sample_and_every_untouched_node(manual, change):
    doc, summary = scene()
    entry = inp.Entry(doc, summary, "c", None if manual else "g", 5 if manual else 1, 30, "yaw", 4.7)
    saved = deepcopy(doc)
    nodes = saved["data"]["nodes"]
    keys = nodes[1 if manual else 3]["keyframes"]
    for k in keys:
        k["v"][1] += math.radians(-.5 if manual else 3.5)
    assert entry.check_saved(saved)
    path = nodes[3]["keyframes"]
    if change == "yaw":
        for key in keys:
            key["v"][1] += .001
    if change == "hidden":
        path[2]["v"][1] -= .2
    if change == "timing":
        keys[0]["p"] += 1
    if change == "easing":
        keys[0]["e"] = 1
    if change == "pitch":
        keys[0]["v"][0] += 1e-8
    if change == "manual":
        nodes[1]["keyframes"][0]["v"][1] += .1
    if change == "audio":
        nodes[4]["gain"] += .001
    if change == "ratio":
        nodes[5]["scale_x"] = .9
    if change == "path":
        path[0]["v"][1] += .001
    try:
        assert not entry.check_saved(saved)
    except gui.StudioError as exc:
        assert "uniformly" in str(exc)


@pytest.mark.parametrize("mode", ["read", "remove", "add", "drag"])
def test_no_popup_during_gap_actions(mode):
    with pytest.raises(ValueError, match="numeric field"):
        tracking_key.change(None, 1, "c", 1, mode, via="input")


@pytest.mark.parametrize("setting", ["asteroid", "zoom_plus", None, "invalid"])
def test_no_popup_for_non_numeric_controls(setting):
    with pytest.raises(ValueError, match="numeric tracking field"):
        tracking_view.change(None, 1, "c", "g", 1, setting, via="input")


@pytest.mark.parametrize("case", ["selection", "frame", "playing", "window", "doc", "controls", "layout", "ok"])
def test_recheck_before_entering_popup(monkeypatch, case):
    doc, summary = scene()
    entry = inp.Entry(doc, summary, "c", "g", 1, 30, "yaw", 5.2)
    st, player = Mock(), Mock(pid=1)
    player.frame.return_value = 0 if case == "frame" else 1
    player.running.return_value = case == "playing"
    if case == "window":
        player.check.side_effect = gui.StudioError("window")
    st.player.return_value = ((0, 1, 10, 10+int(case == "layout")), None)
    monkeypatch.setattr(inp.framing, "switches", Mock(side_effect=[{}, {"new": 1} if case == "controls" else {}]))
    monkeypatch.setattr(inp.framing, "video_selection", lambda *_: ([], [] if case == "selection" else [0]))
    monkeypatch.setattr(inp.draft, "load", lambda _: (None, {} if case == "doc" else doc))
    send = Mock(return_value=1)
    monkeypatch.setattr(inp.view_input, "apply", send)
    if case == "ok":
        entry.apply(st, player, (50, 50), "backup", expected_box=(0, 1, 10, 10))
        send.assert_called_once()
    else:
        with pytest.raises(gui.StudioError, match="Backup"):
            entry.apply(st, player, (50, 50), "backup", expected_box=(0, 1, 10, 10))
        send.assert_not_called()


@pytest.mark.parametrize("ease,expected", [(1, .7), (3, .575)])
def test_fractional_numeric_entry_verifies_the_interpolated_value_and_full_path(ease, expected):
    doc, summary = scene()
    clip = summary["tracks"][0]["clips"][0]
    clip.update(source_out=.3, timeline=[0., .6], speed_type=1, speed=.5)
    clip["keyframe_groups"][0].update(source_out=.1, active_samples=3)
    nodes = doc["data"]["nodes"]
    nodes[0]["filters"] = [dict(k="SourceRangeFilter", v="rate")]
    nodes.append(dict(id="rate", parent_id="c", __type__="SourceRangeFilter",
                      source_range=[0, 300000], speed_type=1, speed=.5))
    for k in nodes[3]["keyframes"]:
        k["e"] = ease
    entry = inp.Entry(doc, summary, "c", "g", 1, 30, "yaw", 2.)
    assert entry.details()["previous_value"] == pytest.approx(expected)
    saved = deepcopy(doc)
    samples = saved["data"]["nodes"][3]["keyframes"]
    for k in samples:
        k["v"][1] += math.radians(2.-expected)
    assert entry.check_saved(saved)
    saved["data"]["nodes"][-1]["speed"] = .6
    assert not entry.check_saved(saved)
    saved["data"]["nodes"][-1]["speed"] = .5
    samples[2]["v"][1] += .2
    with pytest.raises(gui.StudioError, match="uniformly"):
        entry.check_saved(saved)


@pytest.mark.parametrize("shift,accepted", [(3.46, True), (3.54, True), (3.56, False), (3.35, False)])
def test_curve_entry_checks_the_live_angle_and_uniform_raw_shift(shift, accepted):
    from dji360.tracking_curve import Window

    doc, summary = scene()
    group = summary["tracks"][0]["clips"][0]["keyframe_groups"][0]
    window = Window(group, "jump", .04, .02, 0, 1)
    sample = dict(v=[0., math.radians(.8), 0., 60., .8])
    entry = inp.CurveEntry(doc, summary, "c", 1, window, sample, "yaw", 4.3)
    saved = deepcopy(doc)
    for k in saved["data"]["nodes"][3]["keyframes"]:
        k["v"][1] += math.radians(shift)
    result = dict(v=[0., math.radians(4.3), 0., 60., .8])
    assert entry.check_saved(saved, sample=result) is accepted
    assert not entry.check_saved(saved, sample=sample)
    assert not entry.check_saved(saved)
    saved["data"]["nodes"][4]["gain"] += .001
    assert not entry.check_saved(saved, sample=result)
    saved["data"]["nodes"][4]["gain"] -= .001
    saved["data"]["nodes"][3]["keyframes"][-1]["v"][1] += .2
    assert not entry.check_saved(saved, sample=result)


def test_curve_entry_reserves_half_a_display_step_before_dragging():
    from dji360.tracking_curve import Window

    doc, summary = scene()
    group = summary["tracks"][0]["clips"][0]["keyframe_groups"][0]
    window = Window(group, "jump", .04, .02, 0, 1)
    sample = dict(v=[0., math.radians(.8), 0., 60., .8])
    with pytest.raises(gui.StudioError, match="cross a limit"):
        inp.CurveEntry(doc, summary, "c", 1, window, sample, "yaw", 178.6)


@pytest.mark.parametrize("bad", [None, "display", "path", "other"])
def test_verify_intermediate_curve_entry_before_the_final_drag(monkeypatch, bad):
    from dji360 import tracking_curve

    doc, summary = scene()
    group = summary["tracks"][0]["clips"][0]["keyframe_groups"][0]
    window = tracking_curve.Window(group, "jump", .04, .02, 0, 1)
    sample = dict(v=[0., math.radians(.8), 0., 60., .8])
    entry = inp.CurveEntry(doc, summary, "c", 1, window, sample, "yaw", -4.2)
    assert entry.goals == [10.8, -4.2]
    saved = deepcopy(doc)
    for k in saved["data"]["nodes"][3]["keyframes"]:
        k["v"][1] += math.radians(9.9 if bad == "path" else 10)
    if bad == "other":
        saved["data"]["nodes"][5]["scale_y"] += .001
    shown = dict(v=[0., math.radians(10.7 if bad == "display" else 10.8), 0., 60., .8])
    monkeypatch.setattr(tracking_curve, "read_pose", lambda *args: shown)
    assert entry.verify_anchor(Mock(), saved, 10.8) == (bad is None)
    assert entry.intermediate == (saved if bad is None else None)
    assert not entry.check_saved(saved, sample=shown)


def test_absolute_input_preserves_native_title_and_audio():
    doc, summary = scene()
    summary["tracks"].extend([
        dict(id="t", type=3, clips=[dict(clip_id="title", type="TextClip")]),
        dict(id="a", type=2, clips=[dict(clip_id="audio", type="AudioClip", audio=dict(extracted=False))]),
    ])
    doc["data"]["nodes"].append(dict(id="title", __type__="TextClip", text="Hello"))
    entry = inp.Entry(doc, summary, "c", "g", 1, 30, "yaw", 2.7)
    saved = deepcopy(doc)
    for k in saved["data"]["nodes"][3]["keyframes"]:
        k["v"][1] += math.radians(1.5)
    assert entry.check_saved(saved)
    saved["data"]["nodes"][-1]["text"] = "Changed"
    assert not entry.check_saved(saved)


@pytest.mark.parametrize("change", ["flag", "title", "gain", "hidden", "metadata", "pitch", "unexpected_flag"])
def test_layered_fov_guard_only_allows_a_native_lens_flag(change):
    doc, _ = scene()
    doc["data"]["nodes"].append(dict(id="text", __type__="TextClip", text="Hello"))
    axes = ("pitch",) if change == "pitch" else ("fov",)
    saved = deepcopy(doc)
    nodes = saved["data"]["nodes"]
    nodes[0]["metadata_id"] = "md"
    nodes.append(dict(__type__="Metadata", id="md", parent_id="c", entries={"clip.fovChanged": "1"}))
    for k in nodes[3]["keyframes"]:
        k["v"][0 if change == "pitch" else 3] += 1
    if change == "title":
        nodes[-2]["text"] = "Other"
    if change == "gain":
        nodes[4]["gain"] = .9
    if change == "hidden":
        nodes[3]["keyframes"][-1]["p"] += 1
    if change == "metadata":
        nodes[-1]["entries"]["other"] = "1"
    if change == "unexpected_flag":
        nodes[-1]["entries"]["clip.fovChanged"] = "0"
    before = tracking_view.layer_snapshot(doc, "c", "g", axes)
    after = tracking_view.layer_snapshot(saved, "c", "g", axes)
    assert tracking_view.layers_match(before, after, axes) == (change == "flag")
