"""Native Studio HSL presets for one selected shot."""
from __future__ import annotations

from copy import deepcopy
import time
from typing import Literal

from . import curves, draft, gui, image_controls, studio_ui as ui

Color = Literal["red", "orange", "yellow", "green", "cyan", "blue", "purple", "magenta"]
Command = Literal["select", "set", "enable", "disable", "reset", "reset_all"]


def panel(st):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [i for i, _ in ui.controls(st) if i["box"][0] > right and top <= i["box"][1] < bottom]
    checks = [i for i in items if i["role"] == "CheckBox" and i.get("name") == "HSL"]
    levels = sorted((i for i in items if i["role"] == "Slider"), key=lambda i: i["box"][1])
    if len(checks) != 1 or len(levels) != 3 or not checks[0]["enabled"]:
        raise gui.StudioError("Close the expanded HSL selection controls before editing a preset")
    return checks[0], levels


def swatch(st, player, check, color, samples=()):
    x, y = check["box"][0], ui.center(check["box"])[1]
    scale = player.scale
    positions = [x+round((12+33*i)*scale) for i in range(8)]
    row = y+round(60*scale)
    for attempt in range(4):
        image = st.shot()
        selected = [k for k, px in zip(draft.HSL_COLORS, positions)
                    if min(image.getpixel((px, row-round(12*scale)))) > 215]
        if selected == [color]:
            return
        if not selected and samples and scale == 1:
            from .hsl_samples import swatches

            if swatches(image, x, samples) is None:
                break
        elif len(selected) != 1:
            break
        if attempt == 3:
            break
        player.check()
        st._send(st.hwnd, positions[draft.HSL_COLORS.index(color)], row, hover=.03)
        # A double click resets this preset. Allow the full Windows interval
        # to elapse before deciding whether Studio missed a selection.
        time.sleep(max(.8, gui._user32.GetDoubleClickTime()/1000 + .25))
    raise gui.StudioError("Cannot verify the HSL selection outline")


def target(before, command, color, values):
    expected = deepcopy(before)
    if (command in ("select", "set", "reset")) != (color is not None):
        raise ValueError("Choose a color only for select, set or reset")
    if command != "set" and values is not None:
        raise ValueError("Only set accepts values")
    if command in ("enable", "disable"):
        expected["enabled"] = command == "enable"
    elif not before["enabled"]:
        raise ValueError("Enable HSL before editing a color")
    elif command == "set":
        if not values or set(values) - set(draft.HSL_FIELDS) or any(
                type(v) is not int or not -100 <= v <= 100 for v in values.values()):
            raise ValueError("Set hue, saturation or lightness to whole numbers from -100 to 100")
        expected["colors"][color].update(values)
    elif command == "reset":
        expected["colors"][color] = dict.fromkeys(draft.HSL_FIELDS, 0)
    elif command == "reset_all":
        expected = draft.hsl_values({})
    elif command != "select":
        raise ValueError("Unknown HSL action")
    return expected


def levels(items):
    return {key: i["value"] for key, i in zip(draft.HSL_FIELDS, items)}


def change(st, pid, clip_id, command, color, values):
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    edit = image_controls.PictureEdit(st, player, old, idx, "hsl")
    before = clips[idx]["hsl"]
    goal = target(before, command, color, values)
    curves.tab(st, pid, "hsl")
    check, sliders = panel(st)
    if check["checked"] != before["enabled"]:
        raise gui.StudioError("HSL toggle and saved state disagree")
    backup = str(draft.backup(pid))
    if color:
        swatch(st, player, check, color, before.get("samples", []))
        check, sliders = panel(st)
        if levels(sliders) != before["colors"][color]:
            raise gui.StudioError(f"Selected HSL levels and saved values disagree. Backup: {backup}")
    result = {"clip_id": clip_id, "color": color, "hsl": goal}
    if goal == before:
        if edit.check() != old:
            raise gui.StudioError(ui.STALE)
        return {**result, "status": "verified" if command == "select" else "unchanged"}

    def guard():
        edit.check()
        if panel(st)[0] != check:
            raise gui.StudioError(ui.STALE)

    guard()
    if edit.read() != old:
        raise gui.StudioError(ui.STALE)
    x, y = check["box"][0], ui.center(check["box"])[1]
    scale = player.scale
    if command == "set":
        current = before["colors"][color].copy()
        for name, item in zip(draft.HSL_FIELDS, sliders):
            if current[name] == goal["colors"][color][name]:
                continue
            guard()
            swatch(st, player, check, color, before.get("samples", []))
            box = item["box"]
            if levels(panel(st)[1]) != current:
                raise gui.StudioError(f"HSL levels changed during edit. Backup: {backup}")
            current[name] = goal["colors"][color][name]
            point = box[2]+round(37*scale), ui.center(box)[1]
            image_controls.enter_number(st, pid, point, current[name], scale)
            time.sleep(.4)
            if levels(panel(st)[1]) != current:
                raise gui.StudioError(f"Unconfirmed {name}. Check partial edits. Backup: {backup}")
    elif command in ("enable", "disable"):
        st.click(x+round(7*scale), y)
    else:
        point = ((x+round(245*scale), ui.center(sliders[0]["box"])[1]-round(32*scale))
                 if color else (x+round(138*scale), y))
        for _ in range(3):
            guard()
            st._send(st.hwnd, *point, hover=.03)
            time.sleep(.6)
            if levels(panel(st)[1]) != levels(sliders) or edit.read() != old:
                break
    clips[idx]["hsl"] = goal
    end = time.monotonic()+16
    while time.monotonic() < end:
        time.sleep(.35)
        try:
            if edit.read() != old:
                continue
        except (ValueError, OSError):
            continue
        edit.check()
        check_after, items = panel(st)
        if check_after["checked"] == goal["enabled"] and (not color or levels(items) == goal["colors"][color]):
            return {**result, "status": "verified", "backup": backup}
    raise gui.StudioError(f"Unconfirmed HSL edit. Check the saved clip. Backup: {backup}")
