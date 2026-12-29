"""Speed graph controls on a selected Studio video clip."""
from __future__ import annotations

import math
import time
from typing import Literal

from . import draft, gui, studio_ui as ui

Preset = Literal["custom", "montage", "hero_moment", "bullet_time", "jump", "fast_in", "fast_out"]
Command = Literal["status", "seek", "zoom_in", "zoom_out", "zoom", "pan", "add", "remove", "move", "reset"]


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
    found["slider"] = sliders[0]
    return (x-round(188*scale), y-round(81*scale)), sliders[0]["value"], found


def magnification(zoom):
    if not isinstance(zoom, (int, float)) or not 0 <= zoom <= 100:
        raise gui.StudioError("Cannot verify graph magnification")
    return 1 + .09*zoom


def slider_target(box, level):
    """The graph's 64-pixel slider reserves six pixels at each end."""
    left, top, right, bottom = box
    if (right-left, bottom-top) != (64, 10):
        raise gui.StudioError("Set speed graph zoom at 100% Windows scaling")
    offset = round(52*level/100)
    return (left+6+offset, (top+bottom)//2), round(100*offset/52)


def thumb(image, origin, zoom):
    """Read the grey thumb on the 248-pixel rail beneath the speed curve."""
    x, y = origin
    row = image.crop((x, y+67, x+256, y+68)).convert("RGB")
    pixels = []
    for i in range(256):
        r, g, b = row.getpixel((i, 0))
        if 38 <= r <= 65 and r <= g <= b <= r+5:
            pixels.append(i)
    if (not pixels or pixels[0] < 3 or pixels[-1] > 252 or pixels[-1]-pixels[0]+1 != len(pixels)
            or abs(len(pixels)-248/magnification(zoom)) > 1.5):
        raise gui.StudioError("Cannot confirm speed graph scrollbar")
    return pixels[0], pixels[-1]+1


def pan_plan(zoom, duration, seconds):
    """Plan a drag from the left stop so fractional scroll positions are reproducible."""
    width = 256*magnification(zoom)
    delta = round((seconds*width/duration-128)*248/width)
    limit = 248*(width-256)/width
    if delta <= 0:
        return 0, 0
    if delta >= limit:
        return 248, width-256
    return delta, delta*width/248


def pan(st, origin, zoom, duration, seconds, guard):
    delta, offset = pan_plan(zoom, duration, seconds)
    x, y = origin
    guard()
    left, right = thumb(st.shot(), origin, zoom)

    def drag(start, end):
        ui._drag(st, st.hwnd, (x+start, y+67), (x+end, y+67))
        time.sleep(.35)
        guard()
        return thumb(st.shot(), origin, zoom)

    # Move to a known stop even when a rounded thumb looks flush with the edge.
    center = (left+right)//2
    if delta == 248:
        left, right = drag(center, 255)
        if abs(right-252) > 1:
            raise gui.StudioError("Cannot confirm the right edge of the speed graph")
    else:
        left, right = drag(center, 1)
        if abs(left-4) > 1:
            raise gui.StudioError("Cannot confirm the left edge of the speed graph")
        if delta:
            center = (left+right)//2
            left, right = drag(center, center+delta)
            if abs(left-4-delta) > 1:
                raise gui.StudioError("Cannot confirm speed graph scroll position")
    return offset, (left, right)


def point(origin, scale, duration, t, rate, factor=1, offset=0):
    x, y = origin
    return (x+round(256*scale*factor*t/duration-offset), y-round((rate-1)*(6 if rate >= 1 else 60)*scale))


def visible_handle(image, at, edge):
    """Check that the planned drag starts on a white or selected red speed handle."""
    x, y = at
    region = image.crop((x-4, y-4, x+4, y+4)).convert("RGB")
    pixels = region.load()
    white = sum(min(pixels[i, j]) > 185 for i in range(8) for j in range(8))
    if not edge:
        return white >= 25 or selected_handle(image, at, 1)
    # Endpoints are clipped in half. A selected point also has a vertical cursor.
    return white >= 13 or selected_edge(image, at)


def selected_edge(image, at):
    x, y = at
    region = image.crop((x-4, y-4, x+4, y+4)).convert("RGB")
    pixels = region.load()
    return sum(any(pixels[i, j][0] > 200 and pixels[i, j][1] < 95 and pixels[i, j][2] < 120
                   for i in range(8)) for j in range(8)) >= 5


def centered_offset(zoom, duration, seconds):
    width = 256*magnification(zoom)
    return min(width-256, max(0, seconds*width/duration-128))


def selected_point(image, at, edge, scale):
    return selected_edge(image, at) if edge else selected_handle(image, at, scale)


def highlighted_preset(image, labels, preset, scale):
    """Selecting a handle can temporarily highlight Custom on an unchanged built-in graph."""
    point = ui._preset_point(labels, preset, scale)
    active = ui.preset_active(image, point, scale)
    custom = preset != "custom" and ui.preset_active(image, ui._preset_point(labels, "custom", scale), scale)
    if active == custom:
        raise gui.StudioError("Cannot verify a single active speed curve")
    return preset if active else "custom"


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


def validate(action, points, index, seconds, rate, scale, zoom_level=None, factor=1):
    if action == "seek":
        if scale != 1 or rate is not None or zoom_level is not None or (index is None) == (seconds is None):
            raise ValueError("Seek at 100% scaling with either a point index or source seconds")
        if index is not None:
            if type(index) is not int or not 0 <= index < len(points):
                raise ValueError("Use a zero-based point index")
            return points[index]["t"]
        if type(seconds) not in (int, float) or not 0 <= seconds <= points[-1]["t"]:
            raise ValueError("Seek within the source interval")
        return seconds
    if action not in ("add", "move", "remove", "reset", "zoom_in", "zoom_out", "zoom", "pan", "status"):
        raise ValueError("Unknown speed graph action")
    if action == "zoom":
        if type(zoom_level) is not int or not 0 <= zoom_level <= 100:
            raise ValueError("Zoom requires an integer zoom_level from 0 to 100")
    elif zoom_level is not None:
        raise ValueError("Only zoom accepts zoom_level")
    if (action in ("move", "remove")) != (index is not None):
        raise ValueError("Provide the index of the point to move or remove")
    if action != "move" and rate is not None or action not in ("add", "move", "pan") and seconds is not None:
        raise ValueError("Only move takes a rate. Add, move and pan accept source seconds")
    if action == "pan":
        if seconds is None or not 0 <= seconds <= points[-1]["t"]:
            raise ValueError("Pan requires source seconds within the clip")
        return seconds
    if action not in ("add", "move", "remove"):
        return
    if len(points) < 2 or points[0]["t"] != 0 or points[-1]["t"] <= 0:
        raise ValueError("Invalid source duration")
    duration = points[-1]["t"]
    margin = max(12/scale, 12)*duration/(256*factor)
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


def confirmed(action, old, points, index, seconds, rate, scale, saved_preset="custom", factor=1):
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
    return abs(points[index]["t"]-seconds) <= duration*1.25/(256*scale*factor)+.00001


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


def change(st, pid, clip_id, action, index, seconds, rate, expected_preset=None, zoom_level=None, *, before_seek=None):
    target = ui.SpeedTarget(st, pid, clip_id)
    before = target.before
    scale = target.player.scale
    preset = preset_for(before, action, expected_preset)
    points = before["curve_speeds"]
    labels = ui._speed_mode(st, pid, True)
    # Navigation may follow a handle selection with Custom highlighted on a saved preset.
    tile = (highlighted_preset(st.shot(), labels, preset, st.s)
            if action in ("zoom", "zoom_in", "zoom_out", "pan") else preset)
    icon = ui._preset_point(labels, tile, st.s)
    origin, zoom, buttons = graph(st, scale)

    factor = magnification(zoom)
    seconds = validate(action, points, index, seconds, rate, scale, zoom_level, factor)
    locked_thumb = None
    edge = index in (0, len(points)-1)

    def guard(selected=None):
        target.check()
        image = st.shot()
        if locked_thumb is not None and thumb(image, origin, zoom) != locked_thumb:
            raise gui.StudioError(ui.STALE)
        active = ui.preset_active(image, icon, st.s)
        if not active and selected is not None and action in ("move", "remove") and preset != "custom":
            # Selecting an interior point can highlight Custom before the saved preset changes.
            active = (ui.preset_active(image, ui._preset_point(labels, "custom", st.s), st.s)
                      and selected_point(image, selected, edge, scale))
        if not active or graph(st, scale)[:2] != (origin, zoom):
            raise gui.StudioError(ui.STALE)

    result = {"clip_id": clip_id, "preset": preset, "points": points, "zoom": zoom,
              "timeline": before["timeline"], "magnification": factor}
    if action in ("status", "seek"):
        from . import speed_cursor
        if action == "seek":
            return speed_cursor.navigate(target, labels, result, origin, zoom, index, seconds, before_seek=before_seek)
        target.check()
        if graph(st, scale)[:2] != (origin, zoom):
            raise gui.StudioError(ui.STALE)
        image = st.shot()
        highlighted = highlighted_preset(image, labels, preset, st.s)
        info = speed_cursor.position(image, origin, zoom, points[-1]["t"]) if scale == 1 else None
        return dict(result, status="verified", frame=target.player.frame(),
                    highlighted_preset=highlighted, cursor=info)
    duration = points[-1]["t"]
    if action == "pan":
        if not zoom:
            guard()
            return {**result, "status": "unchanged", "visible_source": [0, duration]}
        if scale != 1:
            raise gui.StudioError("Pan at 100% Windows scaling")
        offset, _ = pan(st, origin, zoom, duration, seconds, guard)
        unit = duration/(256*factor)
        return {**result, "status": "verified",
                "visible_source": [round(p*unit, 6) for p in (offset, offset+256)]}
    if action in ("zoom_in", "zoom_out", "zoom"):
        if action == "zoom":
            at, expected = slider_target(buttons["slider"]["box"], zoom_level)
            if zoom == expected:
                guard()
                return {**result, "status": "unchanged"}
        elif not buttons[action]["enabled"]:
            guard()
            return {**result, "status": "unchanged"}
        for _ in range(3):
            guard()
            st.click(*(at if action == "zoom" else ui.center(buttons[action]["box"])))
            time.sleep(.6)
            new_origin, new, _ = graph(st, scale)
            if new != zoom:
                target.check()
                if new_origin != origin or not ui.preset_active(st.shot(), icon, st.s):
                    raise gui.StudioError(ui.STALE)
                if (new == expected if action == "zoom" else (new > zoom) == (action == "zoom_in")):
                    return {**result, "status": "verified", "zoom": new, "magnification": magnification(new)}
                break
        raise gui.StudioError("Could not verify speed graph zoom")
    offset = 0
    if zoom and action != "reset":
        if scale != 1:
            raise gui.StudioError("Edit zoomed speed curves at 100% Windows scaling")
        first = seconds if index is None else points[index]["t"]
        centered = centered_offset(zoom, duration, first)
        if action == "move" and not 0 <= seconds*256*factor/duration-centered <= 256:
            raise ValueError("Zoom out to fit both the original and requested point")
        # A manually selected handle may already show Custom over the saved preset.
        if index is not None:
            current = point(origin, scale, duration, first, points[index]["rate"], factor, centered)
            image = st.shot()
            bar = thumb(image, origin, zoom)
            if (abs(bar[0]-4-centered*248/(256*factor)) <= 1
                    and selected_point(image, current, edge, scale)):
                offset, locked_thumb = centered, bar
        if locked_thumb is None:
            offset, locked_thumb = pan(st, origin, zoom, duration, first, guard)

    def locate(t, v):
        at = point(origin, scale, duration, t, v, factor, offset)
        if not origin[0] <= at[0] <= origin[0]+round(256*scale):
            raise gui.StudioError("Speed point outside the current graph")
        return at

    selected = None
    if index is not None:
        p = points[index]
        selected = locate(p["t"], p["rate"])
    guard(selected)
    if action == "reset" and default_points(preset, points, points[-1]["t"]):
        return {**result, "status": "unchanged"}
    backup = str(draft.backup(pid))
    guard(selected)
    if zoom and selected is not None:
        # Studio seeks and recenters when a point is selected. Dragging before
        # the viewport settles can change its source time even on a vertical move.
        if not visible_handle(st.shot(), selected, edge):
            raise gui.StudioError("Cannot verify the speed handle in the zoomed graph")
        # The last handle straddles the right border. Click one pixel inside.
        st.click(selected[0] - int(index == len(points)-1), selected[1])
        time.sleep(.75)
        offset = centered_offset(zoom, duration, p["t"])
        selected = locate(p["t"], p["rate"])
        image = st.shot()
        locked_thumb = thumb(image, origin, zoom)
        if (abs(locked_thumb[0]-4-offset*248/(256*factor)) > 1
                or not selected_point(image, selected, edge, scale)):
            raise gui.StudioError("Cannot verify the selected point after graph scrolling")
        guard(selected)
    if action == "move":
        start = selected
        end = locate(seconds, rate)
        if start == end:
            return {**result, "status": "unchanged"}
        if zoom and not selected_point(st.shot(), start, edge, scale):
            raise gui.StudioError(ui.STALE)
        if edge:
            start = (start[0]+(1 if index == 0 else -1), start[1])
            end = (start[0], end[1])
        ui._drag(st, st.hwnd, start, end)
    elif action == "reset":
        st.click(*ui.center(buttons["reset"]["box"]))
    else:
        add = action == "add"
        at = locate(seconds, 1) if add else selected
        for attempt in range(3):
            if attempt:
                guard(selected)
            if cursor(st, origin, scale, at):
                break
            st.click(*at)
            time.sleep(.45)
        guard(selected)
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
        if confirmed(action, points, saved["curve_speeds"], index, seconds, rate, scale, active, factor):
            target.player.check()
            if not ui.preset_active(st.shot(), ui._preset_point(labels, active, st.s), st.s):
                continue
            return {**result, "status": "verified", "preset": active, "previous_preset": preset,
                    "points": saved["curve_speeds"],
                    "timeline": saved["timeline"], "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed speed graph edit. Inspect the saved points. Backup: {backup}")
