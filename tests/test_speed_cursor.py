import pytest
from PIL import Image, ImageDraw

from dji360 import gui, speed_cursor as cursor, speed_graph as graph


POINTS = [{"t": t, "rate": r} for t, r in [(0, .5), (1.6, .5), (4, 4), (6.4, .5), (8, .5)]]
ORIGIN = (50, 80)


@pytest.mark.parametrize("index,seconds,expected", [
    (0, None, 0), (3, None, 6.4), (4, None, 8), (None, 0, 0), (None, 3.25, 3.25), (None, 8, 8)
])
def test_seek_position(index, seconds, expected):
    assert graph.validate("seek", POINTS, index, seconds, None, 1) == expected


@pytest.mark.parametrize("index,seconds,rate,scale,zoom", [
    (0, 1, None, 1, None), (None, None, None, 1, None), (None, 8.01, None, 1, None),
    (None, -1, None, 1, None), (None, float("nan"), None, 1, None), (True, None, None, 1, None),
    (5, None, None, 1, None), (-1, None, None, 1, None), (0, None, 1, 1, None),
    (2, None, None, 1.25, None), (None, 2, None, 1, 0)
])
def test_invalid_seek(index, seconds, rate, scale, zoom):
    with pytest.raises(ValueError):
        graph.validate("seek", POINTS, index, seconds, rate, scale, zoom)


def image_with_lines(xs):
    image = Image.new("RGB", (410, 200))
    draw = ImageDraw.Draw(image)
    for x in xs:
        draw.line((50+x, 25, 50+x, 135), fill="grey")
    return image


@pytest.mark.parametrize("xs,value", [([0], .5), ([95, 96], 96), ([255], 255.5), ([], None),
                                      ([14, 17], None), ([9, 10, 11], None)])
def test_cursor_ignores_ambiguous_vertical_lines(xs, value):
    assert cursor.cursor_pixel(image_with_lines(xs), ORIGIN) == value


def test_zoomed_cursor_uses_thumb_and_includes_rounding(monkeypatch):
    im = image_with_lines([127, 128])
    monkeypatch.setattr(graph, "thumb", lambda *_: (116, 141))
    info = cursor.position(im, ORIGIN, 100, 8)
    assert abs(info["source_seconds"]-4) < info["pixel_tolerance_seconds"]
    assert cursor.position(im, ORIGIN, 0, 8)["source_seconds"] == 4


def test_seek_click_stays_clear_of_handles_and_select_targets_one():
    flat = [dict(p, rate=1) for p in POINTS]
    assert cursor.location(ORIGIN, flat, None, 4, 0, 0)[0] == (178, 48)
    assert cursor.location(ORIGIN, flat, 2, 4, 0, 0)[0] == (178, 80)
    assert cursor.location(ORIGIN, flat, 4, 8, 0, 0)[0] == (305, 80)
    with pytest.raises(gui.StudioError, match="outside"):
        cursor.location(ORIGIN, flat, None, 4, 100, 0)


def fake_editor(monkeypatch, x=96):
    from unittest.mock import Mock

    st = Mock(s=.4)
    st.shot.return_value = image_with_lines([x-1, x])
    st.click.side_effect = lambda *_: setattr(st, "at", 131)
    st.at = 0
    target = Mock(st=st, pid=11)
    target.player.fps = 30
    target.player.frame.side_effect = lambda: st.at
    monkeypatch.setattr(cursor.time, "sleep", Mock())
    monkeypatch.setattr(cursor.draft, "load", Mock(return_value=(None, {"draft": 1})))
    monkeypatch.setattr(graph, "graph", lambda *_: (ORIGIN, 0, {}))
    monkeypatch.setattr(graph, "highlighted_preset", lambda *_: "jump")
    result = dict(preset="jump", points=POINTS, timeline=[0, 9.233])
    return target, [], result, ORIGIN, 0, None, 3


def test_seek_reports_native_frame_and_does_not_drag(monkeypatch):
    args = fake_editor(monkeypatch)
    result = cursor.navigate(*args)
    assert result["previous_frame"] == 0 and result["frame"] == 131
    assert result["cursor"]["source_seconds"] == 3
    assert result["at_clip_end"] is False
    args[0].st.click.assert_called_once_with(146, 80)


def test_seek_refuses_stale_draft_before_click(monkeypatch):
    args = fake_editor(monkeypatch)
    cursor.draft.load.side_effect = [(None, {"a": 1}), (None, {"a": 1}), (None, {"a": 2})]
    with pytest.raises(gui.StudioError, match="Studio changed"):
        cursor.navigate(*args)
    args[0].st.click.assert_not_called()


def test_seek_checks_cursor_and_stops_on_unrelated_edit(monkeypatch):
    args = fake_editor(monkeypatch, x=102)
    with pytest.raises(gui.StudioError, match="native speed cursor"):
        cursor.navigate(*args)
    args = fake_editor(monkeypatch)
    cursor.draft.load.side_effect = [(None, {"a": 1})]*3+[(None, {"a": 2})]
    with pytest.raises(gui.StudioError, match="Studio changed"):
        cursor.navigate(*args)
    args[0].st.click.assert_called_once()


def test_tracking_seek_revalidates_saved_path_before_the_graph_click(monkeypatch):
    args = fake_editor(monkeypatch)

    def verify():
        raise gui.StudioError("Selection changed while opening Speed")

    with pytest.raises(gui.StudioError, match="Selection changed"):
        cursor.navigate(*args, before_seek=verify)
    args[0].st.click.assert_not_called()
