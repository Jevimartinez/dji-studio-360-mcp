"""Operate the native General dashboard without importing external activity data."""
from __future__ import annotations

import json
import time
from copy import deepcopy
from typing import Literal, get_args

from . import draft, effects, filters, framing, gui, labels, studio_ui as ui, timeline
from .playback import Player

Action = Literal["status", "add", "enable", "disable", "show", "hide", "reset"]
Metric = Literal["date", "timer", "altitude", "altimeter", "power", "torque", "speed", "location",
                 "totalMileage", "slope", "pace", "gForce", "tiltAngle", "waterDepth", "cadence", "heartRate"]
GRID = get_args(Metric)


def target(before, clip_id, action, dashboard_id, metric, download):
    idx = framing.video_index(before, clip_id, layers=True)
    active = timeline.tracks(before)[0][idx].get("dashboard")
    if action not in get_args(Action) or (action in ("show", "hide")) != (metric is not None):
        raise ValueError("Supply a metric only for show or hide")
    if metric is not None and metric not in GRID:
        raise ValueError("Unknown dashboard metric")
    if action == "add":
        if active or dashboard_id is not None:
            raise ValueError("Only add a dashboard to a shot without one")
    else:
        if not active or not active["linked"] or download:
            raise ValueError("Use an existing General dashboard without requesting a download")
        if (action != "status" or dashboard_id is not None) and dashboard_id != active["id"]:
            raise ValueError("Confirm the dashboard ID from dji_read_project")
        if not active["enabled"] and action in ("show", "hide", "reset"):
            raise ValueError("Enable the dashboard first")
    return idx, active


def metric_point(right, name, order=GRID):
    idx = order.index(name)
    return right+48+(idx%4)*66, 273+(idx//4)*70


def icon(image, point):
    x, y = point
    crop = image.crop((x-13, y-13, x+13, y+13)).convert("RGB")
    pixels = zip(*[band.tobytes() for band in crop.split()])
    if sum(r > 155 and g < 100 and b < 130 for r, g, b in pixels) >= 20:
        return "selected"
    light = crop.convert("L").getextrema()[1]
    if light >= 200:
        return "available"
    if 70 <= light <= 120:
        return "unavailable"
    raise gui.StudioError("Unexpected dashboard icon")


def switch(st):
    item = ui.inspector_switch(st, "dashboard")
    if item:
        return item["box"][0]-21, item["checked"]
    return None


def visible_badges(buttons, boxes, idx, width):
    """Follow contiguous badges up to the source name or the next shot."""
    _, top, end, bottom = boxes[idx]
    limit = boxes[idx+1][0]-22 if idx+1 < len(boxes) else width
    badges = []
    for _ in range(3):
        hits = [b for b in buttons if b[1] == top and b[3] == bottom and b[0] == end+3 and b[2] <= limit]
        if len(hits) != 1:
            break
        badges.append(hits[0])
        end = hits[0][2]
    return badges


def open_panel(st, player, before, idx):
    if switch(st):
        return
    clips = timeline.tracks(before)[0]
    boxes, selected = framing.layer_selection(st, player, before)
    if selected != [idx]:
        raise gui.StudioError(ui.STALE)

    def locate():
        # Mixed tracks expose the leading icon, not the end of the mode badge.
        # Follow the selected clip's inspector instead of guessing its badge.
        if any(c["type"] == "VideoClip" for c in clips):
            return None
        buttons = [i["box"] for i, c in ui.controls(st) if c.ClassName.startswith("IconTextButton_")
                   and i["role"] == "Button" and i["enabled"]]
        tags = [box for box in visible_badges(buttons, boxes, idx, st.shot().width)
                if any(gui.matches("dashboard general", t) for t, _ in st.ocr(box, 3))]
        if len(tags) > 1:
            raise gui.StudioError("Ambiguous General dashboard badges")
        return ui.center(tags[0]) if tags else None

    point = locate()
    filters.guard(st, player, before, idx)
    if framing.layer_selection(st, player, before) != (boxes, selected) or locate() != point:
        raise gui.StudioError(ui.STALE)
    if point is None:
        # The playhead can cross the badge. Keep it on the requested frame and use
        # the same shot's inspector tab, even when it starts outside the tab strip.
        panel = clips[idx].get("dashboard", {})
        if not panel.get("linked") or panel.get("template") != "general":
            raise gui.StudioError("Show the General dashboard badge on the selected shot")
        frame = player.frame()
        ui.inspector(st, player.pid, "dashboard")
        filters.guard(st, player, before, idx)
        if player.frame() != frame:
            raise gui.StudioError(ui.STALE)
    else:
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(.8)
    if not switch(st):
        raise gui.StudioError("Cannot verify the dashboard inspector")


def metric_name(st, image, x, y):
    names = {labels.key(name): name for name in GRID}
    names.update({"totalm": "totalMileage", "waterde": "waterDepth"})
    for scale, top, bottom in ((3, 20, 42), (4, 16, 47), (2, 16, 45)):
        words = st.ocr((x-33, y+top, x+33, y+bottom), scale, image=image)
        hits = [names[labels.key(t)] for t, _ in words if labels.key(t) in names]
        if len(hits) == 1:
            return hits[0]
    raise gui.StudioError("Cannot verify the indicator label")


def grid_state(st, image, right):
    # Studio sorts available indicators first, so positions change with the data source.
    grid = {}
    for slot in GRID:
        point = metric_point(right, slot)
        name = metric_name(st, image, *point)
        if name in grid:
            raise gui.StudioError("Duplicate dashboard indicator label")
        grid[name] = icon(image, point)
    return grid


def controls(st, active):
    state = switch(st)
    if not state or state[1] != active["enabled"]:
        raise gui.StudioError("Dashboard switch disagrees with the saved project")
    right, enabled = state
    if not enabled:
        return right, {}
    image = st.shot()
    words = st.ocr((right+14, 122, right+289, 246), 3, image=image)
    names = [b for t, b in words if labels.key(t) == "general" and abs(b[1]-131) <= 5]
    if len(names) != 1:
        raise gui.StudioError("Cannot verify the General template")
    # Qt can leave the Reset tooltip covering the top row after changing tabs.
    overlays = st.ocr((right+6, 255, right+293, 290), 3, image=image)
    if any(labels.key(t).endswith(("posicionpredeterminada", "defaultposition")) for t, _ in overlays):
        if switch(st) != state or st.dialogs() or st.overlay():
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *ui.center(names[0]), hover=.08)
        time.sleep(.65)
        image = st.shot()
    grid = grid_state(st, image, right)
    if set(active["metrics"]) != {name for name in grid if grid[name] == "selected"}:
        raise gui.StudioError("Dashboard icons differ from the saved indicators")
    return right, grid


def cached():
    path = draft.DJI_ROOT / "dashboard/resources/v2/general/en/dashboard_template.json"
    return path.is_file() and path.absolute() == path.resolve() and path.stat().st_size > 0


def tile(st, player, before):
    player.check()
    if (player.running() or filters.read(player.pid) != before or not any(
            i.get("panel") == "dashboard" and i.get("selected") and i["box"] == (398, 38, 420, 79)
            for i, _ in ui.controls(st))):
        raise gui.StudioError(ui.STALE)
    image = st.shot()
    words = st.ocr((133, 91, 319, 226), 3, image=image)
    if not (any(gui.matches("dashboard recommended", t) and abs(b[1]-99) <= 5 for t, b in words)
            and any(labels.key(t) == "general" and abs(b[1]-202) <= 5 for t, b in words)):
        raise gui.StudioError("Cannot verify the General dashboard tile")
    return effects.icon_status(image, 255, 182)


def add(st, player, before, idx, download):
    ui.panel(st, player.pid, "dashboard")
    badge = tile(st, player, before)
    if not cached():
        if not download:
            raise ValueError("This template needs a Studio download. Use download=true with permission.")
        if badge != "download":
            raise gui.StudioError("Cannot verify the dashboard download icon")
        player.check()
        st._send(st.hwnd, 255, 182, hover=.15)
        for _ in range(25):
            time.sleep(1)
            player.check()
            if cached():
                time.sleep(.8)
                break
    if not cached() or tile(st, player, before) == "download":
        raise gui.StudioError("Cannot confirm dashboard availability")
    filters.guard(st, player, before, idx)
    boxes, selected = framing.layer_selection(st, player, before)
    if selected != [idx]:
        raise gui.StudioError(ui.STALE)
    point = framing.video_drop(before, boxes[idx][:2], layers=True)
    if tile(st, player, before) == "download" or framing.layer_selection(st, player, before) != (boxes, selected):
        raise gui.StudioError(ui.STALE)
    ui._drag(st, st.hwnd, (205, 161), point)


def protected_nodes(doc, clip_id, active, action):
    """Preserve native nodes outside the requested dashboard, including exact audio values."""
    nodes = doc["data"]["nodes"]
    keep = {n["id"]: n for n in nodes}
    if len(keep) != len(nodes) or clip_id not in keep:
        raise gui.StudioError("Cannot verify unique project nodes")
    clip = keep[clip_id]
    links = clip.get("filters", [])
    refs = [row for row in links if row["k"] == "CustomRenderFilter"]
    if action == "add" and not active and not refs:
        return keep
    if not active or refs != [{"k": "CustomRenderFilter", "v": active["id"]}]:
        raise gui.StudioError("Cannot verify the dashboard reference")
    key = active["id"]
    node = keep.get(key, {})
    if (draft.dashboard_summary(node, clip_id) != active
            or any(row["v"] == key for n in nodes if n["id"] != clip_id for row in n.get("filters", []))):
        raise gui.StudioError("Cannot verify dashboard ownership")
    if action == "add":
        keep[clip_id] = dict(clip, filters=[row for row in links if row not in refs])
        del keep[key]
    else:
        editable = {"custom_data"}
        if action in ("enable", "disable"):
            editable.add("disable")
        keep[key] = {k: v for k, v in node.items() if k not in editable}
        if action not in ("import", "select", "video"):
            data = json.loads(node["custom_data"])
            keep[key]["custom_data"] = {k: data.get(k) for k in (
                "category", "fitDataPath", "offsetTime", "offsetTimeEnabled", "timeType")}
    return keep


def verified(before, after, idx, action, metric):
    expected = deepcopy(before)
    clip = timeline.tracks(expected)[0][idx]
    rows = timeline.tracks(after)
    if len(rows) != len(timeline.tracks(before)) or len(rows[0]) <= idx:
        return False
    current = rows[0][idx].get("dashboard")
    if not current or not current["linked"]:
        return False
    if action == "add":
        if not current["enabled"] or current["external_data"]:
            return False
        clip["dashboard"] = current
    else:
        active = clip["dashboard"]
        if action in ("enable", "disable"):
            active["enabled"] = action == "enable"
        else:
            wanted = set(active["metrics"])
            if action == "show":
                wanted.add(metric)
            elif action == "hide":
                wanted.discard(metric)
            if action != "reset" and set(current["metrics"]) != wanted:
                return False
            active["metrics"] = current["metrics"]
    return expected == after


def point_for(st, right, grid, action, metric):
    if action in ("enable", "disable"):
        return right+28, 104
    if action == "reset":
        buttons = [i for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"]
                   and i["box"] == (right+257, 225, right+277, 245)]
        if len(buttons) != 1:
            raise gui.StudioError("Cannot verify the dashboard reset button")
        return right+267, 235
    if grid[metric] == "unavailable":
        raise ValueError("This indicator is unavailable for the current data source")
    return metric_point(right, metric, tuple(grid))


def has_selection(st):
    overlay = st.by_id("playerOverlay")
    if not overlay.NativeWindowHandle or overlay.ProcessId != st.root().ProcessId:
        raise gui.StudioError("Cannot verify the player overlay")
    return st._capture(overlay.NativeWindowHandle).getbbox() is not None


def change(st, pid, clip_id, action="status", dashboard_id=None, metric=None, download=False):
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    layout = draft.dashboard_controls(doc, dashboard_id) if action == "reset" else None
    idx, active = target(before, clip_id, action, dashboard_id, metric, download)
    protected = protected_nodes(doc, clip_id, active, action)
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    timeline.select_layer(st, player, before, [clip_id])
    filters.guard(st, player, before, idx)
    if action == "add":
        backup = str(draft.backup(pid))
        add(st, player, before, idx, download)
    else:
        open_panel(st, player, before, idx)
        right, grid = controls(st, active)
        filters.guard(st, player, before, idx)
        if (action == "status" or (action in ("enable", "disable") and active["enabled"] == (action == "enable"))
                or (metric and (metric in active["metrics"]) == (action == "show"))):
            return {"status": "verified" if action == "status" else "unchanged",
                    "clip_id": clip_id, "dashboard": active, "indicators": grid}
        point = point_for(st, right, grid, action, metric)
        backup = str(draft.backup(pid))
        for attempt in range(3):
            filters.guard(st, player, before, idx)
            fresh_x, fresh_grid = controls(st, active)
            if (fresh_x, list(fresh_grid.items())) != (right, list(grid.items())):
                raise gui.StudioError(ui.STALE)
            if action == "reset":
                if point_for(st, right, grid, action, metric) != point:
                    raise gui.StudioError(ui.STALE)
                if draft.dashboard_controls(draft.load(pid)[1], dashboard_id) != layout:
                    if attempt:
                        break
                    raise gui.StudioError(ui.STALE)
                selected = has_selection(st)
            st._send(st.hwnd, *point, hover=.08)
            time.sleep(.8)
            if action == "reset":
                # Studio can consume the first click to clear a selection. Retry
                # only once, after it disappears and the saved controls stay put.
                if attempt or not selected or ui.identity(st) != player.state or has_selection(st):
                    break
                time.sleep(2)
                fresh = draft.load(pid)[1]
                if draft.summarize(fresh) != before or draft.dashboard_controls(fresh, dashboard_id) != layout:
                    break
                continue
            if (ui.identity(st) != player.state or filters.read(pid) != before
                    or switch(st) != (right, active["enabled"])
                    or (metric and icon(st.shot(), point) != grid[metric])):
                break
    deadline = time.monotonic()+26
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before and (layout is None or draft.dashboard_controls(saved, dashboard_id) == layout):
            continue
        if not verified(before, after, idx, action, metric):
            break
        if ui.identity(st) != player.state:
            continue
        current = timeline.tracks(after)[0][idx]["dashboard"]
        if protected_nodes(saved, clip_id, current, action) != protected:
            break
        try:
            _, grid = controls(st, current)
        except gui.StudioError:
            continue
        filters.guard(st, player, after, idx)
        return {"status": "verified", "clip_id": clip_id, "backup": backup,
                "dashboard": current, "indicators": grid}
    raise gui.StudioError(f"Unconfirmed dashboard change. Inspect the shot before retrying. Backup: {backup}")
