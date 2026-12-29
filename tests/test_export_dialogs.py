"""Timing and ownership guards for Studio's method popup and Windows folder picker."""
from unittest.mock import Mock, PropertyMock

import pytest

from dji360 import export_controls as controls, gui, studio_ui as ui


@pytest.mark.parametrize("delay, clicks", [(0, 1), (6, 1), (9, 2)])
def test_method_menu_only_reopens_if_no_popup_appeared(monkeypatch, delay, clicks):
    st = Mock(s=.4)
    st.overlay.return_value = 5
    box = (100, 100, 340, 130)
    st.rel.return_value = box
    monkeypatch.setattr(controls.time, "sleep", lambda _: None)
    monkeypatch.setattr(gui, "_activate_export", Mock())
    monkeypatch.setattr(gui, "_export_surface", lambda _: (5, None))
    monkeypatch.setattr(gui, "_form", lambda _: (None, {"EditControl": object()}))
    monkeypatch.setattr(gui, "_export_dialogs", Mock(side_effect=[[1]]*delay+[[1, 2]]*2))
    controls._method_popup(st, 5, box)
    assert st._send.call_count == clicks
    assert st._send.call_args.args == (5, 321, 246)


def test_method_menu_stops_on_wrong_overlay(monkeypatch):
    st = Mock(s=.4)
    st.overlay.return_value = 6
    box = (100, 100, 340, 130)
    st.rel.return_value = box
    monkeypatch.setattr(controls.time, "sleep", lambda _: None)
    monkeypatch.setattr(gui, "_activate_export", Mock())
    monkeypatch.setattr(gui, "_export_surface", lambda _: (5, None))
    monkeypatch.setattr(gui, "_form", lambda _: (None, {"EditControl": object()}))
    monkeypatch.setattr(gui, "_export_dialogs", lambda _: [1])
    with pytest.raises(gui.StudioError):
        controls._method_popup(st, 5, box)
    st._send.assert_called_once()


@pytest.fixture
def picker(monkeypatch):
    st = Mock()
    st.overlay.return_value = 8
    state = (1, 2, 8, (3,))
    dlg = Mock(NativeWindowHandle=99, ProcessId=2, Name="Select folder")
    edit = dlg.EditControl.return_value
    edit.IsPassword = False
    accept, cancel = Mock(Name="Select folder", IsEnabled=True), Mock(Name="Cancel", IsEnabled=True)
    dlg.ButtonControl.side_effect = lambda AutomationId: {"1": accept, "2": cancel}[AutomationId]
    monkeypatch.setattr(ui.time, "sleep", lambda _: None)
    monkeypatch.setattr(ui, "identity", lambda _: state)
    monkeypatch.setattr(ui.draft, "open_project_ids", lambda: [3])
    monkeypatch.setattr(ui, "file_dialog", Mock(return_value=dlg))
    return st, state, dlg, edit.GetValuePattern.return_value, accept, cancel


def test_picker_verifies_value_after_initialization(picker):
    st, state, dlg, pattern, accept, cancel = picker
    type(pattern).Value = PropertyMock(side_effect=["", "", "old", "old", "old", "old", "new\\", "new\\"])
    ui.file_dialog.side_effect = [dlg]*8+[None]
    ui.choose_folder(st, state, (100, 200), "new")
    accept.GetInvokePattern().Invoke.assert_called_once()
    cancel.GetInvokePattern().Invoke.assert_not_called()
    pattern.SetValue.assert_called_once_with("new\\")


def test_picker_rejects_late_replacement(picker):
    st, state, _, pattern, accept, cancel = picker
    type(pattern).Value = PropertyMock(side_effect=["old"]*4+["new\\", "other"])
    with pytest.raises(gui.StudioError, match="field changed"):
        ui.choose_folder(st, state, (100, 200), "new")
    accept.GetInvokePattern().Invoke.assert_not_called()
    cancel.GetInvokePattern().Invoke.assert_called_once()


def test_picker_never_confirms_or_cancels_another_window(picker):
    st, state, dlg, pattern, accept, cancel = picker
    pattern.Value = "old"
    ui.file_dialog.side_effect = [dlg, dlg, Mock(NativeWindowHandle=100)]
    with pytest.raises(gui.StudioError):
        ui.choose_folder(st, state, (100, 200), "new")
    accept.GetInvokePattern().Invoke.assert_not_called()
    cancel.GetInvokePattern().Invoke.assert_not_called()


def test_unstable_location_never_writes_or_submits_a_folder(picker):
    st, state, _, pattern, accept, cancel = picker
    type(pattern).Value = PropertyMock(side_effect=["a", "b"]*6)
    with pytest.raises(gui.StudioError, match="still changing"):
        ui.choose_folder(st, state, (100, 200), "new")
    pattern.SetValue.assert_not_called()
    accept.GetInvokePattern().Invoke.assert_not_called()
    cancel.GetInvokePattern().Invoke.assert_not_called()
