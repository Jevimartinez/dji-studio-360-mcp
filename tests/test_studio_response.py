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


@pytest.mark.parametrize("responds,message", [(False, "did not respond"), (True, "accessibility failed")])
def test_com_failure_checks_response_once_without_repeating_the_edit(monkeypatch, responds, message):
    from contextlib import nullcontext

    monkeypatch.setattr(gui, "editor_access", nullcontext)
    monkeypatch.setattr(gui.uia, "UIAutomationInitializerInThread", nullcontext)
    monkeypatch.setattr(gui, "_find_hwnd", lambda: 42)
    monkeypatch.setattr(gui, "Studio", Mock())
    probe = Mock(side_effect=[True, responds])
    monkeypatch.setattr(gui, "responsive", probe)
    edit = Mock(side_effect=gui.COMError(-2146233083, None, (None, None, None, 0, None)))
    with pytest.raises(gui.StudioError, match=message) as result:
        with gui.studio(launch=False, allow_fullscreen=True):
            edit()
    assert isinstance(result.value, gui.StudioNotResponding) == (not responds)
    assert isinstance(result.value.__cause__, gui.COMError)
    assert probe.call_count == 2
    edit.assert_called_once_with()


@pytest.mark.parametrize("state", ["editor", "unknown", "exited", "no_window"])
def test_memory_uses_only_the_main_window_owner(monkeypatch, state):
    def owner(hwnd, out):
        assert hwnd == 42
        out._obj.value = 123
        return 1

    monkeypatch.setattr(gui, "_user32", SimpleNamespace(GetWindowThreadProcessId=owner))
    monkeypatch.setattr(diagnostics.psutil, "virtual_memory", lambda: SimpleNamespace(available=1234*1024**2))
    editor = Mock(pid=123)
    helper = Mock(pid=456)
    editor.memory_info.return_value = SimpleNamespace(rss=4321*1024**2)
    if state == "exited":
        editor.memory_info.side_effect = diagnostics.psutil.NoSuchProcess(123)
    monkeypatch.setattr(diagnostics.draft, "studio_processes",
                        lambda: [helper] if state == "unknown" else [helper, editor])
    info = diagnostics.memory_snapshot(None if state == "no_window" else 42)
    assert info == {"available_mib": 1234, "studio_working_set_mib": 4321 if state == "editor" else None}
    helper.memory_info.assert_not_called()


@pytest.mark.parametrize("offset", [(0, 0), (3, 2), (-2, -3)])
def test_overlay_uses_screen_origin_relative_to_editor(offset):
    st = object.__new__(gui.Studio)
    st.hwnd = 1
    dx, dy = offset
    st.overlay = lambda: 2
    st.rect = lambda: (-12, -9, 8, 11)
    st._window_rect = lambda hwnd: (-12+dx, -9+dy, 8+dx, 11+dy)
    editor = gui.Image.new("RGB", (20, 20), (20, 40, 60))
    overlay = gui.Image.new("RGB", (20, 20))
    overlay.putpixel((8, 8), (255, 0, 50))
    st._capture = {1: editor, 2: overlay}.__getitem__
    result = st.shot()
    assert result.getpixel((8+dx, 8+dy)) == (255, 0, 50)
    assert result.getpixel((10, 10)) == (10, 20, 30)
    assert editor.getpixel((8, 8)) == (20, 40, 60)


@pytest.mark.parametrize("changed", ["parent", "overlay", "handle", "size"])
def test_discard_overlay_when_capture_geometry_changes(changed):
    st = object.__new__(gui.Studio)
    st.hwnd = 1
    box, moved = (0, 0, 16, 16), (0, 1, 16, 17)
    st.overlay = Mock(side_effect=[2, 3 if changed == "handle" else 2])
    st.rect = Mock(side_effect=[box, moved if changed == "parent" else box])
    st._window_rect = Mock(side_effect=[box, moved if changed == "overlay" else box])
    st._capture = lambda h: gui.Image.new("RGB", (15 if changed == "size" else 16, 16))
    with pytest.raises(gui.StudioError, match="moved"):
        st.shot()
