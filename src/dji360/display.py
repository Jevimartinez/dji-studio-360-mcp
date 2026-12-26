"""Native Studio timeline player menus. Read back the selected check mark."""
from __future__ import annotations

import time
from _ctypes import COMError
from typing import Literal

from . import draft, gui, studio_ui as ui
from .playback import Player

Ratio = Literal["16:9", "9:16", "1:1", "4:3", "3:4"]
Quality = Literal["UHD", "HD", "SD"]
RATIOS = ("16:9", "9:16", "1:1", "4:3", "3:4")
QUALITY = ("UHD", "HD", "SD")


def canvas_ratio(ratio):
    """Use only the five integer aspect pairs offered by Studio."""
    if (not isinstance(ratio, (list, tuple)) or len(ratio) != 2 or any(type(n) is not int for n in ratio)
            or f"{ratio[0]}:{ratio[1]}" not in RATIOS):
        raise ValueError("Choose a supported Studio canvas ratio")
    return tuple(ratio)


def caption(text, name):
    if name not in RATIOS:
        return text == name
    # Windows OCR sometimes loses the separator or reads it as a dash/dot.
    # Require the exact digits on each side, even on a small player.
    return any(text == name.replace(":", sep) for sep in (":", "", "-", ".", "•"))


def parse(lines, choices, scale):
    rows = {}
    gap = (32 if choices == RATIOS else 46)*scale
    for name in choices:
        hits = [ui.center(box) for text, box in lines if caption(text, name)]
        if len(hits) != 1:
            raise gui.StudioError("Unexpected player menu labels")
        rows[name] = hits[0]
    x, y = rows[choices[0]]
    if any(abs(a-x) > 10*scale or abs(b-y-i*gap) > 3*scale for i, (a, b) in enumerate(rows.values())):
        raise gui.StudioError("Unexpected player menu layout")
    return rows


def checked(image, marks, scale):
    found = []
    d = round(6*scale)
    for name, (x, y) in marks.items():
        area = image.crop((x-d, y-d, x+d, y+d)).convert("L")
        if sum(area.histogram()[155:]) >= 7*scale*scale:
            found.append(name)
    if len(found) != 1:
        raise gui.StudioError("Cannot identify a unique player menu check mark")
    return found[0]


def menu(st, player, choices, want=None):
    scale = player.scale
    _, _, _, bottom = st.rel(st.by_id("playerOverlay"))
    right = player.box[2]  # Transport width stays fixed when the Info panel changes.
    ratio = choices == RATIOS
    x = right-round((110 if ratio else 80)*scale)
    y = bottom+round(32*scale)
    for _ in range(3):
        player.check()
        st._send(st.hwnd, x, y, hover=.04)
        time.sleep(.6)
        if st.dialogs() or st.overlay():
            break
    dialogs = st.dialogs()
    if st.overlay() or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem":
        raise gui.StudioError("Expected a single Studio player menu")
    bounds = st.rel(dialogs[0])
    if ratio:
        area = x-round(18*scale), y+round(17*scale), x+round(45*scale), y+round(174*scale)
        marks = {name: (x-round(31*scale), y+round((33+32*i)*scale)) for i, name in enumerate(choices)}
    else:
        area = x-round(70*scale), y+round(18*scale), x+round(30*scale), y+round(156*scale)
        marks = {name: (x-round(81*scale), y+round((43+46*i)*scale)) for i, name in enumerate(choices)}
    image = st.shot()
    width, height = image.size
    wide = right-round(288*scale), bottom+round(50*scale), width, min(height, bottom+round(246*scale))
    # A two-letter HD label is sometimes omitted unless tightly cropped.
    a, b = (-23, 30) if ratio else (-71, -1)
    tight = x+round(a*scale), area[1], x+round(b*scale), area[3]
    attempts = [(tight, 2.75)] if ratio else []
    attempts.extend(((wide, 2), (tight, 2), (area, 2), (area, 3), (wide, 3), (area, 4)))
    for region, factor in attempts:
        try:
            rows = parse(st.ocr(region, factor, image=image), choices, scale)
            break
        except gui.StudioError:
            pass
    else:
        raise gui.StudioError("Cannot verify all player menu labels")
    if any(not (12*scale <= rows[k][0]-mx <= 40*scale and abs(rows[k][1]-my) <= 11*scale)
           for k, (mx, my) in marks.items()):
        raise gui.StudioError("The menu moved relative to the player")
    active = checked(image, marks, scale)
    if ratio and list(map(int, active.split(":"))) != draft.summarize(draft.load(player.pid)[1])["ratio"]:
        raise gui.StudioError("Saved aspect and player selection disagree")
    # Dismiss via the blank strip to the left of the menus on a read.
    point = rows[want] if want and want != active else (right-round(216*scale), y)
    for _ in range(3):
        current = st.dialogs()
        if (st.overlay() or len(current) != 1 or st.rel(current[0]) != bounds or
                draft.open_project_ids() != [player.pid] or checked(st.shot(), marks, scale) != active):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.04)
        time.sleep(.6)
        if not st.dialogs():
            player.check()
            return active
    raise gui.StudioError("Studio did not close the player menu")


def dashboard_changes(previous, current):
    """Report only IDs. The source paths and recording details stay local."""
    if previous.keys() != current.keys() or any(
        old_source != current[key][1] or layout.keys() != current[key][0].keys()
        or any(values[-1] != current[key][0][metric][-1] for metric, values in layout.items())
        for key, (layout, old_source) in previous.items()
    ):
        raise gui.StudioError("Dashboard indicators, units or activity source changed. Check Studio before continuing")
    return sorted(key for key in previous if previous[key] != current[key])


def display(st, pid, quality, ratio):
    if quality and ratio:
        raise ValueError("Change one player setting at a time")
    # UI Automation can lose a subscriber while Studio rebuilds the player.
    # Retry only the initial read, never a setting change.
    for attempt in range(3):
        try:
            player = Player(st, pid)
            break
        except COMError:
            if attempt == 2:
                raise
            time.sleep(.6)
    if player.running():
        raise gui.StudioError("Pause before changing the player settings")
    original = draft.load(pid)[1]
    before = draft.summarize(original)
    if not quality and not ratio:
        return {"quality": menu(st, player, QUALITY), "ratio": menu(st, player, RATIOS), "status": "verified"}
    choices, want = (RATIOS, ratio) if ratio else (QUALITY, quality)
    result = {"ratio": ratio} if ratio else {"quality": quality}
    if ratio:
        panels = draft.dashboard_controls(original, include_source=True)
        result["backup"] = str(draft.backup(pid))
    previous = menu(st, player, choices, want)
    if previous == want:
        return {**result, "status": "unchanged"}
    if ratio:
        before["ratio"] = list(map(int, ratio.split(":")))
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.5)
        if draft.summarize(draft.load(pid)[1]) == before:
            if menu(st, player, choices) == want:
                if ratio:
                    saved = draft.load(pid)[1]
                    if draft.summarize(saved) != before:
                        break
                    changed = dashboard_changes(panels, draft.dashboard_controls(saved, include_source=True))
                    if panels:
                        result["changed_dashboard_ids"] = changed
                        result["warning"] = ("Recheck dashboard positions. Studio can reset placements and "
                                             "create several Undo entries for a single aspect change.")
                return {**result, "status": "verified", "previous": previous}
            break
    raise gui.StudioError(f"Unconfirmed player setting. Check the project before retrying. {result}")
