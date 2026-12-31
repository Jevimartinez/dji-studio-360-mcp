import pytest

from dji360 import curves


def flat():
    return {"enabled": True, **{ch: [[0, 0], [1, 1]] for ch in curves.CHANNELS}}


def test_cubic_uses_relative_handles():
    line = [[[0, 0], [0, 0], [1/3, 1/3]], [[1, 1], [-1/3, -1/3], [0, 0]]]
    assert curves.sample(line, .33) == pytest.approx(.33, abs=1e-6)
    line[0][2][1] = 2/3
    assert curves.sample(line, .5) == pytest.approx(.625, abs=1e-6)
    assert curves.sample([], .2) == .2


def test_link_and_separate_channel_edits():
    linked = curves.plan(flat(), "add", "linked", .5, .64, None)
    assert all(linked[c][1] == [.5, .64] for c in "yrgb")
    red = curves.plan(linked, "move", "r", .5, .42, 1)
    assert red["g"][1] == [.5, .64] and red["r"][1] == [.5, .42]
    with pytest.raises(ValueError):
        curves.plan(red, "add", "linked", .25, .6, None)
    assert curves.plan(red, "reset_all", "linked", None, None, None) == flat()
    actual = curves.plan(red, "move", "r", .501, .424, 1)
    assert curves.close_to(actual, red) and not curves.close_to(actual, linked)


@pytest.mark.parametrize("cmd,x,y,index", [
    ("add", 0, .3, None), ("add", .5, -1, None), ("move", .5, .5, 0),
    ("move", .5, .5, 1), ("reset", None, None, None), ("select", .2, None, None)])
def test_bad_curve_operations(cmd, x, y, index):
    with pytest.raises(ValueError):
        curves.plan(flat(), cmd, "linked", x, y, index)


def test_basic_tab_recovers_when_its_switch_has_scrolled_out(monkeypatch):
    from types import SimpleNamespace

    events = []
    image = SimpleNamespace(getpixel=lambda pt: (55 if pt[0] < 1480 else 30, 0, 0))
    st = SimpleNamespace(s=.4, shot=lambda: image, wheel=lambda *args: events.append(args))
    check = {"role": "CheckBox", "name": "Basic correction", "box": (1430, 215, 1546, 243)}
    monkeypatch.setattr(curves.ui, "controls", lambda _: [(check, None)] if events else [])
    monkeypatch.setattr(curves.ui, "_header", lambda _: (1409, 0, 1705, 79))
    monkeypatch.setattr(curves.ui, "inspector", lambda *a: None)
    monkeypatch.setattr(curves.ui, "editor", lambda *a: ())
    monkeypatch.setattr(curves.time, "sleep", lambda _: None)
    assert curves.tab(st, 1, "basic")["status"] == "verified"
    assert events == [(1449, 259, 8)]


def test_point_commands_use_current_indices_and_keep_neighbors():
    red = curves.plan(flat(), "add", "r", .35, .43, None)
    more = curves.plan(red, "add", "r", .6, .71, None)
    assert curves.plan(more, "select", "r", None, None, 2) == more
    assert curves.plan(more, "delete", "r", None, None, 2) == red
    assert curves.plan(more, "delete", "r", None, None, 1)["r"][1] == [.6, .71]
    with pytest.raises(ValueError):
        curves.plan(more, "delete", "linked", None, None, 1)
    disabled = dict(red, enabled=False)
    assert curves.plan(disabled, "status", "linked", None, None, None) == disabled


@pytest.mark.parametrize("i,x,y", [(0, 0, .13), (0, .12, 0), (1, 1, .77), (1, .9, 1)])
def test_endpoints_follow_the_outer_edges(i, x, y):
    initial = flat()
    result = curves.plan(initial, "endpoint", "linked", x, y, i)
    for c in "yrgb":
        assert result[c][i] == [x, y]
        assert result[c][1-i] == initial[c][1-i]
    assert initial == flat()


@pytest.mark.parametrize("cmd,x,y,index,frame", [
    ("delete", None, None, 0, None), ("delete", None, None, 1, None),
    ("delete", .1, None, 1, None), ("select", None, None, -1, None),
    ("select", None, None, True, None), ("select", None, None, 2, None),
    ("endpoint", .13, .15, 0, None), ("endpoint", .85, .91, 1, None),
    ("endpoint", .99, 0, 0, None), ("endpoint", .01, 1, 1, None),
    ("pick", .5, .5, None, None), ("pick", .5, .5, None, -1), ("pick", .5, .5, None, True),
    ("pick", .5, .5, 0, 0), ("pick", None, None, None, 0), ("pick", .25, float("nan"), None, 0),
    ("pick", -.01, .5, None, 0), ("status", None, None, None, 0),
])
def test_reject_unsafe_edits(cmd, x, y, index, frame):
    with pytest.raises(ValueError):
        curves.plan(flat(), cmd, "b", x, y, index, frame)


def test_points_stay_inside_shortened_graph():
    shorter = curves.plan(flat(), "endpoint", "r", .2, 0, 0)
    with pytest.raises(ValueError):
        curves.plan(shorter, "add", "r", .1, .3, None)
    more = curves.plan(shorter, "add", "r", .3, .3, None)
    with pytest.raises(ValueError):
        curves.plan(more, "endpoint", "r", .29, 0, 0)
    with pytest.raises(ValueError):
        curves.plan(more, "endpoint", "r", .35, 0, 1)
    assert curves.pixel(10, 30, 1, 1, 1) == (265, 58)


def test_pick_matches_the_old_cubic_and_exactly_one_insertion():
    handles = [[[0, 0], [0, 0], [1/3, 2/3]], [[1, 1], [-1/3, -1/3], [0, 0]]]
    original = flat()["r"]
    assert curves.plan(flat(), "pick", "r", .2, .4, None, 0) is None
    good = [[0, 0], [.5, .625], [1, 1]]
    assert curves.picked(original, good, handles) == 1
    for wrong in (original, good[1:], [*good, [1, 1]], [[0, 0], [.5, .5], [1, 1]],
                  [[0, .001], *good[1:]], [[0, 0], [0, 0], [1, 1]]):
        assert curves.picked(original, wrong, handles) is None


def test_verify_rejects_small_changes_to_existing_points_or_other_handles():
    from copy import deepcopy
    previous = curves.plan(flat(), "add", "g", .24, .38, None)
    desired = curves.plan(previous, "add", "g", .55, .66, None)
    actual = curves.plan(previous, "add", "g", .551, .664, None)
    doc = {"data": {"nodes": [{"id": "clip", "filters": [{"k": "CurveColorFilter", "v": "cc"}]},
                              {"id": "cc", "knots_r": [[[0, 0], [0, 0], [.3, .3]]]}]}}
    saved = deepcopy(doc)

    def verify():
        return curves.verified(doc, saved, "clip", previous, actual, desired, "add", "g")

    assert verify()
    saved["data"]["nodes"][1]["knots_r"][0][2][0] += .001
    assert not verify()
    saved = deepcopy(doc)
    actual["g"][1] = [.24, .381]
    assert not verify()


def test_selection_ring_requires_an_unambiguous_marker():
    from PIL import Image, ImageDraw

    points = [[0, 0], [.5, .5], [1, 1]]
    image = Image.new("RGB", (270, 240))
    draw = ImageDraw.Draw(image)
    for i, (u, v) in enumerate(points):
        x, y = curves.pixel(5, 5, 1, u, v)
        draw.ellipse((x-4, y-4, x+3, y+3), fill="red")
    assert curves.selected_index(image, 5, 5, points) is None
    for i in (1, 0):
        x, y = curves.pixel(5, 5, 1, *points[i])
        draw.ellipse((x-8, y-8, x+7, y+7), outline="red")
        assert curves.selected_index(image, 5, 5, points) == (1 if i else None)


@pytest.mark.parametrize("states,clicks", [
    ([False, True], [10, 11]), ([False, False, True], [10, 10, 11]),
    ([True], []), ([False, False, False], [10, 10]),
])
def test_picker_checks_arming_and_never_resamples(monkeypatch, states, clicks):
    from unittest.mock import Mock, call
    from dji360 import eyedropper as eye, gui

    st = Mock(hwnd=10)
    overlay = st.by_id.return_value
    overlay.NativeWindowHandle = 11
    overlay.ProcessId = st.root.return_value.ProcessId = 99
    st.player.return_value = ((8, 8, 109, 109), None)
    st.rel.return_value = (2, 8, 115, 109)
    monkeypatch.setattr(eye, "dropper", Mock(side_effect=states))
    monkeypatch.setattr(gui, "_user32", Mock(), raising=False)
    monkeypatch.setattr(eye.time, "sleep", lambda _: None)
    guard = Mock()
    args = st, guard, (140, 50), .5, .25
    if 11 in clicks:
        eye.pick(*args)
        assert st._send.call_args == call(11, 58, 33, hover=.4)
    else:
        with pytest.raises(gui.StudioError):
            eye.pick(*args)
    assert [c.args[0] for c in st._send.call_args_list] == clicks
    assert guard.call_count == len(states)


def test_picker_aborts_on_changed_player_geometry(monkeypatch):
    from unittest.mock import Mock
    from dji360 import eyedropper as eye, gui

    st = Mock(hwnd=10)
    st.by_id.return_value.NativeWindowHandle = 11
    st.by_id.return_value.ProcessId = st.root.return_value.ProcessId = 99
    st.player.side_effect = [((0, 0, n, 100), None) for n in (100, 100, 98)]
    st.rel.return_value = (0, 0, 100, 100)
    monkeypatch.setattr(eye, "dropper", Mock(return_value=False))
    monkeypatch.setattr(gui, "_user32", Mock(), raising=False)
    monkeypatch.setattr(eye.time, "sleep", lambda _: None)
    with pytest.raises(gui.StudioError):
        eye.pick(st, Mock(), (140, 50), .1, .2)
    st._send.assert_called_once_with(10, 140, 50, hover=.15)


def test_point_click_rejects_missing_overlapping_and_out_of_bounds_controls():
    from PIL import Image
    from dji360 import gui

    points = [[0, 0], [.5, .5], [1, 1]]
    im = Image.new("RGB", (270, 240))
    with pytest.raises(gui.StudioError, match="locate"):
        curves.check_point(im, 5, 5, points, 1)
    im.putpixel(curves.pixel(5, 5, 1, .5, .5), (240, 240, 240))
    curves.check_point(im, 5, 5, points, 1)
    points.insert(2, [.52, .5])
    with pytest.raises(gui.StudioError, match="too close"):
        curves.check_point(im, 5, 5, points, 1)
    for p in ([.49, .5], [.52, 4], [.52, float("nan")]):
        points[2] = p
        with pytest.raises(ValueError):
            curves.plan(dict(flat(), g=points), "delete", "g", None, None, 2)
