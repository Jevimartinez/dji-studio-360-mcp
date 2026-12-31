from unittest.mock import Mock

import pytest

from dji360 import gui, view_status as status


def shot():
    return dict(clip_id="osv", timeline=[2., 6.], type="PanoramaVideo", source_in=5.,
                view_mode="free view", keyframes=[dict(t=1., yaw=4), dict(t=2., yaw=6)])


@pytest.mark.parametrize("frame,scope,prev,nxt", [
    (61, "outside_keys", None, 90), (90, "manual_key", None, 120),
    (105, "between_keys", 90, 120), (121, "outside_keys", 120, None),
])
def test_saved_pose_only_at_the_diamond(frame, scope, prev, nxt):
    info = status.describe(shot(), frame, 30)
    assert (info["scope"], info["previous_frame"], info["next_frame"]) == (scope, prev, nxt)
    assert info["saved_view"] == (dict(t=1., yaw=4) if frame == 90 else None)


def test_camera_region_and_static_direction_lock():
    clip = shot()
    keys = clip.pop("keyframes")
    clip.update(keyframes=[], view_mode="direction lock", static_view=keys[0])
    assert status.describe(clip, 110, 30)["scope"] == "static"
    del clip["static_view"]
    clip.update(view_mode="camera view", keyframe_groups=[
        dict(type=3, id="region", source_in=5.5, source_out=8., keyframes=keys)])
    assert status.describe(clip, 120, 30, "region")["scope"] == "region_key"
    assert status.describe(clip, 108, 30, "region")["scope"] == "between_keys"
    with pytest.raises(gui.StudioError):
        status.describe(clip, 108, 30)


@pytest.mark.parametrize("value,expected", [("0,63", .63), ("1.00", 1.), ("1.50", None),
                                           ("0.8°", None), ("00.60", None)])
def test_distortion_precision(value, expected):
    assert status.distortion(value) == expected


def test_conflicting_values_are_not_returned_as_saved():
    st = Mock()
    st.ocr.side_effect = lambda box, *a, **k: [("0.30" if box[1] < 235 and box[0] > 100 else "3.5°", box)]
    saved = dict(yaw=3.5, pitch=-3.5, roll=3.5, fov=60., distortion=.3)
    result = status.displayed(st, object(), (0, 0), saved)
    assert result == dict(yaw=3.5, pitch=None, roll=3.5, fov=None, distortion=.3)


@pytest.mark.parametrize("stale", [False, True])
def test_status_preserves_frame_selection_and_underlying_draft(monkeypatch, stale):
    st, player = Mock(), Mock(scale=1, fps=30)
    player.running.return_value = False
    player.frame.return_value = 105
    st.ocr.return_value = [("Zoom", (1, 2, 3, 4))]
    before = dict(tracks=[dict(type=1, clips=[shot()]), dict(type=3, clips=[dict(timeline=[2, 4])])])
    controls = {k: dict(box=(100, 50, 200, 80), enabled=True, checked=False) for k in ("rocksteady", "horizon")}
    monkeypatch.setattr(status.draft, "load", Mock(side_effect=[(None, {}), (None, {}), (None, {"new": 1} if stale else {})]))
    monkeypatch.setattr(status.draft, "summarize", lambda _: before)
    monkeypatch.setattr(status.framing, "active", lambda *_: (player, before, [shot()], 0, 45, controls))
    monkeypatch.setattr(status.framing, "switches", lambda *_: controls)
    monkeypatch.setattr(status.framing, "layer_selection", lambda *_: ([], [0]))
    monkeypatch.setattr(status, "displayed", lambda *_: {"yaw": 5., "roll": None})
    if stale:
        with pytest.raises(gui.StudioError):
            status.read(st, 1, 105, None)
    else:
        info = status.read(st, 1, 105, None)
        assert info["title_visible"] and info["unreadable"] == ["roll"] and info["saved_view"] is None
    st._send.assert_not_called()
    st.click.assert_not_called()
