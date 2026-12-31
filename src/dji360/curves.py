"""Native Studio tone curves and color-panel navigation."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, eyedropper, gui, image_controls, studio_ui as ui, timeline

Channel = Literal["linked", "y", "r", "g", "b"]
Operation = Literal["status", "select", "pick", "add", "move", "delete", "endpoint", "enable", "disable", "reset", "reset_all"]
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


def plan(curves, action, channel, x, y, index, expected_frame=None):
    if channel not in ("linked", *CHANNELS):
        raise ValueError("Unknown curve channel")
    targets = CHANNELS if channel == "linked" else channel
    desired = dict(curves)
    if action not in ("add", "move", "pick", "endpoint") and (x is not None or y is not None):
        raise ValueError("Unexpected curve coordinates")
    if index is not None and (type(index) is not int or action not in ("select", "move", "delete", "endpoint")):
        raise ValueError("Unexpected curve point index")
    if action != "pick" and expected_frame is not None:
        raise ValueError("Only pick accepts expected_frame")
    if action == "status":
        return desired
    if action in ("enable", "disable"):
        desired["enabled"] = action == "enable"
        return desired
    if not curves["enabled"]:
        raise ValueError("Enable Curves first")
    if action in ("reset", "reset_all"):
        if action == "reset" and channel == "linked":
            raise ValueError("Select an individual channel or use reset_all")
        for c in CHANNELS if action == "reset_all" else targets:
            desired[c] = IDENTITY
        return desired
    if action == "select" and index is None:
        return desired
    points = curves[targets[0]]
    if (len(points) < 2 or any(len(p) != 2 or any(type(n) not in (int, float) or not 0 <= n <= 1
                                                for n in p) for p in points)
            or any(p[0] >= q[0] for p, q in zip(points, points[1:]))):
        raise ValueError("Check the saved curve points before editing the graph")
    if any(curves[c] != points for c in targets):
        raise ValueError("Edit different curves individually before using linked mode")
    if action in ("select", "move", "delete", "endpoint"):
        if index is None or not 0 <= index < len(points):
            raise ValueError("Use a zero-based point index from the current curve")
        if action == "select":
            return desired
        if (index in (0, len(points)-1)) != (action == "endpoint"):
            raise ValueError("Use endpoint for the first or last point and move or delete for interior points")
    if action == "delete":
        for c in targets:
            desired[c] = points[:index]+points[index+1:]
        return desired
    if action not in ("pick", "add", "move", "endpoint"):
        raise ValueError("Unknown curve command")
    if any(type(n) not in (int, float) or not 0 <= n <= 1 for n in (x, y)):
        raise ValueError("Use normalized coordinates from 0 through 1")
    if action == "pick":
        if type(expected_frame) is not int or expected_frame < 0:
            raise ValueError("Pick requires the paused expected_frame")
        return None  # Only Studio knows the sampled input.
    if action == "endpoint":
        edge = 0 if index == 0 else 1
        if x != edge and y != edge:
            raise ValueError("Keep the black point on the left or bottom and the white point on the right or top")
    if action == "add":
        if not points[0][0]+.04 <= x <= points[-1][0]-.04 or any(abs(px-x) < .04 for px, _ in points):
            raise ValueError("Add requires a clear location between the endpoints")
    else:
        if ((index and x < points[index-1][0]+.03)
                or (index+1 < len(points) and x > points[index+1][0]-.03)):
            raise ValueError("Do not cross neighboring points")
        points = points[:index]+points[index+1:]
    for c in targets:
        desired[c] = sorted(points+[[x, y]])
    return desired


def close_to(actual, target):
    return actual["enabled"] == target["enabled"] and all(
        len(actual[c]) == len(target[c]) and all(abs(u-v) < .006 for p, q in zip(actual[c], target[c])
                                                 for u, v in zip(p, q)) for c in CHANNELS)


def picked(previous, current, handles):
    """Match one new interior knot on the original cubic. Never infer GPU color from a screenshot."""
    if len(current) == len(previous)+1:
        for i in range(1, len(current)-1):
            x, y = current[i]
            if (current[:i]+current[i+1:] == previous and previous[i-1][0] < x < previous[i][0]
                    and 0 <= y <= 1 and abs(sample(handles, x)-y) < .006):
                return i
    return None


def verified(doc, saved, clip_id, before, actual, target, action, channel):
    targets = CHANNELS if channel == "linked" or action == "reset_all" else channel
    if action in ("enable", "disable"):
        targets = ""
    if action == "pick":
        key = targets[0]
        if picked(before[key], actual[key], knots(doc, clip_id, key)) is None:
            return False
        target = {**before, **{c: actual[key] for c in targets}}
    if not close_to(actual, target):
        return False
    for c in CHANNELS:
        if c in targets:
            if channel == "linked" and actual[c] != actual["y"]:
                return False
            if action in ("add", "move", "endpoint"):
                # Allow pixel rounding only on the requested point.
                if any(p != q and q in before[c] for p, q in zip(actual[c], target[c])):
                    return False
            elif actual[c] != target[c]:
                return False
        else:
            old = knots(doc, clip_id, c)
            if actual[c] != before[c] or old and old != knots(saved, clip_id, c):
                return False
    return True


def pixel(a, b, scale, u, v):
    # The right edge is exclusive. A click at exactly 256 misses the white point.
    return a+min(round(256*scale)-1, round(256*scale*u)), b+round((28+194.5*(1-v))*scale)


def check_point(image, a, b, points, index):
    """Refuse clicks on a missing point or overlapping controls."""
    x, y = pixel(a, b, 1, *points[index])
    for i, point in enumerate(points):
        u, v = pixel(a, b, 1, *point)
        if i != index and (x-u)**2+(y-v)**2 < 7**2:
            raise gui.StudioError("Curve points are too close to target individually")
    if not any(max(image.getpixel((x+i, y+j))[:3]) > 145
               for i in range(-3, 4) for j in range(-3, 4)):
        raise gui.StudioError("Cannot locate the saved point in the Curves graph")


def selected_index(image, a, b, points):
    """Look for the thin selection ring around exactly one filled control, including clipped edges."""
    matches = []
    for index, (u, v) in enumerate(points):
        x, y = pixel(a, b, 1, u, v)
        if u == 1:
            x += 1
        counts = [0, 0]
        lit = [0, 0]
        for j in range(-9, 9):
            for i in range(-9, 9):
                if not (a <= x+i < a+256 and b+28 <= y+j < b+223):
                    continue
                r2 = (i+.5)**2+(j+.5)**2
                if 16 < r2 < 32 or r2 > 81:
                    continue
                ring = int(r2 >= 32)
                counts[ring] += 1
                lit[ring] += max(image.getpixel((x+i, y+j))[:3]) > 145
        if all(counts) and lit[0] >= counts[0]*.55 and .18*counts[1] <= lit[1] <= .52*counts[1]:
            matches.append(index)
    return matches[0] if len(matches) == 1 else None


def change(st, pid, clip_id, action, channel, x, y, index, expected_frame=None, preview=False):
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    edit = image_controls.PictureEdit(st, player, old, idx, "curves")
    before = clips[idx]["curves"]
    target = plan(before, action, channel, x, y, index, expected_frame)
    scale = player.scale
    if action == "pick":
        start, stop = (round(t*player.fps) for t in clips[idx]["timeline"])
        if scale != 1 or expected_frame != edit.frame or not start <= edit.frame < stop:
            raise gui.StudioError("Confirm the paused frame on the selected shot at 100% Windows scaling")
    if (action == "endpoint" or action == "select" and index is not None) and scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for endpoint edits and point selection")
    tab(st, pid, "curves")
    check, buttons = controls(st)
    if before["enabled"] != check["checked"] or not check["enabled"]:
        raise gui.StudioError("Saved curves and visible switch disagree")
    a = check["box"][0]
    b = ui.center(buttons["y"]["box"])[1]
    picker = a+140, b
    key = "y" if channel == "linked" else channel
    if action in ("pick", "delete", "endpoint", "move", "add") or index is not None:
        right, bottom = st.rel(st.by_id("playerOverlay"))[2:]
        if (b+round(224*scale) > bottom+round(58*scale) or abs(a-right-21*scale) > 2
                or any(abs(ui.center(buttons[c]["box"])[0]-a-(34+24*i)*scale) > 2
                       or ui.center(buttons[c]["box"])[1] != b for i, c in enumerate(CHANNELS))):
            raise gui.StudioError("Show the full Curves graph before editing a point")
    if edit.check() != old:
        raise gui.StudioError(ui.STALE)
    active = selected(st, buttons, scale) if before["enabled"] else None
    info = {"clip_id": clip_id, "curves": before, "channel": active, "frame": edit.frame}
    if action == "status" or preview:
        if active and scale == 1:
            points = before["y" if active == "linked" else active]
            if active != "linked" or all(before[c] == points for c in CHANNELS):
                info["selected_index"] = selected_index(st.shot(), a, b, points)
            info["eyedropper_active"] = eyedropper.dropper(st.shot(), picker)
        if preview:
            return dict(info, status="preview", action=action, requested_channel=channel, target=target,
                        index=index, player_point=[x, y] if action == "pick" else None)
        return dict(info, status="verified")
    if action not in ("enable", "disable", "reset_all"):
        select(st, player, buttons, channel)
        info["channel"] = active = channel
    doc = draft.load(pid)[1]

    def guard():
        if (edit.check() != old or controls(st) != (check, buttons)
                or active and selected(st, buttons, scale) != active or draft.load(pid)[1] != doc):
            raise gui.StudioError(ui.STALE)

    if target != before or index is not None:
        backup = str(draft.backup(pid))
    guard()
    if index is not None and scale == 1:
        check_point(st.shot(), a, b, before[key], index)
    if action == "select" and index is not None:
        if selected_index(st.shot(), a, b, before[key]) != index:
            st.click(*pixel(a, b, scale, *before[key][index]))
            time.sleep(.45)
            guard()
            if selected_index(st.shot(), a, b, before[key]) != index:
                raise gui.StudioError("Cannot confirm the selected curve point")
        return dict(info, status="verified", selected_index=index)
    if target == before:
        return dict(info, status="verified" if action == "select" else "unchanged")
    if action == "pick":
        eyedropper.pick(st, guard, picker, x, y, hover=.04)
    elif action in ("enable", "disable"):
        st.click(a+round(7*scale), ui.center(check["box"])[1])
    elif action in ("reset", "reset_all"):
        point = ((a+round(138*scale), ui.center(check["box"])[1]) if action == "reset_all"
                 else (a+round(245*scale), b))
        for _ in range(3):
            if edit.check() != old:
                break
            guard()
            st._send(st.hwnd, *point, hover=.03)
            time.sleep(.65)
    else:
        start = before[key][index] if index is not None else [x, sample(knots(doc, clip_id, key), x)]
        origin = pixel(a, b, scale, *start)
        if action == "delete":
            st.right_click(*origin)
        else:
            end = pixel(a, b, scale, x, y)
            if action == "endpoint":
                end = origin[0]+round((x-start[0])*256), origin[1]+round((start[1]-y)*194.5)
            if origin == end:
                st.click(*origin)
            else:
                ui._drag(st, st.hwnd, origin, end)
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            saved = draft.load(pid)[1]
            new = edit.read(saved)
        except (ValueError, OSError):
            continue
        if new == old:
            continue
        rows = timeline.layer_video(new)
        if len(rows) != len(clips):
            break
        actual = rows[idx]["curves"]
        if not verified(doc, saved, clip_id, before, actual, target, action, channel):
            break
        clips[idx]["curves"] = actual
        if new != old or edit.check() != new:
            break
        if action == "pick":
            if eyedropper.dropper(st.shot(), picker):
                break
            info["picked_index"] = picked(before[key], actual[key], knots(doc, clip_id, key))
        return dict(info, status="verified", curves=actual, backup=backup,
                    channel=selected(st, buttons, scale) if actual["enabled"] else None)
    raise gui.StudioError(f"Unconfirmed curve change. Read the actual points before retrying. Backup: {backup}")
