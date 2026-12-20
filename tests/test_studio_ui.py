import asyncio
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from dji360 import gui, server, studio_ui as ui


def test_default_profile_is_explicit_and_contains_no_external_editors(monkeypatch):
    names = {t.name for t in asyncio.run(server.studio.list_tools())}
    assert names == server.STUDIO_TOOLS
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
