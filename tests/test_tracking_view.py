from copy import deepcopy
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dji360 import gui, player_drag, tracking_view as view


def sample(i):
    return {"p": 1000000+100000*i, "e": 3, "v": [0.002*i, 0.1*i, 0, 60., .75]}


def fixture():
    groups = [{"type": 2, "id": gid, "source_in": a, "source_out": a+.3,
               "active_samples": 3, "samples": 3, "first": {"yaw": 17.2, "t": 0.3}, "last": {}}
              for gid, a in [("early", 1.), ("late", 1.3)]]
    clip = {"clip_id": "osv", "type": "PanoramaVideo", "view_mode": "free view", "speed": 1,
            "timeline": [3., 3.6], "source_in": 1., "keyframes": [], "keyframe_groups": groups}
    before = {"tracks": [{"type": 1, "id": "shot", "clips": [
        {"type": "VideoClip", "clip_id": "flat", "timeline": [0, 3]}, clip]},
        {"type": 2, "id": "wav", "clips": [{"type": "AudioClip", "clip_id": "music",
                                             "audio": {"extracted": False}, "timeline": [0, 4]}]}]}
    nodes = {k: {"id": k, "keyframes": [sample(i) for i in indices]}
             for k, indices in [("early", range(3)), ("late", range(3, 6))]}
    return before, nodes


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_identify_the_exact_tracking_sample_at_a_shared_boundary(mode):
    before, nodes = fixture()
    before["tracks"][0]["clips"][1]["view_mode"] = mode
    idx, _, group, pos = view.target(before, nodes, "osv", "late", 33, 10)
    assert (idx, group["id"], pos) == (1, "late", 0)
    assert view.target(before, nodes, "osv", "early", 32, 10)[3] == 2
    for gid, f in [("early", 33), ("late", 32), ("late", 36), ("missing", 30)]:
        with pytest.raises(gui.StudioError):
            view.target(before, nodes, "osv", gid, f, 10)
    nodes["late"]["keyframes"][1]["p"] = 1300000
    with pytest.raises(gui.StudioError):
        view.target(before, nodes, "osv", "late", 33, 10)


def test_field_steps_use_the_displayed_pose():
    key = sample(3)
    assert view.field_plan(key, "yaw", 19.2) == (2, ("yaw",))
    assert view.field_plan(key, "distortion", .65) == (-10, ("distortion",))
    assert view.field_plan(key, "zoom_minus", None) == (None, ("fov", "distortion"))
    for control, value in [("pitch", 120), ("yaw", 17.27), ("zoom_plus", 1), (None, 1)]:
        with pytest.raises(ValueError):
            view.field_plan(key, control, value)


def test_full_path_and_neighbors_must_be_preserved():
    before, old = fixture()
    after, new = deepcopy(before), deepcopy(old)
    for k in new["late"]["keyframes"]:
        k["v"][1] += math.radians(3)
    after["tracks"][0]["clips"][1]["keyframe_groups"][1]["first"]["yaw"] = 20.2
    assert view.verified(before, after, 1, "late", old, new, ("yaw",))["yaw"] == pytest.approx(3)
    assert not view.verified(before, after, 1, "late", old, new, ("pitch",))
    for group, field in [("early", "v"), ("late", "p"), ("late", "v"), ("late", "e")]:
        bad = deepcopy(new)
        k = bad[group]["keyframes"][1]
        if field == "v":
            k["v"][1] += .004
        else:
            k[field] += 1
        assert not view.verified(before, after, 1, "late", old, bad, ("yaw",))
    bad = deepcopy(after)
    bad["tracks"][0]["clips"][1]["keyframe_groups"][1]["first"]["t"] += .1
    assert not view.verified(before, bad, 1, "late", old, new, ("yaw",))
    after["tracks"][1]["clips"][0]["timeline"] = [0, 3.9]
    assert not view.verified(before, after, 1, "late", old, new, ("yaw",))


def test_wraparound_and_invalid_samples():
    assert view.delta(179, -178, "yaw") == 3
    assert view.delta(-179, 178, "roll") == -3
    with pytest.raises(gui.StudioError):
        view.pose({"v": [1., 2., float("nan"), 60, .75]})
    with pytest.raises(gui.StudioError):
        view.pose({"v": []})


@pytest.mark.parametrize("steps,current,first", [(2, 0, 8), (-1, 0, -8), (2, 177, -8), (-1, -178, 8)])
def test_short_scrub_finishes_at_the_requested_value_before_release(monkeypatch, steps, current, first):
    st = Mock()
    st.shot.return_value = SimpleNamespace(size=(1200, 800))
    drag = Mock()
    monkeypatch.setattr(view.ui, "_drag", drag)
    monkeypatch.setattr(view.time, "sleep", lambda _: None)
    view.scrub(st, (310, 420), (310+steps, 420), "yaw", current)
    assert drag.call_count == 1
    assert drag.call_args.args[-1] == (310+first, 420)
    assert list(drag.call_args.kwargs["refine_x"](310+first)) == [310+steps]


def test_tracking_group_is_never_translated_as_a_whole_video():
    with pytest.raises(ValueError):
        player_drag.change(None, 1, "osv", "translate", 45, 50, 20, "late")
    with pytest.raises(ValueError):
        player_drag.points((90, 90, 1000, 600), (100, 100, 900, 500), 500, 0)


@pytest.mark.parametrize("invalid", [None, [], [False, 1, 0, 60., .5], [0, "0", 0, 60., .5]])
def test_invalid_sample_away_from_playhead_blocks_edit(invalid):
    before, nodes = fixture()
    nodes["late"]["keyframes"][-1]["v"] = invalid
    with pytest.raises(gui.StudioError):
        view.target(before, nodes, "osv", "late", 33, 10)


def test_wrong_group_mapping_and_sample_count_are_refused():
    before, nodes = fixture()
    with pytest.raises(gui.StudioError):
        view.target(before, {"late": nodes["late"], "other": nodes["early"]}, "osv", "late", 33, 10)
    nodes["late"]["keyframes"].pop()
    with pytest.raises(gui.StudioError):
        view.target(before, nodes, "osv", "late", 33, 10)


def test_drag_must_follow_the_requested_direction():
    shifts = {"yaw": 13.6, "pitch": -5.6}
    assert view.direction(shifts, 60, -20)
    assert view.direction({"yaw": 0, "pitch": -.62}, 0, -4)
    assert not view.direction(shifts, 60, 20)
    assert not view.direction(shifts, -4, 0)
    assert not view.direction({"yaw": 0, "pitch": -.62}, 4, -4)


def test_preview_stale_playhead_and_short_drag_never_touch_selection(monkeypatch):
    before, nodes = fixture()
    clip = before["tracks"][0]["clips"][1]
    clip["keyframe_groups"][0]["last"] = {}
    player, st = Mock(fps=10, scale=1), Mock()
    player.frame.return_value = 33
    player.running.return_value = False
    monkeypatch.setattr(view, "Player", lambda *args: player)
    monkeypatch.setattr(view.draft, "load", lambda pid: (None, before))
    monkeypatch.setattr(view.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(view.native, "originals", lambda *_: nodes)
    select = Mock()
    monkeypatch.setattr(view.framing, "select_ids", select)
    result = view.change(st, 1, "osv", "late", 33, "yaw", 19.2, preview=True)
    assert result["status"] == "preview" and result["view"]["yaw"] == 17.2
    for distance in [0, 1, -2, 3]:
        with pytest.raises(ValueError, match="four pixels"):
            view.change(st, 1, "osv", "late", 33, drag=(0, distance))
    player.frame.return_value = 34
    with pytest.raises(gui.StudioError):
        view.change(st, 1, "osv", "late", 33, "yaw", 19.2)
    select.assert_not_called()
    assert not st.mock_calls


@pytest.mark.parametrize("name,pitch,fov,distortion", [
    ("wide", 0, 60, .600000024),
    ("ultra_wide", 0, 78, .5),
    ("asteroid", -90.0000025, 138, 1),
    ("spherical_correction", 0, 80, .199999988),
])
def test_presets_verify_three_channels_with_studio_precision(name, pitch, fov, distortion):
    key = sample(1)
    assert view.field_plan(key, name, None) == (None, ("pitch", "fov", "distortion"))
    with pytest.raises(ValueError):
        view.field_plan(key, name, fov)
    key["v"] = [math.radians(pitch), .05, 0, fov, distortion]
    assert view.preset_matches(key, name)
    for i in [0, 3, 4]:
        bad = deepcopy(key)
        bad["v"][i] += .005
        assert not view.preset_matches(bad, name)


@pytest.mark.parametrize("hit,changed,clicks", [(2, False, 2), (0, True, 1), (0, False, 4)])
def test_retry_presets_only_while_unconfirmed(monkeypatch, hit, changed, clicks):
    st, guard = Mock(), Mock()
    monkeypatch.setattr(view.time, "sleep", lambda _: None)
    icon = st.shot.return_value.crop.return_value.convert.return_value
    icon.getcolors.side_effect = [[(10, (255, 0, 0) if i == hit else (225, 225, 225))] for i in range(1, 5)]
    view.select_preset(st, (110, 150), guard, lambda: changed)
    assert st._send.call_count == clicks and guard.call_count == clicks-1


def test_stale_selection_prevents_second_click(monkeypatch):
    st = Mock()
    monkeypatch.setattr(view.time, "sleep", lambda _: None)
    st.shot.return_value.crop.return_value.convert.return_value.getcolors.return_value = []
    with pytest.raises(view.gui.StudioError):
        view.select_preset(st, (150, 150), Mock(side_effect=view.gui.StudioError("stale")), lambda: False)
    st._send.assert_called_once()


def test_trimmed_group_preserves_motion_in_inactive_samples():
    before, old = fixture()
    group = before["tracks"][0]["clips"][1]["keyframe_groups"][0]
    group.update(source_out=1.2, active_samples=2, first={"t": 0, "yaw": 0}, last={"t": .2, "yaw": 11.46},
                 active_first={"t": 0, "yaw": 0}, active_last={"t": .1, "yaw": 5.73})
    old["early"]["source_end"] = 1200000
    assert view.target(before, old, "osv", "early", 31, 10)[3] == 1
    with pytest.raises(gui.StudioError):
        view.target(before, old, "osv", "early", 32, 10)
    after, new = deepcopy(before), deepcopy(old)
    for endpoint in ("first", "last", "active_first", "active_last"):
        after["tracks"][0]["clips"][1]["keyframe_groups"][0][endpoint]["yaw"] += 2
    for sample_key in new["early"]["keyframes"][:2]:
        sample_key["v"][1] += math.radians(2)
    assert not view.verified(before, after, 1, "early", old, new, ("yaw",))
    new["early"]["keyframes"][2]["v"][1] += math.radians(2)
    assert view.verified(before, after, 1, "early", old, new, ("yaw",))["yaw"] == pytest.approx(2)
    new["early"]["source_end"] += 1
    assert not view.verified(before, after, 1, "early", old, new, ("yaw",))


def test_reframe_with_a_manual_key_in_a_gap_only():
    before, nodes = fixture()
    clip = before["tracks"][0]["clips"][1]
    clip["keyframe_groups"][0].update(source_out=1.2, active_samples=2)
    clip["keyframes"] = [{"t": .2}]
    assert view.target(before, nodes, "osv", "late", 34, 10)[3] == 1
    clip["keyframes"] = [{"t": .3}]
    with pytest.raises(gui.StudioError, match="Manual keys"):
        view.target(before, nodes, "osv", "late", 34, 10)


@pytest.mark.parametrize("problem", [None, "curve", "movement", "missing", "no_group", "duplicate"])
def test_layered_player_drag_routes_only_constant_tracking_groups(monkeypatch, problem):
    before, _ = fixture()
    title = dict(clip_id="caption", type="TextClip", timeline=[3., 3.3])
    before["tracks"].append(dict(id="text", type=3, clips=[title]))
    assert view.visible_title(before, 30, 10)
    assert not view.visible_title(before, 33, 10)
    shot = before["tracks"][0]["clips"][1]
    if problem == "curve":
        shot["speed_type"] = 3
    if problem == "movement":
        shot["keyframe_groups"][0]["type"] = 1
    if problem == "duplicate":
        title["clip_id"] = "osv"
    gid = "missing" if problem == "missing" else "late"
    change = Mock()
    monkeypatch.setattr(view, "change", change)
    monkeypatch.setattr(player_drag, "Player", Mock())
    monkeypatch.setattr(player_drag.draft, "load", Mock(return_value=(None, {})))
    monkeypatch.setattr(player_drag.draft, "summarize", Mock(return_value=before))
    if problem == "no_group":
        with pytest.raises(gui.StudioError):
            view.layered_path(before, "osv", None)
    elif problem:
        with pytest.raises(gui.StudioError):
            player_drag.change(None, 1, "osv", "reframe", 33, 7, -4, gid)
        change.assert_not_called()
    else:
        player_drag.change(None, 1, "osv", "reframe", 33, 7, -4, gid)
        change.assert_called_once_with(None, 1, "osv", gid, 33, drag=(7, -4))
