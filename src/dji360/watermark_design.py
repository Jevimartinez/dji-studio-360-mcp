"""Identify the built-in project watermark icons in Studio's Name menu."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Literal, get_args

import cv2
import numpy as np
import psutil
from PIL import Image

from . import gui, labels, studio_ui as ui

Design = Literal[
    "dji", "avata_360_1", "avata_360_2", "osmo_360_1", "osmo_360_2", "osmo_3602_1", "osmo_3602_2",
    "osmo_nano_1", "osmo_nano_2", "osmo_action3_1", "osmo_action3_2", "osmo_action3_3",
    "osmo_action4_1", "osmo_action4_2", "osmo_action4_3", "osmo_action5_1", "osmo_action5_2",
    "osmo_action5_3", "osmo_action6_1", "osmo_action6_2", "osmo_pocket3_1", "osmo_pocket3_2",
    "osmo_pocket3_3", "osmo_pocket4_1", "osmo_pocket4_2", "osmo_pocket4P_1", "osmo_pocket4P_2",
]
DESIGNS = get_args(Design)
SERIES = ("dji", "action", "pocket", "360", "nano", "avata")


def family(name):
    if name not in DESIGNS:
        raise ValueError("Choose a built-in watermark design")
    return next(group for group in SERIES if name.startswith((group, "osmo_"+group)))


def icon(st, name):
    """Use only the small preview shipped next to the running Studio executable."""
    family(name)
    exe = Path(psutil.Process(st.root().ProcessId).exe())
    if not exe.is_absolute() or exe.name.lower() != "dji studio.exe":
        raise gui.StudioError("Cannot identify the running Studio installation")
    path = exe.parent / "resource" / "watermark" / name / f"icon_{name}.png"
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 256*1024:
        raise gui.StudioError("Missing or unexpected watermark icon")
    with Image.open(path, formats=["PNG"]) as im:
        if im.mode != "RGBA" or im.height != 32 or not 32 <= im.width <= 184:
            raise gui.StudioError("Unexpected watermark icon dimensions")
        # At 100% scaling Qt samples complete 2x2 blocks, dropping an odd last column.
        width = im.width // 2
        alpha = np.asarray(im.getchannel("A"))[:, :width*2]
    return cv2.resize(alpha, (width, 16), interpolation=cv2.INTER_AREA)


def match(image, template):
    """Return one verified row relative to a 268 x 276 popup, ignoring clipped rows."""
    if image.size != (268, 276) or template.std() < 5:
        raise gui.StudioError("Unexpected watermark menu or icon")
    scan = np.asarray(image.convert("L"))[34:273, 152:250]
    width = template.shape[1]
    scores = cv2.matchTemplate(scan[:, :width], template, cv2.TM_CCOEFF_NORMED)[:, 0]
    # The Osmo 360 wordmark is also the prefix of Osmo 360 II.
    hits = [y for y in np.flatnonzero(scores > .997) if scan[y:y+16, width+1:].max() < 130]
    if len(hits) > 1:
        raise gui.StudioError("Ambiguous watermark design")
    if len(hits) == 1:
        return 152+template.shape[1]//2, 42+int(hits[0])
    return None


def series_row(lines, name):
    choices = {"dji": ("logotipodedji", "djilogo", "dji")}
    for group in SERIES[1:]:
        choices[group] = ("serie"+group, group+"series")
    if len(lines) != len(SERIES):
        raise gui.StudioError("Cannot identify all watermark series")
    points = {}
    for i, (group, (text, box)) in enumerate(zip(SERIES, lines)):
        x, y = ui.center(box)
        if labels.key(text) not in choices[group] or abs(y-50-32*i) > 4 or not 8 < x < 111:
            raise gui.StudioError("Unexpected watermark series order")
        points[group] = (x, y)
    return points[family(name)]


def choose(st, area, name, check, template):
    left, top, _, _ = area

    def series():
        check(navigation=True)
        lines = st.ocr((left, top+34, left+118, top+245), 3)
        return series_row([(t, (a-left, b-top, c-left, d-top)) for t, (a, b, c, d) in lines], name)

    x, y = series()
    for _ in range(3):
        check(navigation=True)
        if st.shot().getpixel((left+110, top+y))[0] > 40:
            break
        st._send(st.hwnd, left+x, top+y, hover=.06)
        time.sleep(.6)
    if series() != (x, y) or st.shot().getpixel((left+110, top+y))[0] <= 40:
        raise gui.StudioError("Cannot confirm selected watermark series")

    def find():
        return match(st.shot().crop(area), template)

    # Studio remembers the scroll offset when switching between families.
    for step in (0, 8, -2, -2):
        check(navigation=True)
        if step:
            st.wheel(left+196, top+170, step)
            time.sleep(.65)
            check(navigation=True)
        hit = find()
        if hit:
            break
    if not hit:
        raise gui.StudioError("The installed watermark icon was not found in the visible menu")
    for _ in range(3):
        check()
        if find() != hit:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, left+hit[0], top+hit[1], hover=.08)
        time.sleep(.75)
        if not st.dialogs():
            return
    raise gui.StudioError("Studio kept the watermark design menu open")
