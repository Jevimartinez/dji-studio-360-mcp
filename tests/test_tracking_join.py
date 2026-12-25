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
    with pytest.raises(gui.StudioError, match="manual"):
        plan(summary, paths)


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
