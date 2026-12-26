from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import gui, player_drag


def fixture():
    return {"clip_id": "selected", "view_mode": "free view", "speed": 1,
            "transform": {"translate_x": 0, "translate_y": 0, "rotation": 0},
            "keyframes": [{"t": 0, "yaw": 59, "pitch": -37, "fov": 58},
                          {"t": 1, "yaw": 70, "pitch": -30, "fov": 60}]}


def test_only_the_requested_transform_can_change():
    before, after = fixture(), fixture()
    after["transform"].update(translate_x=0.129683, translate_y=0.115274)
    delta = (160/1234, 80/694)
    assert player_drag.confirm(before, after, "translate", 0, 30, delta)
    assert not player_drag.confirm(before, after, "translate", 0, 30, (0, 0))
    after["keyframes"][0]["yaw"] = 10
    assert not player_drag.confirm(before, after, "translate", 0, 30, delta)


def test_reframing_requires_a_change_to_only_the_active_view_key():
    before = fixture()
    after = deepcopy(before)
    assert not player_drag.confirm(before, after, "reframe", 0, 30, None)
    after["keyframes"][0].update(yaw=77.38, pitch=-25.63)
    assert player_drag.confirm(before, after, "reframe", 0, 30, None)
    assert not player_drag.confirm(before, after, "reframe", 30, 30, None)
    after["keyframes"][1]["pitch"] = -27
    assert not player_drag.confirm(before, after, "reframe", 0, 30, None)


def test_drag_without_keys_only_moves_the_static_pose():
    before = fixture()
    before["static_view"] = before["keyframes"][0]
    before["keyframes"] = []
    after = deepcopy(before)
    assert not player_drag.confirm(before, after, "reframe", 60, 30, None)
    after["static_view"].update(yaw=-13, pitch=12)
    assert player_drag.confirm(before, after, "reframe", 60, 30, None)
    after["static_view"]["fov"] = 33
    assert not player_drag.confirm(before, after, "reframe", 60, 30, None)
    after["static_view"]["fov"] = 58
    after["transform"]["rotation"] = 10
    assert not player_drag.confirm(before, after, "reframe", 60, 30, None)


def mixed():
    shot = dict(fixture(), timeline=[4., 7.], type="PanoramaVideo")
    music = dict(clip_id="song", timeline=[4., 8.], type="AudioClip", audio={"extracted": False})
    tracks = [
        dict(type=1, id="video", clips=[
            dict(clip_id="left", timeline=[0., 4.], type="VideoClip"), shot,
            dict(clip_id="right", timeline=[7., 8.], type="VideoClip")]),
        dict(type=2, id="music", clips=[music]),
    ]
    nodes = [
        dict(id="selected", __type__="PanoramaVideo", freedom_kfs_id="keys", freedom_view_id="view"),
        dict(id="transform", __type__="TransformFilter", parent_id="selected", scale_x=1.),
        dict(id="view", __type__="PanoramaViewData", parent_id="selected", view_offset=[0.] * 5),
        dict(id="keys", __type__="PanoramaViewKeyframes", parent_id="selected",
             keyframes=[dict(p=i*1000000, v=[0., 0., 0., 60., 1.]) for i in range(2)]),
        dict(id="song", __type__="AudioClip", gain=.71321),
        dict(id="settings", __type__="DraftSettings"),
    ]
    return dict(tracks=tracks, ratio=[16, 9], data=dict(nodes=nodes))


def simulate(monkeypatch, doc, after):
    player = Mock(fps=30, scale=1)
    player.running.return_value = False
    player.frame.return_value = 150
    st = Mock()
    st.rel.return_value = (20, 10, 1060, 620)
    st.player.return_value = ((40, 30, 1040, 590), None)
    sent = Mock()
    monkeypatch.setattr(player_drag, "Player", lambda *_: player)
    monkeypatch.setattr(player_drag.draft, "load", lambda _: (None, after if sent.called else doc))
    monkeypatch.setattr(player_drag.draft, "summarize", lambda d: deepcopy(dict(tracks=d["tracks"], ratio=d["ratio"])))
    monkeypatch.setattr(player_drag.draft, "backup", lambda _: "copy")
    monkeypatch.setattr(player_drag.framing, "video_selection", Mock(return_value=([], [1])))
    monkeypatch.setattr(player_drag, "mode", Mock())
    monkeypatch.setattr(player_drag, "drag", sent)
    monkeypatch.setattr(player_drag.time, "sleep", lambda _: None)
    return st, sent


@pytest.mark.parametrize("action", ["translate", "reframe"])
def test_drag_mixed_track_over_music(monkeypatch, action):
    doc = mixed()
    after = deepcopy(doc)
    shot = after["tracks"][0]["clips"][1]
    if action == "translate":
        after["data"]["nodes"][5]["panorama_gesture_mode"] = 1
        shot["transform"].update(translate_x=.08, translate_y=-.1)
        after["data"]["nodes"][1].update(translate_x=.08, translate_y=-.1)
    else:
        shot["keyframes"][1]["yaw"] += 5
        after["data"]["nodes"][3]["keyframes"][1]["v"][1] += .087
    after["data"]["nodes"].reverse()
    st, sent = simulate(monkeypatch, doc, after)
    result = player_drag.change(st, 1, "selected", action, 150, 40, -28)
    assert result["status"] == "verified"
    assert result["saved"] == (shot["transform"] if action == "translate" else shot["keyframes"][1])
    sent.assert_called_once_with(st, st.by_id.return_value, (520, 300), (560, 272))


@pytest.mark.parametrize("other", ["sound", "hidden", "lens", "ease", "key", "neighbor"])
def test_reject_collateral_drag_changes(monkeypatch, other):
    doc = mixed()
    after = deepcopy(doc)
    after["tracks"][0]["clips"][1]["keyframes"][1]["pitch"] -= 1
    nodes = after["data"]["nodes"]
    keys = nodes[3]["keyframes"]
    keys[1]["v"][0] -= .017
    if other == "sound":
        nodes[4]["gain"] += .000001
    elif other == "hidden":
        nodes[2]["view_offset"][0] = .01
    elif other == "lens":
        keys[1]["v"][3] += .000001
    elif other == "ease":
        keys[1]["e"] = 2
    elif other == "key":
        keys[0]["v"][0] += .001
    else:
        after["tracks"][0]["clips"][0]["speed"] = 2
    st, _ = simulate(monkeypatch, doc, after)
    with pytest.raises(gui.StudioError, match="Backup"):
        player_drag.change(st, 1, "selected", "reframe", 150, 40, -28)


@pytest.mark.parametrize("case", ["extracted", "other_video", "other_key", "sound_selected", "wrong_id",
                                   "duplicate", "moved", "ambiguous", "invalid_mode"])
def test_mixed_guards_stop_before_drag(monkeypatch, case):
    doc = mixed()
    st, sent = simulate(monkeypatch, doc, None)
    if case == "extracted":
        doc["tracks"][1]["clips"][0]["audio"]["extracted"] = True
    elif case == "other_video":
        doc["tracks"].append(deepcopy(doc["tracks"][0]))
    elif case == "other_key":
        doc["tracks"][0]["clips"][1]["keyframes"][1]["t"] += .1
    elif case == "sound_selected":
        player_drag.framing.video_selection.side_effect = gui.StudioError("Deselect the independent audio track")
    elif case == "duplicate":
        doc["tracks"][0]["clips"][2]["clip_id"] = "selected"
    elif case == "moved":
        player_drag.framing.video_selection.side_effect = [([], [1]), ([], [2])]
    elif case == "ambiguous":
        doc["data"]["nodes"].append(dict(id="other", __type__="DraftSettings"))
    elif case == "invalid_mode":
        doc["data"]["nodes"][5]["panorama_gesture_mode"] = 4
    with pytest.raises(gui.StudioError):
        player_drag.change(st, 1, "left" if case == "wrong_id" else "selected", "reframe", 150, 40, -28)
    sent.assert_not_called()


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_static_only_accepts_pitch_yaw_and_requested_globe_state(monkeypatch, mode):
    doc = mixed()
    shot = doc["tracks"][0]["clips"][1]
    shot.update(view_mode=mode, static_view=shot["keyframes"][0], keyframes=[])
    nodes = doc["data"]["nodes"]
    nodes[5]["panorama_gesture_mode"] = 1
    if mode == "direction lock":
        nodes[0].update(view_type=1, dir_lock_view_id="locked")
        nodes.append(dict(id="locked", __type__="PanoramaViewData", parent_id="selected",
                          view_type=1, view_offset=[0.] * 5))
    after = deepcopy(doc)
    after["tracks"][0]["clips"][1]["static_view"]["pitch"] -= 1
    saved = after["data"]["nodes"]
    saved[-1 if mode == "direction lock" else 2]["view_offset"][0] -= .017
    st, _ = simulate(monkeypatch, doc, after)
    with pytest.raises(gui.StudioError, match="Backup"):
        player_drag.change(st, 1, "selected", "reframe", 150, 0, -28)
    saved[5].pop("panorama_gesture_mode")
    st, _ = simulate(monkeypatch, doc, after)
    assert player_drag.change(st, 1, "selected", "reframe", 150, 0, -28)["scope"] == "static"
    saved[2]["view_offset"][2] += .000001
    st, _ = simulate(monkeypatch, doc, after)
    with pytest.raises(gui.StudioError, match="Backup"):
        player_drag.change(st, 1, "selected", "reframe", 150, 0, -28)


@pytest.mark.parametrize("width,height,dx,dy,x,y", [
    (868, 488, -45, 25, -.1037397541, .1024590164),
    (1234, 694, 80, 40, .1296829971, .1152737752),
    (1280, 720, 128, -36, .2, -.1),
])
def test_logical_canvas_inside_render_bounds(width, height, dx, dy, x, y):
    assert player_drag.translation(width, height, dx, dy) == pytest.approx((x, y))


@pytest.mark.parametrize("globe", [0, 1])
def test_flat_translation_bypasses_globe_and_preserves_its_saved_mode(monkeypatch, globe):
    doc = mixed()
    shot = doc["tracks"][0]["clips"][1]
    shot["type"] = "VideoClip"
    for field in ("keyframes", "view_mode"):
        del shot[field]
    doc["data"]["nodes"][0] = dict(id="selected", __type__="VideoClip")
    doc["data"]["nodes"][5]["panorama_gesture_mode"] = globe
    after = deepcopy(doc)
    after["tracks"][0]["clips"][1]["transform"].update(translate_x=.08, translate_y=-.1)
    after["data"]["nodes"][1].update(translate_x=.08, translate_y=-.1)
    st, sent = simulate(monkeypatch, doc, after)
    with pytest.raises(ValueError, match="only whole-image"):
        player_drag.change(st, 1, "selected", "reframe", 150, 40, -28)
    status = player_drag.change(st, 1, "selected", "translate", 150, 0, 0)
    assert status["globe"] is False
    sent.assert_not_called()
    result = player_drag.change(st, 1, "selected", "translate", 150, 40, -28)
    assert result["status"] == "verified" and result["globe"] is False
    player_drag.mode.assert_not_called()
    after["data"]["nodes"][5]["panorama_gesture_mode"] = 1-globe
    st, _ = simulate(monkeypatch, doc, after)
    with pytest.raises(gui.StudioError, match="Backup"):
        player_drag.change(st, 1, "selected", "translate", 150, 40, -28)


def test_large_horizontal_drag_matches_the_native_fractional_width():
    delta = player_drag.translation(868, 488, 137, 31)
    before, after = fixture(), fixture()
    after["transform"].update(translate_x=.315829918, translate_y=.127049180)
    assert player_drag.confirm(before, after, "translate", 0, 30, delta)
    assert not player_drag.confirm(before, after, "translate", 0, 30, (274/868, 62/488))
    after["transform"]["translate_y"] = float("nan")
    assert not player_drag.confirm(before, after, "translate", 0, 30, delta)
