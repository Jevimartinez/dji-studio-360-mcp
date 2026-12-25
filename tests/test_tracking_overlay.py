"""Smart Tracking can share AppOverlay with Studio's task panel at 100% scaling."""
from unittest.mock import Mock, call

import pytest

from dji360 import gui, native


PANEL = (1979, 80, 2275, 774)
BAR = (435, 774, 1978, 834)
SMART = (2137, 597)
QUEUE = (1682, 32, 2027, 454)
TARGET = (1110, 577, 1215, 685)


@pytest.fixture
def studio(monkeypatch):
    st = Mock()
    st.rel.side_effect = lambda x: x.box
    task = Mock(box=(1869, 4, 2028, 30), IsEnabled=True, ProcessId=77)
    st.root.return_value.ProcessId = 77
    st.by_id.return_value = task
    st.hwnd = 100
    st.overlay.return_value = 110
    st.dialogs.side_effect = [[Mock()], [Mock(box=QUEUE)], [Mock(box=QUEUE), Mock()]]
    monkeypatch.setattr(gui, "_is_queue", lambda d: d.box == QUEUE)
    monkeypatch.setattr(gui, "_dismiss_queue", Mock())
    monkeypatch.setattr(gui, "_user32", Mock())
    gui._user32.GetWindowLongW.return_value = 0
    monkeypatch.setattr(native, "_same_smart_button", Mock(return_value=True))
    monkeypatch.setattr(native, "_find", Mock(side_effect=[(604, 805), None, (604, 805)]))
    monkeypatch.setattr(native.time, "sleep", lambda _: None)
    return st


def test_recover_targets_only_task_and_tracking_buttons(studio):
    guard = Mock()
    assert native._activate_selection(studio, 110, PANEL, BAR, SMART, TARGET, guard) == QUEUE
    assert studio._send.call_args_list == [call(100, 1948, 17), call(100, *SMART)]
    assert guard.call_count == 4
    studio.click.assert_not_called()


@pytest.mark.parametrize("target", [(1600, 100, 1700, 170), (1680, 30, 1900, 450), (1800, 420, 1900, 530)])
def test_stop_before_drawing_through_a_task_panel(studio, target):
    with pytest.raises(gui.StudioError, match="overlaps"):
        native._activate_selection(studio, 110, PANEL, BAR, SMART, target, Mock())
    gui._dismiss_queue.assert_called_once_with(studio)
    studio._send.assert_called_once_with(100, 1948, 17)


@pytest.mark.parametrize("failure", ["stale", "owner", "unknown", "transparent", "moved"])
def test_failed_recovery_does_not_attempt_a_selection(studio, failure):
    guard = Mock()
    if failure == "stale":
        guard.side_effect = gui.StudioError("changed")
    elif failure == "owner":
        studio.root.return_value.ProcessId = 99
    elif failure == "unknown":
        studio.dialogs.side_effect = [[Mock()], [Mock()]]
    elif failure == "transparent":
        gui._user32.GetWindowLongW.return_value = 32
    else:
        native._same_smart_button.return_value = False
    with pytest.raises(gui.StudioError):
        native._activate_selection(studio, 110, PANEL, BAR, SMART, TARGET, guard)
    assert studio._send.call_count <= 1
    studio.click.assert_not_called()
