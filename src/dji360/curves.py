"""Native Studio tone curves and color-panel navigation."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, framing, gui, image_controls, studio_ui as ui, timeline

Channel = Literal["linked", "y", "r", "g", "b"]
Operation = Literal["select", "add", "move", "enable", "disable", "reset", "reset_all"]
Tab = Literal["basic", "curves", "wheels", "hsl", "filter"]
CHANNELS = "yrgb"
TABS = ("basic", "curves", "wheels", "hsl", "filter")
IDENTITY = [[0, 0], [1, 1]]


def tab(st, pid, section):
    ui.inspector(st, pid, "adjust")
    state = ui.editor(st, pid)
    x, _, right, top = ui._header(st)
    scale = st.s/.4
    if not 285*scale <= right-x <= 308*scale:
        raise gui.StudioError("Unexpected width of the color inspector")
    width = (right-x-40*scale)/5
    a = round(x+21*scale+TABS.index(section)*width)
    y = top+round(28*scale)
    point = a+round(width/2), y
    scrolled = False
    for attempt in range(5):
        if ui.editor(st, pid) != state:
            raise gui.StudioError(ui.STALE)
        im = st.shot()
        # The selected tab has a lighter background. Sample inside the upper margin.
        def light(i):
            return im.getpixel((round(x+21*scale+(i+.5)*width), y-round(9*scale)))[0]
        if light(TABS.index(section)) > 40 and sum(light(i) > 40 for i in range(5)) == 1:
            if section == "filter":
                return {"section": section, "status": "verified"}
            label = "basic correction" if section == "basic" else section
            if any(i["role"] == "CheckBox" and i["box"][0] > x and gui.matches(label, i.get("name", ""))
                   for i, _ in ui.controls(st)):
                return {"section": section, "status": "verified"}
            # Qt can omit the Basic switch entirely after scrolling to the last row.
            if section == "basic" and not scrolled and attempt < 4:
                if ui.editor(st, pid) != state:
                    raise gui.StudioError(ui.STALE)
                st.wheel(x+round(40*scale), top+round(180*scale), 8)
                scrolled = True
                time.sleep(.65)
                continue
        if attempt != 4:
            st._send(st.hwnd, *point, hover=.03)
            time.sleep(.5)
    raise gui.StudioError("Check the Adjust tab strip and any first-use tips")


def controls(st):
    items = ui.controls(st)
    checks = [i for i, _ in items if i["role"] == "CheckBox" and gui.matches("curves", i.get("name",""))]
    buttons = {i.get("name","").lower(): i for i, c in items if c.ClassName.startswith("ChannelButton_")}
    if len(checks) != 1 or sorted(buttons) != sorted(CHANNELS):
        raise gui.StudioError("Cannot identify the four curve channels")
    return checks[0], buttons


def selected(st, buttons, scale):
    im = st.shot()
    active = []
    for name in CHANNELS:
        x, y = ui.center(buttons[name]["box"])
        # Reset tooltips can cover the upper half of the channel buttons.
        d = round(5*scale)
        if max(im.getpixel((x+d, y+d))) > 180:
            active.append(name)
    if len(active) == 1:
        return active[0]
    if len(active) == 4:
        return "linked"
    raise gui.StudioError("Cannot confirm whether the channels are linked")


def select(st, player, buttons, channel):
    for _ in range(3):
        if selected(st, buttons, player.scale) == channel:
            return
        player.check()
        if channel == "linked":
            x, y = ui.center(buttons["y"]["box"])
            st.click(x-round(22*player.scale), y)
        else:
            st.click(*ui.center(buttons[channel]["box"]))
        time.sleep(.45)
    raise gui.StudioError("Studio did not select the requested channel")


def sample(knots, x):
    """Locate a point on Studio's cubic segment using its relative control handles."""
    if not knots:
        return x
    for a, b in zip(knots, knots[1:]):
        if not a[0][0] <= x <= b[0][0]:
            continue

        def axis(t, i):
            q = 1-t
            return (q**3*a[0][i] + 3*q*q*t*(a[0][i]+a[2][i])
                    + 3*q*t*t*(b[0][i]+b[1][i]) + t**3*b[0][i])

        lo, hi = 0., 1.
        for _ in range(24):
            mid = (lo+hi)/2
            if axis(mid, 0) < x:
                lo = mid
            else:
                hi = mid
        return min(1., max(0., axis((lo+hi)/2, 1)))
    raise ValueError("Input is outside the visible curve")


def knots(doc, clip_id, channel):
    by = {n["id"]: n for n in doc["data"]["nodes"]}
    ref = next((f["v"] for f in by[clip_id]["filters"] if f["k"] == "CurveColorFilter"), None)
    return by.get(ref, {}).get("knots_"+channel, [])


def plan(curves, action, channel, x, y, index):
    targets = CHANNELS if channel == "linked" else channel
    desired = dict(curves)
    if action not in ("add", "move") and (x is not None or y is not None or index is not None):
        raise ValueError("Only add and move accept coordinates")
    if action in ("enable", "disable"):
        desired["enabled"] = action == "enable"
    elif not curves["enabled"]:
        raise ValueError("Enable Curves first")
    elif action in ("reset", "reset_all"):
        if action == "reset" and channel == "linked":
            raise ValueError("Select an individual channel or use reset_all")
        for c in CHANNELS if action == "reset_all" else targets:
            desired[c] = IDENTITY
    elif action in ("add", "move"):
        if x is None or y is None or not (.03 <= x <= .97 and 0 <= y <= 1):
            raise ValueError("Use x from 0.03 through 0.97 and y from 0 through 1")
        points = curves[targets[0]]
        if any(curves[c] != points for c in targets):
            raise ValueError("Edit different curves individually before using linked mode")
        if action == "move":
            if index is None or not 0 < index < len(points)-1:
                raise ValueError("Move requires the index of an interior point")
            if not points[index-1][0]+.03 <= x <= points[index+1][0]-.03:
                raise ValueError("Do not cross neighboring points")
            points = points[:index]+points[index+1:]
        elif index is not None or any(abs(px-x) < .04 for px, _ in points):
            raise ValueError("Add requires a clear location and no index")
        for c in targets:
            desired[c] = sorted(points+[[x, y]])
    elif action != "select":
        raise ValueError("Unknown curve command")
    return desired


def close_to(actual, target):
    return actual["enabled"] == target["enabled"] and all(
        len(actual[c]) == len(target[c]) and all(abs(u-v) < .006 for p, q in zip(actual[c], target[c])
                                                 for u, v in zip(p, q)) for c in CHANNELS)


def change(st, pid, clip_id, action, channel, x, y, index):
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    before = clips[idx]["curves"]
    target = plan(before, action, channel, x, y, index)
    tab(st, pid, "curves")
    check, buttons = controls(st)
    if before["enabled"] != check["checked"]:
        raise gui.StudioError("Saved curves and visible switch disagree")
    scale = player.scale
    if action not in ("enable", "disable", "reset_all"):
        select(st, player, buttons, channel)
    if target == before:
        return {"status": "unchanged", "curves": before, "channel": selected(st, buttons, scale)
                if before["enabled"] else None}
    backup = str(draft.backup(pid))
    player.check()
    doc = draft.load(pid)[1]
    if (draft.summarize(doc) != old or framing.selection(st, clips, scale, allow_flat=True)[1] != [idx]
            or player.running() or controls(st) != (check, buttons)):
        raise gui.StudioError(ui.STALE)
    a = check["box"][0]
    b = ui.center(buttons["y"]["box"])[1]
    if action in ("enable", "disable"):
        st.click(a+round(7*scale), ui.center(check["box"])[1])
    elif action in ("reset", "reset_all"):
        if action == "reset_all":
            point = a+round(138*scale), ui.center(check["box"])[1]
        else:
            point = a+round(245*scale), b
        for _ in range(3):
            player.check()
            if draft.summarize(draft.load(pid)[1]) != old:
                break
            st._send(st.hwnd, *point, hover=.03)
            time.sleep(.65)
    else:
        def pixel(u, v):
            return a+round(256*scale*u), b+round((28+194.5*(1-v))*scale)

        key = "y" if channel == "linked" else channel
        start = (before[key][index] if action == "move" else [x, sample(knots(doc, clip_id, key), x)])
        if selected(st, buttons, scale) != channel:
            raise gui.StudioError(ui.STALE)
        if pixel(*start) == pixel(x, y):
            st.click(*pixel(*start))
        else:
            ui._drag(st, st.hwnd, pixel(*start), pixel(x, y))
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            new = draft.summarize(draft.load(pid)[1])
        except (ValueError, OSError):
            continue
        if new == old:
            continue
        rows = timeline.tracks(new)
        if len(rows) != 1 or len(rows[0]) != len(clips):
            break
        actual = rows[0][idx]["curves"]
        if not close_to(actual, target):
            break
        clips[idx]["curves"] = actual
        if new == old:
            player.check()
            return {"status": "verified", "clip_id": clip_id, "curves": actual, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed curve change. Read the actual points before retrying. Backup: {backup}")
