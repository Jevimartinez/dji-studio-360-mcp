from types import SimpleNamespace

import pytest

from dji360 import export_controls, gui


@pytest.mark.parametrize("name", ["", " ", ".mp4", "..", "aux.mp4", "CON.MP4", "Com1.bak",
                                  "COM¹", "a:b", "a/b", r"a\b", "name.", "x\n", "a"*236])
def test_export_name_rejects_ambiguous_destinations(name):
    with pytest.raises(ValueError):
        gui.export_name(name, [])


def test_separate_preferences_and_queued_names(tmp_path, monkeypatch):
    normal, pano = tmp_path / "normal", tmp_path / "360"
    normal.mkdir()
    pano.mkdir()
    monkeypatch.setattr(gui.draft, "DJI_ROOT", tmp_path)
    (tmp_path / "setting.ini").write_text(
        f'key_export_folder={normal}\nkey_export_pano_folder="{pano}"\n', encoding="utf-8")
    assert gui.export_folder() == normal
    assert gui.export_folder(panorama=True) == pano
    (pano / "Cámara.mp4").touch()
    (normal / "Cámara (2).mp4").mkdir()
    queued = [normal / "CÁMARA (3).mp4"]
    assert gui.export_name("Cámara.MP4", [normal, pano], queued) == "Cámara (4)"


def test_submit_once_even_on_timeout(monkeypatch):
    calls = []
    st = SimpleNamespace(_target=lambda: 55, _send=lambda *a: calls.append(a), rel=lambda c: (30, 60, 40, 70), dialogs=lambda: [1])
    monkeypatch.setattr(gui, "_export_surface", lambda s: (55, SimpleNamespace(IsEnabled=True)))
    monkeypatch.setattr(gui, "_export_open", lambda s: True)
    monkeypatch.setattr(gui.time, "sleep", lambda t: None)
    with pytest.raises(gui.StudioError, match="unconfirmed"):
        gui._submit_export(st)
    assert calls == [(55, 35, 65)]


def test_cancel_refuses_another_popup(monkeypatch):
    st = SimpleNamespace(overlay=lambda: 42, dialogs=lambda: [1, 2])
    monkeypatch.setattr(gui, "_confirm", lambda s: (1, 2))
    with pytest.raises(gui.StudioError, match="one export"):
        gui.cancel_export_dialog(st)


def test_cancel_fallback_only_messages_studio_overlay(monkeypatch):
    events = []
    st = SimpleNamespace(hwnd=55, dialogs=lambda: [1] if len(events) < 7 else [], overlay=lambda: None)
    monkeypatch.setattr(gui, "_export_open", lambda s: True)
    monkeypatch.setattr(gui, "_export_surface", lambda s: (42, 1))
    monkeypatch.setattr(gui, "_user32", SimpleNamespace(PostMessageW=lambda *a: events.append(a)))
    monkeypatch.setattr(gui.time, "sleep", lambda t: None)
    gui.cancel_export_dialog(st)
    assert [(h, msg) for h, msg, *_ in events] == [(42, m) for m in (256, 257, 7, 256, 257, 256, 257)]


@pytest.mark.parametrize("values,selected", [
    (["Cronología completa", "Un único clip"], True),
    (["Varios clips individuales"], False),
    (["Entire timeline", "Multiple individual clips"], False),
    (["Single clip"], True),
    ([], False),
])
def test_export_scope_must_match_selection(values, selected):
    with pytest.raises(gui.StudioError, match="range and method"):
        export_controls.scope(values, selected)


def test_native_export_scope_ocr():
    assert export_controls.scope(["Cronologíacompleta", "Unúnicoclip"], False) == ("timeline", "single_clip")
    assert export_controls.scope(["Variosclipsindividuales"], True) == ("selected_clip", "individual_clips")
    assert export_controls.scope(["Multiple individual clips"], True)[0] == "selected_clip"


@pytest.mark.parametrize("states,resolution", [
    ((0, 1), "1080P-1920x1080"), ((0, 1), "4K"), ((1, 1), "4K-3840x1920"),
    ((0, 0), "8K-7680x3840"), ((1, 0), "4K-3840x1920"),
])
def test_panorama_guard_refuses_ambiguous_types_or_dimensions(states, resolution):
    with pytest.raises(gui.StudioError):
        gui.check_export_type(*states, True, resolution)


def test_native_export_ratio_and_type():
    gui.check_export_type(0, 1, True, "4K - 3840 × 1920")
    gui.check_export_type(0, 1, True, "8K-7776x3888")
    gui.check_export_type(1, 0, False, "1080P-1920x1080")


def test_switch_guard_rejects_an_unrelated_change(monkeypatch):
    state = [1, 0, 1, 0, 0]

    def change():
        state[2] = 0
        state[3] = 1

    switch = SimpleNamespace(IsEnabled=True, GetTogglePattern=lambda: SimpleNamespace(Toggle=change))
    monkeypatch.setattr(gui, "_export_surface", lambda s: (55, None))
    monkeypatch.setattr(export_controls, "switches", lambda s: ([switch]*5, state.copy()))
    monkeypatch.setattr(gui.time, "sleep", lambda t: None)
    with pytest.raises(gui.StudioError, match="confirm"):
        export_controls.configure(None, False, None)
