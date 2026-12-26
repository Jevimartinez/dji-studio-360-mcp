"""Color grading wheels on a selected Studio clip."""
from __future__ import annotations

import math
import time
from typing import Literal

from . import curves, draft, gui, image_controls, studio_ui as ui, timeline

Mode = Literal["primary", "log"]
Wheel = Literal["lift", "gamma", "gain", "offset", "shadow", "midtone", "highlights"]
Command = Literal["status", "saturation", "luminance", "tint", "primary", "log", "set", "reset", "enable", "disable", "reset_all"]


def panel(st):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [i for i, _ in ui.controls(st) if i["box"][0] > right and top <= i["box"][1] < bottom]
    checks = [i for i in items if i["role"] == "CheckBox" and gui.matches("wheels", i.get("name", ""))]
    combos = [i for i in items if i["role"] == "ComboBox"]
    if len(checks) != 1 or len(combos) != 1 or not checks[0]["enabled"]:
        raise gui.StudioError("Cannot identify the color wheel layout")
    return checks[0], combos[0]


def target(before, command, wheel, values, names=draft.WHEELS):
    expected = {**before}
    if (wheel is not None and wheel not in names) or (command in ("set", "reset")) != (wheel is not None):
        raise ValueError("Name a wheel only when setting or resetting it")
    if command != "set" and values is not None:
        raise ValueError("Only set accepts values")
    if command in ("enable", "disable"):
        expected["enabled"] = command == "enable"
    elif not before["enabled"]:
        raise ValueError("Enable color grading before editing")
    elif command == "set":
        if not values or set(values) - set("rgb") or any(
                type(v) not in (int, float) or not math.isfinite(v) or not -1 <= v <= 1
                or round(v, 2) != v for v in values.values()):
            raise ValueError("Supply r, g or b from -1 to 1 with at most two decimal places")
        expected[wheel] = {**before[wheel], **values}
    elif command == "reset":
        expected[wheel] = draft.wheel_values({}, names)[wheel]
    elif command == "reset_all":
        expected = draft.wheel_values({}, names)
    else:
        raise ValueError("Unknown color wheel action")
    return expected


def gesture(command, wheel, values, names=draft.WHEELS):
    if wheel not in names or not values:
        raise ValueError("Provide a wheel and nonzero drag distances")
    keys = {"x", "y"} if command == "tint" else {"up"}
    if (set(values) - keys or not any(values.values()) or any(
            type(v) not in (int, float) or not math.isfinite(v) or int(v) != v
            or abs(v) > (30 if command == "tint" else 80) for v in values.values())):
        raise ValueError("Use whole pixel distances, x/y up to 30 for tint or up to 80 for an arc")
    if command == "tint":
        return 58, int(values.get("x", 0)), int(values.get("y", 0))
    return (11 if command == "saturation" else 105), 0, -int(values["up"])


def tint_handle(image, center, scale):
    """Find the small neutral or white handle inside the colored rim."""
    cx, cy = center
    radius = round(43*scale)
    if radius < 1 or cx-radius < 0 or cy-radius < 0 or cx+radius >= image.width or cy+radius >= image.height:
        raise gui.StudioError("Fit the entire color wheel in the inspector")
    pixels = image.crop((cx-radius, cy-radius, cx+radius+1, cy+radius+1)).convert("RGB").load()
    points = [(x, y) for y in range(-radius, radius+1) for x in range(-radius, radius+1)
              if x*x+y*y <= radius*radius and min(pixels[x+radius, y+radius]) >= 130]
    if not 14*scale**2 <= len(points) <= 38*scale**2:
        raise gui.StudioError("Cannot identify a unique color wheel handle")
    xs, ys = zip(*points)
    if not all(3*scale <= max(axis)-min(axis) <= 7*scale for axis in (xs, ys)):
        raise gui.StudioError("Unexpected color wheel handle shape")
    return cx+round(sum(xs)/len(xs)), cy+round(sum(ys)/len(ys))


def moved(before, after, command, dy):
    changed = {k for k in before if before[k] != after[k]}
    if command == "tint":
        return bool(changed) and changed <= set("rgb")
    key = "s" if command == "saturation" else "y"
    return changed == {key} and (after[key]-before[key])*dy < 0


def change(st, pid, clip_id, command, wheel, values, mode=None):
    if mode not in (None, "primary", "log"):
        raise ValueError("Choose Primary or Log")
    group = command in ("enable", "disable", "reset_all")
    inspect = command in ("primary", "log", "status")
    if (inspect or group) and (mode is not None or values is not None or wheel is not None):
        raise ValueError("Use mode, wheel and values only for individual wheel edits")
    field = "log_wheels" if mode == "log" else "wheels"
    names = draft.LOG_WHEELS if mode == "log" else draft.WHEELS
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    clip = clips[idx]
    edit = image_controls.PictureEdit(st, player, old, idx, "both_wheels" if group else field)
    curves.tab(st, pid, "wheels")
    check, combo = panel(st)
    active = next((name for name in ("primary", "log") if gui.matches("grading "+name, combo.get("name", ""))), None)
    if active is None:
        raise gui.StudioError("Cannot identify the active grading mode")
    if not inspect and not group and active != (mode or "primary"):
        raise gui.StudioError("Select Log before editing Log wheels" if mode == "log" else
                              "Select Primary before editing Lift, Gamma, Gain or Offset")
    before = clip[field]
    if check["checked"] != before["enabled"]:
        raise gui.StudioError("Wheel toggle and draft disagree")

    def guard():
        edit.check()
        if panel(st) != (check, combo) or edit.read() != old:
            raise gui.StudioError(ui.STALE)

    if inspect:
        guard()
        if command != "status" and command != active:
            if not combo["enabled"]:
                raise ValueError("Enable color grading before selecting a mode")
            draft.backup(pid)
            image_controls.choose_menu(st, pid, combo, command, player.scale, "grading ", ("primary", "log"))
            edit.check()
            if edit.read() != old or not gui.matches("grading "+command, panel(st)[1].get("name", "")):
                raise gui.StudioError("Studio did not confirm the requested grading mode")
            active = command
        return {"status": "verified", "clip_id": clip_id, "mode": active,
                "wheels": clip["wheels"], "log_wheels": clip["log_wheels"]}
    drag = None
    if command in ("tint", "saturation", "luminance"):
        if not before["enabled"]:
            raise ValueError("Enable color grading before dragging")
        drag = gesture(command, wheel, values, names)
    goal = None if drag else target(before, command, wheel, values, names)
    changes = {field: goal}
    if group:
        changes["log_wheels"] = target(clip["log_wheels"], command, None, None, draft.LOG_WHEELS)
    result = {"clip_id": clip_id, "mode": active, **changes}
    if all(clip[key] == expected for key, expected in changes.items()):
        guard()
        return {**result, "status": "unchanged"}
    backup = str(draft.backup(pid))
    scale = player.scale
    x, y = check["box"][0], ui.center(check["box"])[1]
    if wheel:
        index = names.index(wheel)
        left = x + round(index%2*140*scale)
        row = y + round((72+index//2*172)*scale)

    def verify():
        deadline = time.monotonic()+14
        while time.monotonic() < deadline:
            time.sleep(.35)
            try:
                if edit.read() != old:
                    continue
            except (ValueError, OSError):
                continue
            edit.check()
            if panel(st)[0]["checked"] == clip[field]["enabled"] and edit.read() == old:
                return
        raise gui.StudioError(f"Unconfirmed color wheel change. Check partial edits. Backup: {backup}")

    if drag:
        px, dx, dy = drag
        start = left + round(px*scale), row + round(62*scale)
        guard()
        if command == "tint":
            start = tint_handle(st.shot(), start, scale)
        end = start[0]+round(dx*scale), start[1]+round(dy*scale)
        ui._drag(st, st.hwnd, start, end)
        time.sleep(.45)
        if not st.overlay():
            # Leave the arc so Studio closes its floating level popup.
            for pos in (px, 58, 134-index%2*140):
                away = left+round(pos*scale), start[1]
                if st.overlay() or not gui._user32.PostMessageW(st.hwnd, 0x200, 0, (away[1]<<16) | away[0]):
                    raise gui.StudioError(f"Studio interface changed during drag. Backup: {backup}")
                time.sleep(.28)
        deadline = time.monotonic()+14
        while time.monotonic() < deadline:
            time.sleep(.4)
            try:
                saved = edit.read()
            except (OSError, ValueError):
                continue
            if saved == old:
                continue
            rows = timeline.tracks(saved)
            if not rows or len(rows[0]) != len(clips):
                break
            after = rows[0][idx][field][wheel]
            if not moved(before[wheel], after, command, dy):
                break
            clip[field] = {**before, wheel: after}
            if saved == old:
                edit.check()
                return {**result, "status": "verified", field: clip[field], "backup": backup}
            break
        raise gui.StudioError(f"Unconfirmed drag. Read back the saved levels. Backup: {backup}")
    if command == "set":
        for i, channel in enumerate("rgb"):
            value = goal[wheel][channel]
            if before[wheel][channel] == value:
                continue
            guard()
            point = left+round((18+40*i)*scale), row+round(127*scale)
            image_controls.enter_number(st, pid, point, value, scale, compact=True)
            before[wheel][channel] = value
            verify()
    else:
        guard()
        if command in ("enable", "disable"):
            st.click(x+round(7*scale), y)
        else:
            point = (left+round(108*scale), row) if wheel else (x+round(138*scale), y)
            # Never repeat the header click. Once inactive, the reset
            # arrow can pass the second click to the group checkbox.
            st._send(st.hwnd, *point, hover=.25)
            if wheel:
                # The individual arrows sometimes consume the first click
                # on hover. Retry only after checking the same wheel is still
                # nonzero and the selection, mode and saved grade still match.
                for _ in range(10):
                    time.sleep(.35)
                    if edit.read() != old:
                        break
                else:
                    guard()
                    st._send(st.hwnd, *point, hover=.25)
        clip.update(changes)
        verify()
    return {**result, "status": "verified", "backup": backup}
