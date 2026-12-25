from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dji360 import gui, diagnostics


def test_response_probe_uses_only_a_bounded_null_message(monkeypatch):
    ping = Mock(side_effect=[1, 0])
    monkeypatch.setattr(gui, "_user32", SimpleNamespace(SendMessageTimeoutW=ping))
    assert gui.responsive(42)
    assert not gui.responsive(42)
    assert all(call.args[:6] == (42, 0, 0, 0, 0x23, 1500) for call in ping.call_args_list)


def test_hung_window_stops_before_capture_controls_or_click(monkeypatch):
    st = object.__new__(gui.Studio)
    st.hwnd = 42
    windows = Mock()
    windows.SendMessageTimeoutW.return_value = 0
    monkeypatch.setattr(gui, "_user32", windows)
    monkeypatch.setattr(gui.uia, "ControlFromHandle", Mock())
    for operation in (st.root, lambda: st._send(42, 1, 1), lambda: st._capture(42)):
        with pytest.raises(gui.StudioError, match="did not respond"):
            operation()
    gui.uia.ControlFromHandle.assert_not_called()
    windows.PrintWindow.assert_not_called()
    windows.PostMessageW.assert_not_called()


@pytest.mark.parametrize("running,handle,response", [(False, None, None), (True, None, None),
                                                       (True, 42, False), (True, 42, True)])
def test_doctor_reports_process_and_window_separately(monkeypatch, running, handle, response):
    monkeypatch.setattr(diagnostics.draft, "studio_running", lambda: running)
    monkeypatch.setattr(diagnostics.draft, "list_projects", lambda: [])
    monkeypatch.setattr(gui, "_find_hwnd", lambda: handle)
    probe = Mock(return_value=response)
    monkeypatch.setattr(gui, "responsive", probe)
    result = diagnostics.doctor()
    assert result["running"] == running and result["window_responsive"] is response
    assert (gui.NOT_RESPONDING in result["issues"]) == (response is False)
    assert probe.call_count == int(bool(handle))
