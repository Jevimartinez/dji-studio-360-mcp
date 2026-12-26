"""Position, hide and switch units on Studio's native General dashboard overlay."""
from __future__ import annotations

import hashlib
import json
import math
import time
from copy import deepcopy
from typing import Literal

from . import dashboard, dashboard_source, draft, filters, framing, gui, player_drag, studio_ui as ui, timeline

Action = Literal["status", "move", "next_unit", "hide"]
WIDTH, HEIGHT = 1920, 1080


def read(doc, clip_id, active):
    nodes = [n for n in doc["data"]["nodes"] if n.get("id") == active["id"]]
    if len(nodes) != 1 or draft.dashboard_summary(nodes[0], clip_id) != active:
        raise gui.StudioError("Cannot identify the active dashboard")
    return json.loads(nodes[0]["custom_data"])


def name(item):
    return "totalMileage" if item["type"] == "totalmMileage" else item["type"]


def timer_geometry(item):
    """General anchors this fixed-size timer at the top center until its first edit."""
    return (item.get("type") == "timer" and (item.get("xAlignment"), item.get("yAlignment")) == (1, 0)
            and (item.get("xRatio"), item.get("yRatio")) == (0, .044)
            and (item.get("width"), item.get("height")) == (426, 132))


def centered_timer(item):
    return (timer_geometry(item) and "graphicRatio" not in item
            and (item.get("x"), item.get("y")) == (0, 0))


def layout(data):
    result = {}
    for item in data["stickers"]:
        metric = name(item)
        if centered_timer(item):
            item = dict(item, x=(WIDTH-item["width"])/2, y=HEIGHT*item["yRatio"], graphicRatio=0)
        alignment = item.get("xAlignment"), item.get("yAlignment")
        values = [item.get(k) for k in ("x", "y", "width", "height")]
        if (metric not in dashboard.GRID or metric in result
                or not all(type(v) in (float, int) and 0 <= v <= WIDTH for v in values)
                or (alignment not in ((0, 0), (2, 2)) and not timer_geometry(item))
                or item.get("graphicRatio") not in (0, 1)):
            raise gui.StudioError("Unrecognized dashboard geometry")
        x, y, w, h = values
        units, index = item.get("units"), item.get("unitOption")
        if (not w or not h or x+w > WIDTH or y+h > HEIGHT or not isinstance(units, list)
                or type(index) is not int or not 0 <= index < len(units)):
            raise gui.StudioError("Unsupported dashboard bounds or unit selection")
        # Never pass free-form activity strings through the tool.
        known = ("m", "ft", "km", "mi", "km/h", "mph", "m/s", "°C", "°F", "W", "bpm", "rpm",
                 "M", "FT", "MILE", "KM/H", "MPH", "°")
        result[metric] = dict(x=x, y=y, width=w, height=h, unit_index=index,
                              template_width=item["graphicRatio"] == 0,
                              unit_count=len(units), unit=units[index] if units[index] in known else None)
    return result


def geometry(box, render):
    l, t, r, b = render
    w, h = r-l, b-t
    if (not (box[0] <= l < r <= box[2] and box[1] <= t < b <= box[3])
            or w < 640 or abs(w-16*h/9) > 2):
        raise gui.StudioError("Use a visible 16:9 player at least 640 pixels wide")
    return l-box[0], t-box[1], w, h


def rect(item, view):
    l, t, w, h = view
    x, y = item["x"], item["y"]
    return (l+round(x*w/WIDTH), t+round(y*h/HEIGHT),
            l+round((x+item["width"])*w/WIDTH), t+round((y+item["height"])*h/HEIGHT))


def start_point(item, box):
    x, y = ui.center(box)
    # Reset stores the template width until Studio measures the rendered text.
    return (min(x, box[0]+28) if item["template_width"] else x), y


def measured(image, box):
    """Measure the live border. After unit changes Studio saves the previous label width."""
    l, t, r, b = box
    y = (t+b)//2
    line = image.crop((l, y, min(image.width, r+(r-l)//2+3), y+1)).convert("L")
    edges = [l+i for i, pixel in enumerate(line.tobytes()) if i >= 50 and pixel >= 115]
    if not edges or edges[-1]-edges[0] > 2:
        raise gui.StudioError("Cannot measure the indicator selection")
    return l, t, edges[-1], b


def materialized(old, new, unit_change):
    """Studio measures all text runs on the first edit after a template reset."""
    if centered_timer(old):
        old.update(x=(WIDTH-old["width"])/2, y=HEIGHT*old["yRatio"], graphicRatio=0)
    if old.get("graphicRatio") != 0 or new.get("graphicRatio") != 1:
        return
    if not (0 < new["width"] <= old["width"]):
        return
    old.update(graphicRatio=1, width=new["width"])
    if "shouldNoEdge" not in old and new.get("shouldNoEdge") is None:
        old["shouldNoEdge"] = None
    if not unit_change:
        text_layout(old, new, template=True)


def text_layout(old, new, template=False):
    """The first drag after switching units can reflow the text inside a fixed-size gauge."""
    for a, b in zip(old["items"], new["items"]):
        if not isinstance(a, dict) or not isinstance(b, dict):
            continue
        if template:
            for key in ("isUnitEnabled", "maxLength", "fontOpacity", "alignmentTarget",
                        "alignment", "alignmentMargin"):
                if a.get(key) is None and b.get(key) is None:
                    if key in b:
                        a[key] = None
                    else:
                        a.pop(key, None)
        for key in ("x", "width"):
            if key in b and type(b[key]) in (int, float) and abs(b[key]) <= WIDTH:
                a[key] = b[key]


def plan(items, view, action, metric, x, y):
    if metric not in items:
        raise ValueError("Choose a visible dashboard indicator")
    item = items[metric]
    box = rect(item, view)
    start = start_point(item, box)
    if box[2]-box[0] < 52 or box[3]-box[1] < 32:
        raise ValueError("Enlarge the player to separate the indicator controls")
    for other, entry in items.items():
        if other != metric:
            l, t, r, b = rect(entry, view)
            if l-22 <= start[0] <= r+22 and t-22 <= start[1] <= b+2:
                raise ValueError("Move the overlapping indicator away from this selection first")
    if action == "hide":
        if len(items) < 2:
            raise ValueError("Keep one indicator visible or disable the dashboard instead")
        return {"visible": False}, (box[2], box[1])
    if action == "next_unit":
        if item["unit_count"] not in (2, 3) or box[0] < 20 or box[1] < 20:
            raise ValueError("Choose a visible switch with two or three units")
        return {"unit_index": (item["unit_index"]+1) % item["unit_count"]}, box[:2]
    dx = round((x-item["x"])*view[2]/WIDTH)
    # The timer uses the horizontal scale for both axes even when the
    # displayed height has been rounded to an integer number of pixels.
    scale_y = WIDTH/view[2] if metric == "timer" else HEIGHT/view[3]
    dy = round((y-item["y"])/scale_y)
    target = dict(item, x=item["x"]+dx*WIDTH/view[2], y=item["y"]+dy*scale_y)
    if not (0 <= target["x"] <= WIDTH-item["width"] and 0 <= target["y"] <= HEIGHT-item["height"]):
        raise ValueError("Keep the full indicator inside the canvas")
    for other, entry in items.items():
        if (other != metric and target["x"] < entry["x"]+entry["width"]
                and entry["x"] < target["x"]+item["width"] and target["y"] < entry["y"]+entry["height"]
                and entry["y"] < target["y"]+item["height"]):
            raise ValueError("Destination overlaps another indicator")
    return {"x": target["x"], "y": target["y"]}, (start[0]+dx, start[1]+dy)


def selected(image, box, units=False):
    """Match the white border and, for a unit change, both arrows on the left."""
    l, t, r, b = box
    x, y = ui.center(box)
    gray = image.convert("L")
    for a, c in ((l, y), (r, y), (x, t), (x, b)):
        if gray.crop((a-2, c-2, a+3, c+3)).getextrema()[1] < 115:
            return False
    if not units:
        return True
    # On an 868 px player the circle is only 27 px across. Sample
    # inside its rim while still requiring both dark horizontal arrows.
    if l < 6 or t < 10 or l+6 >= gray.width or t+10 >= gray.height:
        return False
    for dx in (-6, 0, 6):
        if any(gray.getpixel((l+dx, t+dy)) < 180 for dy in (-10, 0, 10)):
            return False
        for sign in (-1, 1):
            if min(gray.getpixel((l+dx, t+dy*sign)) for dy in (3, 4, 5, 6)) > 95:
                return False
    return True


def close_icon(image, box):
    """Distinguish the diagonal cross from the unit arrows and the border."""
    _, t, r, _ = box
    if r+19 >= image.width or t < 19:
        return False
    gray = image.convert("L")
    for dx in (-6, 6):
        for dy in (-6, 6):
            if gray.crop((r+dx-1, t+dy-1, r+dx+2, t+dy+2)).getextrema()[0] > 95:
                return False
    return all(gray.getpixel((r+dx, t+dy)) > 180
               for dx, dy in ((0, 7), (0, -7), (8, 0), (-8, 0), (0, 13), (0, -13)))


def verified(before, after, idx, old, new, metric, target, measured_width=None):
    expected = deepcopy(before)
    active = timeline.tracks(expected)[0][idx]["dashboard"]
    # Studio can reorder the saved array when it raises the selected indicator.
    active["metrics"] = [name(m) for m in new["stickers"]]
    if expected != after or dict(old, stickers=[]) != dict(new, stickers=[]):
        return False
    wanted = {name(m): deepcopy(m) for m in old["stickers"]}
    actual = {name(m): m for m in new["stickers"]}
    for key in wanted.keys() & actual.keys():
        materialized(wanted[key], actual[key], key == metric and "unit_index" in target)
    if target == {"visible": False}:
        return wanted.pop(metric, None) is not None and wanted == actual and bool(actual)
    if metric not in actual:
        return False
    for k, v in target.items():
        k = "unitOption" if k == "unit_index" else k
        value = actual[metric].get(k)
        if type(value) not in (int, float) or not math.isclose(value, v, abs_tol=.001):
            return False
        wanted[metric][k] = value
    if measured_width and wanted[metric]["width"] != actual[metric]["width"]:
        pixels, player_width = measured_width
        if abs(actual[metric]["width"]*player_width/WIDTH-pixels) > 1.5:
            return False
        wanted[metric]["width"] = actual[metric]["width"]
    if "unit_index" in target:
        wanted[metric]["items"] = actual[metric].get("items")
    elif measured_width:
        text_layout(wanted[metric], actual[metric])
    return wanted == actual


def validate(action, frame, metric, x, y, revision, preview):
    if type(frame) is not int or frame < 0:
        raise ValueError("Confirm the paused timeline frame")
    if action == "status":
        if preview or any(v is not None for v in (metric, x, y, revision)):
            raise ValueError("Read status without edit arguments")
        return
    if action not in ("move", "next_unit", "hide") or metric not in dashboard.GRID or not revision:
        raise ValueError("Confirm the metric and expected_revision from status")
    if action == "move":
        if not (type(x) in (float, int) and type(y) in (float, int) and 0 <= x < WIDTH and 0 <= y < HEIGHT):
            raise ValueError("Provide x and y in 1920 by 1080 canvas coordinates")
    elif x is not None or y is not None:
        raise ValueError("Only move accepts x and y")


def change(st, pid, clip_id, dashboard_id, frame, action="status", metric=None,
           x=None, y=None, expected_revision=None, preview=False):
    validate(action, frame, metric, x, y, expected_revision, preview)
    player, before, idx, active, right = dashboard_source.prepare(st, pid, clip_id, dashboard_id)
    video = {"tracks": [{"clips": framing.video_layer(before)}]}
    if (before["ratio"] != [16, 9] or player.frame() != frame
            or timeline.clip_at(video, frame, player.fps)[0] != idx):
        raise gui.StudioError("Pause on the requested shot in a 16:9 project")
    overlay = st.by_id("playerOverlay")
    hwnd = overlay.NativeWindowHandle
    box, render = st.rel(overlay), st.player()[0]
    view = geometry(box, render)
    original = draft.load(pid)[1]
    old = read(original, clip_id, active)
    protected = dashboard.protected_nodes(original, clip_id, active, action)

    def report(data):
        items = layout(data)
        revision = hashlib.sha256(json.dumps([pid, clip_id, dashboard_id, frame, view, data],
                                              sort_keys=True, allow_nan=False).encode()).hexdigest()
        return dict(clip_id=clip_id, dashboard_id=dashboard_id, frame=frame, revision=revision,
                    canvas=[WIDTH, HEIGHT], indicators=items)

    def guard(summary, selected_dashboard, data):
        filters.guard(st, player, summary, idx)
        if (not hwnd or st.by_id("playerOverlay").NativeWindowHandle != hwnd
                or overlay.ProcessId != st.root().ProcessId or st.rel(overlay) != box
                or st.player()[0] != render or player.frame() != frame or st.overlay() or st.dialogs()
                or dashboard.switch(st) != (right, True)
                or read(draft.load(pid)[1], clip_id, selected_dashboard) != data):
            raise gui.StudioError(ui.STALE)

    result = report(old)
    guard(before, active, old)
    if action == "status":
        return dict(result, status="verified")
    if expected_revision != result["revision"]:
        raise gui.StudioError("Dashboard or viewer changed. Read layout again")
    items = result["indicators"]
    target, end = plan(items, view, action, metric, x, y)
    bounds = rect(items[metric], view)
    start = start_point(items[metric], bounds)
    if preview or (action == "move" and start == end):
        return dict(result, status="preview" if preview else "unchanged", metric=metric, target=target)
    backup = str(draft.backup(pid))
    guard(before, active, old)
    # A click selects the indicator. A drag on an unselected item may do nothing.
    st._send(hwnd, box[0]+start[0], box[1]+start[1])
    time.sleep(.5)
    guard(before, active, old)
    image = st._capture(hwnd)
    variable = items[metric]["unit_count"] > 1
    if items[metric]["template_width"] or variable:
        bounds = measured(image, bounds)
        if action == "move" and variable:
            # Reject a collision revealed by the live width, even after a successful preview.
            live = deepcopy(items)
            live[metric]["width"] = (bounds[2]-bounds[0])*WIDTH/view[2]
            plan(live, view, action, metric, x, y)
        if action == "hide":
            end = bounds[2], bounds[1]
    if not (bounds[0]+20 <= start[0] <= bounds[2]-20):
        raise gui.StudioError("Cannot verify the indicator interior")
    if action == "hide" and not close_icon(image, bounds):
        raise gui.StudioError("Cannot verify the indicator close button")
    if not selected(image, bounds, action == "next_unit"):
        raise gui.StudioError("Cannot verify the selected indicator or its unit switch")
    if action == "move":
        player_drag.drag(st, overlay, start, end)
    else:
        st._send(hwnd, box[0]+end[0], box[1]+end[1])

    deadline = time.monotonic()+22
    while time.monotonic() < deadline:
        time.sleep(.5)
        doc = draft.load(pid)[1]
        after = draft.summarize(doc)
        _, current = dashboard.target(after, clip_id, "status", dashboard_id, None, False)
        new = read(doc, clip_id, current)
        if new == old and after == before:
            continue
        width = (bounds[2]-bounds[0], view[2]) if variable else None
        if (not verified(before, after, idx, old, new, metric, target, width)
                or dashboard.protected_nodes(doc, clip_id, current, action) != protected):
            break
        guard(after, current, new)
        updated = report(new)
        if action == "hide":
            dashboard.controls(st, current)
            guard(after, current, new)
        else:
            image = st._capture(hwnd)
            bounds_after = rect(updated["indicators"][metric], view)
            if variable:
                bounds_after = measured(image, bounds_after)
            if not selected(image, bounds_after, action == "next_unit"):
                continue
        return dict(updated, status="verified", metric=metric, backup=backup)
    raise gui.StudioError(f"Unconfirmed dashboard edit. Check the indicator before retrying. Backup: {backup}")
