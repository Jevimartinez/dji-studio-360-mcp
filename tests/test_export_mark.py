"""Native export logo selection and safety boundaries."""
from contextlib import contextmanager
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import export_controls as controls, export_mark as mark, export_presets, export_save, gui


def sample(active="avata", y=78):
    image = Image.new("RGB", (268, 276), (69, 69, 69))
    draw = ImageDraw.Draw(image)
    if active:
        index = mark.icons.SERIES.index(active)
        draw.rectangle((5, 36+index*32, 114, 64+index*32), fill=(53, 53, 53))
    if y:
        for x, dy in ((132, -1), (134, 1), (136, 3), (138, 1), (140, -1), (142, -4)):
            image.putpixel((x, y+dy), (244,)*3)
    return image


@pytest.mark.parametrize("series", mark.icons.SERIES)
def test_all_series_use_the_export_overlay_palette(series):
    frame = sample(series)
    assert mark.selected_series(frame) == series
    assert mark.tick(frame, 78)
    assert not mark.tick(frame, 110)
    assert not mark.tick(frame, 0)
    frame.putpixel((136, 76), (244,)*3)
    assert not mark.tick(frame, 78)


@pytest.mark.parametrize("case", ["missing", "ambiguous", "wrong_size", "unrecognized"])
def test_no_click_on_ambiguous_series(case):
    frame = sample(None if case == "missing" else "nano")
    if case == "ambiguous":
        frame.putpixel((110, 50), (53,)*3)
    if case == "unrecognized":
        frame.putpixel((110, 50), (170,)*3)
    if case == "wrong_size":
        frame = frame.crop((0, 0, 267, 276))
    with pytest.raises(gui.StudioError):
        mark.selected_series(frame)


@pytest.mark.parametrize("case", ["ok", "missing", "ambiguous", "moved", "other_series", "scroll"])
def test_resolve_only_a_checked_installed_icon(monkeypatch, case):
    st = Mock()
    first = sample(y=None if case in ("missing", "scroll") else 78)
    after = sample("action" if case == "other_series" else "avata", y=110 if case == "moved" else 78)
    if case in ("missing", "ambiguous"):
        after = first
    state = Mock(side_effect=[first, first, after, after] if case == "scroll" else [first]+[after]*12)
    monkeypatch.setattr(mark.time, "sleep", Mock())
    monkeypatch.setattr(mark.icons, "icon", lambda st, name: name)
    monkeypatch.setattr(mark.icons, "match", lambda im, name:
                        (181, 78 if name == "avata_360_1" or case == "ambiguous" else 110))
    if case in ("ok", "scroll"):
        assert mark.find(st, (5, 15, 273, 291), state, "avata") == ("avata_360_1", (181, 78))
        assert st.wheel.call_count == int(case == "scroll")
    else:
        with pytest.raises(gui.StudioError):
            mark.find(st, (5, 15, 273, 291), state, "avata")
    st._send.assert_not_called()


@pytest.mark.parametrize("case", ["ok", "wrong", "delayed", "stuck", "changed"])
def test_one_native_click_then_reopen_and_verify(monkeypatch, case):
    st = Mock()
    st.overlay.return_value = 456 if case == "changed" else 123
    frame = sample(y=None)

    @contextmanager
    def menu(st):
        yield 123, (20, 40, 288, 316), lambda: frame

    monkeypatch.setattr(mark, "popup", menu)
    monkeypatch.setattr(mark, "series_points", lambda st, im: {"avata": (44, 210)})
    monkeypatch.setattr(mark, "find", lambda *args: ("avata_360_2", (181, 110)))
    monkeypatch.setattr(mark.icons, "icon", Mock())
    monkeypatch.setattr(mark.icons, "match", Mock(return_value=(181, 110)))
    monkeypatch.setattr(mark.time, "sleep", Mock())
    dialogs = [[1, 2]]*4 if case == "stuck" else [[1, 2], [1, 2], [1]] if case == "delayed" else [[1]]
    monkeypatch.setattr(gui, "_export_dialogs", Mock(side_effect=dialogs))
    monkeypatch.setattr(mark, "read", lambda st: "avata_360_1" if case == "wrong" else "avata_360_2")
    if case in ("wrong", "stuck", "changed"):
        with pytest.raises(gui.StudioError):
            mark.select(st, "avata_360_2")
    else:
        mark.select(st, "avata_360_2")
    st._send.assert_called_once_with(123, 201, 150, hover=.12)


@pytest.mark.parametrize("kwargs", [
    {"watermark": False}, {"watermark": None}, {"watermark_design": "../icon"},
    {"panorama": True}, {"individual_clips": True}, {"clip_id": "c"},
])
def test_reject_incompatible_settings_before_opening_studio(kwargs):
    args = dict(clip_id=None, watermark=True, watermark_design="dji")
    args.update(kwargs)
    with pytest.raises(ValueError):
        controls.inspect(None, 1, **args)


def test_preview_rolls_back_design_after_interrupted_capture(monkeypatch):
    logo = ["avata_360_1"]
    monkeypatch.setattr(controls, "_scroll", Mock())
    monkeypatch.setattr(gui, "_export_surface", lambda st: (9, None))
    monkeypatch.setattr(mark, "read", lambda st: logo[0])
    monkeypatch.setattr(mark, "select", lambda st, name: logo.__setitem__(0, name))
    with pytest.raises(RuntimeError, match="capture"):
        with controls.option_scope(None, None, None, "dji", preview=True) as choices:
            assert logo == ["dji"] and choices == {"watermark_design": "dji"}
            raise RuntimeError("capture")
    assert logo == ["avata_360_1"]


def test_preset_save_and_readback_match_device_not_just_enabled_state(monkeypatch):
    row = dict(id="one", name="Logo", colorDepth=8, mode=0, waterMark=dict(enabled=True, waterMarkSlug="dji"))
    settings = dict(ten_bit=False, panorama=False, watermark=True, watermark_design="dji", preset_text="Logo")
    monkeypatch.setattr(export_presets.catalog, "read", lambda: [row])
    preset = export_save.saved([], [row], "Logo", settings)["saved_preset"]
    export_presets.verify(settings, preset)
    settings["watermark_design"] = "avata_360_1"
    with pytest.raises(gui.StudioError):
        export_save.saved([], [row], "Logo", settings)
    with pytest.raises(gui.StudioError):
        export_presets.verify(settings, preset)
    with pytest.raises(gui.StudioError):
        export_presets.restored(settings, dict(settings, watermark_design="dji"))


@pytest.mark.parametrize("reason", ["ok", "other_edit", "wrong_design", "wrong_position",
                                    "new_tab", "during_copy", "unreadable", "hidden"])
def test_account_for_the_watermark_saved_by_export(monkeypatch, reason):
    from copy import deepcopy
    from dji360 import draft

    before = {"data": {"nodes": [
        {"id": "p", "__type__": "Draft"}, {"id": "c", "__type__": "Clip"},
    ]}}
    after = deepcopy(before)
    rows = after["data"]["nodes"]
    rows[0].update(watermark="w", assets=["a"])
    rows.extend([
        dict(id="w", __type__="Watermark", parent_id="p", resource_asset="a",
             translate_x=.85, translate_y=-.86),
        dict(id="a", __type__="Asset", scheme=5, type=16, locator="dji", ref_nodes=["w"]),
    ])
    settings = dict(watermark=True, watermark_position="top_right", watermark_design="dji")
    backup = Mock(return_value="copy")
    monkeypatch.setattr(draft, "load", Mock(side_effect=[(None, before), (None, after if reason == "during_copy" else before)]))
    monkeypatch.setattr(draft, "backup", backup)
    monkeypatch.setattr(draft, "open_project_ids", lambda: [1, 2] if reason == "new_tab" else [1])
    monkeypatch.setattr(mark.time, "sleep", Mock())
    if reason == "hidden":
        assert mark.protect(1, {"watermark": False}) is None
        backup.assert_not_called()
        return
    if reason in ("during_copy", "new_tab"):
        with pytest.raises(gui.StudioError, match="backup"):
            mark.protect(1, settings)
        return
    protection = mark.protect(1, settings)
    backup.assert_called_once_with(1)
    if reason == "other_edit":
        rows[1]["length"] = 1
    if reason == "wrong_design":
        rows[-1]["locator"] = "avata_360_2"
    if reason == "wrong_position":
        rows[-2]["translate_y"] = .86
    monkeypatch.setattr(draft, "load", Mock(return_value=(None, after),
                                           side_effect=OSError if reason == "unreadable" else None))
    result = mark.report(1, settings, protection)
    assert result["backup"] == "copy"
    if reason == "ok":
        assert result["status"] == "verified" and result["changed"]
        assert result["before"] is None and result["after"]["design"] == "dji"
    else:
        assert result["status"] == "unconfirmed" and "advice" in result


@pytest.mark.parametrize("reason", ["moved", "another_process", "another_popup"])
def test_never_dismiss_a_replacement_popup(monkeypatch, reason):
    st = Mock()
    st.shot.return_value.height = 1000
    st.overlay.return_value = 8
    st.root.return_value.ProcessId = 12
    st.rel.return_value = (37, 132, 305, 408)
    popup = Mock(ClassName="QQuickPopupItem", ProcessId=12)
    monkeypatch.setattr(gui, "_export_surface", lambda st: (8, None))
    monkeypatch.setattr(gui, "_export_dialogs", lambda st: [Mock(), popup])
    monkeypatch.setattr(controls, "_dropdown", Mock())
    monkeypatch.setattr(mark, "field", lambda st: (100, 100, 345, lambda: True))
    with pytest.raises(gui.StudioError, match="watermark menu"):
        with mark.popup(st) as (_, _, image):
            image()
            if reason == "moved":
                st.rel.return_value = (37, 122, 305, 398)
            if reason == "another_process":
                popup.ProcessId = 13
            if reason == "another_popup":
                popup.ClassName = "Other"
    st._send.assert_not_called()
