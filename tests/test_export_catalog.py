"""Saved presets must be pinned to the original native entry and a readable row."""
import json
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import draft, export_catalog as cat, export_presets as ep, gui

ROW = dict(id="sample", mode=0, name="Test HD", colorDepth=8, waterMark={"enabled": False}, bitrateType=1)
BOX = (50, 20, 231, 48)


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(draft, "DJI_ROOT", tmp_path)
    return tmp_path / "export_presets.json"


def store(path, *rows):
    path.write_text(json.dumps({"version": 1, "presets": rows}), encoding="utf-8")


def test_catalog_is_optional_and_omits_raw_metadata(catalog):
    assert cat.read() == []
    store(catalog, ROW)
    record, = cat.read()
    key = cat.token(record)
    assert cat.describe(record) == dict(saved_preset=key, name="Test HD", ten_bit=False,
                                        panorama=False, watermark=False)
    assert ep.request(None, key) == key
    ep.validate(key, None, None, None, None, None)
    with pytest.raises(gui.StudioError):
        ep.validate(key, True, None, None, None, None)
    with pytest.raises(ValueError):
        ep.validate(key, False, None, 60, None, None)
    with pytest.raises(ValueError):
        ep.request("custom", key)
    with pytest.raises(ValueError):
        ep.request(None, "Test HD")
    store(catalog, dict(ROW, bitrateType=2))
    with pytest.raises(gui.StudioError):
        ep.validate(key, False, None, None, None, None)


@pytest.mark.parametrize("data", ["{", "null", '{"version": 2, "presets": []}', " " * 1048577])
def test_bad_registry(catalog, data):
    catalog.write_text(data)
    with pytest.raises(gui.StudioError):
        cat.read()


@pytest.mark.parametrize("change", [{"name": ""}, {"name": 1}, {"colorDepth": 12}, {"mode": False},
                                    {"mode": 2}, {"waterMark": None}, {"waterMark": {"enabled": "false"}}])
def test_bad_entry(catalog, change):
    store(catalog, dict(ROW, **change))
    with pytest.raises(gui.StudioError):
        cat.read()


def test_duplicate_id_or_ambiguous_names(catalog):
    store(catalog, ROW, ROW)
    with pytest.raises(gui.StudioError):
        cat.read()
    other = dict(ROW, id="other", name="testHD")
    with pytest.raises(gui.StudioError):
        cat.names([ROW, other], False)
    assert cat.names([ROW, dict(other, mode=1)], False) == {"TestHD": cat.token(ROW)}


def test_readback_requires_caption_and_switches(catalog):
    store(catalog, ROW)
    key = cat.token(ROW)
    settings = dict(preset_text="TestHD", ten_bit=False, watermark=False, panorama=False)
    ep.verify(settings, key)
    for change in (dict(preset_text="Test"), dict(ten_bit=True), dict(watermark=True), dict(panorama=True)):
        with pytest.raises(gui.StudioError):
            ep.verify({**settings, **change}, key)


def test_only_fully_visible_unique_personal_row():
    st = Mock()
    image = Image.new("RGB", (300, 300), "#43454a")
    st.shot.return_value = image
    names = cat.names([ROW], False)
    key = cat.token(ROW)
    row = ("TestHD", (85, 248, 142, 260))
    st.ocr.return_value = [row]
    assert ep._personal(st, BOX, names, key, False) == (113, 254)
    with pytest.raises(gui.StudioError):
        ep._personal(st, BOX, names, key, True)
    ImageDraw.Draw(image).line((67, 254, 77, 254), fill="white", width=2)
    assert ep._personal(st, BOX, names, key, True) == (113, 254)
    for rows in ([row, row], [], [("Test...", row[1])], [("TestHD", (85, 259, 142, 270))]):
        st.ocr.return_value = rows
        with pytest.raises(gui.StudioError):
            ep._personal(st, BOX, names, key, True)


def pages(monkeypatch, rows):
    st = Mock()
    image = Image.new("RGB", (300, 300), "#43454a")
    st.shot.return_value = image
    st.ocr.side_effect = rows
    monkeypatch.setattr(ep, "_popup", Mock())
    monkeypatch.setattr(ep.time, "sleep", lambda _: None)
    return st


def test_scan_stops_on_intermediate_page_instead_of_skipping_to_end(monkeypatch):
    item = ("TestHD", (85, 129, 142, 141))
    st = pages(monkeypatch, [[("Other", (85, 174, 142, 186))], [item], []])
    assert ep._find_personal(st, False, BOX, 1, {"TestHD": "saved"}, "saved", False) == (113, 135)
    assert [call.args[-1] for call in st.wheel.call_args_list] == [-1, -2]
    assert ep._popup.call_count == 4


def test_clipped_row_can_become_visible_but_duplicates_stop_immediately(monkeypatch):
    item = ("TestHD", (85, 109, 142, 121))
    st = pages(monkeypatch, [[("TestHD", (85, 256, 142, 268))], [item]])
    assert ep._find_personal(st, True, BOX, 1, {"TestHD": "saved"}, "saved", False) == (113, 115)
    st = pages(monkeypatch, [[item, item], [item]])
    with pytest.raises(gui.StudioError):
        ep._find_personal(st, True, BOX, 1, {"TestHD": "saved"}, "saved", False)
    assert st.wheel.call_count == 1


def test_stalled_scroll_or_changed_checkmark_cannot_select_another_row(monkeypatch):
    st = pages(monkeypatch, [[], []])
    with pytest.raises(gui.StudioError, match="My Presets"):
        ep._find_personal(st, False, BOX, 1, {"TestHD": "saved"}, "saved", False)
    assert st.wheel.call_count == 2
    st = pages(monkeypatch, [[("TestHD", (85, 129, 142, 141))]])
    with pytest.raises(gui.StudioError, match="selection changed"):
        ep._find_personal(st, False, BOX, 1, {"TestHD": "saved"}, "saved", True)
    assert st.wheel.call_count == 1
