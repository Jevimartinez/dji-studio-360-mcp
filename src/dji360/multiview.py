"""Native single-view and four-angle preview switch."""
from __future__ import annotations

import time

from . import draft, gui, studio_ui as ui
from .playback import Player


def buttons(slider, overlay, panes, scale):
    x, floor, right, _ = slider
    left, top, end, bottom = overlay
    # With no selected shot the Info panel takes an extra eight logical pixels.
    gap = right-end
    if (abs(left-x) > 2 or abs(floor-bottom) > 2 or top < 35*scale or right-x < 180*scale
            or len(panes) not in (0, 4) or (not panes and min(abs(gap), abs(gap-8*scale)) > 2)):
        raise gui.StudioError("Unexpected player layout")
    last = top
    for a, b, c, d in panes:
        if not (end <= a < c <= right+2 and last <= b < d <= bottom):
            raise gui.StudioError("Unexpected auxiliary preview bounds")
        last = d
    mid = (x+right)//2
    return [(mid+round(i*scale), top-round(23*scale)) for i in (-34, 34)]


def inspect(st, player):
    overlays, panes = [], []
    for c in st.children():
        if c.Name not in ("editor_overlay", "multiView_render") or not c.NativeWindowHandle:
            continue
        if gui._user32.IsWindowVisible(c.NativeWindowHandle) and c.ProcessId == player.state[1]:
            (panes if c.Name == "multiView_render" else overlays).append(st.rel(c))
    if len(overlays) != 1:
        raise gui.StudioError("Cannot identify the timeline overlay")
    panes.sort(key=lambda box: box[1])
    points = buttons(player.box, overlays[0], panes, player.scale)
    image = st.shot().convert("L")
    for x, y in points:
        d = round(9*player.scale)
        if sum(image.crop((x-d, y-d, x+d, y+d)).histogram()[118:]) < 10*player.scale**2:
            raise gui.StudioError("Cannot verify both player layout buttons")
    return points, panes


def change(st, pid, enabled):
    player = Player(st, pid)
    frame = player.frame()
    if player.running():
        raise gui.StudioError("Pause before changing the player layout")
    old = draft.summarize(draft.load(pid)[1])
    points, panes = inspect(st, player)
    status = "verified"
    if enabled is not None:
        if bool(panes) == enabled:
            status = "unchanged"
        else:
            player.check()
            if player.running() or player.frame() != frame or inspect(st, player) != (points, panes):
                raise gui.StudioError(ui.STALE)
            st.click(*points[int(enabled)])
            time.sleep(.8)
            player = Player(st, pid)
            _, panes = inspect(st, player)
            if bool(panes) != enabled:
                raise gui.StudioError("Studio did not confirm the requested player layout")
    if player.running() or player.frame() != frame or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": status, "enabled": bool(panes), "frame": frame, "auxiliary_views": panes}
