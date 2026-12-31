from copy import deepcopy
from unittest.mock import Mock, call

import pytest

from dji360 import gui, player_zoom as zoom


def sample(fov=60., distortion=1., time=0):
    return dict(p=time, v=[.2, .4, .1, fov, distortion], e=3)


def fixture(scope):
    nodes = [
        dict(id="shot", __type__="PanoramaVideo", freedom_kfs_id="key", freedom_view_id="pose"),
        dict(id="key", __type__="PanoramaViewKeyframes", parent_id="shot"),
        dict(id="pose", __type__="PanoramaViewData", parent_id="shot", view_param=sample()["v"]),
        dict(id="settings", __type__="DraftSettings"),
        dict(id="audio", __type__="AudioClip", gain=.713),
        dict(id="tx", __type__="TransformFilter", scale_x=1., scale_y=1.),
    ]
    doc = dict(data=dict(nodes=nodes))
    if scope == "static":
        return doc, zoom.Target("static", "pose", None)
    if scope == "manual_key":
        node = nodes[1]
    else:
        node = dict(id="group", parent_id="key", __type__="PanoramaKeyframeGroup")
        nodes.append(node)
    node["keyframes"] = [sample(60., .8, 0), sample(69., .5, 33333), sample(75., .9, 66667)]
    return doc, zoom.Target(scope, node["id"], 1)


def updated(original, target, steps):
    doc = deepcopy(original)
    nodes = doc["data"]["nodes"]
    node = next(n for n in nodes if n["id"] == target.node_id)
    if target.scope == "static":
        f, d = zoom.lens(node["view_param"], steps)
        node["view_offset"] = [0., 0., 0., f-60., d-1.]
    else:
        for i, key in enumerate(node["keyframes"]):
            if target.scope == "tracking_group" or i == target.index:
                key["v"][3:] = zoom.lens(key["v"], steps)
    nodes[0]["metadata_id"] = "meta"
    nodes.append(dict(id="meta", __type__="Metadata", parent_id="shot", entries={"clip.fovChanged": "1"}))
    return doc


@pytest.mark.parametrize("steps,fov,d", [(1, 54.58333, .958333), (-2, 70.83333, 1.), (24, 20., 0.),
                                         (-24, 150., 1.), (0, 60., 1.)])
def test_native_wheel_range(steps, fov, d):
    assert zoom.lens(sample()["v"], steps) == pytest.approx((fov, d), abs=.00001)


@pytest.mark.parametrize("scope", ["static", "manual_key", "movement_key", "region_key", "tracking_group"])
@pytest.mark.parametrize("steps", [-3, 1, 4])
def test_verify_only_active_lens(scope, steps):
    doc, target = fixture(scope)
    saved = updated(doc, target, steps)
    copy = deepcopy(saved)
    saved["data"]["nodes"].reverse()
    first = zoom.snapshot(doc, "shot", target)
    last = zoom.snapshot(saved, "shot", target)
    assert zoom.verify(first, last, steps, False)
    assert not zoom.verify(first, last, -steps, False)
    assert not zoom.verify(first, first, steps, False)
    assert len(last[0]) == (3 if scope == "tracking_group" else 1)
    assert copy["data"]["nodes"] == saved["data"]["nodes"][::-1]


@pytest.mark.parametrize("change", ["sound", "scale", "metadata", "yaw", "ease", "neighbor", "time",
                                    "globe", "hidden_pose", "partial", "wrong_delta", "distortion"])
def test_verify_rejects_all_unrelated_changes(change):
    doc, target = fixture("tracking_group" if change == "partial" else "manual_key")
    saved = updated(doc, target, 1)
    nodes = saved["data"]["nodes"]
    keys = next(n for n in nodes if n["id"] == target.node_id)["keyframes"]
    if change == "sound":
        nodes[4]["gain"] += .00001
    if change == "scale":
        nodes[5]["scale_x"] = .9
    if change == "metadata":
        nodes[-1]["entries"]["other"] = "0"
    if change == "yaw":
        keys[1]["v"][1] += .000001
    if change == "ease":
        keys[1]["e"] = 1
    if change == "neighbor":
        keys[0]["v"][3] += .001
    if change == "time":
        keys[1]["p"] += 1
    if change == "globe":
        nodes[3]["panorama_gesture_mode"] = 1
    if change == "hidden_pose":
        nodes[2]["view_param"][0] += .000001
    if change == "partial":
        keys[0] = sample(60., .8)
    if change == "wrong_delta":
        keys[1]["v"][3] += .002
    if change == "distortion":
        keys[1]["v"][4] += .00002
    a, b = [zoom.snapshot(d, "shot", target) for d in (doc, saved)]
    assert not zoom.verify(a, b, 1, False)
    assert zoom.verify(a, b, 1, True) == (change == "globe")


def test_only_own_metadata_may_be_created():
    doc, target = fixture("static")
    saved = updated(doc, target, 1)
    saved["data"]["nodes"][4]["metadata_id"] = "meta"
    with pytest.raises(gui.StudioError, match="metadata"):
        zoom.snapshot(saved, "shot", target)


@pytest.mark.parametrize("steps", [True, -25, 25, .5])
def test_invalid_notches_never_touch_the_player(steps):
    with pytest.raises(ValueError):
        zoom.change(None, 1, "shot", 0, steps)


@pytest.mark.parametrize("stale", [False, True])
def test_direct_wheel_uses_signed_screen_coordinates_and_no_global_input(monkeypatch, stale):
    st = Mock()
    st.root.return_value.ProcessId = 12
    st.rect.return_value = (-250, -20, 750, 680)
    st.overlay.return_value = None
    overlay = Mock(NativeWindowHandle=42, ProcessId=12, AutomationId="playerOverlay")
    monkeypatch.setattr(zoom.gui.uia, "ControlFromHandle", lambda handle: overlay)
    win = Mock()
    monkeypatch.setattr(zoom.gui, "_user32", win)
    monkeypatch.setattr(zoom, "time", Mock())
    params = st, overlay, (50, 20, 250, 220), (50, 20, 250, 220), -1
    expected = [call.PostMessageW(42, 0x200, 0, (100 << 16) | 100)]
    if stale:
        with pytest.raises(gui.StudioError):
            zoom.wheel(*params, Mock(side_effect=gui.StudioError("stale")))
    else:
        zoom.wheel(*params, Mock())
        expected.append(call.PostMessageW(42, 0x20A, ((-120 & 65535) << 16), (100 << 16) | (-100 & 65535)))
    assert [c for c in win.method_calls if c[0] == "PostMessageW"] == expected


@pytest.fixture
def simulation(monkeypatch):
    doc, target = fixture("static")
    clip = dict(type="PanoramaVideo", clip_id="shot", view_mode="free view", speed=1,
                keyframes=[], timeline=[0., 4.], static_view=dict(fov=60., distortion=1.))
    summary = dict(tracks=[dict(type=1, id="video", clips=[clip])])
    player = Mock(pid=1, fps=30, scale=1)
    player.running.return_value = False
    player.frame.return_value = 10
    st = Mock()
    st.rel.return_value = (20, 10, 1060, 586)
    st.player.return_value = ((28, 10, 1052, 586), None)
    sent = Mock()
    st.saved = updated(doc, target, 1)
    st.player_state = player
    st.selection = [0]
    st.doc, st.clip = doc, clip
    st.delayed = 0

    def load(pid):
        if not sent.called:
            return None, doc
        if st.delayed:
            st.delayed -= 1
            return None, doc
        return None, st.saved

    def emit(*args):
        args[-1]()
        sent()

    monkeypatch.setattr(zoom, "Player", lambda *_: player)
    monkeypatch.setattr(zoom, "wheel", emit)
    monkeypatch.setattr(zoom.draft, "load", load)
    monkeypatch.setattr(zoom.draft, "summarize", lambda doc: summary)
    monkeypatch.setattr(zoom.draft, "backup", Mock(return_value="copy"))
    monkeypatch.setattr(zoom.framing, "video_selection", lambda *args: ([], st.selection))
    monkeypatch.setattr(zoom.timeline, "switch_state", lambda *args: False)
    monkeypatch.setattr(zoom, "time", Mock())
    zoom.time.monotonic.side_effect = range(500)
    return st, sent


def test_read_does_not_send_or_back_up(simulation):
    st, sent = simulation
    result = zoom.change(st, 1, "shot", 10)
    assert result["status"] == "read" and result["scope"] == "static"
    assert result["requested"] == result["previous"]
    zoom.draft.backup.assert_not_called()
    sent.assert_not_called()


@pytest.mark.parametrize("wait", [0, 10, 40])
def test_wait_for_one_save_without_replaying_wheel(simulation, wait):
    st, sent = simulation
    st.delayed = wait
    if wait < 20:
        result = zoom.change(st, 1, "shot", 10, 1)
        assert result["status"] == "verified" and result["backup"] == "copy"
        assert result["saved"]["fov"] == pytest.approx(54.583333)
    else:
        with pytest.raises(gui.StudioError, match="Backup"):
            zoom.change(st, 1, "shot", 10, 1)
    sent.assert_called_once()
    zoom.draft.backup.assert_called_once_with(1)


@pytest.mark.parametrize("case", ["frame", "playing", "speed", "flat", "camera", "wrong", "off_key", "group",
                                  "selection", "multiple", "duplicate", "moved", "unknown_mode"])
def test_failed_precondition_sends_nothing(simulation, case):
    st, sent = simulation
    if case == "frame":
        st.player_state.frame.return_value = 9
    if case == "playing":
        st.player_state.running.return_value = True
    if case == "speed":
        st.clip["speed_type"] = 3
    if case == "flat":
        st.clip["type"] = "VideoClip"
    if case == "camera":
        st.clip["view_mode"] = "camera view"
    if case == "off_key":
        st.clip.pop("static_view")
        st.clip["keyframes"] = [dict(t=1.)]
    if case == "selection":
        st.selection = []
    if case == "multiple":
        st.selection = [0, 1]
    if case == "duplicate":
        st.doc["data"]["nodes"].append(dict(id="tx", __type__="TransformFilter"))
    if case == "moved":
        st.rel.side_effect = [(20, 10, 1060, 586), (20, 10, 1060, 586), (21, 10, 1061, 586)]
    if case == "unknown_mode":
        st.doc["data"]["nodes"][3]["panorama_gesture_mode"] = 4
    with pytest.raises((gui.StudioError, ValueError)):
        zoom.change(st, 1, "other" if case == "wrong" else "shot", 10, 1, "g" if case == "group" else None)
    sent.assert_not_called()


def test_already_at_both_limits_never_emits_a_wheel(simulation):
    st, sent = simulation
    st.doc["data"]["nodes"][2]["view_param"][3:] = [150., 1.]
    st.clip["static_view"] = dict(fov=150., distortion=1.)
    assert zoom.change(st, 1, "shot", 10, -1)["status"] == "unchanged"
    sent.assert_not_called()


def tracked():
    doc, target = fixture("tracking_group")
    nodes = doc["data"]["nodes"]
    nodes[1]["group_refs"] = [{"g": target.node_id}]
    nodes[-1]["type"] = 2
    group = dict(id=target.node_id, type=2, source_in=0., source_out=.066667, samples=3, active_samples=2)
    clip = dict(clip_id="shot", type="PanoramaVideo", timeline=[0., .2], source_in=0., view_mode="free view",
                keyframes=[], keyframe_groups=[group], speed=1.)
    return doc, dict(tracks=[dict(type=1, id="video", clips=[clip])])


def test_tracked_zoom_keeps_hidden_samples_in_scope():
    doc, summary = tracked()
    idx, target = zoom.resolve(doc, summary, "shot", 1, "group", 30)
    assert idx == 0 and target == zoom.Target("tracking_group", "group", 1, 2)
    assert len(zoom.snapshot(doc, "shot", target)[0]) == 3
    for frame, group in [(1, None), (1, "missing"), (2, "group"), (2, None)]:
        with pytest.raises(gui.StudioError):
            zoom.resolve(doc, summary, "shot", frame, group, 30)


def test_manual_key_in_gap_requires_exact_time():
    doc, summary = tracked()
    doc["data"]["nodes"][1]["keyframes"] = [sample(time=100000)]
    summary["tracks"][0]["clips"][0]["keyframes"] = [dict(t=.1)]
    assert zoom.resolve(doc, summary, "shot", 3, None, 30)[1] == zoom.Target("manual_key", "key", 0)
    with pytest.raises(gui.StudioError):
        zoom.resolve(doc, summary, "shot", 4, None, 30)


def test_group_owned_by_another_channel_is_rejected():
    doc, summary = tracked()
    doc["data"]["nodes"].append(dict(id="other", __type__="PanoramaViewKeyframes", group_refs=[{"g": "group"}]))
    with pytest.raises(gui.StudioError):
        zoom.resolve(doc, summary, "shot", 0, "group", 30)


@pytest.mark.parametrize("steps,pixels", [(1, 4), (-2, -10), (0, True), (0, 1), (0, -1), (0, 4.5),
                                            (0, -2), (0, 2), (0, -61), (0, 61), (0, None)])
def test_bad_inspector_requests_are_rejected_before_touching_studio(steps, pixels):
    with pytest.raises(ValueError):
        zoom.change(None, 1, "shot", 0, steps, inspector_pixels=pixels)


@pytest.fixture
def inspector(simulation, monkeypatch):
    st, sent = simulation
    st.shot.return_value.size = (1920, 1080)
    st.ocr.side_effect = [[("Zoom", ())], [("183.0°", ())]]
    st.overlay.return_value = None
    st.dialogs.return_value = []
    controls = {"rocksteady": {"box": (1644, 186, 1736, 205)}}
    monkeypatch.setattr(zoom.framing, "switches", Mock(return_value=controls))
    monkeypatch.setattr(zoom.ui, "inspector", Mock())
    monkeypatch.setattr(zoom.ui, "_drag", Mock(side_effect=lambda *args: sent()))
    return st, sent


@pytest.mark.parametrize("pixels,fov,d", [(-17, 48.95, .915), (24, 75.6, 1.), (-4, 57.4, .98),
                                          (3, 61.95, 1.), (-60, 21., .7), (60, 99., 1.)])
def test_zoom_field_uses_relative_pixels_and_checks_both_components(inspector, pixels, fov, d):
    st, sent = inspector
    st.saved["data"]["nodes"][2]["view_offset"][3:] = [fov-60., d-1.]
    result = zoom.change(st, 1, "shot", 10, inspector_pixels=pixels)
    assert result["status"] == "verified" and result["inspector_pixels"] == pixels and not result["notches"]
    assert result["saved"] == pytest.approx(dict(fov=fov, distortion=d))
    assert result["requested"] == pytest.approx(result["saved"])
    zoom.ui._drag.assert_called_once_with(st, st.hwnd, (1854, 387), (1854+pixels, 387))
    zoom.ui.inspector.assert_called_once_with(st, 1, "video")
    sent.assert_called_once()


@pytest.mark.parametrize("problem", ["scale", "label", "value", "edge", "overlay", "dialog", "moved", "selection"])
def test_inspector_rechecks_field_and_selection_before_drag(inspector, problem):
    st, sent = inspector
    if problem == "scale":
        st.player_state.scale = 1.25
    if problem == "label":
        st.ocr.side_effect = [[("FOV", ())], [("183.0°", ())]]
    if problem == "value":
        st.ocr.side_effect = [[("Zoom", ())], []]
    if problem == "edge":
        st.shot.return_value.size = (1860, 1080)
    if problem == "overlay":
        st.overlay.return_value = 55
    if problem == "dialog":
        st.dialogs.return_value = [Mock()]
    if problem == "moved":
        zoom.framing.switches.side_effect = [zoom.framing.switches.return_value, {}]
    if problem == "selection":
        zoom.ui.inspector.side_effect = lambda *args: st.selection.clear()
    with pytest.raises((gui.StudioError, ValueError)):
        zoom.change(st, 1, "shot", 10, inspector_pixels=20)
    sent.assert_not_called()
    zoom.ui._drag.assert_not_called()


def test_wrong_inspector_step_is_not_replayed(inspector):
    st, sent = inspector
    with pytest.raises(gui.StudioError, match="Backup"):
        zoom.change(st, 1, "shot", 10, inspector_pixels=-10)
    sent.assert_called_once()
    zoom.ui._drag.assert_called_once()


@pytest.mark.parametrize("stale", [None, "clear", "reselect", "frame"])
def test_tracked_inspector_refreshes_pose_before_scrubbing(inspector, monkeypatch, stale):
    st, sent = inspector
    doc, summary = tracked()
    st.doc.update(doc)
    st.clip.update(summary["tracks"][0]["clips"][0])
    st.player_state.frame.return_value = 1
    st.saved = updated(doc, zoom.Target("tracking_group", "group", 1, 2), 6*24/200)

    def select(studio, pid, ids, *, soundtrack):
        assert studio == st and pid == 1 and soundtrack
        st.selection = [0] if ids else []
        if stale == ("reselect" if ids else "clear"):
            st.selection = [2]
        if stale == "frame":
            st.player_state.frame.return_value = 2

    choose = Mock(side_effect=select)
    monkeypatch.setattr(zoom.framing, "select_ids", choose)
    assert zoom.change(st, 1, "shot", 1, group_id="group")["status"] == "read"
    choose.assert_not_called()
    if stale:
        with pytest.raises(gui.StudioError):
            zoom.change(st, 1, "shot", 1, group_id="group", inspector_pixels=-6)
        sent.assert_not_called()
        zoom.draft.backup.assert_not_called()
        return
    result = zoom.change(st, 1, "shot", 1, group_id="group", inspector_pixels=-6)
    assert result["status"] == "verified"
    assert choose.call_args_list == [call(st, 1, [], soundtrack=True), call(st, 1, ["shot"], soundtrack=True)]
    sent.assert_called_once()


def test_layered_zoom_wheel_stops_before_touching_a_title(inspector, monkeypatch):
    st, sent = inspector
    doc, summary = tracked()
    summary["tracks"].append(dict(id="t", type=3, clips=[
        dict(type="TextClip", clip_id="caption", timeline=[0., .1])]))
    monkeypatch.setattr(zoom.draft, "summarize", lambda _: summary)
    monkeypatch.setattr(zoom.draft, "load", lambda _: (None, doc))
    with pytest.raises(gui.StudioError, match="inspector_pixels"):
        zoom.change(st, 1, "shot", 1, steps=1, group_id="group")
    zoom.draft.backup.assert_not_called()
    sent.assert_not_called()


@pytest.mark.parametrize("scope", ["static", "manual_key"])
def test_layered_framing_resolves_the_same_lens_and_protects_raw_caption(scope):
    doc, target = fixture(scope)
    keyframes = [] if scope == "static" else [dict(t=f/30) for f in range(3)]
    clip = dict(clip_id="shot", type="PanoramaVideo", timeline=[0, 3], source_in=0.,
                speed=1., view_mode="free view", keyframes=keyframes)
    if scope == "static":
        clip["static_view"] = {"fov": 60.}
    summary = dict(tracks=[
        dict(id="video", type=1, clips=[clip]),
        dict(id="text", type=3, clips=[dict(clip_id="caption", type="TextClip", timeline=[0, 2])]),
        dict(id="sound", type=2, clips=[dict(clip_id="audio", type="AudioClip", audio={"extracted": False})]),
    ])
    doc["data"]["nodes"].append(dict(id="caption", __type__="TextClip", size=22))
    assert zoom.tracking_view.layered_path(summary, "shot", None) == "framing"
    assert zoom.resolve(doc, summary, "shot", 1, None, 30, layers=True) == (0, target)
    before = zoom.snapshot(doc, "shot", target)
    saved = updated(doc, target, 1)
    assert zoom.verify(before, zoom.snapshot(saved, "shot", target), 1, False)
    saved["data"]["nodes"][-2]["size"] += .001
    assert not zoom.verify(before, zoom.snapshot(saved, "shot", target), 1, False)
