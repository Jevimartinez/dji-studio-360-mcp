"""Speed graph controls on a selected OSV shot."""
from __future__ import annotations

import math
import time
from typing import Literal

from . import draft, gui, studio_ui as ui

Preset = Literal["custom", "montage", "hero_moment", "bullet_time", "jump", "fast_in", "fast_out"]
Command = Literal["status", "zoom_in", "zoom_out", "add", "remove", "move", "reset"]


# Studio remembers which preset a Custom curve was derived from in the editor.
# Reset can restore that preset. Times below are percentages of the source interval.
DEFAULTS = {
    "custom": ((0, 25, 50, 75, 100), (1, 1, 1, 1, 1)),
    "montage": ((0, 20, 40, 60, 80, 100), (1, 1.2, 4, .5, 1, 1)),
    "hero_moment": ((0, 10, 40, 50, 60, 70, 90, 100), (1, 1.2, 4, .5, .5, 4, 1.2, 1)),
    "bullet_time": ((0, 40, 50, 60, 70, 100), (4, 4, .5, .5, 4, 4)),
    "jump": ((0, 20, 50, 80, 100), (.5, .5, 4, .5, .5)),
    "fast_in": ((0, 40, 60, 100), (4, 4, 1, 1)),
    "fast_out": ((0, 40, 60, 100), (1, 1, 4, 4)),
}


def default_points(name, points, duration):
    times, rates = DEFAULTS[name]
    return len(points) == len(times) and all(
        abs(p["t"]-duration*t/100) < .00001 and p["rate"] == r for p, t, r in zip(points, times, rates))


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


def preset_for(clip, action, expected):
    code = clip.get("curve_type")
    if clip.get("speed_type") != 3 or type(code) is not int or not 1 <= code < len(ui.PRESETS):
        raise ValueError("Select a native variable-speed curve first")
    name = ui.PRESETS[code]
    if expected is not None and name != expected:
        raise ValueError("The speed preset changed. Read the current points before editing")
    if action in ("move", "add", "remove") and name != "custom" and expected is None:
        raise ValueError("Confirm expected_preset. Studio converts an edited preset to Custom")
    points = clip.get("curve_speeds", [])
    if (len(points) < 2 or points[0]["t"] != 0
            or any(not math.isfinite(p["t"]) or not .1 <= p["rate"] <= 10 for p in points)
            or any(a["t"] >= b["t"] for a, b in zip(points, points[1:]))):
        raise ValueError("Cannot verify the saved speed points")
    return name


def validate(action, points, index, seconds, rate, scale):
    if action not in ("add", "move", "remove", "reset", "zoom_in", "zoom_out", "status"):
        raise ValueError("Unknown speed graph action")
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
    if index is not None and (type(index) is not int or not 0 <= index < len(points)):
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


def confirmed(action, old, points, index, seconds, rate, scale, saved_preset="custom"):
    duration = old[-1]["t"]
    if action == "reset":
        return default_points(saved_preset, points, duration)
    if saved_preset != "custom":
        return False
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


def selected_handle(image, at, scale):
    x, y = at
    radius = round(4*scale)
    region = image.crop((x-radius, y-radius, x+radius, y+radius)).convert("RGB")
    pixels = region.load()

    def red(i, j):
        r, g, b = pixels[i, j]
        return r > 200 and g < 95 and b < 120

    return all(sum(red(i, j) for i in side for j in range(2*radius)) >= 10*scale*scale
               for side in (range(radius), range(radius, 2*radius)))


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


def change(st, pid, clip_id, action, index, seconds, rate, expected_preset=None):
    target = ui.SpeedTarget(st, pid, clip_id)
    before = target.before
    scale = target.player.scale
    preset = preset_for(before, action, expected_preset)
    points = before["curve_speeds"]
    seconds = validate(action, points, index, seconds, rate, scale)
    labels = ui._speed_mode(st, pid, True)
    icon = ui._preset_point(labels, preset, st.s)
    origin, zoom, buttons = graph(st, scale)

    def guard(removing=None):
        target.check()
        image = st.shot()
        active = ui.preset_active(image, icon, st.s)
        if not active and removing is not None and action == "remove" and preset != "custom":
            # Selecting an interior point can highlight Custom before the saved preset changes.
            active = (ui.preset_active(image, ui._preset_point(labels, "custom", st.s), st.s)
                      and selected_handle(image, removing, scale))
        if not active or graph(st, scale)[:2] != (origin, zoom):
            raise gui.StudioError(ui.STALE)

    result = {"clip_id": clip_id, "preset": preset, "points": points, "zoom": zoom,
              "timeline": before["timeline"]}
    if action == "status":
        guard()
        return {**result, "status": "verified"}
    if action in ("zoom_in", "zoom_out"):
        if not buttons[action]["enabled"]:
            guard()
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
    duration = points[-1]["t"]
    removing = None
    if action == "remove":
        p = points[index]
        removing = point(origin, scale, duration, p["t"], p["rate"])
    guard(removing)
    if action == "reset" and default_points(preset, points, points[-1]["t"]):
        return {**result, "status": "unchanged"}
    backup = str(draft.backup(pid))
    guard(removing)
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
        at = point(origin, scale, duration, seconds, 1) if add else removing
        for attempt in range(3):
            if attempt:
                guard(removing)
            if cursor(st, origin, scale, at):
                break
            st.click(*at)
            time.sleep(.45)
        guard(removing)
        button = graph(st, scale)[2]["point"]
        if not (button["enabled"] and cursor(st, origin, scale, at) and plus(st, button, scale) == add
                and (add or selected_handle(st.shot(), at, scale))):
            raise gui.StudioError("Cannot verify the speed cursor and add/remove button")
        st.click(*ui.center(button["box"]))
    deadline = time.monotonic()+14
    while time.monotonic() < deadline:
        time.sleep(.4)
        saved = target.read()
        if saved == before:
            continue
        try:
            active = preset_for(saved, "status", None)
        except ValueError:
            break
        if confirmed(action, points, saved["curve_speeds"], index, seconds, rate, scale, active):
            target.player.check()
            if not ui.preset_active(st.shot(), ui._preset_point(labels, active, st.s), st.s):
                continue
            return {**result, "status": "verified", "preset": active, "previous_preset": preset,
                    "points": saved["curve_speeds"],
                    "timeline": saved["timeline"], "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed speed graph edit. Inspect the saved points. Backup: {backup}")
