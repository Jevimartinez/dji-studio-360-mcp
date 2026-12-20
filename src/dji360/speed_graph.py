"""Speed graph controls on a selected OSV shot."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, gui, studio_ui as ui

Command = Literal["status", "zoom_in", "zoom_out", "add", "remove", "move", "reset"]


def graph(st, scale):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [(i, c) for i, c in ui.controls(st) if i["box"][0] > right and top <= i["box"][1] < bottom]
    sliders = [i for i, _ in items if i["role"] == "Slider" and i["enabled"]]
    buttons = [i for i, c in items if i["role"] == "Button" and c.ClassName.startswith("ImageButton_")]
    if len(sliders) != 1 or len(buttons) != 4:
        raise gui.StudioError("Cannot identify the Studio speed graph")
    x, y = ui.center(sliders[0]["box"])
    found = {}
    for key, dx, dy in (("zoom_out", -46, 0), ("zoom_in", 46, 0), ("reset", 46, -162), ("point", 14, -162)):
        hits = [b for b in buttons if abs(ui.center(b["box"])[0]-x-dx*scale) < 3*scale
                and abs(ui.center(b["box"])[1]-y-dy*scale) < 3*scale]
        if len(hits) != 1:
            raise gui.StudioError("Unexpected speed graph toolbar")
        found[key] = hits[0]
    return (x-round(188*scale), y-round(81*scale)), sliders[0]["value"], found


def point(origin, scale, duration, t, rate):
    x, y = origin
    return (x+round(256*scale*t/duration), y-round((rate-1)*(6 if rate >= 1 else 60)*scale))


def validate(action, points, index, seconds, rate, scale):
    if (action in ("move", "remove")) != (index is not None):
        raise ValueError("Provide the index of the point to move or remove")
    if action != "move" and rate is not None or action not in ("add", "move") and seconds is not None:
        raise ValueError("Only move takes a rate, and only add or move take source seconds")
    if action not in ("add", "move", "remove"):
        return
    if len(points) < 2 or points[0]["t"] != 0 or points[-1]["t"] <= 0:
        raise ValueError("Invalid source duration")
    duration = points[-1]["t"]
    margin = max(12/scale, 12)*duration/256
    if index is not None and not 0 <= index < len(points):
        raise ValueError("Use a zero-based point index")
    if action == "remove":
        if index in (0, len(points)-1):
            raise ValueError("Cannot remove the end points")
    if action == "move":
        if rate is None or not .1 <= rate <= 10:
            raise ValueError("Provide a speed from 0.1 to 10")
        if seconds is None:
            seconds = points[index]["t"]
        if index in (0, len(points)-1) and seconds != points[index]["t"]:
            raise ValueError("The first and last points have fixed times")
        if ((index > 0 and not seconds >= points[index-1]["t"]+margin)
                or (index < len(points)-1 and not seconds <= points[index+1]["t"]-margin)):
            raise ValueError("Do not cross or crowd neighboring points")
    if action == "add" and (seconds is None or not 0 < seconds < duration
                            or any(abs(p["t"]-seconds) < margin for p in points)):
        raise ValueError("Choose source seconds between existing points, away from their handles")
    return seconds


def confirmed(action, old, points, index, seconds, rate, scale):
    duration = old[-1]["t"]
    if action == "reset":
        return len(points) == 5 and all(abs(p["t"]-duration*i/4) < .001 and p["rate"] == 1
                                        for i, p in enumerate(points))
    if action == "remove":
        return points == old[:index]+old[index+1:]
    if action == "add":
        index = sum(p["t"] < seconds for p in old)
        if len(points) != len(old)+1 or points[:index]+points[index+1:] != old:
            return False
    if action == "move":
        if len(points) != len(old) or old[:index]+old[index+1:] != points[:index]+points[index+1:]:
            return False
        if abs(points[index]["rate"]-rate) > (.18 if rate >= 1 else .025)/scale:
            return False
    return abs(points[index]["t"]-seconds) <= duration*1.25/(256*scale)+.00001


def cursor(st, origin, scale, at):
    # A thin vertical line runs through the graph at the selected source position.
    x, y = at[0], origin[1]
    im = st.shot().convert("L")
    return any(sum(im.getpixel((x+off, y+round(d*scale))) > 90 for d in range(-48, 48, 4)) >= 18
               for off in range(-2, 3))


def plus(st, item, scale):
    x, y = ui.center(item["box"])
    im = st.shot().convert("L")
    # The black vertical stroke distinguishes + from the horizontal minus.
    v = [im.getpixel((x+i, y+round(j*scale))) for i in (-1, 0) for j in (-3, 3)]
    if max(v) < 140:
        return True
    if min(v) > 160:
        return False
    raise gui.StudioError("Cannot verify the add/remove icon")


def change(st, pid, clip_id, action, index, seconds, rate):
    target = ui.SpeedTarget(st, pid, clip_id)
    before = target.before
    scale = target.player.scale
    if before.get("speed_type") != 3 or before.get("curve_type") != 1:
        raise ValueError("Select the custom speed preset on the specified shot first")
    points = before["curve_speeds"]
    seconds = validate(action, points, index, seconds, rate, scale)
    labels = ui._speed_mode(st, pid, True)
    icon = ui._preset_point(labels, "custom", st.s)
    origin, zoom, buttons = graph(st, scale)

    def guard():
        target.check()
        if not ui.preset_active(st.shot(), icon, st.s) or graph(st, scale)[:2] != (origin, zoom):
            raise gui.StudioError(ui.STALE)

    result = {"clip_id": clip_id, "points": points, "zoom": zoom, "timeline": before["timeline"]}
    if action == "status":
        guard()
        return {**result, "status": "verified"}
    if action in ("zoom_in", "zoom_out"):
        if not buttons[action]["enabled"]:
            return {**result, "status": "unchanged"}
        for _ in range(3):
            guard()
            st.click(*ui.center(buttons[action]["box"]))
            time.sleep(.6)
            new = graph(st, scale)[1]
            if new != zoom:
                target.check()
                if (new > zoom) == (action == "zoom_in"):
                    return {**result, "status": "verified", "zoom": new}
                break
        raise gui.StudioError("Could not verify speed graph zoom")
    if zoom:
        raise ValueError("Zoom out to zero before editing speed points")
    if action == "reset" and confirmed(action, points, points, index, seconds, rate, scale):
        return {**result, "status": "unchanged"}
    backup = str(draft.backup(pid))
    duration = points[-1]["t"]
    guard()
    if action == "move":
        p = points[index]
        start = point(origin, scale, duration, p["t"], p["rate"])
        end = point(origin, scale, duration, seconds, rate)
        if start == end:
            return {**result, "status": "unchanged"}
        if index in (0, len(points)-1):
            start = (start[0]+(1 if index == 0 else -1), start[1])
            end = (start[0], end[1])
        ui._drag(st, st.hwnd, start, end)
    elif action == "reset":
        st.click(*ui.center(buttons["reset"]["box"]))
    else:
        add = action == "add"
        p = {"t": seconds, "rate": 1} if add else points[index]
        at = point(origin, scale, duration, p["t"], p["rate"])
        for attempt in range(3):
            if attempt:
                guard()
            if cursor(st, origin, scale, at):
                break
            st.click(*at)
            time.sleep(.45)
        guard()
        button = graph(st, scale)[2]["point"]
        if not (button["enabled"] and cursor(st, origin, scale, at) and plus(st, button, scale) == add):
            raise gui.StudioError("Cannot verify the speed cursor and add/remove button")
        st.click(*ui.center(button["box"]))
    deadline = time.monotonic()+14
    while time.monotonic() < deadline:
        time.sleep(.4)
        saved = target.read()
        if saved == before:
            continue
        if saved.get("curve_type") == 1 and confirmed(
                action, points, saved["curve_speeds"], index, seconds, rate, scale):
            target.player.check()
            return {**result, "status": "verified", "points": saved["curve_speeds"],
                    "timeline": saved["timeline"], "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed speed graph edit. Inspect the saved points. Backup: {backup}")
