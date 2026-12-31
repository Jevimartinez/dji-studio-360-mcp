"""Select official and personal presets in the native Studio export menu."""
from __future__ import annotations

import re
import time
from typing import Literal

from . import export_catalog as catalog, gui, labels, studio_ui as ui

Preset = Literal["custom", "4k_high", "4k_recommended", "1080p_high", "1080p_recommended",
                 "8k_high", "8k_recommended", "6k_high", "6k_recommended"]


def choices(panorama):
    sizes = ("8k", "6k") if panorama else ("4k", "1080p")
    return ["custom"]+[f"{size}_{rate}" for size in sizes for rate in ("high", "recommended")]


def validate(preset, panorama, resolution, fps, bitrate, bitrate_mbps):
    if preset is None:
        return
    if not isinstance(preset, str):
        raise ValueError("Expected an export preset reference")
    saved = None
    if preset.startswith("saved_"):
        saved = catalog.resolve(catalog.read(), preset, panorama)
    elif preset not in choices(panorama):
        raise ValueError(f"Choose a preset for this export type from {choices(panorama)}")
    if any(v is not None for v in (resolution, fps, bitrate, bitrate_mbps)):
        raise ValueError("Omit resolution, fps, bitrate and bitrate_mbps when selecting a preset")
    return saved


def check_scope(saved, clip_id, clip_ids, individual):
    if saved and saved["waterMark"]["enabled"]:
        if clip_id is not None or clip_ids is not None or individual or saved["mode"]:
            raise ValueError("A saved watermark requires a regular single-file timeline export")
        return False
    return individual


def identify(text):
    if gui.matches("custom", text):
        return "custom"
    # Studio truncates Recommended differently in the menu and the narrower caption.
    value = labels.key(text)
    match = re.fullmatch(r"(1080p|[468]k)(tasadebitsalta|highbitrate)", value)
    if match:
        return match[1]+"_high"
    match = re.fullmatch(r"(1080p|[468]k)(tasadebitsr(?:e|eco|ecom|ecomendada)?|recommendedbitrate)", value)
    if match:
        return match[1]+"_recommended"
    raise gui.StudioError("Cannot identify the selected Studio export preset")


def bounds(st, selected):
    pane, form = gui._form(st)
    x, y, right, bottom = st.rel(form["EditControl"])
    a, b, c, d = st.rel(pane)
    top = y+(149 if selected else 193)
    if (st.s != .4 or abs(bottom-y-30) > 2 or not a <= x < right <= c or right-x < 235
            or not b <= y < top < top+28 <= d):
        raise gui.StudioError("Show the top of Studio's export options at 100% Windows scaling")
    return x, top, right-64, top+28


def caption(st, box, names=None):
    x, y, r, b = box
    rows = st.ocr((x-2, y-3, r, b+3), 3)
    if len(rows) != 1:
        raise gui.StudioError("Cannot read the export preset caption")
    text = rows[0][0]
    if names and text in names:
        try:
            identify(text)
        except gui.StudioError:
            return names[text]
        raise gui.StudioError("Saved preset name conflicts with a built-in caption")
    return identify(text)


def menu(image, box, rows, panorama, *, allow_hidden=False):
    """Match the heading and four ordered presets. Read the tick independently of OCR."""
    x, y, right, bottom = box
    if (len(rows) != 6 or labels.key(rows[1][0]) not in ("ajustespreestablecidosoficiales",
            "ajustespreestablecidosoficials", "officialpresets")
            or abs(ui.center(rows[1][1])[1]-(y+85)) > 5):
        raise gui.StudioError("Cannot identify the official export preset list")
    items = [rows[0], *rows[2:]]
    keys = choices(panorama)
    checked = []
    points = {}
    for key, (text, rect), offset in zip(keys, items, (49, 117, 149, 181, 213)):
        a, b = ui.center(rect)
        if not (x+28 < a < right and abs(b-(y+offset)) <= 5):
            raise gui.StudioError("Unexpected export preset row")
        mark = image.crop((x+12, y+offset-8, x+28, y+offset+8)).convert("L")
        if sum(mark.histogram()[160:]) >= 6:
            checked.append(key)
            text = re.sub(r"^[vV✓√]['’ ]*", "", text)
        if identify(text) != key:
            raise gui.StudioError("The export preset menu order changed")
        points[key] = (a, b)
    if allow_hidden and not checked:
        return None, points
    if len(checked) != 1:
        raise gui.StudioError("Cannot verify a single active export preset")
    return checked[0], points


def request(preset, saved_preset):
    if saved_preset is None:
        return preset
    if preset is not None or not re.fullmatch(r"saved_[0-9a-f]{64}", saved_preset):
        raise ValueError("Use saved_preset from dji_export_preset alone, without preset")
    return saved_preset


def _popup(st, selected, box, over):
    if (st.overlay() != over or len(gui._export_dialogs(st)) != 2 or bounds(st, selected) != box):
        raise gui.StudioError(ui.STALE)


def _personal(st, box, names, wanted, checked, *, scanning=False):
    """The menu opens scrolled to the active row. Locate a full visible name, away from row actions."""
    x, y, right, _ = box
    image = st.shot()
    rows = st.ocr((x+30, y+33, right-8, y+251), 3, image=image)
    hits = []
    for text, rect in rows:
        if names.get(text) != wanted:
            continue
        try:
            identify(text)
        except gui.StudioError:
            hits.append(rect)
        else:
            raise gui.StudioError("Saved preset name conflicts with a built-in caption")
    if not hits and scanning:
        return None
    if len(hits) != 1:
        raise gui.StudioError("Cannot locate one full saved preset name in My Presets")
    rect = hits[0]
    a, b = ui.center(rect)
    if scanning and not y+46 <= b <= y+238:
        return None
    if not (x+32 <= rect[0] < rect[2] <= right-10 and y+46 <= b <= y+238):
        raise gui.StudioError("The saved export preset is clipped")
    mark = image.crop((x+12, b-8, x+28, b+8)).convert("L")
    if (sum(mark.histogram()[160:]) >= 6) != checked:
        raise gui.StudioError("The saved preset selection changed")
    return a, b


def _find_personal(st, selected, box, over, names, wanted, checked):
    """Scan down from the verified official rows. Keep overlap across adjacent pages."""
    x, y, right, _ = box
    previous = None
    # Studio moves 72 pixels per notch in this menu at 100% scaling. The
    # useful height for complete rows is 192 pixels and each row is 32 high.
    # Limit the scan even if a tooltip or animation prevents pixel agreement.
    for index in range(len(names)+3):
        _popup(st, selected, box, over)
        st.wheel(x+73, y+108, -1 if index == 0 else -2)
        time.sleep(.65)
        _popup(st, selected, box, over)
        point = _personal(st, box, names, wanted, checked, scanning=True)
        if point is not None:
            return point
        # The accessibility scrollbar reports a zero range even when scrolled.
        # Compare just the captions, excluding the thumb and the active tick.
        current = st.shot().crop((x+30, y+33, right-12, y+251)).tobytes()
        if current == previous:
            break
        previous = current
    raise gui.StudioError("Cannot locate a full saved preset name. Check My Presets in Studio")


def _navigate(st, selected, panorama, box, over, previous, preset, names):
    x, y, right, _ = box
    scroll = (x+73, y+108)
    saved = previous in names.values()
    if saved:
        _personal(st, box, names, previous, True)
    if names:
        _popup(st, selected, box, over)
        # A long personal list can start more than 24 notches below Custom.
        st.wheel(*scroll, min(260, 24+len(names)//2))
        time.sleep(.65)
    image = st.shot()
    rows = st.ocr((x-3, y+35, right+9, y+238), 3, image=image)
    current, points = menu(image, box, rows, panorama, allow_hidden=saved)
    if current != (None if saved else previous):
        raise gui.StudioError(ui.STALE)
    if preset in points:
        return points[preset]
    return _find_personal(st, selected, box, over, names, preset, previous == preset)


def choose(st, selected, panorama, preset):
    entries = catalog.read()
    names = catalog.names(entries, panorama)
    over = gui._export_surface(st)[0]
    box = bounds(st, selected)
    previous = caption(st, box, names)
    x, y, right, _ = box
    if (preset not in choices(panorama) and preset not in names.values()) or gui._export_surface(st)[0] != over:
        raise gui.StudioError(ui.STALE)
    st._send(over, right-18, y+14)
    time.sleep(.65)
    try:
        _popup(st, selected, box, over)
        point = _navigate(st, selected, panorama, box, over, previous, preset, names)
        _popup(st, selected, box, over)
        if (catalog.read() != entries or caption(st, box, names) != previous
                or preset in names.values() and _personal(st, box, names, preset, previous == preset) != point):
            raise gui.StudioError(ui.STALE)
        _popup(st, selected, box, over)
        st._send(over, *point)
        time.sleep(.8)
    finally:
        if len(gui._export_dialogs(st)) == 2 and st.overlay() == over and bounds(st, selected) == box:
            st._send(over, x-112, y+14)
            time.sleep(.5)
    if gui._export_surface(st)[0] != over or caption(st, box, names) != preset or catalog.read() != entries:
        raise gui.StudioError("Studio did not confirm the requested export preset")
    return choices(panorama)


def verify(settings, preset):
    if preset.startswith("saved_"):
        row = catalog.resolve(catalog.read(), preset, settings["panorama"])
        if (settings["preset_text"] != gui.norm_text(row["name"])
                or settings["ten_bit"] != (row["colorDepth"] == 10)
                or bool(settings["watermark"]) != row["waterMark"]["enabled"]
                or settings.get("watermark_design") is not None
                and row["waterMark"].get("waterMarkSlug") != settings["watermark_design"]):
            raise gui.StudioError("The saved preset, color depth or watermark changed during setup")
        return
    if identify(settings["preset_text"] or "") != preset:
        raise gui.StudioError("The export preset changed during setup")
    if preset != "custom":
        size, rate = preset.split("_")
        if settings["resolution"].split("-")[0].lower() != size or not gui.matches(rate, settings["bitrate"]):
            raise gui.StudioError("The resolution or bitrate disagrees with the selected preset")


def restored(before, after):
    fields = ("range", "method", "panorama", "configured_folder", "resolution", "frame rate", "bitrate",
              "bitrate_mbps", "ten_bit", "noise_reduction", "watermark", "preset_text",
              "noise_priority", "watermark_position", "watermark_design")
    if any(before.get(k) != after.get(k) for k in fields):
        raise gui.StudioError("Reopened export settings differ from the original values. Check Studio")
