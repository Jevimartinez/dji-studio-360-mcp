import pytest
from dji360 import gui, framing as f


def test_native_field_steps():
    assert f.delta("distortion", .35, .50) == -15
    assert f.delta("pitch", -37, 0) == -37
    assert f.delta("fov", 150, 60) == 90
    assert f.delta("fov", 20, 150) == -130
    assert f.delta("roll", 1, 0) == 1
    assert f.delta("yaw", 29.5, 23.5) == 6


@pytest.mark.parametrize("setting,value", [
    ("distortion", 1.15), ("distortion", .004), ("yaw", float("inf")), ("pitch", -100),
    ("roll", 1.2), ("fov", 16), ("fov", 151), ("fov", None), ("pitch", True)])
def test_bad_values(setting, value):
    with pytest.raises(ValueError):
        f.delta(setting, value, 0)


def test_preset_requires_saved_view_parameters():
    clip = {"keyframes": [{"t": 1.001, "yaw": 11, "pitch": -90, "fov": 138, "distortion": 1}]}
    assert f.verified(clip, 30, 30, "asteroid", None)
    assert not f.verified(clip, 30, 30, "ultra_wide", None)
    assert f.verified(clip, 30, 30, "yaw", 11)
    assert not f.verified(clip, 30, 30, "yaw", 12)
    with pytest.raises(gui.StudioError):
        f.key_at(clip, 31, 30)
    for attr in ({"speed": 2}, {"speed_type": 3}, {"keyframe_groups": [{"id": "test"}]}):
        with pytest.raises(gui.StudioError):
            f.key_at({**clip, **attr}, 30, 30)


def test_selection_requires_matching_visible_headers(monkeypatch):
    from types import SimpleNamespace
    from PIL import Image, ImageDraw

    image = Image.new("L", (640, 480), 25)
    ImageDraw.Draw(image).line((235, 294, 380, 294), fill=238)
    st = SimpleNamespace(shot=lambda: image, rel=lambda item: (0, 0, 400, 200), by_id=lambda name: None)
    headers = [({"box": (x, 297, x+70, 315), "enabled": True, "role": "Button"},
                SimpleNamespace(ClassName="IconTextButton_QML")) for x in (106, 256)]
    monkeypatch.setattr(f.ui, "controls", lambda st: headers)
    clips = [{"type": "PanoramaVideo"}]*2
    assert f.selection(st, clips, 1)[1] == [1]
    with pytest.raises(gui.StudioError):
        f.selection(st, clips[:1], 1)
    with pytest.raises(gui.StudioError):
        f.selection(st, [clips[0], {"type": "VideoClip"}], 1)


@pytest.mark.parametrize("setting,pitch,fov,distortion", [
    ("asteroid", -90, 138, 1), ("ultra_wide", 0, 78, .5),
    ("wide", 0, 60, .6), ("spherical_correction", 0, 80, .2)])
def test_saved_presets(setting, pitch, fov, distortion):
    key = {"t": 0, "pitch": pitch, "fov": fov, "distortion": distortion}
    clip = {"keyframes": [key]}
    assert f.verified(clip, 0, 30, setting, None)
    key["distortion"] += .01
    assert not f.verified(clip, 0, 30, setting, None)


def test_save_retries_readback_without_toggling_twice(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    st = SimpleNamespace(click=Mock())
    player = SimpleNamespace(frame=lambda: 0, running=lambda: False, fps=30, scale=1, state=("editor",),
                             check=lambda: None)
    clip = {"clip_id": "first", "timeline": [0, 3], "type": "PanoramaVideo", "view_mode": "free view",
            "stabilize": True, "horizon_correct": True}
    updated = {**clip, "horizon_correct": False}
    controls = {name: {"checked": True, "enabled": True, "box": (20, 20, 40, 40)}
                for name in ("rocksteady", "horizon")}
    monkeypatch.setattr(f, "Player", lambda *args: player)
    monkeypatch.setattr(f, "selection", lambda *args, **kwargs: ([], [0]))
    monkeypatch.setattr(f, "switches", lambda st: controls)
    monkeypatch.setattr(f.ui, "inspector", lambda *args: None)
    monkeypatch.setattr(f.ui, "editor", Mock(side_effect=[f.COMError(-2147220991, "stale", None), player.state]))
    monkeypatch.setattr(f.draft, "load", lambda pid: (None, updated if st.click.called else clip))
    monkeypatch.setattr(f.draft, "summarize", lambda c: {"tracks": [{"type": 1, "id": "video", "clips": [c]}]})
    monkeypatch.setattr(f.draft, "backup", lambda pid: "test")
    monkeypatch.setattr(f.time, "sleep", lambda _: None)
    result = f.change(st, 1, 0, "horizon", False)
    assert result["status"] == "verified" and not result["horizon"]
    st.click.assert_called_once()


def test_key_navigation_ignores_outside_trim_and_exclusive_end():
    clip = {"timeline": [3, 6], "keyframes": [{"t": t} for t in [-2, 0, 1, 2, 3]]}
    assert f.neighbors(clip, 120, 30) == (90, 150, True)
    assert f.neighbors(clip, 105, 30) == (90, 120, False)
    assert f.neighbors(clip, 90, 30) == (None, 120, True)
    assert f.neighbors(clip, 151, 30) == (150, None, False)
    with pytest.raises(gui.StudioError):
        f.neighbors({**clip, "speed_type": 3}, 120, 30)
    clip["keyframes"].append({"t": 1.001})
    with pytest.raises(gui.StudioError):
        f.neighbors(clip, 120, 30)


def test_animation_codes_follow_the_studio_grid():
    assert sorted(f.EASING.values()) == list(enumerate([0, 3, 8, 7, 37, 9, 1]))


def test_apply_all_includes_last_key_and_other_clips():
    a = {"view_mode": "free view", "keyframes": [{"ease": 1}, {"ease": 3}]}
    b = {"view_mode": "free view", "keyframes": [{"ease": 7}]}
    keys = f.all_keys([a, b])
    assert [k["ease"] for k in keys] == [1, 3, 7]
    keys[-1]["ease"] = 1
    assert b["keyframes"][0]["ease"] == 1
    for extra in ({"view_mode": "camera view"}, {"keyframes": []}, {"keyframe_groups": ["track"]},
                  {"speed_type": 3}, {"speed": 2}):
        with pytest.raises(gui.StudioError):
            f.all_keys([a, {**b, **extra}])


def test_magnifiers_preserve_orientation():
    key = {"t": 0, "yaw": 59, "pitch": -37, "roll": 0, "ease": 3, "fov": 58, "distortion": .35}
    larger = {**key, "fov": 64.5, "distortion": .4}
    assert f.lens_changed(key, larger, 1)
    assert f.lens_changed(larger, key, -1)
    assert not f.lens_changed(key, larger, -1)
    assert not f.lens_changed(key, {**larger, "yaw": 40}, 1)


@pytest.mark.parametrize("clip_id,count,groups", [("other", 1, []), ("test", 0, []), ("test", 2, []),
                                                  ("test", 1, [{"type": "tracking"}])])
def test_clear_guards_before_click(monkeypatch, clip_id, count, groups):
    clip = {"clip_id": "test", "keyframes": [{"t": 0}], "keyframe_groups": groups}
    monkeypatch.setattr(f, "active", lambda *args: (None, {}, [clip], 0, 0, {}))
    with pytest.raises(gui.StudioError):
        f.clear_keys(None, 1, 0, clip_id, count)


@pytest.mark.parametrize("case", ["first", "retry", "missing", "ambiguous", "reordered", "spacing"])
def test_verify_menu_labels_before_switching_perspectives(case):
    from unittest.mock import Mock

    st = Mock()
    rows = [("Vista de cámara", (2031, 172, 2124, 183)), ("Vista libre", (2031, 227, 2088, 238)),
            ("Bloqueo de dirección", (2031, 282, 2155, 296))]
    damaged = [("istadecámara", rows[0][1]), *rows[1:]]
    if case == "missing":
        rows = damaged
    elif case == "ambiguous":
        rows += [rows[1]]
    elif case == "reordered":
        rows[0], rows[1] = (rows[1][0], rows[0][1]), (rows[0][0], rows[1][1])
    elif case == "spacing":
        rows[1] = ("Vista libre", (2031, 191, 2088, 202))
    st.ocr.side_effect = [damaged if case == "retry" else rows, rows]
    if case in ("first", "retry"):
        result = f.perspective_choices(st, (1986, 160, 2274, 331), 1)
        assert result["free view"] == rows[1][1]
        assert [c.args[0][0] for c in st.ocr.call_args_list] == ([2029, 2037] if case == "retry" else [2029])
    else:
        with pytest.raises(gui.StudioError):
            f.perspective_choices(st, (1986, 160, 2274, 331), 1)
    st.shot.assert_called_once()
    st._send.assert_not_called()


def test_perspective_requires_unambiguous_mode_label():
    box = (10, 20, 200, 30)
    assert f.mode_label([("Vista de cámara", box)], "camera view") == box
    assert f.mode_label([("Bloqueodedirección", box)], "direction lock") == box
    with pytest.raises(gui.StudioError):
        f.mode_label([("Free view", box), ("Vista libre", box)], "free view")
    with pytest.raises(gui.StudioError):
        f.mode_label([("Camera View", box)], "free view")


def test_selection_order_and_duplicates():
    clips = [{"clip_id": k} for k in ("a", "b", "c")]
    assert f.selection_indices(clips, ["b", "c"]) == [1, 2]
    assert f.selection_indices(clips, []) == []
    for bad in (["b", "a"], ["x"], ["a", "c"], ["b", "b"], ["c", "a"]):
        with pytest.raises(ValueError):
            f.selection_indices(clips, bad)
    with pytest.raises(gui.StudioError):
        f.selection_indices(clips+clips, ["a"])


def test_marquee_requires_blank_space_and_skips_playhead():
    from PIL import Image, ImageDraw

    image = Image.new("L", (720, 480), 32)
    boxes = [(92, 250, 104, 264), (143, 250, 155, 264), (551, 250, 563, 264)]
    assert f.marquee(image, boxes, [0, 1]) == ((98, 223), (155, 270))
    assert f.marquee(image, boxes, [1]) == ((149, 223), (155, 270))
    assert f.marquee(image, boxes, []) == ((98, 223), (102, 199))
    ImageDraw.Draw(image).line((98, 130, 98, 310), fill=220)
    assert f.marquee(image, boxes, [0, 1])[0] == (94, 223)
    assert f.marquee(image, boxes, [])[0] == (102, 223)
    ImageDraw.Draw(image).rectangle((90, 200, 200, 240), fill=80)
    with pytest.raises(gui.StudioError):
        f.marquee(image, boxes, [0, 1])
    assert f.marquee(image, boxes, [])[0] == (557, 223)


@pytest.mark.parametrize("active", [False, True])
def test_one_soundtrack_uses_both_edges_and_handles_the_playhead(active):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (410, 180), (25, 25, 26))
    draw = ImageDraw.Draw(image)
    draw.rectangle((180, 90, 243, 145), fill=(46, 39, 109))
    if active:
        draw.line((180, 90, 243, 90), fill="white")
        draw.line((180, 144, 243, 144), fill="white")
    draw.line((207, 32, 207, 161), fill="gray", width=2)
    assert f.soundtrack_band(image, 90) == ((211, 118), active)
    draw.rectangle((286, 90, 372, 145), fill=(46, 39, 109))
    with pytest.raises(gui.StudioError, match="visible"):
        f.soundtrack_band(image, 90)


def test_one_ambiguous_audio_edge_is_not_a_selection():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (400, 180), (25, 25, 26))
    draw = ImageDraw.Draw(image)
    with pytest.raises(gui.StudioError):
        f.soundtrack_band(image, 90)
    draw.rectangle((180, 90, 243, 145), fill=(46, 39, 109))
    draw.line((180, 90, 243, 90), fill="white")
    with pytest.raises(gui.StudioError, match="outline"):
        f.soundtrack_band(image, 90)


def test_verify_manual_pose_in_a_mixed_sequence_above_music():
    from copy import deepcopy

    shot = {"type": "PanoramaVideo", "timeline": [4, 9], "keyframes": [
        {"t": 0, "yaw": 0, "ease": 3}, {"t": 1, "yaw": 0, "ease": 0}]}
    old = {"tracks": [{"clips": [{"type": "VideoClip"}, shot]},
                      {"clips": [{"type": "AudioClip", "timeline": [1, 6]}]}]}
    after = deepcopy(old)
    changed = after["tracks"][0]["clips"][1]
    changed["keyframes"][1]["yaw"] = 15
    assert f.view_change(old, after, 1, "yaw", 30, 30)
    changed["keyframes"][1]["ease"] = 3
    assert not f.view_change(old, after, 1, "yaw", 30, 30)
    changed["keyframes"][1]["ease"] = 0
    after["tracks"][1]["clips"][0]["timeline"] = [2, 7]
    assert not f.view_change(old, after, 1, "yaw", 30, 30)


@pytest.mark.parametrize("group_type", [1, 2, 3, None])
def test_selection_avoids_seeking_on_movement_tracking_and_region_bars(monkeypatch, group_type):
    from unittest.mock import Mock
    from PIL import Image

    st = Mock()
    st.shot.return_value = Image.new("RGB", (720, 480), (32, 32, 32))
    shot = {"clip_id": "video", "type": "PanoramaVideo"}
    if group_type:
        shot["keyframe_groups"] = [{"type": group_type}]
    summary = {"tracks": [{"clips": [shot]}]}
    player = Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 180
    boxes = [(106, 250, 176, 264)]
    monkeypatch.setattr(f, "Player", lambda *_: player)
    monkeypatch.setattr(f.draft, "load", lambda _: (None, summary))
    monkeypatch.setattr(f.draft, "summarize", lambda data: data)
    monkeypatch.setattr(f, "selection", Mock(side_effect=[(boxes, []), (boxes, []), (boxes, [0])]))
    monkeypatch.setattr(f.time, "sleep", lambda _: None)
    drag = Mock()
    monkeypatch.setattr(f.ui, "_drag", drag)
    assert f.select_ids(st, 1, ["video"])["frame"] == 180
    if group_type:
        drag.assert_called_once_with(st, st.hwnd, (112, 223), (118, 270))
        st.click.assert_not_called()
    else:
        drag.assert_not_called()
        st.click.assert_called_once_with(141, 285)


@pytest.mark.parametrize("outcome", ["recovered", "moved", "timeout", "wrong_window"])
def test_busy_selection_rechecks_without_a_second_gesture(monkeypatch, outcome):
    from types import SimpleNamespace
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.side_effect = [10, 10, 11 if outcome == "moved" else 10]
    busy = gui.StudioNotResponding(gui.NOT_RESPONDING)
    player.check.side_effect = [None, busy, gui.StudioError("wrong window") if outcome == "wrong_window" else None]
    summary = {"tracks": [{"clips": [{"clip_id": "video", "type": "PanoramaVideo"}]}]}
    boxes = [(106, 250, 176, 264)]
    monkeypatch.setattr(f, "Player", lambda *_: player)
    monkeypatch.setattr(f.draft, "load", lambda _: (None, summary))
    monkeypatch.setattr(f.draft, "summarize", lambda data: data)
    monkeypatch.setattr(f, "selection", Mock(side_effect=[(boxes, []), (boxes, []), (boxes, [0])]))
    clock = Mock(side_effect=[0, 16 if outcome == "timeout" else 2])
    monkeypatch.setattr(f, "time", SimpleNamespace(monotonic=clock, sleep=Mock()))
    if outcome == "recovered":
        assert f.select_ids(st, 1, ["video"])["frame"] == 10
    else:
        with pytest.raises(gui.StudioError):
            f.select_ids(st, 1, ["video"])
    st.click.assert_called_once_with(141, 285)


def test_clear_selection_checks_the_entire_vertical_drag():
    from PIL import Image, ImageDraw

    image = Image.new("L", (720, 480), 32)
    boxes = [(92, 250, 104, 264), (143, 250, 155, 264)]
    ImageDraw.Draw(image).line((90, 201, 111, 201), fill=220)
    assert f.marquee(image, boxes, []) == ((149, 223), (153, 199))
    with pytest.raises(gui.StudioError):
        f.marquee(image, boxes[:1], [])
    with pytest.raises(gui.StudioError):
        f.marquee(image, [(92, 50, 104, 64)], [])


@pytest.mark.parametrize("final_frame,message", [(110, "moved from frame 0 to 110"), (0, "selection at frame 0")])
def test_failed_clear_reports_frame_or_selection_without_retry(monkeypatch, final_frame, message):
    from PIL import Image
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    st.shot.return_value = Image.new("L", (720, 480), 32)
    player.running.return_value = False
    player.frame.side_effect = [0, 0, final_frame]
    summary = {"tracks": [{"clips": [{"clip_id": "video", "type": "VideoClip"}]}]}
    monkeypatch.setattr(f, "Player", lambda *_: player)
    monkeypatch.setattr(f.draft, "load", lambda _: (None, summary))
    monkeypatch.setattr(f.draft, "summarize", lambda data: data)
    monkeypatch.setattr(f, "selection", lambda *args, **kw: ([(92, 250, 104, 264)], [0]))
    monkeypatch.setattr(f.time, "sleep", lambda _: None)
    drag = Mock()
    monkeypatch.setattr(f.ui, "_drag", drag)
    with pytest.raises(gui.StudioError, match=message):
        f.select_ids(st, 1, [])
    drag.assert_called_once_with(st, st.hwnd, (98, 223), (102, 199))


@pytest.mark.parametrize("case", ["ok", "stale", "caption", "audio", "selected_title"])
def test_layered_stabilization_checks_selection_and_raw_data(monkeypatch, case):
    from copy import deepcopy
    from unittest.mock import Mock

    clip = dict(clip_id="osv", type="PanoramaVideo", timeline=[0, 3], view_mode="free view",
                stabilize=True, horizon_correct=True, keyframes=[])
    summary = dict(tracks=[
        dict(id="vid", type=1, clips=[clip]),
        dict(id="text", type=3, clips=[dict(clip_id="caption", type="TextClip")]),
        dict(id="sound", type=2, clips=[dict(clip_id="wav", type="AudioClip", audio={"extracted": False})]),
    ])
    original = dict(data=dict(nodes=[
        dict(id="text", __type__="Track"), dict(id="sound", __type__="Track"),
        dict(id="caption", __type__="TextClip", parent_id="text", opacity=1.),
        dict(id="wav", __type__="AudioClip", parent_id="sound", gain=.7),
    ]))
    altered = deepcopy(original)
    if case in ("stale", "caption"):
        altered["data"]["nodes"][2]["opacity"] -= .00001
    if case == "audio":
        altered["data"]["nodes"][3]["gain"] += .00001
    saved = deepcopy(summary)
    saved["tracks"][0]["clips"][0]["horizon_correct"] = False
    st, player = Mock(), Mock(fps=30, scale=1)
    player.frame.return_value = 30
    player.running.return_value = False
    controls = {"rocksteady": {"box": (100, 10, 146, 30)},
                "horizon": {"box": (100, 40, 146, 60), "enabled": True, "checked": True}}
    monkeypatch.setattr(f, "Player", lambda *_: player)
    monkeypatch.setattr(f, "switches", lambda *_: controls)
    monkeypatch.setattr(f.ui, "inspector", Mock())
    monkeypatch.setattr(f.ui, "editor", lambda *_: player.state)
    monkeypatch.setattr(f, "layer_selection", lambda *_: ([], [] if case == "selected_title" else [0]))
    monkeypatch.setattr(f.draft, "load", Mock(side_effect=[
        (None, original), (None, original), (None, altered if case == "stale" else original), (None, altered)]))
    monkeypatch.setattr(f.draft, "summarize", lambda _: saved if st.click.called else summary)
    monkeypatch.setattr(f.draft, "backup", Mock(return_value="copy"))
    monkeypatch.setattr(f.time, "sleep", Mock())
    if case == "ok":
        assert f.change(st, 1, 30, "horizon", False)["status"] == "verified"
    else:
        with pytest.raises(gui.StudioError):
            f.change(st, 1, 30, "horizon", False)
    assert st.click.call_count == int(case not in ("stale", "selected_title"))


@pytest.mark.parametrize("case", ["visible", "tooltip", "stale", "blocked", "displaced"])
def test_magnifier_refreshes_obscured_zoom_without_a_relative_click(monkeypatch, case):
    from unittest.mock import Mock

    clip = dict(clip_id="osv", type="PanoramaVideo")
    summary = {"tracks": [dict(type=1, id="video", clips=[clip])]}
    controls = {"rocksteady": {"box": (100, 25, 180, 43)}}
    st, player = Mock(), Mock(pid=1, scale=1)
    player.running.return_value = False
    player.frame.return_value = 30
    st.dialogs.return_value = []
    st.overlay.return_value = None
    digit = [("131.50", (295, 221, 330, 231))]
    covered = [("Corrección", (290, 212, 330, 221))]
    displaced = [("131.50", (295, 211, 330, 221))]
    st.ocr.side_effect = [digit if case == "visible" else covered,
                         covered if case == "blocked" else displaced if case == "displaced" else digit]
    select = Mock()
    monkeypatch.setattr(f.timeline, "select_layer", select)
    monkeypatch.setattr(f, "layer_selection", Mock(side_effect=[([], [0]), ([], []), ([], [0])]))
    monkeypatch.setattr(f, "switches", lambda *_: controls)
    monkeypatch.setattr(f.ui, "inspector", Mock())
    monkeypatch.setattr(f.draft, "load", lambda _: (None, {"changed": True} if case == "stale" else {}))
    args = st, player, summary, 0, controls, 30, {}
    if case in ("visible", "tooltip"):
        f.reveal_zoom(*args)
    else:
        with pytest.raises(gui.StudioError):
            f.reveal_zoom(*args)
    assert [c.args[-1] for c in select.call_args_list] == ([] if case in ("visible", "stale") else [[], ["osv"]])
    st._send.assert_not_called()
