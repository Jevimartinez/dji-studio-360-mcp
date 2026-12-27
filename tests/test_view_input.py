from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from PIL import Image, ImageDraw

from dji360 import framing, gui, player_zoom, view_input as entry


@pytest.mark.parametrize("field,value,text", [
    ("yaw", -157, "-157"), ("yaw", 165., "165"), ("pitch", 16.5, "16.500"),
    ("roll", 6.7, "06.700"), ("fov", 75.5, "75.500"), ("fov", 150, "150"),
    ("yaw", 99.9, "99.900"), ("distortion", .63, "00.630"), ("distortion", .01, "00.010"),
    ("yaw", -.0, "0"), ("distortion", 1., "1"),
])
def test_six_character_popup(field, value, text):
    assert entry.plan(field, value) == (text, 0)


@pytest.mark.parametrize("field,value", [
    ("yaw", True), ("yaw", None), ("pitch", 91), ("roll", -181), ("distortion", .123),
    ("yaw", -.51), ("fov", 110.21), ("yaw", 1.01), ("yaw", float("nan")), ("roll", float("inf")),
    ("fov", 19), ("distortion", "0.5"), ("zoom_plus", None), ("rocksteady", True),
    ("asteroid", None), ("reset_static", None),
])
def test_invalid_entry_stops_before_studio(field, value):
    with pytest.raises(ValueError):
        framing.change(None, 1, 0, field, value, via="input")


def test_unknown_method_stops_before_studio():
    with pytest.raises(ValueError):
        framing.change(None, 1, 0, "yaw", 17, via="other")


def sample(p):
    return dict(p=p, v=[.1, .2, .3, 60., .65], e=3)


@pytest.mark.parametrize("scope", ["static", "manual_key", "region_key", "movement_key"])
@pytest.mark.parametrize("field,index", [("yaw", 1), ("fov", 3), ("distortion", 4)])
def test_accept_only_the_requested_raw_axis(scope, field, index):
    shot = dict(id="shot", __type__="PanoramaVideo")
    target = player_zoom.Target(scope, "n", None if scope == "static" else 1)
    node = dict(id="n", __type__="PanoramaViewData", view_param=sample(0)["v"], view_offset=[0.]*5)
    if scope != "static":
        node = dict(id="n", __type__="PanoramaViewKeyframes", keyframes=[sample(i) for i in range(3)])
    doc = dict(data=dict(nodes=[shot, node, dict(id="t", __type__="TransformFilter", scale_x=1.)]))

    def capture(d):
        return entry.capture(d, "shot", target, field)

    before = capture(doc)
    saved = deepcopy(doc)
    current = saved["data"]["nodes"][1]
    vector = current["view_offset"] if scope == "static" else current["keyframes"][1]["v"]
    vector[index] += .1
    goal = capture(saved)[0][field]

    def matches():
        return entry.matches(before, capture(saved), field, goal)

    assert matches()
    assert not entry.matches(before, before, field, before[0][field])
    assert not entry.matches(before, capture(saved), field, goal+.001)
    for axis in set(range(5))-{index}:
        original = vector[axis]
        vector[axis] += .0000001
        assert not matches()
        vector[axis] = original
    saved["data"]["nodes"][2]["scale_x"] = .9
    assert not matches()
    saved["data"]["nodes"][2]["scale_x"] = 1.
    if scope == "static":
        current["view_param"][0] += .00001
    else:
        current["keyframes"][2]["v"][1] += .000001
    assert not matches()


def test_entry_never_accepts_a_tracking_group():
    target = player_zoom.Target("tracking_group", "g", 0)
    doc = dict(data=dict(nodes=[dict(id="shot", __type__="PanoramaVideo"),
                                dict(id="g", __type__="PanoramaKeyframeGroup", keyframes=[sample(0)])]))
    with pytest.raises(gui.StudioError, match="tracked path"):
        entry.capture(doc, "shot", target, "fov")


def test_metadata_is_only_permitted_for_fov():
    before = (dict(fov=60., yaw=0.), {}, None, None)
    assert entry.matches(before, (dict(fov=70., yaw=0.), {}, "created", "1"), "fov", 70.)
    assert not entry.matches(before, (dict(fov=60., yaw=3.), {}, "created", "1"), "yaw", 3.)
    existing = (*before[:2], "existing", "0")
    assert not entry.matches(existing, (dict(fov=70., yaw=0.), {}, "other", "1"), "fov", 70.)


def field_image(text):
    image = Image.new("L", (52, 24), 30)
    draw = ImageDraw.Draw(image)
    draw.line((43, 4, 43, 19), fill=255)
    draw.text((10, 4), text, fill=255)
    return image


@pytest.fixture
def popup(monkeypatch):
    state = (11, 12, None, (1,), (-125, -110, 1795, 922), ())
    box = (65, 20, 117, 44)
    st = Mock(hwnd=11)
    st.rect.return_value = state[4]
    st.rel.return_value = box
    st.dialogs.return_value = [SimpleNamespace(ClassName="QQuickPopupItem", ProcessId=12)]
    st.overlay.return_value = None
    st.shot.return_value.crop.side_effect = [field_image(t) for t in ("60.0", "", "75.500")]
    monkeypatch.setattr(entry.ui, "identity", Mock(return_value=(*state[:-1], (box,))))
    monkeypatch.setattr(entry.time, "sleep", Mock())
    send = Mock(return_value=True)
    monkeypatch.setattr(entry.gui._user32, "PostMessageW", send)
    return st, SimpleNamespace(state=state), send


def test_replace_digits_only_in_target_window(popup):
    st, player, send = popup
    guard = Mock()
    entry.enter(st, player, (80, 32), "75.500", guard)
    st.click.assert_called_once_with(80, 32)
    assert guard.call_count == 3
    assert send.call_args_list == [call(11, 256, 8, 0x000E0001), call(11, 257, 8, 0xC00E0001)]*7 + [
        call(11, 258, ord(ch), 1) for ch in "75.500"]
    st.press_enter.assert_called_once()


@pytest.mark.parametrize("case", ["missing", "extra", "type", "owner", "overlay", "position", "identity",
                                  "empty", "uncleared", "dropped", "send", "guard", "popup_closed"])
def test_failed_popup_checks_never_submit(popup, case):
    st, player, send = popup
    guard = Mock()
    if case == "missing":
        st.dialogs.return_value.clear()
    if case == "extra":
        st.dialogs.return_value.append(Mock())
    if case == "type":
        st.dialogs.return_value[0].ClassName = "Other"
    if case == "owner":
        st.dialogs.return_value[0].ProcessId = 777
    if case == "overlay":
        st.overlay.return_value = 23
    if case == "position":
        st.rel.return_value = (64, 20, 128, 44)
    if case == "identity":
        entry.ui.identity.return_value = player.state
    if case == "empty":
        st.shot.return_value.crop.side_effect = [field_image("")]
    if case == "uncleared":
        st.shot.return_value.crop.side_effect = [field_image("60"), field_image("6")]
    if case == "dropped":
        st.shot.return_value.crop.side_effect = [field_image("60"), field_image(""), field_image("")]
    if case == "send":
        send.return_value = False
    if case == "guard":
        guard.side_effect = [None, None, gui.StudioError("stale")]
    if case == "popup_closed":
        st.dialogs.side_effect = [st.dialogs.return_value]*3+[[]]
    with pytest.raises(gui.StudioError):
        entry.enter(st, player, (80, 32), "75.500", guard)
    if case in {"missing", "extra", "type", "owner", "overlay", "position", "identity", "empty"}:
        send.assert_not_called()
    if case == "uncleared":
        assert all(c.args[1] != 258 for c in send.call_args_list)
    st.press_enter.assert_not_called()


@pytest.mark.parametrize("field,value,text,pixels", [
    ("yaw", -127.3, "10.700", -138), ("pitch", -.1, "10.900", -11),
    ("roll", 179.9, "90.900", 89), ("pitch", -89.9, "10.100", -100),
    ("fov", 100.1, "90.100", 10), ("fov", 149.9, "90.900", 59),
])
def test_long_decimal_plan_stays_inside_limits(field, value, text, pixels):
    assert entry.plan(field, value) == (text, pixels)
    assert float(text)+pixels == pytest.approx(value)
    assert len(text) == 6 and abs(pixels) >= 10


@pytest.mark.parametrize("case", ["verified", "stale", "mismatch", "timeout", "wrong_editor",
                                  "anchor", "offscreen", "guard", "single"])
def test_verify_intermediate_before_any_field_drag(monkeypatch, case):
    st, player, guard = Mock(), Mock(pid=1), Mock()
    st.shot.return_value.size = (1920, 1080) if case != "offscreen" else (1600, 1080)
    original, saved = {"data": "before"}, {"data": "after"}
    before = (dict(fov=90.4 if case == "anchor" else 60), {}, None, None)
    middle = (dict(fov=90.4), {"unexpected": True} if case == "mismatch" else {}, None, None)
    monkeypatch.setattr(entry, "enter", Mock())
    monkeypatch.setattr(entry, "capture", Mock(return_value=middle))
    monkeypatch.setattr(entry.ui, "_drag", Mock())
    monkeypatch.setattr(entry.ui, "editor", Mock(return_value=None if case == "wrong_editor" else player.state))
    monkeypatch.setattr(entry, "time", Mock())
    entry.time.monotonic.side_effect = range(100)
    monkeypatch.setattr(entry.draft, "load", Mock(return_value=(None, original)))
    if case != "timeout":
        entry.draft.load.side_effect = [OSError(), (None, original), (None, saved)]
    if case == "guard":
        guard.side_effect = gui.StudioError("stale")
    if case == "stale":
        player.check.side_effect = gui.StudioError("stale")
    args = (st, player, (1580, 333), "90.400", 0 if case == "single" else 49, guard,
            original, before, "shot", None, "fov")
    if case in ("verified", "anchor"):
        assert entry.apply(*args) == (1 if case == "anchor" else 2)
        guard.assert_called_once_with(original if case == "anchor" else saved)
        entry.ui._drag.assert_called_once_with(st, st.hwnd, (1580, 333), (1629, 333))
    elif case == "single":
        assert entry.apply(*args) == 1
        entry.ui._drag.assert_not_called()
        entry.draft.load.assert_not_called()
    else:
        with pytest.raises((gui.StudioError, ValueError)):
            entry.apply(*args)
        entry.ui._drag.assert_not_called()
    assert entry.enter.call_count == (0 if case in ("offscreen", "anchor") else 1)


@pytest.mark.parametrize("setting", list(framing.FIELDS))
def test_every_display_value_has_an_exact_in_range_plan(setting):
    low, high = framing.FIELDS[setting][2:4]
    precision = 100 if setting == "distortion" else 10
    for units in range(low*precision, high*precision+1):
        value = units/precision
        text, pixels = entry.plan(setting, value)
        assert len(text) <= 6 and low <= float(text) <= high
        assert abs(float(text)+pixels-value) < 1e-10
        assert not pixels or 10 <= abs(pixels) <= 190
        if "." in text:
            assert text[2] == "." and len(text) == 6 and text[:2].isdigit() and text[3:].isdigit()
