from types import SimpleNamespace

import pytest

from dji360 import gui, multiview


SLIDER = (435, 774, 1986, 784)
SINGLE = (435, 80, 1986, 774)
MULTI = (435, 80, 1734, 774)
PANES = [(1742, y, 1986, y+137) for y in (147, 288, 429, 570)]


def test_buttons_are_centered_above_whole_slider():
    assert multiview.buttons(SLIDER, SINGLE, [], 1) == [(1176, 57), (1244, 57)]
    assert multiview.buttons(SLIDER, (435, 80, 1978, 774), [], 1) == [(1176, 57), (1244, 57)]
    assert multiview.buttons(SLIDER, MULTI, PANES, 1) == [(1176, 57), (1244, 57)]


@pytest.mark.parametrize("overlay,panes", [
    (MULTI, []), (SINGLE, PANES), (MULTI, PANES[:2]), (MULTI, PANES[::-1]),
    ((435, 80, 1734, 750), PANES), (PANES[0], PANES)])
def test_partial_or_misaligned_layout_rejected(overlay, panes):
    with pytest.raises(gui.StudioError):
        multiview.buttons(SLIDER, overlay, panes, 1)


@pytest.mark.parametrize("settled", [True, False])
def test_wait_for_four_panes_without_clicking_twice(monkeypatch, settled):
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 90
    points = [(1176, 57), (1244, 57)]
    single = (points, [])
    partial = gui.StudioError("Unexpected player layout")
    states = [single, single, partial, single, partial, partial, (points, PANES) if settled else partial]
    monkeypatch.setattr(multiview, "inspect", Mock(side_effect=states))
    monkeypatch.setattr(multiview, "Player", lambda *_: player)
    monkeypatch.setattr(multiview.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(multiview.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(multiview.time, "sleep", Mock())
    if settled:
        assert multiview.change(st, 1, True)["auxiliary_views"] == PANES
    else:
        with pytest.raises(gui.StudioError, match="layout"):
            multiview.change(st, 1, True)
    st.click.assert_called_once_with(*points[1])


def test_refuse_ambiguous_overlay(monkeypatch):
    windows = [SimpleNamespace(AutomationId="playerOverlay", NativeWindowHandle=i, Name=name)
               for i, name in enumerate(("editor_overlay", "multiView_overlay"), 1)]
    st = SimpleNamespace(children=lambda: windows)
    monkeypatch.setattr(gui._user32, "IsWindowVisible", lambda handle: True)
    with pytest.raises(gui.StudioError, match="single view"):
        gui.Studio.by_id(st, "playerOverlay")
    windows.pop()
    assert gui.Studio.by_id(st, "playerOverlay") is windows[0]
