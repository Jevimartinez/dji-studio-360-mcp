import asyncio
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from dji360 import gui, server, studio_ui as ui


def test_default_profile_is_explicit_and_contains_no_external_editors(monkeypatch):
    names = {t.name for t in asyncio.run(server.studio.list_tools())}
    assert names == server.STUDIO_TOOLS
    assert {"dji_camera_movement", "dji_movement_range", "dji_remove_movement", "dji_reset_movements"} <= names
    assert {"dji_inspect", "dji_control", "dji_speed", "dji_panel", "dji_import_media"} <= names
    assert not names.intersection({"render_draft", "dji_finish_edit", "dji_check_motion", "dji_write_timeline",
                                   "dji_music_beats", "dji_compose", "track_subject"})
    selected = []
    monkeypatch.setattr(server.studio, "run", lambda _: selected.append("studio"))
    monkeypatch.setattr(server.mcp, "run", lambda _: selected.append("extended"))
    monkeypatch.setattr(server.sys, "argv", ["dji-avata360-mcp"])
    server.main()
    server.sys.argv.append("--extended")
    server.main()
    assert selected == ["studio", "extended"]


@pytest.mark.parametrize("data", [
    {"kind": "click"}, {"kind": "click", "ref": "u1", "point": [10, 10]},
    {"kind": "click", "ref": "u1", "text": "unsafe"},
    {"kind": "drag", "point": [10, 10]}, {"kind": "edit", "point": [20, 20], "text": "abc"},
    {"kind": "edit", "ref": "u2", "text": "X\nEnter"},
    {"kind": "slider", "ref": "u2", "fraction": 1.1},
    {"kind": "scroll", "ref": "u1", "notches": 0}, {"kind": "toggle", "ref": "u1"},
])
def test_bad_action(data):
    with pytest.raises(ValueError):
        ui.Action(**data)


@pytest.fixture
def window(monkeypatch):
    im = Image.new("RGB", (200, 80))
    calls = []
    item = {"role": "Button", "enabled": True, "box": (20, 20, 40, 40)}
    st = SimpleNamespace(hwnd=55, overlay=lambda: None, shot=lambda _: im.copy(),
                         dialogs=lambda: [], rect=lambda: (0, 0, 200, 80),
                         _send=lambda *args: calls.append(args))
    state = (55, 33, None, (1,), (0, 0, 200, 80), ())
    monkeypatch.setattr(ui, "identity", lambda st: state)
    monkeypatch.setattr(ui, "controls", lambda st: [(item.copy(), object())])
    monkeypatch.setattr(ui, "_last", None)
    snap, _ = ui.inspect(st, words=False)
    return st, snap["snapshot"], calls, item, im


def test_one_use_snapshot(window):
    st, token, calls, _, _ = window
    click = ui.Action(kind="click", ref="u0")
    assert ui.act(st, token, click)["status"] == "sent"
    with pytest.raises(gui.StudioError):
        ui.act(st, token, click)
    assert calls == [(55, 30, 30)]


@pytest.mark.parametrize("change", ["expired", "pixels", "identity", "control", "outside", "destination"])
def test_stale_actions_cannot_send(window, change, monkeypatch):
    st, token, calls, item, im = window
    action = ui.Action(kind="click", ref="u0")
    if change == "expired":
        ui._last.created = time.monotonic() - 181
    elif change == "pixels":
        im.putpixel((30, 30), (200, 0, 0))
    elif change == "identity":
        monkeypatch.setattr(ui, "identity", lambda st: ("different",))
    elif change == "control":
        item["enabled"] = False
    elif change == "outside":
        action = ui.Action(kind="click", point=[-1, 0])
    else:
        action = ui.Action(kind="drag", point=[12, 12], end=[200, 40])
    with pytest.raises((gui.StudioError, ValueError)):
        ui.act(st, token, action)
    assert calls == []


def test_native_speed_rejects_multiple_videos_and_invalid_rate(monkeypatch):
    clips = [{"type": "PanoramaVideo"}, {"type": "VideoClip"}]
    monkeypatch.setattr(ui.draft, "load", lambda pid: (None, {}))
    monkeypatch.setattr(ui.draft, "summarize", lambda doc: {"tracks": [{"clips": clips}]})
    with pytest.raises(gui.StudioError, match="single"):
        ui._video(1)
    with pytest.raises(ValueError):
        ui.speed(None, 1, float("nan"))


def test_speed_grid_rejects_missing_or_moved_labels():
    labels = [("Ninguno", (0, 0, 40, 10)), ("Montaje", (134, 0, 174, 10)),
              ("Saltar", (67, 87, 107, 97)), ("Salida rá...", (201, 87, 241, 97))]
    assert ui._preset_point(labels, "jump", 0.4) == (87, 48)
    assert ui._preset_point(labels, "fast_out", 0.4) == (221, 48)
    with pytest.raises(gui.StudioError):
        ui._preset_point(labels, "montage", 1.0)
    with pytest.raises(gui.StudioError):
        ui._preset_point(labels[1:], "jump", 0.4)
    with pytest.raises(gui.StudioError):
        ui._preset_point(labels+labels, "jump", 0.4)


def test_spanish_custom_curve_caption_is_specific_to_the_speed_grid():
    labels = [("Ninguno", (25, 118, 73, 130)), ("Montaje", (159, 118, 207, 130)),
              ("Saltar", (92, 205, 140, 217)), ("Personal...", (92, 118, 140, 130))]
    assert ui._preset_point(labels, "custom", .4) == (116, 80)
    assert not gui.matches("custom", "Personal...")
    assert gui.matches("custom", "Personalizada")
    with pytest.raises(gui.StudioError):
        ui._preset_point(labels+labels[-1:], "custom", .4)


def test_native_curve_uses_source_relative_times():
    nodes = [
        {"id": "d", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "clips": [{"id": "c", "e": 2000000}]},
        {"id": "c", "__type__": "VideoClip", "filters": [{"k": "SourceRangeFilter", "v": "s"}]},
        {"id": "s", "__type__": "SourceRangeFilter", "speed_type": 3, "speed": 1.5, "curve_type": 5,
         "source_range": [2000000, 5000000], "curve_speeds": [
             {"position": 2000000, "speed": 1}, {"position": 3500000, "speed": 4}]},
    ]
    clip = ui.draft.summarize({"data": {"nodes": nodes}})["tracks"][0]["clips"][0]
    assert clip["curve_type"] == 5 and "speed" not in clip
    assert clip["curve_speeds"] == [{"t": 0, "rate": 1}, {"t": 1.5, "rate": 4}]


def test_halfway_slider_lands_in_the_center(window, monkeypatch):
    st, _, calls, item, _ = window
    item.update(role="Slider", box=(10, 10, 152, 20))
    snap, _ = ui.inspect(st, words=False)
    ui.act(st, snap["snapshot"], ui.Action(kind="slider", ref="u0", fraction=0.5))
    assert calls == [(55, 81, 15)]


def test_speed_edit_clears_prefix_and_checks_before_committing(monkeypatch):
    pattern = SimpleNamespace(Value="1x", IsReadOnly=False)
    pattern.SetValue = lambda value: setattr(pattern, "Value", value+"x")
    control = SimpleNamespace(IsPassword=False, HasKeyboardFocus=True, GetValuePattern=lambda: pattern)
    submitted = []
    st = SimpleNamespace(hwnd=55, overlay=lambda: None, _target=lambda: 55, rel=lambda _: (5, 6, 12, 14),
                         _send=lambda *args: None, press_enter=lambda: submitted.append(pattern.Value))
    def post(hwnd, msg, ch, flags):
        pattern.Value = pattern.Value[:-1] + chr(ch) + "x"
        return True
    monkeypatch.setattr(ui.time, "sleep", lambda t: None)
    monkeypatch.setattr(ui.gui, "_user32", SimpleNamespace(PostMessageW=post))
    ui.enter(st, control, "2", speed_field=True)
    assert submitted == ["2x"]
    pattern.SetValue = lambda value: None
    with pytest.raises(gui.StudioError, match="clear"):
        ui.enter(st, control, "3", speed_field=True)
    assert submitted == ["2x"]


def test_foreign_window_is_never_an_action_target():
    dlg = SimpleNamespace(NativeWindowHandle=42, ProcessId=123, ClassName="CustomWindow_QMLTYPE")
    st = SimpleNamespace(dialogs=lambda: [dlg], overlay=lambda: None, root=lambda: SimpleNamespace(ProcessId=321))
    with pytest.raises(gui.StudioError, match="Unsupported dialog"):
        ui.surface(st)


def test_dialog_inspection_uses_its_own_geometry(window, monkeypatch):
    parent, _, _, _, _ = window
    surface = SimpleNamespace(hwnd=62, rect=lambda: (110, 30, 180, 90), overlay=lambda: None,
                              shot=lambda _: Image.new("RGB", (70, 60)))
    monkeypatch.setattr(ui, "surface", lambda _: surface)
    r, im = ui.inspect(parent, words=False)
    assert r["surface"] == "dialog" and im.size == (70, 60)
    with pytest.raises(ValueError):
        ui.act(parent, r["snapshot"], ui.Action(kind="click", point=(110, 30)))


def test_menu_click_uses_accessibility_not_underlying_window(window, monkeypatch):
    st, _, calls, item, _ = window
    item.update(role="MenuItem")
    invoked = []
    node = SimpleNamespace(GetInvokePattern=lambda: SimpleNamespace(Invoke=lambda: invoked.append(True) or True))
    monkeypatch.setattr(ui, "controls", lambda s: [(item, node)])
    snap, _ = ui.inspect(st, words=False)
    ui.act(st, snap["snapshot"], ui.Action(kind="click", ref="u0"))
    assert not calls and invoked == [True]


def test_file_dialog_only_queries_studio_windows(monkeypatch):
    queries = []
    dialog = SimpleNamespace(NativeWindowHandle=42, ProcessId=7, ClassName="#32770", IsOffscreen=False)
    st = SimpleNamespace(root=lambda: SimpleNamespace(ProcessId=7), children=lambda: [])
    monkeypatch.setattr(gui, "dialog_handles", lambda pid: {42} if pid == 7 else set())
    monkeypatch.setattr(gui.uia, "ControlFromHandle", lambda handle: queries.append(handle) or dialog)
    monkeypatch.setattr(gui.uia, "GetRootControl", lambda: pytest.fail("Desktop-wide UIA query"))
    assert ui.file_dialog(st) is dialog
    assert queries == [42]
    dialog.ProcessId = 8
    with pytest.raises(gui.StudioError, match="changed"):
        ui.file_dialog(st)


def test_file_dialog_rejects_multiple_studio_pickers(monkeypatch):
    def item(hwnd):
        return SimpleNamespace(NativeWindowHandle=hwnd, ProcessId=7, ClassName="#32770", IsOffscreen=False)
    st = SimpleNamespace(root=lambda: SimpleNamespace(ProcessId=7), children=lambda: [item(11)])
    monkeypatch.setattr(gui, "dialog_handles", lambda pid: {11, 12})
    monkeypatch.setattr(gui.uia, "ControlFromHandle", item)
    with pytest.raises(gui.StudioError, match="Multiple"):
        ui.file_dialog(st)


def test_material_highlight_requires_unique_icon_and_caption():
    tabs = [{"box": (i*40, 0, i*40+22, 41)} for i in range(8)]
    im = Image.new("RGB", (320, 41))
    red = (235, 32, 54)
    assert ui.highlighted_material(tabs, im) is None
    im.paste(red, (0, 0, 10, 10))
    assert ui.highlighted_material(tabs, im) is None
    im.paste(red, (0, 27, 10, 35))
    assert ui.highlighted_material(tabs, im) is tabs[0]
    assert ui.highlighted_material(tabs[:-1], im) is None
    im.paste(red, (42, 0, 49, 37))
    assert ui.highlighted_material(tabs, im) is None


@pytest.mark.parametrize("changed", [False, True])
def test_import_waits_for_progress_only_on_same_project(monkeypatch, changed):
    calls = []
    state = (11, 55, None, (3,), (0, 0, 1200, 800), ())
    progress = (11, 55, 22, (4,) if changed else (3,), state[4], ((10, 10, 40, 40),))
    observations = iter([progress, state, state])
    view = SimpleNamespace(ocr=lambda *args, **kw: [("Import", (10, 20, 40, 30))],
                           click=lambda *args: calls.append(args), by_id=lambda name: object(), s=.4)
    tab = {"role": "TabItem", "panel": "media", "box": (20, 38, 42, 79)}
    tile = {"role": "Button", "id": "delegateItem0", "name": "sample.mp4"}
    monkeypatch.setattr(ui.media, "source", lambda path, types: path)
    monkeypatch.setattr(ui, "panel", lambda *args: None)
    monkeypatch.setattr(ui, "editor", lambda *args: state)
    monkeypatch.setattr(ui, "identity", lambda st: next(observations))
    monkeypatch.setattr(ui, "file_dialog", lambda st: None)
    monkeypatch.setattr(ui, "controls", lambda st: [(tab, None)]+([(tile, None)] if calls else []))
    monkeypatch.setattr(ui, "pick_open_file", lambda *args: None)
    monkeypatch.setattr(ui.time, "sleep", lambda duration: None)
    result = ui.import_media(view, 3, "sample.mp4")
    assert result["status"] == ("unconfirmed" if changed else "verified")
    assert calls == [(25, 25)]


@pytest.mark.parametrize("case", ["slow", "stuck", "changed", "error", "duplicate"])
def test_import_observation_never_repeats_open(monkeypatch, case):
    from unittest.mock import Mock

    state = (11, 55, None, (3,), (0, 0, 1200, 800), ())
    view = Mock(s=.4)
    view.ocr.return_value = [("Import", (10, 20, 40, 30))]
    tab = {"role": "TabItem", "panel": "media", "box": (20, 38, 42, 79)}
    tile = {"role": "Button", "id": "delegateItem0", "name": "sample.osv"}
    pick = Mock()
    monkeypatch.setattr(ui.media, "source", lambda path, types: path)
    monkeypatch.setattr(ui, "panel", Mock())
    monkeypatch.setattr(ui, "editor", Mock(return_value=state))
    monkeypatch.setattr(ui, "pick_open_file", pick)
    monkeypatch.setattr(ui, "identity", Mock(return_value=(11, 56, *state[2:]) if case == "changed" else state))
    busy = gui.StudioNotResponding(gui.NOT_RESPONDING)
    dialog = Mock(side_effect=[None, busy, gui.StudioError("unexpected dialog") if case == "error" else None, None])
    monkeypatch.setattr(ui, "file_dialog", dialog)
    grid = [(tab, None)]
    monkeypatch.setattr(ui, "controls", Mock(side_effect=[grid, grid, busy,
                        grid+[(tile, None)]*(2 if case == "duplicate" else 1)]))
    ticks = iter([0, 1, 50] if case == "stuck" else [0, 1, 5, 10, 50])
    monkeypatch.setattr(ui, "time", SimpleNamespace(monotonic=lambda: next(ticks), sleep=lambda _: None))
    if case == "error":
        with pytest.raises(gui.StudioError, match="unexpected dialog"):
            ui.import_media(view, 3, "sample.osv")
    else:
        result = ui.import_media(view, 3, "sample.osv")
        assert result["status"] == ("verified" if case == "slow" else "unconfirmed")
    view.click.assert_called_once_with(25, 25)
    pick.assert_called_once_with(view, 3, "sample.osv")
