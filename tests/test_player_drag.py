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
    st.rel.return_value = (20, 10, 1060, 586)
    st.player.return_value = ((28, 10, 1052, 586), None)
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
        shot["transform"].update(translate_x=80/1024, translate_y=-56/576)
        after["data"]["nodes"][1].update(translate_x=80/1024, translate_y=-56/576)
    else:
        shot["keyframes"][1]["yaw"] += 5
        after["data"]["nodes"][3]["keyframes"][1]["v"][1] += .087
    after["data"]["nodes"].reverse()
    st, sent = simulate(monkeypatch, doc, after)
    result = player_drag.change(st, 1, "selected", action, 150, 40, -28)
    assert result["status"] == "verified"
    assert result["saved"] == (shot["transform"] if action == "translate" else shot["keyframes"][1])
    sent.assert_called_once_with(st, st.by_id.return_value, (520, 288), (560, 260))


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
    after["tracks"][0]["clips"][1]["transform"].update(translate_x=80/1024, translate_y=-56/576)
    after["data"]["nodes"][1].update(translate_x=80/1024, translate_y=-56/576)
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


@pytest.mark.parametrize("ratio,width,logical", [
    ([9, 16], 275, 274.5),
    ([1, 1], 488, 488),
    ([3, 4], 366, 366),
    ([4, 3], 651, 650+2/3),
    ([16, 9], 868, 867+5/9),
])
def test_translation_uses_the_project_canvas(monkeypatch, ratio, width, logical):
    doc = mixed()
    doc["ratio"] = ratio
    after = deepcopy(doc)
    after["data"]["nodes"][5]["panorama_gesture_mode"] = 1
    expected = {"translate_x": 156/logical, "translate_y": -230/488}
    after["tracks"][0]["clips"][1]["transform"].update(expected)
    after["data"]["nodes"][1].update(expected)
    st, sent = simulate(monkeypatch, doc, after)
    st.rel.return_value = (435, 80, 1409, 568)
    left = 435+(974-width)//2
    st.player.return_value = ((left, 80, left+width, 568), None)
    result = player_drag.change(st, 1, "selected", "translate", 150, 78, -115)
    assert result["ratio"] == ratio and result["status"] == "verified"
    assert result["translation_delta"] == pytest.approx({"x": 156/logical, "y": -230/488})
    sent.assert_called_once()


def test_logical_canvas_allows_edge_rounding_in_either_direction():
    for width in (274, 275):
        assert player_drag.translation(width, 488, 78, -115, [9, 16], viewport=(974, 488)) == pytest.approx(
            (.56830601093, -.47131147541))
    # A narrow overlay fits by width, leaving space above and below.
    assert player_drag.translation(641, 481, 80, 40, [4, 3], viewport=(641, 700)) == pytest.approx(
        (160/641, 80/480.75))


@pytest.mark.parametrize("ratio", [None, [], [9], [0, 0], [1, True], [1., 1], [3, 2], "9:16", [9, 16]])
def test_bad_aspect_or_stale_player_never_switches_mode(monkeypatch, ratio):
    doc = mixed()
    doc["ratio"] = ratio
    st, sent = simulate(monkeypatch, doc, None)
    with pytest.raises((ValueError, gui.StudioError), match="canvas"):
        player_drag.change(st, 1, "selected", "translate", 150, 0, 0)
    player_drag.mode.assert_not_called()
    sent.assert_not_called()


@pytest.mark.parametrize("issue", [None, "no_switch", "audio", "ratio", "wrong_mode", "position"])
def test_globe_may_autosave_before_the_drag(monkeypatch, issue):
    doc = mixed()
    early = deepcopy(doc)
    early["data"]["nodes"][5]["panorama_gesture_mode"] = 1
    after = deepcopy(early)
    updated = {"translate_x": 80/1024, "translate_y": -56/576}
    after["tracks"][0]["clips"][1]["transform"].update(updated)
    after["data"]["nodes"][1].update(updated)
    if issue == "audio":
        early["data"]["nodes"][4]["gain"] += .001
    elif issue == "ratio":
        early["data"]["nodes"][5]["ratio"] = [9, 16]
    elif issue == "wrong_mode":
        doc["data"]["nodes"][5]["panorama_gesture_mode"] = 1
        early["data"]["nodes"][5]["panorama_gesture_mode"] = 0
    elif issue == "position":
        early["data"]["nodes"][1]["translate_x"] = .01
    st, sent = simulate(monkeypatch, doc, after)
    player_drag.mode.return_value = issue != "no_switch"
    reads = [(None, snapshot) for snapshot in (doc, doc, early, after)]
    monkeypatch.setattr(player_drag.draft, "load", Mock(side_effect=reads))
    if issue:
        with pytest.raises(gui.StudioError):
            player_drag.change(st, 1, "selected", "translate", 150, 40, -28)
        sent.assert_not_called()
    else:
        assert player_drag.change(st, 1, "selected", "translate", 150, 40, -28)["status"] == "verified"
        sent.assert_called_once()


def test_globe_only_change_backs_up_before_click(monkeypatch):
    doc = mixed()
    st, sent = simulate(monkeypatch, doc, None)
    order = []
    monkeypatch.setattr(player_drag.draft, "backup", lambda _: order.append("backup") or "prior")
    player_drag.mode.side_effect = lambda *_: order.append("switch") or True
    result = player_drag.change(st, 1, "selected", "translate", 150, 0, 0)
    assert order == ["backup", "switch"] and result["backup"] == "prior"
    sent.assert_not_called()


def grouped(kind=3):
    """Three native diamonds in a trimmed OSV with a soundtrack."""
    doc = mixed()
    shot = doc["tracks"][0]["clips"][1]
    poses = [dict(t=i, yaw=10., pitch=5., roll=0., fov=60., distortion=1., ease=3) for i in range(3)]
    group = dict(id="group", type=kind, source_in=5., source_out=8. if kind == 3 else 7.,
                 samples=3, keyframes=poses, first=poses[0].copy(), last=poses[-1].copy())
    camera = kind == 3
    if not camera:
        group["movement"] = {"preset": "Camera_360_05"}
    shot.update(view_mode="camera view" if camera else "free view", source_in=5., source_out=8.,
                keyframes=[], keyframe_groups=[group])
    nodes = doc["data"]["nodes"]
    if camera:
        nodes[0].update(view_type=2, viewing_kfs_id="keys", freedom_kfs_id="other")
    end = int(group["source_out"]*1e6)
    nodes[3].update(view_type=2 if camera else 0, keyframes=[],
                    group_refs=[dict(g="group", ss=5000000, se=end)])
    keys = [dict(p=(5+i)*1000000, v=[.087266, .174533, 0., 60., 1.], e=3) for i in range(3)]
    nodes.append(dict(__type__="PanoramaKeyframeGroup", id="group", type=kind, parent_id="keys",
                      keyframes=keys, source_start=5000000, source_end=end))
    return doc


def shifted(doc, index=1):
    after = deepcopy(doc)
    shot = after["tracks"][0]["clips"][1]
    shot["keyframe_groups"][0]["keyframes"][index].update(yaw=20., pitch=2.)
    player_drag.framing.sync_endpoints(shot, "group")
    after["data"]["nodes"][-1]["keyframes"][index]["v"][:2] = [.034907, .349066]
    return after


@pytest.mark.parametrize("kind,scope", [(3, "region_key"), (1, "movement_key")])
@pytest.mark.parametrize("index", [0, 1, 2])
def test_drag_grouped_diamond_never_changes_its_neighbors(monkeypatch, kind, scope, index):
    doc = grouped(kind)
    after = shifted(doc, index)
    st, sent = simulate(monkeypatch, doc, after)
    frame = 120+index*30
    player_drag.Player(st, 1).frame.return_value = frame
    result = player_drag.change(st, 1, "selected", "reframe", frame, 36, -18, "group")
    assert result["status"] == "verified" and result["scope"] == scope
    assert result["group_id"] == "group" and result["frame"] == frame
    assert result["previous"]["yaw"] == 10 and result["saved"]["pitch"] == 2
    sent.assert_called_once()


@pytest.mark.parametrize("kind", [1, 3])
@pytest.mark.parametrize("case", ["missing_id", "wrong_id", "wrong_owner", "wrong_time", "absent", "retimed",
                                  "duplicate", "tiny", "lens_missing", "wrong_mode", "outside", "shared"])
def test_grouped_drag_checks_identity_before_switching_globe(monkeypatch, kind, case):
    doc = grouped(kind)
    shot = doc["tracks"][0]["clips"][1]
    node = doc["data"]["nodes"][-1]
    gid, dx = "group", 31
    if case == "missing_id":
        gid = None
    elif case == "wrong_id":
        gid = "other"
    elif case == "wrong_owner":
        node["parent_id"] = "other"
    elif case == "wrong_time":
        node["keyframes"][1]["p"] += 50000
    elif case == "absent":
        node["keyframes"].pop()
    elif case == "retimed":
        shot["speed"] = 2
    elif case == "duplicate":
        shot["keyframe_groups"].append(deepcopy(shot["keyframe_groups"][0]))
    elif case == "tiny":
        dx = 3
    elif case == "lens_missing":
        node["keyframes"][1]["v"].pop()
    elif case == "wrong_mode":
        shot["view_mode"] = "direction lock"
    elif case == "outside":
        shot["keyframe_groups"][0]["source_in"] = 7
    elif case == "shared":
        doc["data"]["nodes"].append(dict(id="hidden", __type__="PanoramaViewKeyframes",
                                         group_refs=[dict(g="group")]))
    st, sent = simulate(monkeypatch, doc, None)
    with pytest.raises((gui.StudioError, ValueError)):
        player_drag.change(st, 1, "selected", "reframe", 150, dx, -2, gid)
    sent.assert_not_called()
    player_drag.mode.assert_not_called()


@pytest.mark.parametrize("kind", [1, 3])
@pytest.mark.parametrize("issue", ["neighbor", "timing", "roll", "curve", "sound", "hidden", "endpoint", "wrong_way"])
def test_grouped_drag_rejects_collateral_changes_at_full_precision(monkeypatch, kind, issue):
    doc = grouped(kind)
    after = shifted(doc)
    nodes = after["data"]["nodes"]
    keys = nodes[-1]["keyframes"]
    if issue == "neighbor":
        keys[0]["v"][0] += .000001
    elif issue == "timing":
        keys[1]["p"] += 1
    elif issue == "roll":
        keys[1]["v"][2] += .000001
    elif issue == "curve":
        keys[1]["e"] = 2
    elif issue == "sound":
        nodes[4]["gain"] += .000001
    elif issue == "hidden":
        nodes[2]["view_offset"][0] += .000001
    elif issue == "endpoint":
        after["tracks"][0]["clips"][1]["keyframe_groups"][0]["last"]["pitch"] = 8
    st, _ = simulate(monkeypatch, doc, after)
    with pytest.raises(gui.StudioError, match="Backup"):
        player_drag.change(st, 1, "selected", "reframe", 150, -20 if issue == "wrong_way" else 20, -8, "group")


def test_smart_tracking_id_still_targets_the_entire_path(monkeypatch):
    from dji360 import tracking_view

    doc = grouped()
    doc["tracks"][0]["clips"][1]["keyframe_groups"][0]["type"] = 2
    st, sent = simulate(monkeypatch, doc, None)
    route = Mock()
    monkeypatch.setattr(tracking_view, "change", route)
    player_drag.change(st, 1, "selected", "reframe", 150, 36, -18, "group")
    route.assert_called_once_with(st, 1, "selected", "group", 150, drag=(36, -18))
    sent.assert_not_called()


@pytest.mark.parametrize("case", ["valid", "inside", "stale", "wrong_id", "missing", "shared", "changed"])
def test_separate_manual_key_next_to_linked_movement(monkeypatch, case):
    doc = grouped(1)
    shot = doc["tracks"][0]["clips"][1]
    nodes = doc["data"]["nodes"]
    shot.update(timeline=[4., 8.], source_in=4., keyframes=[dict(t=0., yaw=25., pitch=3.)])
    for key in shot["keyframe_groups"][0]["keyframes"]:
        key["t"] += 1
    player_drag.framing.sync_endpoints(shot, "group")
    nodes[3]["keyframes"] = [dict(p=4000000, v=[.05236, .43633, 0., 60., 1.])]
    if case == "inside":
        shot["keyframes"][0]["t"] = 1.5
    elif case == "stale":
        nodes[3]["keyframes"][0]["p"] += 40000
    elif case == "shared":
        nodes[-1]["parent_id"] = "other"
    after = deepcopy(doc)
    after["tracks"][0]["clips"][1]["keyframes"][0].update(yaw=30.)
    after["data"]["nodes"][3]["keyframes"][0]["v"][1] = .523599
    if case == "changed":
        after["data"]["nodes"][-1]["keyframes"][1]["v"][1] += .000001
    st, sent = simulate(monkeypatch, doc, after)
    frame = 150 if case == "missing" else 120
    player_drag.Player(st, 1).frame.return_value = frame
    args = st, 1, "selected", "reframe", frame, 20, 0, "group" if case == "wrong_id" else None
    if case == "valid":
        result = player_drag.change(*args)
        assert result["scope"] == "manual_key" and result["saved"]["yaw"] == 30
        assert result["previous"]["yaw"] == 25
        sent.assert_called_once()
    else:
        with pytest.raises(gui.StudioError):
            player_drag.change(*args)
        if case != "changed":
            sent.assert_not_called()
            player_drag.mode.assert_not_called()


@pytest.mark.parametrize("action", ["translate", "reframe"])
@pytest.mark.parametrize("case", ["visible", "end", "changed"])
def test_drag_never_grabs_or_changes_a_title(monkeypatch, action, case):
    doc = mixed()
    end = 5.1 if case == "visible" else 5.
    caption = dict(clip_id="caption", type="TextClip", timeline=[4.5, end])
    doc["tracks"].append(dict(id="text", type=3, clips=[caption]))
    doc["data"]["nodes"].append(dict(id="style", __type__="TextBasicFilter", opacity=1.))
    after = deepcopy(doc)
    shot = after["tracks"][0]["clips"][1]
    nodes = after["data"]["nodes"]
    if action == "translate":
        nodes[5]["panorama_gesture_mode"] = 1
        shot["transform"].update(translate_x=80/1024, translate_y=-56/576)
        nodes[1].update(translate_x=80/1024, translate_y=-56/576)
    else:
        shot["keyframes"][1]["yaw"] += 5
        nodes[3]["keyframes"][1]["v"][1] += .087
    if case == "changed":
        nodes[-1]["opacity"] -= .00001
    st, sent = simulate(monkeypatch, doc, after)
    monkeypatch.setattr(player_drag.framing, "layer_selection", Mock(return_value=([], [1])))
    args = st, 1, "selected", action, 150, 40, -28
    if case == "end":
        assert player_drag.change(*args)["status"] == "verified"
    else:
        with pytest.raises(gui.StudioError, match="title" if case == "visible" else "Backup"):
            player_drag.change(*args)
        if case == "visible":
            sent.assert_not_called()
            player_drag.mode.assert_not_called()
