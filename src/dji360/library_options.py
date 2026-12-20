"""Filters, sort order and layout in Studio's local media tab."""
from __future__ import annotations

import re
import time
from typing import Literal, get_args

from . import draft, gui, studio_ui as ui
from .playback import Player

Filter = Literal["all", "video", "images", "favorites"]
Sort = Literal["imported", "created", "modified", "type", "size", "name"]
Order = Literal["ascending", "descending"]
Layout = Literal["grid", "list"]
FILTERS = get_args(Filter)
SORTS = get_args(Sort)
ORDERS = get_args(Order)


def layout(image, x, y, scale):
    """Distinguish four outlined squares from two wide bars, even with no visible tiles."""
    def bright(dx, dy):
        r, g, b = image.getpixel((x+round(dx*scale), y+round(dy*scale)))[:3]
        return max(r, g, b) > 92

    if not all(bright(dx, dy) for dx in (-6, 5) for dy in (-4, 3)):
        raise gui.StudioError("Cannot verify the media layout icon")
    middle = [bright(dx, dy) for dx in (-1, 0) for dy in (-4, 3)]
    if all(middle):
        return "grid"
    if not any(middle):
        return "list"
    raise gui.StudioError("Unrecognized media layout")


def toolbar(st, pid):
    state = ui.editor(st, pid)
    scale = st.s / .4
    tabs = [i for i, _ in ui.controls(st) if i.get("panel") == "media" and i.get("selected")]
    player = st.by_id("playerOverlay")
    if len(tabs) != 1 or not player:
        raise gui.StudioError("Show Studio's local media tab and timeline player")
    edge = st.rel(player)[0]
    top = tabs[0]["box"][3]
    x, y = edge-round(57*scale), top+round(29*scale)
    if x < 355*scale:
        raise gui.StudioError("Widen the media library to show its toolbar")
    image = st.shot()
    area = (round(132*scale), top, x-round(54*scale), top+round(53*scale))
    if not any(gui.matches("import", text) for text, _ in st.ocr(area, 3, image=image)):
        raise gui.StudioError("Cannot verify the local media Import button")
    mode = layout(image, x, y, scale)
    if ui.editor(st, pid) != state:
        raise gui.StudioError(ui.STALE)
    return state, x, y, mode


def entries(lines, groups, box, image, scale):
    options = tuple(option for group in groups for option in group)
    if (len(lines) != len(options) or any(not gui.matches("library " + key, t)
            for key, (t, _) in zip(options, lines))
            or any(a[1][3] >= b[1][1] for a, b in zip(lines, lines[1:]))):
        raise gui.StudioError("Cannot verify Studio's library menu choices")
    points = {k: ui.center(r) for k, (_, r) in zip(options, lines)}
    selected = []
    left = box[0] + round(20*scale)
    d = round(6*scale)
    for group in groups:
        marked = []
        for name in group:
            y = points[name][1]
            patch = image.crop((left-d, y-d, left+d, y+d)).convert("L")
            if sum(patch.histogram()[160:]) >= 5*scale*scale:
                marked.append(name)
        if len(marked) != 1:
            raise gui.StudioError("Ambiguous library menu check marks")
        selected.append(marked[0])
    return tuple(selected), points


def menu(st, pid, groups, changes):
    state, x, y, _ = toolbar(st, pid)
    scale = st.s / .4
    point = x+round((-35 if groups[0] == FILTERS else 35)*scale), y
    st.click(*point)
    time.sleep(.65)
    current = ui.identity(st)
    dialogs = st.dialogs()
    if current[:-1] != state[:-1] or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem":
        raise gui.StudioError("Expected one media toolbar menu")
    box = st.rel(dialogs[0])
    if not (box[0] <= point[0] <= box[2] and y < box[1] < y+30*scale):
        raise gui.StudioError("Unexpected media toolbar menu location")
    target = None
    try:
        image = st.shot()
        area = (box[0]+round(28*scale), *box[1:])
        selected, points = entries(st.ocr(area, 3, image=image), groups, box, image, scale)
        target = next((points[value] for value, old in zip(changes, selected)
                       if value is not None and value != old), None)
    finally:
        if ui.identity(st) != current:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *(target or (x-round(78*scale), y)))
        time.sleep(.6)
    if ui.editor(st, pid) != state:
        raise gui.StudioError("Studio did not close the library menu")
    return selected, target is not None


def apply_menu(st, pid, groups, changes):
    for _ in range(len(groups)+1):
        selected, changed = menu(st, pid, groups, changes)
        if not changed:
            return selected
    raise gui.StudioError("Studio did not retain the requested library settings")


def change(st, pid, media_filter, sort_by, direction, view):
    for option, allowed in zip((media_filter, sort_by, direction, view), (FILTERS, SORTS, ORDERS, get_args(Layout))):
        if option is not None and option not in allowed:
            raise ValueError("Invalid media library option")
    if Player(st, pid).running():
        raise gui.StudioError("Pause playback before browsing media")
    old = draft.summarize(draft.load(pid)[1])
    ui.panel(st, pid, "media")
    state, x, y, mode = toolbar(st, pid)
    if view and view != mode:
        st.click(x, y)
        time.sleep(.65)
        if toolbar(st, pid) != (state, x, y, view):
            raise gui.StudioError("Studio did not confirm the requested library layout")
        mode = view
    filtered, = apply_menu(st, pid, (FILTERS,), (media_filter,))
    sort, order = apply_menu(st, pid, (SORTS, ORDERS), (sort_by, direction))
    visible = [{"name": i.get("name", ""), "box": i["box"]} for i, _ in ui.controls(st)
               if i["role"] == "Button" and re.fullmatch(r"delegateItem\d+", i.get("id", ""))
               and i["box"][1] > y]
    if toolbar(st, pid) != (state, x, y, mode) or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": "verified", "layout": mode, "media_filter": filtered, "sort_by": sort,
            "direction": order, "visible": visible}
