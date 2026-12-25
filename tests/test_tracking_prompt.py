"""Smart Tracking preview must restore the checkbox and cancel, never submit."""
from unittest.mock import Mock, call

import pytest

from dji360 import gui, native, tracking_prompt as prompt

BAR = (435, 774, 1978, 834)
START = (1262, 803)
CHECK = (455, 803)


@pytest.fixture
def editor(monkeypatch):
    st = Mock(s=.4)
    st.root.return_value.ProcessId = 12
    st.overlay.return_value = 100
    st.rel.side_effect = lambda cb: cb.box
    control = Mock(ControlTypeName="CheckBoxControl", ClassName="LightCheckBox_QMLTYPE_809",
                   ProcessId=12, IsEnabled=True, box=(448, 789, 584, 817))
    control.Name = "Habilitar Seguimiento de Multiplicador de Velocidad"
    dialog = Mock()
    dialog.GetChildren.return_value = [control]
    st.dialogs.return_value = [dialog]
    monkeypatch.setattr(gui, "_is_queue", lambda _: False)
    monkeypatch.setattr(gui, "_user32", Mock())
    gui._user32.GetWindowLongW.return_value = 0
    monkeypatch.setattr(prompt.time, "sleep", lambda _: None)
    monkeypatch.setattr(native, "_find", Mock(return_value=START))
    control.GetTogglePattern.return_value.ToggleState = 0
    return st, control


@pytest.mark.parametrize("speed,preview", [(False, False), (True, False), (None, True), (1, True), (None, 1)])
def test_options_require_a_box_and_valid_booleans(speed, preview):
    with pytest.raises(ValueError):
        prompt.validate(None, speed, preview)
    if type(speed) is int or type(preview) is int:
        with pytest.raises(ValueError):
            prompt.validate([.1, .2, .4, .6], speed, preview)


@pytest.mark.parametrize("initial,want,preview,clicks", [
    (False, None, False, 0), (False, False, True, 0), (True, False, False, 1),
    (False, True, False, 1), (False, True, True, 2), (True, False, True, 2)])
def test_verify_toggle_and_restore_before_cancel(editor, initial, want, preview, clicks):
    st, control = editor
    toggle = control.GetTogglePattern.return_value
    toggle.ToggleState = int(initial)

    def toggle_box(hwnd, *point):
        assert hwnd == 100 and point == CHECK
        toggle.ToggleState = 1-toggle.ToggleState

    st._send.side_effect = toggle_box
    result = prompt.configure(st, BAR, 100, START, want, preview, Mock())
    assert result["previous_speed_multiplier"] is initial
    assert result["speed_multiplier"] is (initial if want is None else want)
    assert st._send.call_count == clicks
    assert bool(toggle.ToggleState) is (initial if preview or want is None else want)


@pytest.mark.parametrize("failure", ["wrong", "unknown", "position", "disabled", "owner", "overlay", "stale"])
def test_mismatched_checkbox_does_not_click(editor, failure):
    st, control = editor
    guard = Mock()
    if failure == "wrong":
        control.Name = "Eliminar seguimiento inteligente"
    elif failure == "unknown":
        control.GetTogglePattern.return_value.ToggleState = 2
    elif failure == "position":
        control.box = (920, 789, 1100, 817)
    elif failure == "disabled":
        control.IsEnabled = False
    elif failure == "owner":
        control.ProcessId = 13
    elif failure == "overlay":
        st.overlay.return_value = 101
    else:
        guard.side_effect = [None, gui.StudioError("changed")]
    with pytest.raises(gui.StudioError):
        prompt.configure(st, BAR, 100, START, True, True, guard)
    st._send.assert_not_called()


def test_no_repeat_when_toggle_is_ignored(editor):
    st, _ = editor
    with pytest.raises(gui.StudioError, match="verify"):
        prompt.configure(st, BAR, 100, START, True, True, Mock())
    st._send.assert_called_once_with(100, *CHECK)


def test_cancel_checks_labels_and_overlay_then_verifies_exit(editor):
    st, _ = editor
    native._find.side_effect = [(1158, 803), START, (1158, 803)]
    st.overlay.side_effect = [100, None, None]
    st.dialogs.return_value = []
    prompt.cancel(st, BAR, 100, START, Mock())
    assert st._send.call_args_list == [call(100, 1158, 803)]


def test_reject_cancel_if_start_has_moved(editor):
    st, _ = editor
    native._find.side_effect = [(1158, 803), (1378, 803)]
    with pytest.raises(gui.StudioError, match="changed"):
        prompt.cancel(st, BAR, 100, START, Mock())
    st._send.assert_not_called()
