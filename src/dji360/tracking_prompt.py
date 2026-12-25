"""Smart Tracking controls exposed by Studio only after drawing the target."""
from __future__ import annotations

import time

from . import gui, native
from .labels import matches


def validate(box, speed_multiplier, preview_box):
    if (speed_multiplier is not None and type(speed_multiplier) is not bool
            or type(preview_box) is not bool):
        raise ValueError("Use boolean tracking options")
    if box is None and (speed_multiplier is not None or preview_box):
        raise ValueError("Draw a box to inspect or set speed multiplier tracking")


def option(st, bar, overlay):
    if st.overlay() != overlay or gui._user32.GetWindowLongW(overlay, -20) & 0x20:
        raise gui.StudioError("The tracking overlay changed")
    dialogs = [d for d in st.dialogs() if not gui._is_queue(d)]
    if len(dialogs) != 1:
        raise gui.StudioError("Check the open tracking prompt")
    hits = [c for c in dialogs[0].GetChildren() if c.ControlTypeName == "CheckBoxControl"
            and c.ClassName.startswith("LightCheckBox_") and matches("speed multiplier tracking", c.Name)]
    if not hits:
        return None
    if len(hits) != 1 or hits[0].ProcessId != st.root().ProcessId or not hits[0].IsEnabled:
        raise gui.StudioError("Cannot identify one enabled speed multiplier checkbox")
    checkbox, = hits
    x, y, right, bottom = st.rel(checkbox)
    left, top, end, lower = bar
    scale = st.s/.4
    if not (left <= x < left+40*scale and x+18*scale < right < (left+end)/2
            and top <= y < bottom <= lower and 16*scale <= bottom-y <= 40*scale):
        raise gui.StudioError("Cannot confirm speed multiplier checkbox position")
    state = checkbox.GetTogglePattern().ToggleState
    if state not in (0, 1):
        raise gui.StudioError("Cannot read speed multiplier checkbox")
    return (x+round(7*scale), (y+bottom)//2), bool(state)


def configure(st, bar, overlay, start, want, preview_box, guard):
    """Check native state after each press and restore the old state before Cancel."""
    def ready():
        guard()
        if native._find(st, bar, "start", contrast=True) != start:
            raise gui.StudioError("The tracking prompt changed")
        return option(st, bar, overlay)

    before = ready()
    if before is None:
        if want is not None:
            raise gui.StudioError("The native speed multiplier checkbox is unavailable in this language or layout")
        return {"speed_multiplier": None}
    point, initial = before
    goal = initial if want is None else want
    if goal != initial:
        for value in ([goal, initial] if preview_box else [goal]):
            if ready() != (point, not value):
                raise gui.StudioError("The speed multiplier checkbox changed")
            st._send(overlay, *point)
            time.sleep(.65)
            if ready() != (point, value):
                raise gui.StudioError("Cannot verify speed multiplier tracking. Inspect Studio before retrying.")
    return {"speed_multiplier": goal, "previous_speed_multiplier": initial}


def cancel(st, bar, overlay, start, guard):
    button = native._find(st, bar, "cancel tracking", contrast=True)
    if not button or not button[0] < start[0] or abs(button[1]-start[1]) > 4:
        raise gui.StudioError("Cannot verify Cancel beside Start Tracking")
    guard()
    if (native._find(st, bar, "start", contrast=True) != start
            or native._find(st, bar, "cancel tracking", contrast=True) != button or st.overlay() != overlay):
        raise gui.StudioError("The tracking prompt changed before Cancel")
    st._send(overlay, *button)
    time.sleep(.8)
    if st.overlay() == overlay and getattr(st, "_export_queue", None) == overlay:
        gui._dismiss_queue(st)
    if st.overlay() or st.dialogs():
        raise gui.StudioError("Check the tracking window after Cancel")
