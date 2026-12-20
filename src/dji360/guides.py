"""Composition guides in the Studio player menu."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, gui, studio_ui as ui
from .playback import Player

Guide = Literal["master", "grid", "center", "cross", "diagonals"]
GUIDES = ("master", "grid", "center", "cross", "diagonals")


def read(image, items, scale):
    state = {}
    for key in GUIDES:
        box = items[key][0]["box"]
        x, y = box[0]+round(20*scale), ui.center(box)[1]
        d = round(7*scale)
        tick = image.crop((x-d, y-d, x+d, y+d)).convert("L")
        # Disabled subitems keep a dim check mark when the master switch is off.
        state[key] = sum(tick.histogram()[70:]) >= 5*scale*scale
    return state


def inspect(st, player):
    if not st.overlay():
        player.check()
        right, _, _, top = ui._header(st)
        st.click(right-round(14*player.scale), top-round(22*player.scale))
        time.sleep(.6)
    identity = ui.identity(st)
    if not identity[2] or identity[3] != (player.pid,) or identity[4] != player.state[4]:
        raise gui.StudioError("Cannot verify the composition menu")
    rows = sorted([(i, c) for i, c in ui.controls(st) if i["role"] == "MenuItem"],
                  key=lambda p: p[0]["box"][1])
    items = dict(zip(GUIDES, rows))
    if len(rows) != len(GUIDES) or any(
            not gui.matches("guide "+name, i.get("name", "")) for name, (i, _) in items.items()):
        raise gui.StudioError("Unexpected composition guide menu")
    return identity, items, read(st.shot(), items, player.scale)


def dismiss(st, identity):
    if ui.identity(st) != identity:
        raise gui.StudioError(ui.STALE)
    hwnd = identity[2]
    gui._user32.PostMessageW(hwnd, 0x100, 27, 0x10001)
    time.sleep(.06)
    gui._user32.PostMessageW(hwnd, 0x101, 27, 0xc0010001)
    time.sleep(.55)


def change(st, pid, guide, enabled):
    if (guide is None) != (enabled is None):
        raise ValueError("Provide both a guide and enabled, or neither to read the menu")
    player = Player(st, pid)
    if player.running():
        raise gui.StudioError("Pause before inspecting composition guides")
    old = draft.summarize(draft.load(pid)[1])
    identity, items, state = inspect(st, player)
    status = "verified"
    try:
        if guide and state[guide] == enabled:
            status = "unchanged"
        elif guide:
            if guide != "master" and not state["master"]:
                raise ValueError("Enable the master guide switch first")
            item, control = items[guide]
            if (not item["enabled"] or ui.identity(st) != identity
                    or read(st.shot(), items, player.scale) != state):
                raise gui.StudioError(ui.STALE)
            if not control.GetInvokePattern().Invoke():
                raise gui.StudioError("Studio rejected the guide command")
            time.sleep(.65)
            identity, items, actual = inspect(st, player)
            if actual != {**state, guide: enabled}:
                raise gui.StudioError("Guide check marks did not match the requested change")
            state = actual
    finally:
        if st.overlay() == identity[2]:
            dismiss(st, identity)
    player.check()
    if draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": status, "guides": state}
