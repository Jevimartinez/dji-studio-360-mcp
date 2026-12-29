"""Native horizontal and vertical timeline scrollbar geometry and fit checks."""
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import gui, timeline_scroll as scroll

H = (84, 1014, 1902, 1024)
V = (1902, 738, 1912, 1013)


def screen(x=0, width=819, y=0, height=271, level=67):
    image = Image.new("L", (1920, 1032), 32)
    draw = ImageDraw.Draw(image)
    draw.rectangle((86+x, 1016, 85+x+width, 1021), fill=level)
    draw.rectangle((1904, 740+y, 1909, 739+y+height), fill=67)
    return image


@pytest.mark.parametrize("start,level", [(0, 67), (500, 89), (995, 67)])
def test_scroll_geometry_and_hover(start, level):
    image = screen(start, level=level)
    bar = scroll.measure(image, H)
    assert bar == scroll.Bar(H, start, 819)
    assert bar.horizontal and bar.travel == 995
    assert bar.details()["position_percent"] == round(100*start/995, 3)
    assert scroll.measure(image, V).travel == 0
    target = 995 if start == 0 else 0
    a, b = bar.gesture(target)
    assert a == (86+start+409, 1019) and b == (86+target+409+(5 if target else -5), 1019)


def test_vertical_thumb_and_static_horizontal():
    image = screen(width=1814, y=21, height=190)
    bar = scroll.measure(image, V)
    assert not bar.horizontal and bar.travel == 81 and bar.offset == 21
    assert bar.gesture(81) == ((1907, 856), (1907, 921))
    assert scroll.measure(image, H).details()["position_percent"] == 0


@pytest.mark.parametrize("bad", ["gap", "glare", "blank", "different", "outside", "shape"])
def test_fail_closed_on_unrecognized_scrollbar(bad):
    image, box = screen(), H
    if bad == "gap":
        image.putpixel((400, 1018), 32)
    if bad == "glare":
        image.putpixel((400, 1018), 200)
    if bad == "blank":
        image = Image.new("L", image.size, 32)
    if bad == "different":
        ImageDraw.Draw(image).line((905, 1019, 909, 1019), 67)
    if bad == "outside":
        box = (-1, 1014, 1902, 1024)
    if bad == "shape":
        box = (84, 1014, 1902, 1023)
    with pytest.raises(gui.StudioError):
        scroll.measure(image, box)


@pytest.mark.parametrize("current", [0, 17.5, 31, 99.9, 100])
def test_fit_finds_the_last_level_even_when_starting_beyond_it(current):
    for limit in range(101):
        seen = []

        def fits(n):
            seen.append(n)
            return n <= limit

        assert scroll.fit_level(current, fits) == limit
        assert limit in seen and (limit == 100 or limit+1 in seen)
        assert len(set(seen)) == len(seen) <= 16
        assert min(seen) >= 0 and max(seen) <= 100
    with pytest.raises(gui.StudioError):
        scroll.fit_level(current, lambda _: False)


@pytest.mark.parametrize("mode", ["wrong_parent", "hidden", "duplicate", "moved", "other_process", "valid"])
def test_insist_on_the_connected_pair_of_native_bars(mode):
    st = Mock()
    row = Mock(ProcessId=17, IsOffscreen=False)
    col = Mock(ProcessId=17, IsOffscreen=False)
    st.children.return_value = [row, col]

    def control(box):
        return Mock(box=box, ProcessId=17, ClassName="ScrollBar_QMLTYPE_67", IsOffscreen=False,
                    IsEnabled=True, ControlTypeName="ScrollBarControl")

    horizontal, vertical = control(H), control(V)
    st.rel.side_effect = lambda item: item.box
    row.GetChildren.return_value = [horizontal, vertical]
    col.GetChildren.return_value = [control((424, 132, 434, 672))]
    if mode == "wrong_parent":
        row.GetChildren.return_value = [horizontal]
        col.GetChildren.return_value.append(vertical)
    elif mode == "hidden":
        vertical.IsOffscreen = True
    elif mode == "duplicate":
        row.GetChildren.return_value.append(control(H))
    elif mode == "moved":
        horizontal.box = (83, 1014, 1901, 1024)
    elif mode == "other_process":
        horizontal.ProcessId = 54
    else:
        assert scroll.layout(st, 17, (1920, 1032)) == (H, V)
        return
    with pytest.raises(gui.StudioError):
        scroll.layout(st, 17, (1920, 1032))


@pytest.mark.parametrize("bad", [-1, 101, float("nan"), True, "20"])
def test_reject_invalid_scroll_before_opening_the_player(bad):
    with pytest.raises(ValueError):
        scroll.change(None, 1, position=bad)
    with pytest.raises(ValueError):
        scroll.fit(None, 1, bad)


@pytest.mark.parametrize("case", ["ok", "stale", "no_change", "missed", "wrong_axis", "wrong_length"])
def test_native_drag_is_never_replayed_after_a_failure(monkeypatch, case):
    view = Mock()
    monkeypatch.setattr(scroll, "View", lambda *args: view)
    monkeypatch.setattr(scroll.time, "sleep", Mock())
    monkeypatch.setattr(scroll.ui, "_drag", Mock())
    before = scroll.Bar(H, 0, 819), scroll.Bar(V, 0, 271)
    after = scroll.Bar(H, 995, 819), before[1]
    if case == "wrong_axis":
        after = (after[0], scroll.Bar(V, 0, 250))
    elif case == "wrong_length":
        after = (scroll.Bar(H, 995, 810), before[1])
    elif case == "missed":
        after = before
    view.read.side_effect = [before, after if case == "stale" else before, after]
    view.report.return_value = {}
    if case in ("ok", "no_change"):
        result = scroll.change(Mock(), 1, position=0 if case == "no_change" else 100)
        assert result["status"] == ("unchanged" if case == "no_change" else "verified")
    else:
        with pytest.raises(gui.StudioError):
            scroll.change(Mock(), 1, position=100)
    assert scroll.ui._drag.call_count == int(case not in ("stale", "no_change"))


@pytest.mark.parametrize("level", [67, 89])
def test_left_edge_fade_after_scrolling_back(level):
    measured = [46, 55, 58, 61, 64, 67, 70, 73, 76, 79, 82, 85, 88]
    values = bytes([round(v*level/89) for v in measured]+[level]*805+[55]+[32]*995)
    assert scroll.thumb_edges(values, True) == (0, 819)
    with pytest.raises(gui.StudioError):
        scroll.thumb_edges(values, False)
    assert scroll.thumb_edges(bytes([level]*819+[32]*995), True) == (0, 819)


def test_fit_verifies_adjacent_zoom_levels_and_restores_the_largest_fitting_one(monkeypatch):
    view = Mock()
    monkeypatch.setattr(scroll, "View", lambda *a: view)
    levels = [45]
    vertical = scroll.Bar(V, 0, 271)

    def zoom(st, pid, command, level, *, expected=None):
        if command == "set":
            assert levels[-1] == expected
            levels.append(level)
        return {"level": levels[-1]}

    monkeypatch.setattr(scroll.timeline, "zoom", zoom)
    view.read.side_effect = lambda: (scroll.Bar(H, 0, 1814 if levels[-1] <= 31 else 1500), vertical)
    view.report.return_value = {"frame": 45}
    assert scroll.fit(None, 1, None) == dict(level=31, previous_level=45, frame=45, method="fit")
    assert levels[-1] == 31 and 32 in levels


@pytest.mark.parametrize("change", ["frame", "project", "playing", "window", "bars"])
def test_stop_before_drag_on_stale_editor(monkeypatch, change):
    player = Mock(scale=1, state=(1000, 77))
    player.frame.return_value = 120
    player.running.return_value = False
    monkeypatch.setattr(scroll, "Player", lambda *a: player)
    st = Mock()
    st.shot.return_value = screen()
    doc = {"nodes": []}
    monkeypatch.setattr(scroll.draft, "load", Mock(return_value=(None, doc)))
    monkeypatch.setattr(scroll, "layout", Mock(return_value=(H, V)))
    view = scroll.View(st, 1)
    if change == "frame":
        player.frame.return_value = 119
    elif change == "project":
        scroll.draft.load.return_value = None, {"nodes": [1]}
    elif change == "playing":
        player.running.return_value = True
    elif change == "window":
        st.shot.return_value = screen().crop((0, 0, 1910, 1032))
    else:
        scroll.layout.return_value = H, (1902, 718, 1912, 1013)
    with pytest.raises(gui.StudioError):
        view.read()


@pytest.mark.parametrize("bad", ["duplicate", "owner", "hidden", "row", "player", "pixels", "ok"])
def test_split_view_identification(monkeypatch, bad):
    st = Mock()
    st.rel.side_effect = lambda c: c.box
    panel = Mock(IsOffscreen=False, ProcessId=11)
    split = Mock(IsOffscreen=False, ProcessId=11, IsEnabled=True, ClassName="SplitView_QMLTYPE_93",
                 box=(8, 34, 1912, 672))
    player = Mock(IsOffscreen=False, ProcessId=11, box=(435, 80, 1623, 614))
    st.by_id.return_value = player
    st.children.return_value = [panel]
    panel.GetChildren.return_value = [split]
    view = Mock(st=st, size=(1920, 1032), boxes=(H, V))
    view.player.state = (12, 11)
    monkeypatch.setattr(scroll.ui, "controls", Mock())
    monkeypatch.setattr(scroll.timeline, "button", Mock(return_value=(128, 692 if bad == "row" else 693)))
    im = screen().convert("RGB")
    for y, level in enumerate((31, 20, 47), 671):
        ImageDraw.Draw(im).line((717, y, 747, y), (level,)*3)
    st.shot.return_value = im
    if bad == "duplicate":
        panel.GetChildren.return_value.append(split)
    elif bad == "owner":
        split.ProcessId = 12
    elif bad == "hidden":
        split.IsOffscreen = True
    elif bad == "player":
        player.box = (435, 80, 1623, 611)
    elif bad == "pixels":
        im.putpixel((735, 672), (47,)*3)
    elif bad == "ok":
        assert scroll.divider(view) == (732, 672)
        return
    with pytest.raises(gui.StudioError):
        scroll.divider(view)


@pytest.mark.parametrize("case", ["ok", "read", "unchanged", "outside", "large", "stale", "zoom",
                                  "frame", "project", "owner", "missed", "rounding"])
def test_height_verifies_the_new_view_without_replaying_input(monkeypatch, case):
    before, after = Mock(), Mock()
    for view in (before, after):
        view.size, view.frame, view.doc, view.player.state = (1920, 1032), 0, {}, (12, 11)
    monkeypatch.setattr(scroll, "View", Mock(side_effect=[before, after]))
    monkeypatch.setattr(scroll.time, "sleep", Mock())
    monkeypatch.setattr(scroll.ui, "_drag", Mock())
    monkeypatch.setattr(scroll.timeline, "zoom", Mock(side_effect=[{"level": 31}, {"level": 30 if case == "zoom" else 31}]))
    target = {"missed": 672, "rounding": 633}.get(case, 632)
    monkeypatch.setattr(scroll, "divider", Mock(side_effect=[(732, 672), (732, 671 if case == "stale" else 672),
                                                            (732, target)]))
    if case == "frame":
        after.frame = 2
    elif case == "owner":
        after.player.state = (11, 12)
    elif case == "project":
        after.doc = {"changed": True}
    value = {"read": None, "outside": 248, "large": 572, "unchanged": 360}.get(case, 400)
    if case in ("read", "unchanged", "ok", "rounding"):
        result = scroll.height(Mock(), 1, value)
        assert result["height_pixels"] == (360 if value != 400 else 1032-target)
        assert result["previous_pixels"] == 360
    else:
        with pytest.raises(ValueError if case in ("outside", "large") else gui.StudioError):
            scroll.height(Mock(), 1, value)
    assert scroll.ui._drag.call_count == int(value == 400 and case != "stale")
