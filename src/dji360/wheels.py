"""Color grading wheels on a selected Studio clip."""
from __future__ import annotations

import math
import time
from typing import Literal

from . import curves, draft, framing, gui, image_controls, studio_ui as ui, timeline

Wheel = Literal["lift", "gamma", "gain", "offset"]
Command = Literal["saturation", "luminance", "tint", "primary", "log", "set", "reset", "enable", "disable", "reset_all"]


def panel(st):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [i for i, _ in ui.controls(st) if i["box"][0] > right and top <= i["box"][1] < bottom]
    checks = [i for i in items if i["role"] == "CheckBox" and gui.matches("wheels", i.get("name", ""))]
    combos = [i for i in items if i["role"] == "ComboBox"]
    if len(checks) != 1 or len(combos) != 1 or not checks[0]["enabled"]:
        raise gui.StudioError("Cannot identify the color wheel layout")
    return checks[0], combos[0]


def target(before, command, wheel, values):
    expected = {**before}
    if (command in ("set", "reset")) != (wheel in draft.WHEELS):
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
        expected[wheel] = draft.wheel_values({})[wheel]
    elif command == "reset_all":
        expected = draft.wheel_values({})
    else:
        raise ValueError("Unknown color wheel action")
    return expected


def gesture(command, wheel, values):
    if wheel not in draft.WHEELS or not values:
        raise ValueError("Provide a wheel and nonzero drag distances")
    keys = {"x", "y"} if command == "tint" else {"up"}
    if (set(values) - keys or not any(values.values()) or any(
            type(v) not in (int, float) or not math.isfinite(v) or int(v) != v
            or abs(v) > (30 if command == "tint" else 80) for v in values.values())):
        raise ValueError("Use whole pixel distances, x/y up to 30 for tint or up to 80 for an arc")
    if command == "tint":
        return 58, int(values.get("x", 0)), int(values.get("y", 0))
    return (11 if command == "saturation" else 105), 0, -int(values["up"])


def moved(before, after, command, dy):
    changed = {k for k in before if before[k] != after[k]}
    if command == "tint":
        return bool(changed) and changed <= set("rgb")
    key = "s" if command == "saturation" else "y"
    return changed == {key} and (after[key]-before[key])*dy < 0


def change(st, pid, clip_id, command, wheel, values):
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    before = clips[idx]["wheels"]
    curves.tab(st, pid, "wheels")
    check, combo = panel(st)
    if check["checked"] != before["enabled"]:
        raise gui.StudioError("Wheel toggle and draft disagree")
    if command in ("primary", "log"):
        if values is not None or wheel is not None or not combo["enabled"]:
            raise ValueError("Select the grading mode with the group enabled and no other fields")
        if not gui.matches("grading "+command, combo.get("name", "")):
            player.check()
            if (player.running() or framing.selection(st, clips, player.scale, allow_flat=True)[1] != [idx]
                    or draft.summarize(draft.load(pid)[1]) != old):
                raise gui.StudioError(ui.STALE)
            draft.backup(pid)
            image_controls.choose_menu(st, pid, combo, command, player.scale, "grading ", ("primary", "log"))
            player.check()
            if not gui.matches("grading "+command, panel(st)[1].get("name", "")):
                raise gui.StudioError("Studio did not confirm the requested grading mode")
        return {"status": "verified", "clip_id": clip_id, "mode": command}
    drag = None
    if command in ("tint", "saturation", "luminance"):
        if not before["enabled"]:
            raise ValueError("Enable color grading before dragging")
        drag = gesture(command, wheel, values)
    goal = None if drag else target(before, command, wheel, values)
    result = {"clip_id": clip_id, "wheels": goal}
    if goal == before:
        return {**result, "status": "unchanged"}
    backup = str(draft.backup(pid))
    scale = player.scale
    x, y = check["box"][0], ui.center(check["box"])[1]
    if wheel:
        index = draft.WHEELS.index(wheel)
        left = x + round(index%2*140*scale)
        row = y + round((72+index//2*172)*scale)

    def guard():
        player.check()
        if (player.running() or framing.selection(st, clips, scale, allow_flat=True)[1] != [idx]
                or panel(st) != (check, combo) or draft.summarize(draft.load(pid)[1]) != old):
            raise gui.StudioError(ui.STALE)

    def verify():
        deadline = time.monotonic()+14
        while time.monotonic() < deadline:
            time.sleep(.35)
            try:
                if draft.summarize(draft.load(pid)[1]) != old:
                    continue
            except (ValueError, OSError):
                continue
            player.check()
            return
        raise gui.StudioError(f"Unconfirmed color wheel change. Check partial edits. Backup: {backup}")

    if drag:
        px, dx, dy = drag
        start = left + round(px*scale), row + round(62*scale)
        end = start[0]+round(dx*scale), start[1]+round(dy*scale)
        guard()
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
                saved = draft.summarize(draft.load(pid)[1])
            except (OSError, ValueError):
                continue
            if saved == old:
                continue
            rows = timeline.tracks(saved)
            if len(rows) != 1 or len(rows[0]) != len(clips):
                break
            after = rows[0][idx]["wheels"][wheel]
            if not moved(before[wheel], after, command, dy):
                break
            clips[idx]["wheels"] = {**before, wheel: after}
            if saved == old:
                player.check()
                return {"clip_id": clip_id, "status": "verified", "wheels": clips[idx]["wheels"], "backup": backup}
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
            for _ in range(3):
                guard()
                st._send(st.hwnd, *point, hover=.06)
                time.sleep(.8)
                if draft.summarize(draft.load(pid)[1]) != old:
                    break
        clips[idx]["wheels"] = goal
        verify()
    return {**result, "status": "verified", "backup": backup}
