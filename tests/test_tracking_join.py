import math
from unittest.mock import Mock

import pytest

from dji360 import gui, tracking_join as join

BOX = (50, 20, 1284, 714)


def fixture(split=False):
    paths, groups = {}, []
    for name, start, yaw, pitch in (("a", 0, 2.64, -1.66), ("b", 3, .69, -.23)):
        groups.append(dict(type=2, id=name, samples=3, active_samples=3,
                           source_in=start/10, source_out=(start+3)/10))
        keys = [dict(p=i*100000, v=[math.radians(pitch), math.radians(yaw), 0, 60., 1.])
                for i in range(start, start+3)]
        paths[name] = dict(id=name, keyframes=keys)
    clip = dict(type="PanoramaVideo", view_mode="free view", clip_id="shot", file="same.osv",
                source_in=0., source_out=.6, timeline=[0, .6], keyframes=[], speed=1, keyframe_groups=groups)
    clips = [clip]
    if split:
        clips = [dict(clip, clip_id="left", timeline=[0, .3], source_out=.3, keyframe_groups=groups[:1]),
                 dict(clip, timeline=[.3, .6], source_in=.3, keyframe_groups=groups[1:])]
    return {"tracks": [{"type": 1, "clips": clips}]}, paths


def plan(summary, paths, frame=3, box=BOX, method="auto"):
    return join.plan(1, summary, paths, "shot", "b", frame, 10, box, method)


@pytest.mark.parametrize("split", [True, False])
def test_one_native_gesture_and_inspector_fallback(split):
    summary, paths = fixture(split)
    result = plan(summary, paths)
    assert result["before"] == pytest.approx({"yaw": -1.95, "pitch": 1.43})
    assert result["action"] == {"drag": (10, -6)}
    assert result["previous_clip"] == ("left" if split else "shot")
    assert result["review_next_boundary"] is None
    small = (0, 0, 800, 450)
    assert plan(summary, paths, box=small)["action"] == {"setting": "yaw", "value": 2.7}
    assert plan(summary, paths, method="inspector")["action"] == {"setting": "yaw", "value": 2.7}
    with pytest.raises(gui.StudioError):
        plan(summary, paths, box=small, method="player")


@pytest.mark.parametrize("field,value", [("file", "other.osv"), ("speed", 2), ("source_out", .2),
                                          ("timeline", [0, .2]), ("transition_out", {"time": .2})])
def test_discontinuous_cuts_are_refused(field, value):
    summary, paths = fixture(True)
    summary["tracks"][0]["clips"][0][field] = value
    with pytest.raises(gui.StudioError):
        plan(summary, paths)


@pytest.mark.parametrize("channel,value", [(0, 1.), (1, .6), (2, .2), (3, 70), (4, .75)])
def test_large_jumps_and_different_lens_or_roll_are_refused(channel, value):
    summary, paths = fixture()
    paths["a"]["keyframes"][-1]["v"][channel] = value
    with pytest.raises(gui.StudioError):
        plan(summary, paths)


def test_wrong_boundary_missing_sample_manual_keys_and_limits():
    summary, paths = fixture()
    with pytest.raises(gui.StudioError):
        plan(summary, paths, frame=4)
    paths["a"]["keyframes"][-1]["p"] = 100000
    with pytest.raises(gui.StudioError):
        plan(summary, paths)
    summary, paths = fixture()
    paths["b"]["keyframes"][-1]["v"][0] = math.radians(-89)
    with pytest.raises(gui.StudioError, match="pitch limit"):
        plan(summary, paths)
    summary, paths = fixture(True)
    summary["tracks"][0]["clips"][0]["keyframes"] = [{"t": 0.}]
    with pytest.raises(gui.StudioError, match="Manual keys"):
        plan(summary, paths)


def copied_paths(mode="direction lock", offset=0., turn=1.2):
    summary, paths = fixture(split=True)
    for clip in summary["tracks"][0]["clips"]:
        clip["view_mode"] = mode
        group, = clip["keyframe_groups"]
        group.update(samples=6, active_samples=6, source_in=0., source_out=.6)
        name = group["id"]
        keys = [dict(p=i*100000, v=[0., math.radians(i*turn+(offset if name == "b" else 0.)), 0., 60., 1.])
                for i in range(6)]
        paths[name].update(parent_id=name+"-keys", type=2, keyframes=keys)
    return summary, paths


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_split_preserves_original_camera_motion_instead_of_stopping_it(mode):
    summary, paths = copied_paths(mode)
    result = plan(summary, paths, method="inspector")
    assert result["before"]["yaw"] == pytest.approx(1.2)
    assert result["original_step"] == pytest.approx(result["before"])
    assert result["alignment_error"] == pytest.approx({"yaw": 0., "pitch": 0.})
    assert result["action"] is None
    summary, paths = copied_paths(mode, offset=2.)
    result = plan(summary, paths, method="inspector")
    assert result["before"]["yaw"] == pytest.approx(3.2)
    assert result["alignment_error"]["yaw"] == pytest.approx(2.)
    assert result["action"] == {"setting": "yaw", "value": 3.6}


@pytest.mark.parametrize("change", ["pose", "ease", "time", "owner", "trim"])
def test_do_not_assume_hidden_paths_match_without_full_evidence(change):
    summary, paths = copied_paths(offset=2.)
    incoming = paths["b"]
    first = incoming["keyframes"][0]
    if change == "pose":
        first["v"][1] += .001
    elif change == "ease":
        first["e"] = 3
    elif change == "time":
        first["p"] += 1
    elif change == "owner":
        incoming["parent_id"] = paths["a"]["parent_id"]
    else:
        incoming["source_start"] = 100000
    result = plan(summary, paths)
    assert "original_step" not in result
    assert result["alignment_error"] == pytest.approx(result["before"])


def test_cut_requires_a_shared_perspective():
    summary, paths = copied_paths()
    summary["tracks"][0]["clips"][0]["view_mode"] = "free view"
    with pytest.raises(gui.StudioError, match="continuous cut"):
        plan(summary, paths)


def test_locked_adjacent_ranges_without_split_use_visible_samples():
    summary, paths = fixture()
    summary["tracks"][0]["clips"][0]["view_mode"] = "direction lock"
    result = plan(summary, paths, method="inspector")
    assert "original_step" not in result
    assert result["action"] == {"setting": "yaw", "value": 2.7}


def test_verified_correction_can_restore_a_larger_natural_step(monkeypatch):
    summary, paths = copied_paths(offset=-1.)
    st = Mock()
    st.player.return_value = (BOX, None)
    player = Mock(scale=1, fps=10)
    player.running.return_value = False
    player.frame.return_value = 3
    monkeypatch.setattr(join, "Player", lambda *_: player)
    monkeypatch.setattr(join.draft, "load", lambda _: (None, summary))
    monkeypatch.setattr(join.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(join.native, "originals", lambda *_: paths)
    edit = Mock(return_value=dict(status="verified", delta={"yaw": 1.}, sample_delta={"yaw": 1.},
                                  backup="backup", joins=[], cut_joins=[]))
    monkeypatch.setattr(join.view, "change", edit)
    args = st, 1, "shot", "b", 3, "inspector"
    preview = join.change(*args)
    assert preview["before"]["yaw"] == pytest.approx(.2)
    result = join.change(*args, expected_revision=preview["expected_revision"], confirm=True)
    assert result["status"] == "verified"
    assert result["residual"]["yaw"] == pytest.approx(1.2)
    assert result["remaining_error"]["yaw"] == pytest.approx(0.)


def test_no_small_repeat_and_wraparound():
    summary, paths = fixture()
    for name, yaw in (("a", 179.99), ("b", -179.9)):
        for k in paths[name]["keyframes"]:
            k["v"][:2] = [0., math.radians(yaw)]
    result = plan(summary, paths)
    assert result["action"] is None and result["before"]["yaw"] == pytest.approx(.11)
    paths["b"]["keyframes"][0]["v"][1] = math.radians(-179.2)
    with pytest.raises(gui.StudioError, match="yaw wrap"):
        plan(summary, paths, method="inspector")


def test_revision_binds_layout_method_and_samples_outside_the_join():
    summary, paths = fixture()
    results = [plan(summary, paths), plan(summary, paths, box=(0, 0, 1234, 694)),
               plan(summary, paths, method="player")]
    paths["a"]["keyframes"][0]["v"][1] += .01
    results.append(plan(summary, paths))
    assert len({r["expected_revision"] for r in results}) == 4


def test_preview_stale_confirmation_and_saved_overshoot(monkeypatch):
    summary, paths = fixture()
    st = Mock()
    st.player.return_value = (BOX, None)
    player = Mock(scale=1, fps=10)
    player.running.return_value = False
    player.frame.return_value = 3
    monkeypatch.setattr(join, "Player", lambda *_: player)
    monkeypatch.setattr(join.draft, "load", lambda _: (None, summary))
    monkeypatch.setattr(join.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(join.native, "originals", lambda *_: paths)
    delta = {"yaw": 5., "pitch": -2.}
    edit = Mock(return_value=dict(status="verified", delta=delta, sample_delta=delta,
                                  backup="backup", joins=[], cut_joins=[]))
    monkeypatch.setattr(join.view, "change", edit)
    args = st, 1, "shot", "b", 3
    preview = join.change(*args)
    assert preview["status"] == "preview"
    with pytest.raises(gui.StudioError, match="expected_revision"):
        join.change(*args, expected_revision="stale", confirm=True)
    edit.assert_not_called()
    result = join.change(*args, expected_revision=preview["expected_revision"], confirm=True)
    assert result["status"] == "review" and result["backup"] == "backup"
    assert result["residual"]["yaw"] == pytest.approx(3.05)
    edit.assert_called_once_with(*args, drag=(10, -6), expected_state=(summary, paths, BOX))


def test_split_with_manual_keys_outside_the_tracking_interval():
    summary, paths = fixture(True)
    left, right = summary["tracks"][0]["clips"]
    left["keyframes"] = [{"t": -.1}, {"t": .6}]
    right["keyframes"] = [{"t": -.4}, {"t": .3}]
    assert plan(summary, paths)["action"] == {"drag": (10, -6)}
    right["keyframes"].insert(1, {"t": .1})
    with pytest.raises(gui.StudioError, match="Manual keys"):
        plan(summary, paths)


COMPACT = (97, 50, 965, 538)


@pytest.mark.parametrize("split", [True, False])
def test_compact_join_and_revision_bound_to_render_area(split):
    summary, paths = fixture(split)
    result = plan(summary, paths, box=COMPACT)
    assert result["action"] == {"drag": (6, -4)}
    assert plan(summary, paths)["expected_revision"] != result["expected_revision"]
    assert plan(summary, paths, box=COMPACT, method="inspector")["action"] == {"setting": "yaw", "value": 2.7}


@pytest.mark.parametrize("yaw,pitch,drag", [
    (1.95, -1.43, (-6, 4)), (-1.18, 2.22, (4, -6)), (2.78, 1.33, (-8, -4)),
    (-1.58, 0., (6, 0)), (0., .89, (0, -4)), (-1.98, -.89, (7, 2)),
])
def test_compact_drag_uses_measured_lengths_and_signs(yaw, pitch, drag):
    sample = fixture()[1]["b"]["keyframes"][0]
    for method in ("player", "auto"):
        assert join.gesture(sample, dict(yaw=yaw, pitch=pitch), COMPACT, method) == {"drag": drag}


def test_compact_drag_avoids_overshoot_and_prefers_more_precise_inspector():
    sample = fixture()[1]["b"]["keyframes"][0]
    for method in ("player", "auto"):
        assert join.gesture(sample, dict(yaw=.02, pitch=.105), COMPACT, method) is None
    jump = dict(yaw=-2., pitch=.01)
    assert join.gesture(sample, jump, COMPACT, "auto") == {"setting": "yaw", "value": 2.7}
    assert join.gesture(sample, jump, COMPACT, "player") == {"drag": (6, 0)}


@pytest.mark.parametrize("box,channel,value", [
    ((0, 0, 868, 489), 2, 0.), ((0, 0, 867, 488), 2, 0.),
    (COMPACT, 2, .01), (COMPACT, 3, 59.), (COMPACT, 4, .9), (COMPACT, 0, .1),
])
def test_compact_drag_requires_calibrated_view(box, channel, value):
    sample = fixture()[1]["b"]["keyframes"][0]
    sample["v"][channel] = value
    jump = dict(yaw=-1.95, pitch=1.43)
    assert join.gesture(sample, jump, box, "auto") == {"setting": "yaw", "value": 2.7}
    with pytest.raises(gui.StudioError, match="inspector"):
        join.gesture(sample, jump, box, "player")


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_compact_split_keeps_the_original_step(mode):
    summary, paths = copied_paths(mode, offset=-1.58, turn=1.58)
    preview = plan(summary, paths, box=COMPACT)
    assert preview["before"]["yaw"] == pytest.approx(0.)
    assert preview["original_step"]["yaw"] == pytest.approx(1.58)
    assert preview["action"] == {"drag": (6, 0)}
    assert plan(*copied_paths(mode, turn=1.58), box=COMPACT)["action"] is None


@pytest.mark.parametrize("split", [True, False])
def test_numeric_join_previews_absolute_pose_and_one_or_two_edits(split):
    summary, paths = fixture(split)
    result = plan(summary, paths, method="input")
    assert result["action"] == dict(setting="yaw", value=2.6, via="input")
    assert result["targets"] == [2.6] and result["edits"] == 1
    assert result["expected_revision"] != plan(summary, paths)["expected_revision"]
    for key in paths["b"]["keyframes"]:
        key["v"][1] = math.radians(2.6)
    result = plan(summary, paths, method="input")
    assert result["action"] == dict(setting="pitch", value=-1.7, via="input")
    assert result["targets"] == [10.3, -1.7] and result["edits"] == 2
    for key in paths["b"]["keyframes"]:
        key["v"][0] = math.radians(-1.7)
    result = plan(summary, paths, method="input")
    assert result["action"] is None and result["edits"] == 0 and result["targets"] == []


def test_numeric_join_preserves_original_fractional_motion_of_split_paths():
    summary, paths = copied_paths(offset=.29, turn=.4)
    result = plan(summary, paths, method="input")
    assert result["original_step"]["yaw"] == pytest.approx(.4)
    assert result["action"] == dict(setting="yaw", value=1.2, via="input")
    assert plan(summary, paths, method="inspector")["action"] is None


def test_numeric_join_skips_unsafe_axis_and_refuses_unsafe_intermediate():
    summary, paths = fixture()
    paths["b"]["keyframes"][2]["v"][1] = math.radians(179.)
    result = plan(summary, paths, method="input")
    assert result["action"]["setting"] == "pitch"
    paths["b"]["keyframes"][2]["v"][0] = math.radians(82.)
    with pytest.raises(gui.StudioError, match="path limit"):
        plan(summary, paths, method="input")


def test_numeric_join_ignores_rounding_that_would_make_the_step_larger():
    summary, paths = fixture()
    for name, yaw in (("a", 1.046), ("b", 1.043)):
        for key in paths[name]["keyframes"]:
            key["v"][:2] = [0., math.radians(yaw)]
    result = plan(summary, paths, method="input")
    assert result["action"] is None


def test_numeric_join_confirms_only_the_current_preview(monkeypatch):
    summary, paths = fixture()
    st = Mock()
    st.player.return_value = (BOX, None)
    player = Mock(scale=1, fps=10)
    player.running.return_value = False
    player.frame.return_value = 3
    monkeypatch.setattr(join, "Player", lambda *_: player)
    monkeypatch.setattr(join.draft, "load", lambda _: (None, summary))
    monkeypatch.setattr(join.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(join.native, "originals", lambda *_: paths)
    edit = Mock(return_value=dict(status="verified", delta={"yaw": 1.91}, sample_delta={"yaw": 1.91},
                                  backup="backup", joins=[], cut_joins=[]))
    monkeypatch.setattr(join.view, "change", edit)
    args = st, 1, "shot", "b", 3
    other = join.change(*args, method="inspector")
    with pytest.raises(gui.StudioError, match="expected_revision"):
        join.change(*args, method="input", expected_revision=other["expected_revision"], confirm=True)
    preview = join.change(*args, method="input")
    edit.assert_not_called()
    result = join.change(*args, method="input", expected_revision=preview["expected_revision"], confirm=True)
    assert result["status"] == "verified" and result["remaining_error"]["yaw"] == pytest.approx(-.04)
    edit.assert_called_once_with(*args, setting="yaw", value=2.6, via="input", expected_state=(summary, paths, BOX))


def test_numeric_join_uses_shortest_difference_across_yaw_wrap():
    summary, paths = fixture()
    for name, yaw in (("a", 179.85), ("b", -179.7)):
        for key in paths[name]["keyframes"]:
            key["v"][:2] = [0., math.radians(yaw)]
    result = plan(summary, paths, method="input")
    assert result["before"]["yaw"] == pytest.approx(.45)
    assert result["action"]["setting"] == "yaw"
    value = result["action"]["value"]
    assert abs(join.view.delta(179.85, value, "yaw")) <= .050001


def test_numeric_join_plans_below_player_drag_resolution():
    summary, paths = fixture()
    for name, yaw in (("a", 3.28), ("b", 3.12)):
        for key in paths[name]["keyframes"]:
            key["v"][:2] = [0., math.radians(yaw)]
    assert plan(summary, paths, method="inspector")["action"] is None
    assert plan(summary, paths, method="player")["action"] is None
    assert plan(summary, paths, method="input")["action"] == dict(setting="yaw", value=3.3, via="input")


MEDIUM = (51, 10, 1000, 544)


@pytest.mark.parametrize("split", [True, False])
def test_medium_join_predicts_remaining_error_and_binds_viewer(split):
    summary, paths = fixture(split)
    result = plan(summary, paths, box=MEDIUM)
    assert result["player_size"] == (949, 534)
    assert result["action"] == {"drag": (7, -4)}
    assert result["predicted_remaining_error"] == pytest.approx(dict(yaw=-.004, pitch=.215))
    assert result["expected_revision"] != plan(summary, paths, box=COMPACT)["expected_revision"]
    for box in ((51, 10, 1001, 544), (51, 10, 1000, 543)):
        fallback = plan(summary, paths, box=box)
        assert fallback["action"]["setting"] == "yaw"
        assert "predicted_remaining_error" not in fallback
        with pytest.raises(gui.StudioError, match="inspector"):
            plan(summary, paths, box=box, method="player")


@pytest.mark.parametrize("dx,dy,yaw,pitch", join.MEDIUM_DRAGS)
def test_medium_drag_mirrors_measured_travel(dx, dy, yaw, pitch):
    sample = fixture()[1]["b"]["keyframes"][0]
    for sign in (-1, 1):
        jump = dict(yaw=sign*yaw, pitch=-sign*pitch)
        assert join.gesture(sample, jump, MEDIUM, "player") == {"drag": (-sign*dx, sign*dy)}


def test_medium_auto_preserves_smaller_offsets_and_prefers_exact_inspector():
    sample = fixture()[1]["b"]["keyframes"][0]
    for method in ("player", "auto"):
        assert join.gesture(sample, dict(yaw=-.01, pitch=.22), MEDIUM, method) is None
    jump = dict(yaw=-2., pitch=.01)
    assert join.gesture(sample, jump, MEDIUM, "auto") == {"setting": "yaw", "value": 2.7}
    assert join.gesture(sample, jump, MEDIUM, "player") == {"drag": (7, 0)}


@pytest.mark.parametrize("start,end,visible", [(0., .3, False), (.3, .4, True), (.4, .5, False)])
def test_title_at_join_protects_the_player_and_keeps_numeric_input(start, end, visible):
    summary, paths = fixture()
    original = plan(summary, paths, box=MEDIUM)
    summary["tracks"][0]["id"] = "v"
    title = dict(type="TextClip", clip_id="caption", timeline=[start, end])
    audio = dict(type="AudioClip", clip_id="sound", audio=dict(extracted=False))
    summary["tracks"].extend([dict(type=3, id="t", clips=[title]), dict(type=2, id="a", clips=[audio])])
    result = plan(summary, paths, box=MEDIUM)
    assert result["expected_revision"] != original["expected_revision"]
    assert plan(summary, paths, method="input")["action"]["via"] == "input"
    if visible:
        assert result["action"]["setting"] == "yaw"
        with pytest.raises(gui.StudioError, match="title"):
            plan(summary, paths, box=MEDIUM, method="player")
    else:
        assert result["action"] == original["action"]
    audio["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError, match="independent"):
        plan(summary, paths, box=MEDIUM)


@pytest.mark.parametrize("split", [True, False])
def test_both_axes_preview_lists_every_native_step(split):
    summary, paths = fixture(split)
    result = plan(summary, paths, method="both")
    assert result["action"] == dict(via="input", fields=[
        dict(setting="yaw", value=2.6, targets=[2.6]),
        dict(setting="pitch", value=-1.7, targets=[10.3, -1.7]),
    ])
    assert result["edits"] == 3
    assert result["predicted_remaining_error"] == pytest.approx(dict(yaw=-.04, pitch=-.04))
    assert result["expected_revision"] != plan(summary, paths, method="input")["expected_revision"]
    for k in paths["b"]["keyframes"]:
        k["v"][1] = math.radians(2.6)
    single = plan(summary, paths, method="both")
    assert single["action"]["fields"] == result["action"]["fields"][1:]
    for k in paths["b"]["keyframes"]:
        k["v"][0] = math.radians(-1.7)
    assert plan(summary, paths, method="both")["action"] is None


def test_both_axes_preflight_checks_hidden_limits_and_wrap():
    summary, paths = fixture()
    paths["b"]["keyframes"][-1]["v"][0] = math.radians(82.)
    assert plan(summary, paths, method="input")["action"]["setting"] == "yaw"
    with pytest.raises(gui.StudioError, match="path limit"):
        plan(summary, paths, method="both")
    for name, yaw in (("a", 179.85), ("b", -179.7)):
        for key in paths[name]["keyframes"]:
            key["v"][:2] = [0., math.radians(yaw)]
    with pytest.raises(gui.StudioError, match="wrap"):
        plan(summary, paths, method="both")


def test_both_axes_keep_motion_after_split():
    summary, paths = copied_paths(offset=.29, turn=.4)
    result = plan(summary, paths, method="both")
    assert result["original_step"]["yaw"] == pytest.approx(.4)
    assert result["action"]["fields"] == [dict(setting="yaw", targets=[1.2], value=1.2)]


@pytest.mark.parametrize("issue", [None, "stale", "changed_title", "hidden", "second", "move", "missed"])
def test_confirm_both_fields_stops_on_first_unverified_save(monkeypatch, issue):
    from copy import deepcopy

    summary, paths = fixture()
    st = Mock()
    st.player.return_value = (BOX, None)
    player = Mock(scale=1, fps=10)
    player.running.return_value = False
    player.frame.return_value = 3
    for node in paths.values():
        node["__type__"] = "PanoramaKeyframeGroup"
    doc = dict(data=dict(nodes=[*paths.values(), dict(id="t", __type__="TextClip", text="kept")]))
    monkeypatch.setattr(join, "Player", lambda *_: player)
    monkeypatch.setattr(join.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(join.draft, "summarize", lambda _: summary)
    args = st, 1, "shot", "b", 3, "both"
    applied = []

    def adjust(*args, setting, value, via, expected_state, expected_doc):
        assert expected_doc == doc and via == "input"
        assert expected_state[1]["b"] == doc["data"]["nodes"][1]
        if issue == "second" and applied:
            raise gui.StudioError("popup moved")
        applied.append(setting)
        axis = join.view.CHANNELS.index(setting)
        keys = doc["data"]["nodes"][1]["keyframes"]
        for k in keys:
            k["v"][axis] = math.radians(value + (.2 if issue == "missed" else 0))
        if issue == "changed_title":
            doc["data"]["nodes"][-1]["text"] = "changed"
        if issue == "hidden":
            keys[-1]["v"][axis] += .1
        if issue == "move":
            player.frame.return_value = 5
        targets = [2.6] if setting == "yaw" else [10.3, -1.7]
        return dict(status="verified", targets=targets, backup=setting, joins=[], cut_joins=[])

    monkeypatch.setattr(join.view, "change", adjust)
    preview = join.change(*args)
    assert not applied
    confirm = dict(confirm=True, expected_revision=preview["expected_revision"])
    if issue == "stale":
        doc["data"]["nodes"][-1]["text"] = "other"
        with pytest.raises(gui.StudioError, match="expected_revision"):
            join.change(*args, **confirm)
        assert not applied
        return
    result = join.change(*args, **confirm)
    if issue:
        assert applied == ["yaw"]
        assert result["status"] == ("partial" if issue in ("second", "move") else "unconfirmed")
        assert result["backups"] == ["yaw"]
        assert "remaining_error" not in result
    else:
        assert applied == result["completed_axes"] == ["yaw", "pitch"]
        assert result["status"] == "verified" and result["backups"] == applied
        assert result["remaining_error"] == pytest.approx(preview["predicted_remaining_error"])
