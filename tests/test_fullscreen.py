from types import SimpleNamespace

import pytest

from dji360 import fullscreen, gui

BAR = (1036, 1324, 1357, 1337)


@pytest.mark.parametrize("frame,x", [(0, 1038), (90, 1144), (135, 1197), (270, 1355)])
def test_fullscreen_seeks_floor_to_requested_frame(frame, x):
    assert fullscreen.seek_point(BAR, 1, frame, 270) == (x, 1330)


@pytest.mark.parametrize("frame", [-1, 1, 9999])
def test_unreachable_fullscreen_position(frame):
    with pytest.raises(ValueError):
        fullscreen.seek_point(BAR, 1, frame, 2000)


@pytest.mark.parametrize("cmd,frame", [("play", 5), ("seek", None), ("exit", 0)])
def test_reject_ambiguous_commands(cmd, frame):
    with pytest.raises(ValueError):
        fullscreen.change(None, 1, cmd, frame)


def test_overlay_must_cover_the_window(monkeypatch):
    item = SimpleNamespace(AutomationId="playerOverlay", NativeWindowHandle=88)
    monkeypatch.setattr(gui._user32, "IsWindowVisible", lambda h: h == 88)
    st = SimpleNamespace(rect=lambda: (-1920, 0, 0, 1080), children=lambda: [item],
                         rel=lambda c: (0, 0, 1920, 1080))
    assert gui.Studio.fullscreen_overlay(st) is item
    st.rel = lambda c: (120, 45, 1600, 840)
    assert gui.Studio.fullscreen_overlay(st) is None
