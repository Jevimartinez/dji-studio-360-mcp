import pytest

from dji360 import speed_graph as graph


P = [{"t": t, "rate": 1.0} for t in (0, 1.5, 3, 4.5, 6)]


def test_native_speed_coordinates_and_rounded_result():
    assert graph.point((1999, 414), 1, 6, 2.7, 4) == (2114, 396)
    assert graph.point((1999, 414), 1, 6, 1.5, .5) == (2063, 444)
    assert graph.validate("move", P, 1, None, .5, 1) == 1.5
    after = P.copy()
    after[2] = {"t": 2.695312, "rate": 4.0}
    assert graph.confirmed("move", P, after, 2, 2.7, 4, 1)
    assert not graph.confirmed("move", P, after, 2, 2.7, 3, 1)
    assert not graph.confirmed("move", P, after, 2, 2.5, 4, 1)
    after[1] = {"t": 1.5, "rate": .5}
    assert not graph.confirmed("move", P, after, 2, 2.7, 4, 1)


def test_changes_only_the_selected_speed_point():
    short = P[:2]+P[3:]
    assert graph.confirmed("remove", P, short, 2, None, None, 1)
    assert not graph.confirmed("remove", P, short, 1, None, None, 1)
    assert graph.confirmed("add", short, P, None, 3, None, 1)
    assert not graph.confirmed("add", short, P, None, 2.7, None, 1)
    assert graph.confirmed("reset", short, P, None, None, None, 1)


@pytest.mark.parametrize("cmd,index,seconds,rate", [
    ("move", 0, .7, .5), ("move", 2, 1.5, .5), ("move", 1, None, 10.1),
    ("move", -1, None, .8), ("move", 5, None, 1), ("move", 2, None, None),
    ("add", None, 3.01, None), ("add", None, 6, None), ("add", 1, 2, None),
    ("remove", 4, None, None), ("remove", 0, None, None), ("remove", 2, None, 1),
    ("reset", None, 1, None), ("status", 2, None, None)])
def test_bad_speed_point_inputs(cmd, index, seconds, rate):
    with pytest.raises(ValueError):
        graph.validate(cmd, P, index, seconds, rate, 1)


@pytest.mark.parametrize("code,name", list(enumerate(("custom", "montage", "hero_moment", "bullet_time",
                                                "jump", "fast_in", "fast_out"), start=1)))
def test_preset_is_checked_before_an_edit(code, name):
    clip = {"speed_type": 3, "curve_type": code, "curve_speeds": P}
    for action in ("status", "zoom_in", "zoom_out", "reset"):
        assert graph.preset_for(clip, action, None) == name
    for action in ("move", "remove", "add"):
        assert graph.preset_for(clip, action, name) == name
        if name != "custom":
            with pytest.raises(ValueError, match="expected_preset"):
                graph.preset_for(clip, action, None)
        else:
            assert graph.preset_for(clip, action, None) == name
    with pytest.raises(ValueError, match="changed"):
        graph.preset_for(clip, "move", "montage" if code != 2 else "jump")


@pytest.mark.parametrize("props", [
    {"curve_type": 0}, {"curve_type": 8}, {"curve_type": True}, {"speed_type": 1},
    {"curve_speeds": []}, {"curve_speeds": [P[0], P[0]]}, {"curve_speeds": P[::-1]},
    {"curve_speeds": [P[0], {"t": float("inf"), "rate": 1}]},
    {"curve_speeds": [P[0], {"t": 2, "rate": float("nan")}]}])
def test_bad_speed_graph_state(props):
    clip = {"speed_type": 3, "curve_type": 1, "curve_speeds": P, **props}
    with pytest.raises(ValueError):
        graph.preset_for(clip, "status", None)


@pytest.mark.parametrize("name", list(graph.DEFAULTS))
def test_reset_verifies_the_full_preset_at_source_duration(name):
    duration = 31.765067
    times, rates = graph.DEFAULTS[name]
    points = [{"t": int(duration*t*10000)/1e6, "rate": rate} for t, rate in zip(times, rates)]
    old = [{"t": 0, "rate": 1}, {"t": duration, "rate": 7}]
    args = old, points, None, None, None, 1, name
    assert graph.confirmed("reset", *args)
    if name != "custom":
        assert not graph.confirmed("reset", *args[:-1], "custom")
        assert not graph.confirmed("move", *args)
    points[1]["t"] += .001
    assert not graph.confirmed("reset", *args)
    points[1]["t"] -= .001
    points[1]["rate"] += .1
    assert not graph.confirmed("reset", *args)


def test_native_montage_move_preserves_other_rates_and_reports_pixel_rounding():
    old = [{"t": t, "rate": v} for t, v in zip(
        (0, 6.353013, 12.706026, 19.05904, 25.412053, 31.765067), (1, 1.2, 4, .5, 1, 1))]
    moved = [*old[:2], {"t": 12.656394, "rate": 7}, *old[3:]]
    assert graph.confirmed("move", old, moved, 2, old[2]["t"], 7, 1, "custom")
    assert not graph.confirmed("move", old, moved, 2, old[2]["t"], 7, 1, "montage")
    assert graph.confirmed("reset", moved, old, None, None, None, 1, "montage")


def test_selected_speed_point_requires_a_red_handle_not_just_a_curve():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (200, 200), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 99, 199, 100), fill="#f22443")
    assert not graph.selected_handle(image, (50, 100), 1)
    draw.ellipse((46, 96, 53, 103), fill="#f22443")
    draw.line((50, 0, 50, 199), fill="white")
    assert graph.selected_handle(image, (50, 100), 1)
    assert not graph.selected_handle(image, (57, 100), 1)


@pytest.mark.parametrize("red,minus,ok", [(True, True, True), (False, True, False), (True, False, False)])
def test_selecting_a_preset_point_can_highlight_custom_before_remove(monkeypatch, red, minus, ok):
    from unittest.mock import Mock, call

    st = Mock(s=.4)
    st.shot.side_effect = lambda: "custom" if st.click.called else "jump"
    before = {"clip_id": "c", "speed_type": 3, "curve_type": 5, "timeline": [0, 6], "curve_speeds": P}
    target = Mock(before=before)
    target.player.scale = 1
    target.read.return_value = dict(before, curve_type=1, curve_speeds=P[:2]+P[3:])
    monkeypatch.setattr(graph.ui, "SpeedTarget", lambda *args: target)
    monkeypatch.setattr(graph.ui, "_speed_mode", lambda *args: [])
    monkeypatch.setattr(graph.ui, "_preset_point", lambda labels, preset, scale: preset)
    monkeypatch.setattr(graph.ui, "preset_active", lambda image, icon, scale: image == icon)
    buttons = {"point": {"box": (20, 20, 40, 40), "enabled": True}}
    monkeypatch.setattr(graph, "graph", lambda *args: ((100, 100), 0, buttons))
    monkeypatch.setattr(graph.draft, "backup", lambda pid: "backup")
    monkeypatch.setattr(graph.time, "sleep", lambda _: None)
    monkeypatch.setattr(graph, "cursor", lambda *args: st.click.called)
    monkeypatch.setattr(graph, "selected_handle", lambda image, pos, scale: red and pos == (228, 100))
    monkeypatch.setattr(graph, "plus", lambda *args: not minus)
    args = st, 1, "c", "remove", 2, None, None, "jump"
    if ok:
        assert graph.change(*args)["preset"] == "custom"
        assert st.click.call_args_list == [call(228, 100), call(30, 30)]
    else:
        with pytest.raises(graph.gui.StudioError):
            graph.change(*args)
        st.click.assert_called_once_with(228, 100)


@pytest.mark.parametrize("level,x,actual", [
    (0, 2161, 0), (10, 2166, 10), (22, 2172, 21), (33, 2178, 33),
    (50, 2187, 50), (67, 2196, 67), (100, 2213, 100)])
def test_graph_slider_uses_physical_pixels(level, x, actual):
    assert graph.slider_target((2155, 490, 2219, 500), level) == ((x, 495), actual)
    assert graph.magnification(actual) == pytest.approx(1+.09*actual)


@pytest.mark.parametrize("action,seconds,level", [
    ("zoom", None, None), ("zoom", 1, 40), ("zoom", None, True), ("zoom", None, 100.1),
    ("zoom", None, -1), ("pan", None, None), ("pan", 1, 50), ("pan", -1, None),
    ("pan", 6.1, None), ("pan", float("nan"), None), ("zoom_in", None, 100)])
def test_graph_navigation_arguments(action, seconds, level):
    with pytest.raises(ValueError):
        graph.validate(action, P, None, seconds, None, 1, level)


@pytest.mark.parametrize("zoom,left,width", [
    (100/9, 4, 124), (100/9, 128, 124), (33, 4, 62), (67, 4, 35), (100, 227, 25)])
def test_read_native_graph_scrollbar(zoom, left, width):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (300, 240), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((left+17, 167, left+16+width, 170), fill=(47, 48, 50))
    assert graph.thumb(image, (17, 102), zoom) == (left, left+width)
    with pytest.raises(graph.gui.StudioError):
        graph.thumb(image, (17, 102), 0)
    draw.point((left+17+width//2, 169), fill="#19191a")
    with pytest.raises(graph.gui.StudioError):
        graph.thumb(image, (17, 102), zoom)


@pytest.mark.parametrize("level", [1, 10, 100/9, 33, 50, 67, 90, 100])
def test_scroll_into_view_at_both_stops_and_interior(level):
    width = graph.magnification(level)*256
    for tick in range(101):
        t = tick/100*4
        delta, offset = graph.pan_plan(level, 4, t)
        assert 0 <= delta <= 248
        assert 0 <= offset <= width-256
        assert 0 <= t*width/4-offset <= 256


def test_zoomed_edit_uses_recentred_graph_and_tighter_source_tolerance():
    points = [{"t": t, "rate": v} for t, v in zip((0, .8, 1.6, 2.4, 3.2, 4), (1, 1.2, 4, .5, 1, 1))]
    assert graph.centered_offset(100, 4, 0) == 0
    assert graph.centered_offset(100, 4, 4) == 2304
    offset = graph.centered_offset(100, 4, 1.6)
    assert graph.point((1999, 414), 1, 4, 1.6, 4, 10, offset) == (2127, 396)
    assert graph.point((1999, 414), 1, 4, 1.65, 7, 10, offset) == (2159, 378)
    with pytest.raises(ValueError):
        graph.validate("add", points, None, 1.55, None, 1)
    assert graph.validate("add", points, None, 1.55, None, 1, factor=10) == 1.55
    for t, ok in [(1.5999, True), (1.59, False), (1.850875, False)]:
        after = [*points[:2], {"t": t, "rate": 7}, *points[3:]]
        assert graph.confirmed("move", points, after, 2, 1.6, 7, 1, factor=10) == ok


def test_zoomed_handle_detection_rejects_a_line_or_cursor():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (200, 200), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((50, 99, 199, 100), fill="#f22443")
    draw.line((50, 0, 50, 199), fill="white")
    assert not graph.visible_handle(image, (50, 100), False)
    assert not graph.visible_handle(image, (50, 100), True)
    draw.ellipse((46, 96, 53, 103), fill="#f22443")
    draw.rectangle((0, 95, 49, 104), fill="#19191a")
    assert graph.selected_point(image, (50, 100), True, 1)
    draw.ellipse((96, 96, 103, 103), fill="#eeeeee")
    assert graph.visible_handle(image, (100, 100), False)
    assert not graph.selected_point(image, (100, 100), False, 1)


@pytest.mark.parametrize("index,initial,expected_start,expected_end", [
    (2, False, (228, 82), (228, 64)),
    (5, True, (355, 100), (355, 94)),
])
def test_zoomed_drag_confirms_recentered_point_before_moving(monkeypatch, index, initial,
                                                            expected_start, expected_end):
    from unittest.mock import Mock, call

    old = [{"t": t, "rate": v} for t, v in zip((0, .8, 1.6, 2.4, 3.2, 4), (1, 1.2, 4, .5, 1, 1))]
    rate = 2 if initial else 7
    changed = old.copy()
    changed[index] = dict(old[index], rate=rate)
    before = {"clip_id": "c", "speed_type": 3, "curve_type": 2, "timeline": [0, 3.5], "curve_speeds": old}
    target = Mock(before=before)
    target.player.scale = 1
    target.read.return_value = dict(before, curve_type=1, curve_speeds=changed)
    st = Mock(s=.4)
    st.shot.side_effect = lambda: "custom" if initial or st.click.called else "montage"
    monkeypatch.setattr(graph.ui, "SpeedTarget", lambda *args: target)
    monkeypatch.setattr(graph.ui, "_speed_mode", lambda *args: [])
    monkeypatch.setattr(graph.ui, "_preset_point", lambda labels, preset, scale: preset)
    monkeypatch.setattr(graph.ui, "preset_active", lambda image, icon, scale: image == icon)
    monkeypatch.setattr(graph, "graph", lambda *args: ((100, 100), 100, {}))
    monkeypatch.setattr(graph.draft, "backup", lambda pid: "backup")
    monkeypatch.setattr(graph.time, "sleep", lambda _: None)
    monkeypatch.setattr(graph, "visible_handle", lambda *args: True)
    monkeypatch.setattr(graph, "selected_point", lambda image, at, *args: image == "custom"
                        and at == ((356, 100) if initial else (228, 82)))
    monkeypatch.setattr(graph, "thumb", lambda *args: (227, 252) if initial else (91, 115))
    pan = Mock(return_value=(87*2560/248, (91, 115)))
    monkeypatch.setattr(graph, "pan", pan)
    drag = Mock()
    monkeypatch.setattr(graph.ui, "_drag", drag)
    result = graph.change(st, 1, "c", "move", index, None, rate, "montage")
    assert result["points"] == changed
    assert pan.call_count == int(not initial)
    assert st.click.call_args_list == [call(355, 100) if initial else call(226, 82)]
    drag.assert_called_once_with(st, st.hwnd, expected_start, expected_end)
