import pytest
from PIL import Image, ImageDraw

from dji360 import gui, marker_menu as mm


def fixture():
    return {"tracks": [{"id": "v", "type": 1, "clips": [
        {"clip_id": "a", "type": "VideoClip", "timeline": [0, 4]},
        {"clip_id": "b", "type": "PanoramaVideo", "timeline": [4, 12]}]},
        {"id": "s", "type": 2, "clips": [
            {"clip_id": "c", "type": "AudioClip", "timeline": [2, 8], "audio": {"extracted": False}}]}],
        "markers": [{"id": "one", "scope": "timeline", "seconds": 2},
                    {"id": "two", "scope": "timeline", "seconds": 3},
                    {"id": "a1", "scope": "clip", "seconds": 2, "clip_id": "a"},
                    {"id": "b1", "scope": "clip", "seconds": 5, "clip_id": "b"},
                    {"id": "b2", "scope": "clip", "seconds": 7, "clip_id": "b"},
                    {"id": "c1", "scope": "clip", "seconds": 5, "clip_id": "c"}]}


@pytest.mark.parametrize("key,action,ids,row,frames,index", [
    ("one", "clear", ["one", "two"], "timeline", [60, 90], 0),
    ("b2", "clear", ["b1", "b2"], "video", [60, 150, 210], 2),
    ("b1", "remove", ["b1"], "video", [60, 150, 210], 1),
    ("c1", "remove", ["c1"], "audio", [150], 0),
])
def test_owner_specific_plan(key, action, ids, row, frames, index):
    old = fixture()
    target, affected, expected = mm.plan(old, key, action, None, False)
    assert [m["id"] for m in affected] == ids
    assert expected == dict(old, markers=[m for m in old["markers"] if m["id"] not in ids])
    assert mm.row_markers(old, target, 30) == (row, frames, index)
    assert mm.plan(old, key, action, ids, True) == (target, affected, expected)
    assert old == fixture()


@pytest.mark.parametrize("ids", [None, [], ["b2"], ["b2", "b1"], ["b1", "b2", "a1"]])
def test_no_implicit_or_stale_bulk_clear(ids):
    with pytest.raises(ValueError, match="expected_ids"):
        mm.plan(fixture(), "b1", "clear", ids, True)


def test_refuse_unknown_duplicate_and_hidden_markers():
    data = fixture()
    with pytest.raises(ValueError):
        mm.plan(data, "other", "remove", None, False)
    data["markers"][0]["id"] = "two"
    with pytest.raises(ValueError):
        mm.plan(data, "two", "remove", None, False)
    for t in (None, 7, 12):
        data = fixture()
        data["markers"][3]["seconds"] = t
        with pytest.raises(gui.StudioError):
            mm.row_markers(data, data["markers"][3], 30)


def flag(draw, x, y, color):
    draw.rectangle((x-4, y-4, x+3, y+1), fill=color)
    draw.rectangle((x-2, y+2, x+1, y+3), fill=color)


def test_identify_hover_and_normal_flags_against_ruler():
    image = Image.new("RGB", (480, 420))
    draw = ImageDraw.Draw(image)
    for x, color in zip([144, 174], mm.COLORS):
        flag(draw, x, 47, color)
    args = ([(92, 175, 104, 189), (212, 175, 224, 189)], (380, 30, 389, 400),
            fixture()["tracks"][0]["clips"], 30, 300, "timeline", [60, 90], 1)
    assert mm.locate(image, *args) == (174, 47)
    with pytest.raises(gui.StudioError):
        mm.locate(image, *args[:-2], [60, 99], 1)
    with pytest.raises(gui.StudioError):
        mm.locate(image, args[0], (170, 30, 179, 400), args[2], 30, 90, *args[5:])
    flag(draw, 290, 47, mm.COLORS[0])
    with pytest.raises(gui.StudioError):
        mm.locate(image, *args)


@pytest.mark.parametrize("scope,caption", [("timeline", "Eliminartodaslasmarcasdelalíneadetiempo"),
                                          ("clip", "Eliminar todas las marcas de este clip")])
def test_verify_popup_owner_position_and_row_order(scope, caption):
    lines = [("Eliminarmarca", (119, 119, 190, 130)), (caption, (119, 150, 303, 165))]
    args = (107, 107, 323, 175), (100, 100)
    assert mm.menu(lines, *args, scope, "remove") == (154, 124)
    assert mm.menu(lines, *args, scope, "clear") == (211, 157)
    other = "clip" if scope == "timeline" else "timeline"
    for rows, owner in [(lines, other), (lines[::-1], scope), (lines[1:], scope)]:
        with pytest.raises(gui.StudioError):
            mm.menu(rows, *args, owner, "clear")
    with pytest.raises(gui.StudioError):
        mm.menu(lines, args[0], (109, 110), scope, "remove")


def test_preview_never_opens_popup_and_confirm_rechecks_saved_markers(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    data = fixture()
    image = Image.new("RGB", (480, 420))
    draw = ImageDraw.Draw(image)
    for x in (144, 174):
        flag(draw, x, 47, mm.COLORS[0])
    right_click = Mock()
    st = SimpleNamespace(shot=lambda: image, right_click=right_click)
    player = SimpleNamespace(frame=lambda: 300, running=lambda: False, check=lambda: None, scale=1, fps=30)
    cursor = ({"box": (380, 30, 389, 400), "enabled": True, "role": "Button"},
              SimpleNamespace(ClassName="FrameIndicator_QML"))
    backup = Mock()
    monkeypatch.setattr(mm, "Player", lambda *_: player)
    monkeypatch.setattr(mm.ui, "controls", lambda _: [cursor])
    monkeypatch.setattr(mm.framing, "selection", lambda *a, **k: ([(92, 175), (212, 175)], []))
    monkeypatch.setattr(mm.draft, "load", lambda _: (None, data))
    monkeypatch.setattr(mm.draft, "summarize", lambda _: fixture())
    monkeypatch.setattr(mm.draft, "backup", backup)
    preview = mm.change(st, 1, "one", "clear")
    assert preview["expected_ids"] == ["one", "two"] and preview["status"] == "preview"
    backup.assert_not_called()
    changed = fixture()
    changed["markers"].pop()
    monkeypatch.setattr(mm.draft, "summarize", Mock(side_effect=[fixture(), fixture(), changed]))
    with pytest.raises(gui.StudioError):
        mm.change(st, 1, "one", "clear", preview["expected_ids"], True)
    backup.assert_called_once_with(1)
    right_click.assert_not_called()
