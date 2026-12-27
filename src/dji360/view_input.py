"""Direct entry in Studio's Manual Framing numeric popups."""
from __future__ import annotations

import math
import time

from . import framing, gui, player_zoom, studio_ui as ui, tracking_view


def number(setting, value):
    if setting not in framing.FIELDS:
        raise ValueError("Numeric input requires a framing field")
    low, high = framing.FIELDS[setting][2:4]
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{setting} must be between {low} and {high}")
    if value == int(value):
        return str(int(value))
    places = 2 if setting == "distortion" else 1
    if round(value, places) != value:
        raise ValueError(f"{setting} accepts at most {places} decimal places")
    # On a Spanish installation, 75.5 silently became 20 and 75,5 became 75.
    # The six-character field accepted 75.500, 06.700 and 00.630 exactly.
    if not 0 <= value < 100:
        raise ValueError("Studio requires a whole number or a decimal between 0 and 99.9")
    return f"{value:06.3f}"


def text_present(image):
    """Distinguish digits from the blinking caret and the dim degree suffix."""
    mask = image.convert("L").point(lambda v: 255 if v > 135 else 0)
    return sum(mask.getprojection()[0]) >= 3


def popup(st, state, point):
    dialogs = st.dialogs()
    if (len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
            or dialogs[0].ProcessId != state[1] or st.overlay()):
        raise gui.StudioError("Expected one Studio framing field")
    box = st.rel(dialogs[0])
    x, y = point
    expected = (x-15, y-12, x+37, y+12)
    if any(abs(a-b) > 2 for a, b in zip(box, expected)):
        raise gui.StudioError("Unexpected framing field position")
    return box


def enter(st, player, point, text, guard):
    """Replace all digits in one verified Qt popup. Never send global keyboard input."""
    state = player.state
    st.click(*point)
    time.sleep(.35)
    box = popup(st, state, point)

    def check():
        if (st.hwnd != state[0] or st.rect() != state[4] or popup(st, state, point) != box):
            raise gui.StudioError(ui.STALE)

    def post(msg, key, flags):
        if not gui._user32.PostMessageW(state[0], msg, key, flags):
            raise gui.StudioError("Studio did not accept numeric input")

    def confirm():
        if ui.identity(st) != (*state[:-1], (box,)):
            raise gui.StudioError(ui.STALE)
        guard()
        check()

    confirm()
    if not text_present(st.shot().crop(box)):
        raise gui.StudioError("Cannot identify the initial framing number")
    # The insertion point opens at the end. A click does not select the old text.
    for _ in range(7):
        check()
        post(0x100, 8, 0x000E0001)
        time.sleep(.04)
        post(0x101, 8, 0xC00E0001)
        time.sleep(.04)
    time.sleep(.15)
    confirm()
    if text_present(st.shot().crop(box)):
        raise gui.StudioError("Studio did not clear the old number")
    for ch in text:
        check()
        post(0x102, ord(ch), 1)
        time.sleep(.04)
    time.sleep(.2)
    confirm()
    if not text_present(st.shot().crop(box)):
        raise gui.StudioError("Missing new framing number")
    st.press_enter()


def capture(doc, clip_id, target, setting):
    axis = tracking_view.CHANNELS.index(setting)
    values, keep, mid, flag = player_zoom.snapshot(doc, clip_id, target, axes=(axis,))
    if len(values) != 1 or target.scope == "tracking_group":
        raise gui.StudioError("Use dji_tracking_view for a tracked path")
    return tracking_view.pose({"v": values[0]}), keep, mid, flag


def matches(before, after, setting, value):
    pose, keep, mid, flag = before
    saved, current, saved_mid, saved_flag = after
    if keep != current or pose == saved:
        return False
    if setting == "fov":
        if (mid and saved_mid != mid) or (saved_flag != flag and saved_flag != "1"):
            return False
    elif (mid, flag) != (saved_mid, saved_flag):
        return False
    return math.isclose(saved[setting], value, rel_tol=0, abs_tol=.00004)
