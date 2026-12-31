"""Studio's Beauty inspector. Verify preset values and individual numeric fields."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, gui, image_controls, level_controls, studio_ui as ui

Command = Literal["status", "reset_field", "slider", "set", "minimum", "default", "medium", "maximum", "enable", "disable", "reset"]

PRESETS = {
    "minimum": [10, 15, 0, 30, 20, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0],
    "default": [20, 25, 0, 70, 50, 0, 50, 0, 0, 0, 20, 0, 0, 0, 0],
    "medium":  [40, 35, 10, 75, 55, 30, 55, 0, 20, 20, 30, 15, 0, 0, 0],
    "maximum": [55, 50, 20, 80, 60, 50, 60, 0, 40, 35, 45, 30, 20, 0, 0],
}


def target(before, action, values, field=None, slider_percent=None):
    individual = level_controls.plan(before, "beauty", action, field, slider_percent, values)
    if individual is not None:
        return individual
    goal = before.copy()
    if action != "set" and values is not None:
        raise ValueError("Only set accepts values")
    if action == "status":
        return goal
    if action in ("enable", "disable"):
        goal["enabled"] = action == "enable"
    elif not before["enabled"]:
        raise ValueError("Enable Beauty before changing its settings")
    elif action == "set":
        if not values or set(values)-draft.BEAUTY.keys():
            raise ValueError("Choose one or more Beauty fields")
        for key, value in values.items():
            low = -100 if key in level_controls.SIGNED else 0
            if type(value) is not int or not low <= value <= 100:
                raise ValueError(f"{key} takes whole numbers from {low} to 100")
        goal.update(values)
    elif action == "reset":
        goal = draft.beauty_values({})
    elif action in PRESETS:
        goal.update(zip(draft.BEAUTY, PRESETS[action]))
    else:
        raise ValueError("Unknown Beauty command")
    return goal


def panel(st, scale):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    # The inspector extends below the image into the transport row.
    bottom += round(58*scale)
    # Qt exposes clipped Beauty rows outside the inspector. Read the entire column,
    # excluding the timeline zoom slider which can overlap it in screen coordinates.
    items = [(i, c) for i, c in ui.controls(st) if i["box"][0] > right]
    checks = [i for i, _ in items if i["role"] == "CheckBox" and top <= i["box"][1]
              and i["box"][3] <= bottom and gui.matches("beauty", i.get("name", ""))]
    rows = sorted([(i["box"][1], i, c.ClassName) for i, c in items if i["role"] == "Slider"
                   and c.ClassName.startswith(("LightBaseSlider_", "LightCenterSlider_"))],
                  key=lambda r: r[0])
    if len(rows) != len(draft.BEAUTY):
        raise gui.StudioError("Cannot identify all fifteen Beauty levels")
    sliders = {}
    for index, (key, (y, item, kind)) in enumerate(zip(draft.BEAUTY, rows)):
        gap = 67 if index in (3, 10, 13) else 28
        if index and abs(y-rows[index-1][0]-gap*scale) > 3:
            raise gui.StudioError("Unexpected Beauty slider spacing")
        center = key in level_controls.SIGNED
        if (center != kind.startswith("LightCenterSlider_") or "value" not in item
                or item["box"][0] != rows[0][1]["box"][0]):
            raise gui.StudioError("Unexpected Beauty slider layout")
        sliders[key] = item
    return checks[0] if len(checks) == 1 else None, sliders


def read(st, scale):
    check, sliders = panel(st, scale)
    return {"enabled": check["checked"] if check else sliders["smooth"]["enabled"],
            **{name: item["value"] for name, item in sliders.items()}}


def scroll(st, player, bottom):
    a, _, b, y = ui._header(st)
    player.check()
    st.wheel((a+b)//2, y+round(230*player.scale), -8 if bottom else 8)
    time.sleep(.65)
    player.check()
    return panel(st, player.scale)


def preset(image, check, scale):
    """Distinguish Studio's selected tile from matching numeric values."""
    left, top = check["box"][0], ui.center(check["box"])[1]
    matches = []
    radius = round(20*scale)
    for i, name in enumerate(PRESETS):
        x, y = left+round((27+67*i)*scale), top+round(80*scale)
        tile = image.crop((x-radius, y-radius, x+radius, y+radius)).convert("RGB")
        pixels = zip(*(c.tobytes() for c in tile.split()))
        red = sum(r > 155 and g < 100 and b < 120 for r, g, b in pixels)/scale**2
        white = sum(tile.convert("L").histogram()[156:])/scale**2
        if 85 <= red <= 240 and white < 10:
            matches.append(name)
        elif not (85 <= white <= 240 and red < 10):
            raise gui.StudioError("Cannot verify all four Beauty preset icons")
    if len(matches) > 1:
        raise gui.StudioError("Ambiguous Beauty preset selection")
    return matches[0] if matches else None


def inspect(st, check, before, scale):
    if not before["enabled"]:
        return None
    active = preset(st.shot(), check, scale)
    if active and target(before, active, None) != before:
        raise gui.StudioError("Highlighted Beauty preset differs from the saved levels")
    return active


def change(st, pid, clip_id, action, values, *, preview=False, field=None, slider_percent=None):
    if action == "status" and (values is not None or preview or field is not None or slider_percent is not None):
        raise ValueError("Omit edit parameters for Beauty status")
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "beauty", allow_flat=True)
    edit = image_controls.PictureEdit(st, player, old, idx, "beauty")
    before = clips[idx]["beauty"]
    goal = target(before, action, values, field, slider_percent)
    scale = player.scale
    if action in level_controls.ACTIONS and scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for slider and reset_field")
    check, sliders = scroll(st, player, False)
    if not check or not check["enabled"] or read(st, scale) != before:
        raise gui.StudioError("Beauty levels and saved shot disagree")
    result = {"clip_id": clip_id, "beauty": goal}
    if preview or goal == before:
        if edit.check() != old or panel(st, scale)[0] != check or read(st, scale) != before:
            raise gui.StudioError(ui.STALE)
        active = inspect(st, check, before, scale)
        if preview:
            changed = [key for key in ("enabled", *draft.BEAUTY) if goal[key] != before[key]]
            return {"status": "preview", "clip_id": clip_id, "beauty": before, "preset": active,
                    "target": goal, "changed_fields": changed}
        return {**result, "status": "verified" if action == "status" else "unchanged", "preset": active}
    current = before.copy()
    backup = str(draft.backup(pid))

    def guard():
        edit.check()
        if read(st, scale) != current:
            raise gui.StudioError(ui.STALE)

    try:
        if edit.read() != old:
            raise gui.StudioError(ui.STALE)
        if action == "set" or action in level_controls.ACTIONS:
            _, top, _, bottom = st.rel(st.by_id("playerOverlay"))
            bottom += round(58*scale)
            for key in draft.BEAUTY:
                if current[key] == goal[key]:
                    continue
                box = sliders[key]["box"]
                # The fixed Apply to all footer can cover the final rows.
                if box[3] >= bottom-34*scale:
                    _, sliders = scroll(st, player, True)
                    box = sliders[key]["box"]
                if box[1] < top+round(4*scale) or box[3] >= bottom-34*scale:
                    raise gui.StudioError("The requested Beauty field is outside the visible panel")
                guard()
                slider = panel(st, scale)[1][key]
                if slider["box"] != box or not slider["enabled"]:
                    raise gui.StudioError(ui.STALE)
                if action in level_controls.ACTIONS:
                    if edit.read() != old:
                        raise gui.StudioError(ui.STALE)
                    level_controls.operate(st, "beauty", slider, slider_percent)
                else:
                    point = box[2]+round(22*scale), ui.center(box)[1]
                    image_controls.enter_number(st, pid, point, goal[key], scale, compact=True)
                current[key] = goal[key]
                time.sleep(.4)
                if read(st, scale) != current:
                    raise gui.StudioError(f"Unconfirmed Beauty value for {key}")
        else:
            guard()
            if panel(st, scale)[0] != check:
                raise gui.StudioError(ui.STALE)
            x, y = check["box"][0], ui.center(check["box"])[1]
            if action in ("enable", "disable"):
                st.click(x+round(7*scale), y)
            else:
                point = x+round(245*scale), y
                if action in PRESETS:
                    inspect(st, check, before, scale)
                    i = list(PRESETS).index(action)
                    point = x+round((27+67*i)*scale), y+round(80*scale)
                _, top, _, bottom = st.rel(st.by_id("playerOverlay"))
                if not top < point[1] < bottom+round(24*scale):
                    raise gui.StudioError("Expand the Beauty inspector to show the preset")
                for _ in range(3):
                    guard()
                    st._send(st.hwnd, *point, hover=.04)
                    time.sleep(.7)
                    if read(st, scale) != current:
                        break
        clips[idx]["beauty"] = goal
        deadline = time.monotonic()+16
        while time.monotonic() < deadline:
            time.sleep(.4)
            try:
                new = edit.read()
            except (OSError, ValueError):
                continue
            if new == old and read(st, scale) == goal:
                if edit.check() != new:
                    raise gui.StudioError(ui.STALE)
                if action in PRESETS and inspect(st, check, goal, scale) != action:
                    raise gui.StudioError("Studio did not highlight the requested Beauty preset")
                return {**result, "status": "verified", "backup": backup}
        raise gui.StudioError("Studio did not confirm the requested Beauty levels")
    except Exception as exc:
        raise gui.StudioError(f"{exc}. Check for partial edits. Backup: {backup}") from exc
