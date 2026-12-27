"""Read the native keyboard reference or switch an explicitly confirmed global profile."""
from __future__ import annotations

import time
from typing import Literal, get_args

from . import draft, gui, preferences, shortcut_map, studio_ui as ui
from .playback import Player

Page = Literal["player", "edit", "basic"]
Profile = Literal["premiere_pro", "final_cut_pro", "custom_1", "custom_2"]
PAGES = get_args(Page)
PROFILES = get_args(Profile)
HEIGHTS = (380, 508, 412)


def saved():
    value = preferences.general_value(draft.DJI_ROOT / "setting.ini", "ShortcutConfigTypeKey")
    if value is None:
        return None
    if value not in ("0", "1", "2", "3"):
        raise gui.StudioError("Unknown keyboard profile")
    return PROFILES[int(value)]


def layout(items, image, overlay=None):
    tabs = sorted((i["box"] for i in items if i["role"] == "TabItem" and i["enabled"]))
    combos = [i for i in items if i["role"] == "ComboBox" and i["enabled"]]
    if len(tabs) != 3 or len(combos) != 1:
        raise gui.StudioError("Expected three shortcut tabs and one profile selector")
    x, y = tabs[0][:2]
    combo = combos[0]
    if (tabs != [(x+i*72, y, x+i*72+72, y+24) for i in range(3)]
            or combo["box"] != (x+416, y, x+544, y+24)
            or combo.get("name") not in ("0", "1", "2", "3")):
        raise gui.StudioError("Unexpected keyboard shortcuts layout")
    # The first tab may be visually active while UI Automation reports no selection.
    gray = image.convert("L")
    active = [i for i in range(3) if gray.getpixel((x+5+72*i, y+12)) > 60]
    if len(active) != 1:
        raise gui.StudioError("Cannot identify the active keyboard tab")
    h = HEIGHTS[active[0]]
    cx, cy = ui.center(overlay or (0, 0, *image.size))
    if (abs(y-64+h/2-cy) > 2 or abs(x+272-cx) > 2
            or not (0 <= x-28 < x+572 <= image.width and 0 <= y-64 < y-64+h <= image.height)):
        raise gui.StudioError("Unexpected shortcut dialog size")
    return x, y, PAGES[active[0]], PROFILES[int(combo["name"])]


def matches(profile, label):
    return profile.replace("_", "") == label.replace(" ", "").casefold()


def option(box, lines, profile):
    x, y, r, b = box
    if r-x != 128 or b-y != 132 or len(lines) != 4:
        raise gui.StudioError("Unexpected shortcut profile menu")
    for idx, name in enumerate(PROFILES):
        rows = [rect for t, rect in lines if matches(name, t)]
        if len(rows) != 1 or abs(ui.center(rows[0])[1]-y-17-32*idx) > 3:
            raise gui.StudioError("Cannot verify all four profile choices")
    return x+74, y+17+32*PROFILES.index(profile)


def read(st, state):
    if ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    im = st.shot()
    x, y, page, profile = layout([i for i, _ in ui.controls(st)], im, state[-1][0])
    title = st.ocr((x+120, y-62, x+430, y-23), 3, image=im)
    row = st.ocr((x-2, y-2, x+550, y+30), 3, image=im)
    if (not any(gui.matches("shortcuts", t) for t, _ in title)
            or not any(matches(profile, t) and r[0] > x+416 for t, r in row)
            or saved() not in (None, profile) or ui.identity(st) != state):
        raise gui.StudioError("Cannot verify the active Studio keyboard profile")
    return x, y, page, profile, im


def switch(st, state, old, target):
    x, y, _, active, _ = read(st, state)
    if old != active:
        raise gui.StudioError(ui.STALE)
    st._send(state[2], x+527, y+12, hover=.15)
    time.sleep(.65)
    menu = ui.identity(st)
    if (menu[:-1] != state[:-1] or len(menu[-1]) != 2 or menu[-1][:1] != state[-1]
            or menu[-1][1][:2] != (x+416, y+28)):
        raise gui.StudioError("Cannot verify the keyboard profile menu")
    box = menu[-1][1]
    point = option(box, st.ocr(box, 3), target)
    if (ui.identity(st) != menu or saved() not in (None, old)
            or layout([i for i, _ in ui.controls(st)], st.shot(), state[-1][0])[3] != old):
        raise gui.StudioError(ui.STALE)
    st._send(state[2], *point, hover=.15)
    time.sleep(.8)
    if saved() != target or read(st, state)[3] != target:
        raise gui.StudioError("Check the global keyboard profile before retrying")


COUNTS = {"player": (6, 6), "edit": (10, 10), "basic": (7, 6)}


def slots(page):
    """Key fields in the 600 px wide shortcut card, in column order."""
    for column, left, count in zip(("left", "right"), (174, 472), COUNTS[page]):
        for row in range(count):
            top = 104+32*row
            yield f"{column}_{row+1}", (left, top, left+96, top+24)


def key_image(card, box):
    left, top, right, bottom = box
    # Ignore the red focus outline and the separate clear button.
    return card.crop((left+2, top+2, right-2, bottom-2)).convert("RGB")


def assigned(cell):
    return cell.convert("L").getextrema()[1] > 95


def rows(st, page, card):
    if card.size != (600, HEIGHTS[PAGES.index(page)]):
        raise gui.StudioError("Unexpected keyboard reference size")
    labels = []
    for x, count in zip((28, 327), COUNTS[page]):
        area = (x-2, 100, x+138, card.height-88)
        lines = sorted(st.ocr(area, 3, image=card), key=lambda item: item[1][1])
        if len(lines) != count:
            return []
        for i, (text, box) in enumerate(lines):
            if (not text or abs(ui.center(box)[1]-116-i*32) > 5
                    or not x-4 <= box[0] < box[2] <= x+140):
                return []
            labels.append(text)
    return [dict(slot=slot, label_ocr=text, assigned=assigned(key_image(card, box)))
            for text, (slot, box) in zip(labels, slots(page), strict=True)]


def visit(st, state, page, profile):
    x, y, current, active, im = read(st, state)
    if active != profile:
        raise gui.StudioError(ui.STALE)
    if current != page:
        st._send(state[2], x+36+72*PAGES.index(page), y+12, hover=.15)
        time.sleep(.75)
        x, y, current, active, im = read(st, state)
        if current != page or active != profile:
            raise gui.StudioError("Cannot verify the selected shortcut tab")
    top = y-64
    return (x-28, top), im.crop((x-28, top, x+572, top+HEIGHTS[PAGES.index(page)]))


def show(st, pid, page, profile=None, expected=None, check_fields=None):
    if check_fields and (profile is not None or saved() not in ("custom_1", "custom_2")):
        raise ValueError("Check editable fields separately with an active custom profile")
    if (page not in PAGES or (profile is None) != (expected is None)
            or profile is not None and (profile not in PROFILES or expected not in PROFILES)):
        raise ValueError("To change profiles, provide both profile and expected_profile")
    player = Player(st, pid)
    if player.running() or player.scale != 1:
        raise gui.StudioError("Pause and use 100% Windows scaling")
    if expected and saved() not in (None, expected):
        raise ValueError("Read the current keyboard profile first")
    before = draft.summarize(draft.load(pid)[1])
    if check_fields:
        preferences.check_idle(pid, player.state[1], before)
    ui.open_settings(st, "shortcuts")
    state = ui.identity(st)
    if state[3] != (pid,) or not state[2] or len(state[-1]) != 1:
        raise gui.StudioError("Expected the Studio keyboard shortcuts overlay")
    x, y, current, old, im = read(st, state)
    if expected and old != expected:
        raise gui.StudioError(ui.STALE)
    if current != page:
        visit(st, state, page, old)
    if profile and profile != old:
        switch(st, state, old, profile)
    x, y, current, active, im = read(st, state)
    inspected = None
    if check_fields:
        origin, card = visit(st, state, page, old)
        inspected = check_fields(st, state, page, old, origin, card)
        x, y, current, active, im = read(st, state)
    height = HEIGHTS[PAGES.index(page)]
    bottom = y-64+height
    region = (x+453, bottom-57, x+550, bottom-20)
    cancel = [ui.center(r) for t, r in st.ocr(region, 3, contrast=True, image=im) if gui.matches("cancel still", t)]
    if (current != page or active != (profile or old) or len(cancel) != 1 or ui.identity(st) != state
            or im.getpixel((x+391, bottom-38))[0] >= 180):
        raise gui.StudioError("Check the shortcuts dialog. A profile change applies immediately")
    st._send(state[2], *cancel[0], hover=.15)
    time.sleep(.85)
    ui.editor(st, pid)
    if (saved() not in (None, active) or draft.summarize(draft.load(pid)[1]) != before):
        raise gui.StudioError("Inspect the keyboard profile and open project before retrying")
    result = {"status": "verified", "page": current, "profile": active, "previous": old,
              "profiles": PROFILES, "changed": old != active}
    card = im.crop((x-28, y-64, x+572, bottom))
    result["bindings"] = inspected if inspected is not None else rows(st, current, card)
    shortcut_map.describe(result)
    return result, card
