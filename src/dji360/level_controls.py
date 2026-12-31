"""Individual Studio slider clicks and label resets in the Basic and Beauty inspectors."""
from __future__ import annotations

from . import draft, gui, studio_ui as ui

ACTIONS = ("reset_field", "slider")
SIGNED = ("tan", "mouth", "chin")


def position(percent, span):
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("Use an integer slider_percent from 0 to 100")
    return round(percent*span/100)


def plan(before, section, action, field, percent, values):
    if action not in ACTIONS:
        if field is not None or percent is not None:
            raise ValueError("Only slider and reset_field accept individual controls")
        return None
    if not before["enabled"]:
        raise ValueError("Enable the adjustment before operating a field")
    names = draft.BEAUTY if section == "beauty" else draft.BASIC_FIELDS
    if values is not None or field not in names:
        raise ValueError(f"Specify one {section} field and omit values")
    if action == "slider":
        span = 79 if section == "beauty" else 130
        offset = position(percent, span)
        low = -100 if section == "basic" or field in SIGNED else 0
        level = round(low+(100-low)*offset/span)
    else:
        if percent is not None:
            raise ValueError("Omit slider_percent for reset_field")
        level = 0
    return {**before, field: level}


def point(st, section, slider, percent):
    """Match both the slider track and its adjacent label in the same row."""
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    x, y, r, b = slider["box"]
    left = right+21
    span = 79 if section == "beauty" else 130
    if (not slider["enabled"] or b-y != 12 or r != left+220 or r-x != span+12
            or y < top+(4 if section == "beauty" else 45) or b >= bottom+22):
        raise gui.StudioError("Cannot verify the visible adjustment slider")
    labels = [i["box"] for i, c in ui.controls(st)
              if c.ClassName == "QQuickText" and i["role"] == "Button" and i["enabled"]
              and i["box"] == (left, y-2, left+66, y+13)]
    if len(labels) != 1:
        raise gui.StudioError("Cannot verify the individual adjustment label")
    if percent is None:
        return ui.center(labels[0])
    return x+6+position(percent, span), y+6


def operate(st, section, slider, percent):
    x, y = point(st, section, slider, percent)
    st._send(st.hwnd, x, y)
    if percent is None:
        st._send(st.hwnd, x, y, 0x203, 0x202)
