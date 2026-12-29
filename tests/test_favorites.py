import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw

from dji360 import favorites as fav, gui


def marked_image(x=207, y=142):
    image = Image.new("RGB", (440, 400), "#303030")
    draw = ImageDraw.Draw(image)
    draw.rectangle((38, 104, 60, 115), fill="#f22443")
    draw.polygon([(x+a, y+b) for a, b in ((-8, -4), (-4, -7), (0, -5), (4, -7), (8, -4),
                                          (7, 0), (0, 7), (-7, 0))], fill="#f22443")
    return image


@pytest.mark.parametrize("library,key", [
    ("effects", "FT_Snow1"), ("motion", "Camera_360_03"),
    ("motion", "WACamera_360_36"), ("transitions", "TR_ShotZoomOutN")])
def test_collection_formats_and_private_fields(monkeypatch, tmp_path, library, key):
    monkeypatch.setattr(fav.draft, "DJI_ROOT", tmp_path)
    assert fav.read(library) == []
    directory, kind, _ = fav.KINDS[library]
    path = tmp_path / directory / "collect_resource.json"
    path.parent.mkdir()
    entry = dict(slug=key, type=kind, name="private", resource_url="private", meta="private")

    def write(rows):
        value = {"ResourceCollectList": rows} if library == "motion" else rows
        path.write_text(json.dumps(value), encoding="utf-8-sig")

    write([entry])
    assert fav.read(library) == [key]
    view = SimpleNamespace(shot=marked_image, ocr=lambda *a, **k: [("Favoritos", (141, 99, 192, 109))])
    result = fav.enrich(view, library, {"empty": None})
    assert result["presets"] == (["zoom_out"] if library == "transitions" else [key])
    assert not result["empty"] and "private" not in str(result)
    with pytest.raises(gui.StudioError):
        fav.enrich(view, library, {"empty": True})
    for invalid in [[entry, entry], [dict(entry, type="other")], [dict(entry, slug="../private")], {}, [None]]:
        write(invalid)
        with pytest.raises(gui.StudioError):
            fav.read(library)


def test_empty_requires_agreement_and_selected_heart_shape(monkeypatch):
    monkeypatch.setattr(fav, "read", lambda _: [])
    with pytest.raises(gui.StudioError):
        fav.enrich(None, "effects", {"empty": None})
    assert fav.enrich(None, "effects", {"empty": True})["presets"] == []
    for offset in range(-3, 4):
        assert fav.heart(marked_image(), 207, 142+offset)
    assert not fav.heart(marked_image(), 190, 142)
    assert not fav.heart(marked_image(), 1, 142)
    assert not fav.heart(Image.new("RGB", (440, 400), "#f22443"), 207, 142)


@pytest.mark.parametrize("library,preset,enabled", [
    ("all", "FT_Snow1", True), ("motion", None, True), ("effects", "", False),
    ("motion", "Camera_360_03", 1), ("transitions", "unknown", True)])
def test_validate_before_ui(library, preset, enabled):
    with pytest.raises(ValueError):
        fav.change(None, 1, library, preset, enabled)


@pytest.fixture
def setup(monkeypatch):
    st = Mock()
    st.shot.return_value = Image.new("RGB", (440, 400))
    player = Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 55
    read = Mock(return_value=[])
    page = Mock(return_value=({"timeline_frame": 55}, None))
    point = Mock(return_value=(181, 168))
    monkeypatch.setattr(fav, "Player", lambda *_: player)
    monkeypatch.setattr(fav, "locate", lambda *args: point)
    monkeypatch.setattr(fav, "read", read)
    monkeypatch.setattr(fav, "list_page", page)
    monkeypatch.setattr(fav.time, "sleep", lambda _: None)
    monkeypatch.setattr(fav.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(fav.draft, "summarize", lambda doc: doc)
    return st, player, read, point, page


def test_idempotent_request_does_not_press_heart(setup):
    st, _, _, _, page = setup
    for want in (None, False):
        result = fav.change(st, 1, "transitions", "zoom_out", want)
        assert not result["favorite"]
    assert page.call_count == 2
    st._send.assert_not_called()


def test_single_click_requires_exact_registry_delta_and_same_position(setup):
    st, _, read, point, page = setup
    point.side_effect = [(181, 168), (273, 168)]
    with pytest.raises(gui.StudioError):
        fav.change(st, 1, "transitions", "zoom_out", True)
    st._send.assert_not_called()
    point.side_effect = None
    read.side_effect = [[], [], ["TR_ShotZoomOutN", "TR_Other"]]
    with pytest.raises(gui.StudioError, match="Unconfirmed"):
        fav.change(st, 1, "transitions", "zoom_out", True)
    st._send.assert_called_once()
    page.assert_not_called()


def test_add_and_restore_favorite(setup):
    st, _, read, _, _ = setup
    for enabled in (True, False):
        before, after = ([], ["TR_ShotZoomOutN"]) if enabled else (["TR_ShotZoomOutN"], [])
        read.side_effect = [before, before, after, after]
        blank = Image.new("RGB", (440, 400))
        st.shot.side_effect = [blank, marked_image()] if enabled else [marked_image(), blank]
        result = fav.change(st, 1, "transitions", "zoom_out", enabled)
        assert result["favorite"] == enabled
        st._send.assert_called_once_with(st.hwnd, 207, 142, hover=.15)
        st._send.reset_mock()


@pytest.mark.parametrize("reason", ["ok", "missing", "ambiguous"])
def test_favorites_use_saved_order_and_exact_catalog_metadata(monkeypatch, reason):
    snow = dict(preset="FT_Snow1", name="Snow 01")
    film = dict(preset="FT_OldVhs", name="Videotape")
    second = dict(snow, name="Different") if reason == "ambiguous" else snow
    monkeypatch.setattr(fav, "read", lambda _: ["FT_OldVhs", "FT_Snow1"])
    monkeypatch.setattr(fav.effects, "catalog", lambda c:
                        [snow] if c == "basic" or reason == "missing" else [film, second])
    if reason == "ok":
        assert fav.items("effects") == [film, snow]
    else:
        with pytest.raises(gui.StudioError):
            fav.items("effects")


@pytest.mark.parametrize("case", ["ok", "stale", "wrong", "heading", "heart", "page", "hidden", "uncached"])
def test_only_verified_favorite_in_the_requested_slot(monkeypatch, case):
    ids = ["FT_Snow1", "FT_OldVhs"]
    monkeypatch.setattr(fav, "read", Mock(side_effect=[ids, ids[::-1] if case == "stale" else ids]))
    monkeypatch.setattr(fav.effects, "cached", lambda _: case != "uncached")
    image = marked_image(x=207 if case == "heart" else 299)
    if case == "page":
        ImageDraw.Draw(image).rectangle((35, 101, 82, 119), fill="#303030")
    st = Mock()
    st.rel.return_value = (435, 80, 1200, 130 if case == "hidden" else 400)
    st.ocr.side_effect = lambda box, *a, **k: [(
        ("Basic" if case == "heading" else "Favorites") if box[1] == 87 else
        ("Snow01" if case == "wrong" else "Videotape"), (141, 99, 192, 109))]
    row = {"preset": ids[1], "name": "Videotape"}
    if case == "ok":
        assert fav.tile(st, "effects", row, 1, image) == (273, 168)
    else:
        with pytest.raises((gui.StudioError, ValueError)):
            fav.tile(st, "effects", row, 1, image)
    st._send.assert_not_called()


@pytest.mark.parametrize("action, download", [("list", False), ("remove", False), ("add", True), ("preview", True)])
def test_transition_favorites_cannot_trigger_other_actions(action, download):
    with pytest.raises(ValueError, match="via=favorites"):
        fav.transitions.change(None, 1, action, preset="zoom_out", via="favorites", download=download)


@pytest.mark.parametrize("enabled", [None, True])
def test_direct_removal_rejects_non_removal_requests(enabled):
    with pytest.raises(ValueError, match="via=favorites"):
        fav.change(None, 1, "effects", "FT_Snow1", enabled, via="favorites")


def test_remove_first_favorite_when_next_heart_moves_into_same_slot(setup, monkeypatch):
    st, _, read, _, page = setup
    before, after = ["TR_ShotZoomOutN", "TR_StretchOffLeftN"], ["TR_StretchOffLeftN"]
    read.side_effect = [before, before, after, after]
    monkeypatch.setattr(fav, "items", lambda _: [dict(preset=k) for k in before])
    monkeypatch.setattr(fav, "tile", Mock(return_value=(181, 168)))
    monkeypatch.setattr(fav.transitions, "panel_state", Mock())
    monkeypatch.setattr(fav.transitions, "check", Mock())
    st.shot.return_value = marked_image()
    result = fav.change(st, 1, "transitions", "zoom_out", False, via="favorites")
    assert result["status"] == "verified" and not result["favorite"]
    assert page.call_count == 2
    st._send.assert_called_once_with(st.hwnd, 207, 142, hover=.15)


@pytest.mark.parametrize("index,offset", [(0, 32), (1, 32), (5, 58), (7, 32), (8, 32), (9, 25)])
def test_transition_direction_needs_both_strokes_and_caption(index, offset):
    image = Image.new("RGB", (95, 106), "#202020")
    draw = ImageDraw.Draw(image)
    key, label = fav.transitions.RESOURCES[index], fav.transitions.LABELS[index]
    if index in (1, 8):
        head = 89 if index == 1 else 95
        draw.line((offset+3, 88, offset+3, 96), fill="white")
        draw.line((offset+1, head, offset+4, head), fill="white")
        opposite = 8 if index == 1 else 1
    else:
        head = 2 if index in (0, 9) else 9
        draw.line((offset+1, 92, offset+10, 92), fill="white")
        draw.line((offset+head, 90, offset+head, 93), fill="white")
        opposite = 7 if index in (0, 9) else 0
    assert fav.transition_caption(image, 0, 0, key, label)
    assert not fav.transition_caption(image, 0, 0, key, "Other")
    assert not fav.transition_caption(image, 0, 0, fav.transitions.RESOURCES[opposite], "Slide")
    draw.rectangle((offset, 91, offset+12, 93), fill="#202020")
    assert not fav.transition_caption(image, 0, 0, key, label)
