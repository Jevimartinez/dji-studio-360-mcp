"""Inspect Studio's Effects catalog, without fetching resources from the network."""
from __future__ import annotations

import json
import re
import time
from typing import Literal, get_args

from . import draft, gui, labels, studio_ui as ui
from .playback import Player

Category = Literal["basic", "split", "light", "retro"]
CATEGORIES = get_args(Category)


def catalog(category):
    if category not in CATEGORIES:
        raise ValueError("Choose an effect category")
    path = draft.DJI_ROOT / "effect" / "cloud_resource.json"
    if not path.is_file() or path.stat().st_size > 4_000_000:
        raise gui.StudioError("Open Studio's Effects library to load its catalog")
    groups = json.loads(path.read_text(encoding="utf-8-sig"))["resources"]
    hits = [g for g in groups if gui.matches("effect "+category, g["name"])]
    if len(hits) != 1:
        raise gui.StudioError("Cannot identify the selected effect collection")
    result = []
    for row in hits[0]["resources"]:
        if (row.get("type") != "effect" or not re.fullmatch(r"FT_[a-zA-Z0-9_]{1,90}", row["slug"])
                or not row["name"] or not row["name"].isprintable() or len(row["name"]) > 120):
            raise gui.StudioError("Unexpected Studio effect metadata")
        result.append({"preset": row["slug"], "name": row["name"]})
    if not result or len({a["preset"] for a in result}) != len(result):
        raise gui.StudioError("Expected distinct effect IDs in the selected collection")
    return result


def icon_status(image, x, y):
    """Classify Studio's circular download badge. A bright thumbnail can be ambiguous."""
    icon = image.crop((x-8, y-8, x+8, y+8)).convert("L")
    white = sum(icon.histogram()[150:])
    if white < 12:
        return "no_badge"
    if (30 <= white <= 100 and sum(icon.crop((4, 10, 12, 14)).histogram()[150:]) >= 10
            and sum(icon.crop((6, 1, 10, 7)).histogram()[150:]) >= 6):
        return "download"
    return "unknown"


def caption(name, text):
    # Windows OCR frequently reads a lowercase L as an uppercase I.
    parts = [labels.key(s).replace("l", "i") for s in text.replace("…", "...").split("...")]
    actual = labels.key(name).replace("l", "i")
    return parts == [actual] or (len(parts) == 2 and min(map(len, parts)) >= 3
                                 and actual.startswith(parts[0]) and actual.endswith(parts[1]))


def visible(items, columns, bottom):
    """Confirm complete tiles using the column, caption and another tile on the same row."""
    rows = {}
    for col, lines in enumerate(columns):
        x = 141+92*col
        for text, rect in lines:
            y = rect[1]-87
            if abs(rect[0]-x) > 6 or y < 82 or y+104 > bottom:
                continue
            hits = [i for i in range(col, len(items), 3) if caption(items[i]["name"], text)]
            if len(hits) == 1:
                rows.setdefault(hits[0]//3, []).append((hits[0], y))
    result = {}
    for row, hits in rows.items():
        ys = sorted(p[1] for p in hits)
        if max(ys)-min(ys) > 5 or len({i for i, _ in hits}) != len(hits):
            continue
        if len(hits) < 2 and 3*row+1 < len(items):
            continue
        y = ys[len(ys)//2]
        for i, _ in hits:
            result[items[i]["preset"]] = (141+92*(i%3), y)
    return result


def check(st, player, before):
    player.check()
    if (player.scale != 1 or player.running() or draft.summarize(draft.load(player.pid)[1]) != before
            or not any(i.get("panel") == "effects" and i.get("selected") and i["box"] == (182, 38, 204, 79)
                       for i, _ in ui.controls(st))):
        raise gui.StudioError("Pause on the unchanged timeline at 100% Windows scaling with Effects open")


def fill_rows(items, boxes):
    """For browsing only, mark a missing caption if both other tiles establish the row."""
    located = boxes.copy()
    for start in range(0, len(items)-2, 3):
        row = [a["preset"] for a in items[start:start+3]]
        missing = [key for key in row if key not in boxes]
        if len(missing) != 1:
            continue
        left, right = [boxes[key][1] for key in row if key in boxes]
        if left == right:
            located[missing[0]] = 141+92*row.index(missing[0]), left
    return located


def page(st, items):
    image = st.shot()
    bottom = min(st.rel(st.by_id("playerOverlay"))[3]+48, image.height)
    columns = [st.ocr((x-3, 83, x+84, bottom), 3, image=image) for x in (141, 233, 325)]
    matched = visible(items, columns, bottom)
    return image, fill_rows(items, matched), matched


def browse(st, pid, category, preset=None):
    before = draft.summarize(draft.load(pid)[1])
    player = Player(st, pid)
    ui.panel(st, pid, "effects")
    check(st, player, before)
    items = catalog(category)
    if preset is not None and not any(a["preset"] == preset for a in items):
        raise ValueError("Choose a preset from the current effect category")
    y = 190+36*CATEGORIES.index(category)
    for scale in (4, 3, 2):
        lines = st.ocr((18, 88, 125, 365), scale)
        hits = [r for t, r in lines if abs(ui.center(r)[1]-y) <= 6 and gui.matches("effect "+category, t)]
        if len(hits) == 1:
            break
    if len(hits) != 1:
        raise gui.StudioError("Expand Studio's effects list")
    player.check()
    st._send(st.hwnd, *ui.center(hits[0]), hover=.15)
    time.sleep(1.05)
    image, boxes, matched = page(st, items)
    # Studio may still be populating the panel after the sidebar selection.
    if len(boxes) < min(9, len(items)) or (preset and preset not in boxes):
        time.sleep(.65)
        image, boxes, matched = page(st, items)
    headings = st.ocr((133, 87, 230, 610), 3, image=image)
    if not any(gui.matches("effect "+category, t) for t, _ in headings) or not boxes:
        raise gui.StudioError("Cannot identify the active Studio effect collection")
    if preset is not None:
        order = {a["preset"]: i for i, a in enumerate(items)}
        for _ in range(12):
            if preset in boxes or order[preset] <= max(order[key] for key in boxes):
                break
            check(st, player, before)
            st.wheel(266, 370, -3)
            time.sleep(.8)
            image, next_boxes, matched = page(st, items)
            if boxes == next_boxes or not next_boxes:
                break
            boxes = next_boxes
        if preset not in boxes:
            raise gui.StudioError("Cannot verify the requested effect tile")
    result = []
    for item in items:
        if item["preset"] in boxes:
            x, y = boxes[item["preset"]]
            identified = "caption" if item["preset"] in matched else "row_only"
            result.append(dict(item, badge=icon_status(image, x+66, y+67), identified_by=identified,
                               center=[x+40, y+40]))
    check(st, player, before)
    return {"category": category, "presets": items, "visible": result}, image.crop((8, 80, 434, 818))
