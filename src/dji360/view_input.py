"""Direct entry in Studio's Manual Framing numeric popups."""
from __future__ import annotations

import math
import time

from . import draft, framing, gui, player_zoom, studio_ui as ui, tracking_view
from .tracking_time import vector_at


def plan(setting, value):
    """Fit the requested value into Studio's six-character field and return any remaining drag."""
    if setting not in framing.FIELDS:
        raise ValueError("Numeric input requires a framing field")
    low, high = framing.FIELDS[setting][2:4]
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{setting} must be between {low} and {high}")
    if value == int(value):
        return str(int(value)), 0
    places = 2 if setting == "distortion" else 1
    if round(value, places) != value:
        limit = "two decimal places" if places == 2 else "one decimal place"
        raise ValueError(f"{setting} accepts at most {limit}")
    # On a Spanish installation, 75.5 silently became 20 and 75,5 became 75.
    # Studio accepted 75.500, 06.700 and 00.630 exactly. Keep the fractional
    # part and leave enough travel for a whole-degree drag near 0 and 100.
    steps = 0
    if value < 0 or value >= 100:
        steps = math.floor(value) - (10 if value < 0 else 90)
    return f"{value-steps:06.3f}", steps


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


def capture(doc, clip_id, target, setting, *, path=None):
    axis = tracking_view.CHANNELS.index(setting)
    values, keep, mid, flag = player_zoom.snapshot(doc, clip_id, target, axes=(axis,))
    if target.scope == "tracking_group":
        if path is None or path.get("id") != target.node_id:
            raise gui.StudioError("Use dji_tracking_view for a tracked path")
        node = next(n for n in doc["data"]["nodes"] if n["id"] == target.node_id)
        if node != path and not tracking_view.uniform(path, node, (setting,)):
            raise gui.StudioError("Studio did not shift the full tracking path uniformly")
        vector = vector_at(values, target.index)
    else:
        if path is not None or len(values) != 1:
            raise gui.StudioError("Expected one framing pose")
        vector = values[0]
    return tracking_view.pose({"v": vector}), keep, mid, flag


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


def apply(st, player, point, text, steps, guard, original, before, clip_id, target, setting, *, path=None,
          verify_anchor=None):
    """Finish long decimal entries with the same fractional part and a native field drag."""
    if not steps:
        enter(st, player, point, text, guard)
        return 1
    end = ui.check_point((point[0]+steps, point[1]), st.shot().size)
    anchor = float(text)
    count = 1
    saved = original
    tolerance = .0002 if path is not None else .00004
    if not math.isclose(before[0][setting], anchor, rel_tol=0, abs_tol=tolerance):
        enter(st, player, point, text, guard)
        count = 2
        deadline = time.monotonic()+18
        while time.monotonic() < deadline:
            time.sleep(.35)
            try:
                current = draft.load(player.pid)[1]
            except (OSError, ValueError):
                continue
            if current == original:
                continue
            if verify_anchor:
                guard(current)
                confirmed = verify_anchor(st, current, anchor)
            else:
                confirmed = matches(before, capture(current, clip_id, target, setting, path=path), setting, anchor)
            if confirmed:
                saved = current
            break
        if saved is original:
            raise gui.StudioError(f"Unconfirmed intermediate {setting}")
    player.check()
    guard(saved)
    if ui.editor(st, player.pid) != player.state:
        raise gui.StudioError(ui.STALE)
    ui._drag(st, st.hwnd, point, end)
    return count
