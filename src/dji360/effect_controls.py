"""Read the native Effects inspector and edit its verified numeric controls."""
from __future__ import annotations

from copy import deepcopy
import math
import time

from . import draft, effects, framing, gui, image_controls, studio_ui as ui, timeline
from .playback import Player
from .tracking_reset import arrow

# Match the saved parameter, inspector order and default for each tested effect.
PARAMETERS = {"FT_Mosaic": ("blur", 0.0)}


def desired(active, action, value):
    if action not in ("status", "set", "slider", "increase", "decrease", "reset"):
        raise ValueError("Unknown Effects inspector action")
    if (action in ("set", "slider")) != (value is not None):
        raise ValueError("Supply value only for set or slider")
    if action == "status":
        return None
    if not active["enabled"]:
        raise ValueError("Enable the effect before editing its parameters")
    config = PARAMETERS.get(active["preset"])
    params = active.get("parameters", {})
    if not config or set(params) != {config[0]}:
        raise gui.StudioError("This effect has no verified parameter control")
    key, default = config
    current = params[key]
    if not 0 <= current <= 1 or not math.isclose(current, round(current, 2), abs_tol=1e-6):
        raise gui.StudioError("Unexpected saved effect parameter")
    if action == "reset":
        return default
    if action in ("increase", "decrease"):
        value = round(current+(.01 if action == "increase" else -.01), 2)
    if type(value) not in (int, float) or not 0 <= value <= 1 or round(value, 2) != value:
        raise ValueError("Choose a value from 0 to 1 in steps of 0.01")
    return value


def node(doc, active):
    hits = [n for n in doc["data"]["nodes"] if n.get("id") == active["id"]]
    if len(hits) != 1 or hits[0].get("__type__") != "EffectFilter":
        raise gui.StudioError("Cannot verify a unique effect on the selected shot")
    return hits[0]


def verify(before, after, idx, old_node, new_node, key, value):
    expected = deepcopy(before)
    active = timeline.tracks(expected)[0][idx]["effect"]
    active["parameters"][key] = value
    return expected == after and new_node == dict(old_node, effect_params=active["parameters"])


def name_visible(st, right, name):
    image = st.shot()
    # Windows OCR can omit the entire B&W prefix in a wide column.
    for left, top, width, height, zoom in ((88, 119, 194, 38, 3), (93, 125, 84, 29, 2),
                                           (89, 124, 84, 29, 2.5), (80, 124, 84, 29, 3),
                                           (88, 119, 194, 38, 2), (88, 119, 194, 38, 4)):
        area = (right+left, top, right+left+width, top+height)
        lines = st.ocr(area, zoom, image=image)
        if len(lines) == 1 and effects.caption(name, lines[0][0]) and abs(lines[0][1][0]-right-93) <= 4:
            return True
    return False


def inspector(st, active, name):
    x, _ = effects.switch(st, active)
    right = x-28
    if not name_visible(st, right, name):
        raise gui.StudioError("Cannot verify the effect name in Studio")
    rows = [i for i, c in ui.controls(st) if i["role"] == "Slider" and i["box"][0] > right
            and c.ClassName.startswith("LightBaseSlider_")]
    return right, rows


def slider_value(right, rows):
    if (len(rows) != 1 or not rows[0]["enabled"] or rows[0]["box"] != (right+93, 168, right+197, 180)
            or rows[0].get("value") is None):
        raise gui.StudioError("Expected one enabled Effects slider")
    return rows[0]["value"]


def point(right, action, value):
    if action == "reset":
        return right+267, 106
    if action in ("increase", "decrease"):
        return right+271, 168 if action == "increase" else 180
    if action == "set":
        return right+237, 174
    return right+99+round(value*92), 174


def steps(action, current, goal):
    """The text field truncates after tenths. The 92-pixel slider skips eight hundredths."""
    if math.isclose(goal, current, abs_tol=1e-6):
        return []
    if action not in ("set", "slider") or (action == "set" and round(goal, 1) == goal):
        return [(action, goal)]
    snapped = round(round(goal*92)/92, 2)
    if snapped == goal:
        return [("slider", goal)]
    coarse = [] if math.isclose(snapped, current, abs_tol=1e-6) else [("slider", snapped)]
    return coarse+[("increase" if goal > snapped else "decrease", goal)]


def change(st, pid, clip_id, action, effect_id, value):
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, active = effects.target(before, "enable", clip_id, effect_id, None, None, False)
    old_node = node(doc, active)
    goal = desired(active, action, value)
    names = {row["name"] for cat in effects.CATEGORIES for row in effects.catalog(cat)
             if row["preset"] == active["preset"]}
    if len(names) != 1:
        raise gui.StudioError("Cannot identify one effect name in Studio's catalog")
    name, = names
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    frame = player.frame()

    def guard():
        player.check()
        if (player.running() or player.frame() != frame or framing.video_selection(st, before, 1)[1] != [idx]):
            raise gui.StudioError(ui.STALE)

    def unchanged():
        guard()
        saved = draft.load(pid)[1]
        if draft.summarize(saved) != before or node(saved, active) != old_node:
            raise gui.StudioError(ui.STALE)

    framing.select(st, pid, clip_id)
    unchanged()
    ui.inspector(st, pid, "effects")
    right, rows = inspector(st, active, name)
    unchanged()
    result = {"clip_id": clip_id, "effect": active, "name": name, "sliders": len(rows)}
    config = PARAMETERS.get(active["preset"])
    if config and active["enabled"] and set(active.get("parameters", {})) == {config[0]}:
        key, default = config
        current = active["parameters"][key]
        if not math.isclose(slider_value(right, rows), current, abs_tol=1e-6):
            raise gui.StudioError("The Effects slider differs from the saved parameter")
        result["control"] = {"parameter": key, "min": 0, "max": 1, "step": .01, "default": default}
    if action == "status":
        return dict(result, status="verified")
    if "control" not in result:
        raise gui.StudioError("Cannot identify the selected effect control")
    edits = steps(action, current, goal)
    if not edits:
        return dict(result, status="unchanged", edits=0)
    backup = str(draft.backup(pid))
    for method, wanted in edits:
        x, y = point(right, method, wanted)
        for _ in range(2):
            unchanged()
            if inspector(st, active, name) != (right, rows):
                raise gui.StudioError(ui.STALE)
            if method == "reset" and not arrow(st.shot().crop((x-9, y-9, x+10, y+10))):
                raise gui.StudioError("Cannot verify the Effects reset arrow")
            if method == "set":
                image_controls.enter_number(st, pid, (x, y), f"{wanted:.1f}", 1)
            else:
                st._send(st.hwnd, x, y, hover=.15)
            time.sleep(1)
            guard()
            if method != "reset" or inspector(st, active, name) != (right, rows):
                break
        deadline = time.monotonic()+18
        while time.monotonic() < deadline:
            time.sleep(.45)
            saved = draft.load(pid)[1]
            after = draft.summarize(saved)
            if after == before:
                continue
            guard()
            observed, updated = inspector(st, active, name)
            new_node = node(saved, active)
            if (observed != right or not math.isclose(slider_value(right, updated), wanted, abs_tol=1e-6)
                    or not verify(before, after, idx, old_node, new_node, key, wanted)):
                raise gui.StudioError(f"Unexpected change during {method}. Check the saved effect. Backup: {backup}")
            before, old_node, rows = after, new_node, updated
            break
        else:
            raise gui.StudioError(f"Unconfirmed effect parameter. Check Studio before retrying. Backup: {backup}")
    return dict(result, status="verified", previous_value=current, backup=backup, edits=len(edits),
                effect=timeline.tracks(before)[0][idx]["effect"])
