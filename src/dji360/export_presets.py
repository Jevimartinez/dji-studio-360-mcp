"""Identify the official preset rows and operate Studio's native export preset menu."""
from __future__ import annotations

import re
import time
from typing import Literal

from . import gui, labels, studio_ui as ui

Preset = Literal["custom", "4k_high", "4k_recommended", "1080p_high", "1080p_recommended",
                 "8k_high", "8k_recommended", "6k_high", "6k_recommended"]


def choices(panorama):
    sizes = ("8k", "6k") if panorama else ("4k", "1080p")
    return ["custom"]+[f"{size}_{rate}" for size in sizes for rate in ("high", "recommended")]


def validate(preset, panorama, resolution, fps, bitrate, bitrate_mbps):
    if preset is None:
        return
    if preset not in choices(panorama):
        raise ValueError(f"Choose a preset for this export type from {choices(panorama)}")
    if any(v is not None for v in (resolution, fps, bitrate, bitrate_mbps)):
        raise ValueError("Omit resolution, fps, bitrate and bitrate_mbps when selecting a preset")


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


def caption(st, box):
    x, y, r, b = box
    rows = st.ocr((x-2, y-3, r, b+3), 3)
    if len(rows) != 1:
        raise gui.StudioError("Cannot read the export preset caption")
    return identify(rows[0][0])


def menu(image, box, rows, panorama):
    """Match the heading and four ordered presets. Read the tick independently of OCR."""
    x, y, right, bottom = box
    if (len(rows) != 6 or labels.key(rows[1][0]) not in ("ajustespreestablecidosoficiales", "officialpresets")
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
    if len(checked) != 1:
        raise gui.StudioError("Cannot verify a single active export preset")
    return checked[0], points


def choose(st, selected, panorama, preset):
    over = gui._export_surface(st)[0]
    box = bounds(st, selected)
    previous = caption(st, box)
    x, y, right, bottom = box
    if preset not in choices(panorama) or gui._export_surface(st)[0] != over:
        raise gui.StudioError(ui.STALE)
    st._send(over, right-18, y+14)
    time.sleep(.65)
    try:
        if len(gui._export_dialogs(st)) != 2 or st.overlay() != over:
            raise gui.StudioError("Studio did not open the preset menu")
        image = st.shot()
        rows = st.ocr((x-3, y+35, right+9, y+238), 3, image=image)
        current, points = menu(image, box, rows, panorama)
        if (previous != current or len(gui._export_dialogs(st)) != 2 or st.overlay() != over
                or bounds(st, selected) != box):
            raise gui.StudioError(ui.STALE)
        st._send(over, *points[preset])
        time.sleep(.8)
    finally:
        if len(gui._export_dialogs(st)) == 2 and st.overlay() == over:
            st._send(over, x-112, y+14)
            time.sleep(.5)
    if gui._export_surface(st)[0] != over or caption(st, box) != preset:
        raise gui.StudioError("Studio did not confirm the requested export preset")
    return list(points)


def verify(settings, preset):
    if identify(settings["preset_text"] or "") != preset:
        raise gui.StudioError("The export preset changed during setup")
    if preset != "custom":
        size, rate = preset.split("_")
        if settings["resolution"].split("-")[0].lower() != size or not gui.matches(rate, settings["bitrate"]):
            raise gui.StudioError("The resolution or bitrate disagrees with the selected preset")


def restored(before, after):
    fields = ("range", "method", "panorama", "configured_folder", "resolution", "frame rate", "bitrate",
              "bitrate_mbps", "ten_bit", "noise_reduction", "watermark", "preset_text")
    if any(before.get(k) != after.get(k) for k in fields):
        raise gui.StudioError("Reopened export settings differ from the original values. Check Studio")
