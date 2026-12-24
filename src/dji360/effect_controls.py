"""Read the native Effects inspector and edit its verified numeric controls."""
from __future__ import annotations

from copy import deepcopy
import math
import time

from . import draft, effects, framing, gui, image_controls, studio_ui as ui, timeline
from .playback import Player
from .tracking_reset import arrow

# Insertion order is the vertical order in Studio's inspector.
PARAMETERS = {"FT_Mosaic": {"blur": 0.0}, "FT_BlackWhiteFilm": {"strength": 1.0, "speed": .3}}
LABELS = {"strength": ("strength", "intensity", "intensidad"), "speed": ("speed", "velocidad")}


def choose(config, action, parameter):
    if action == "status":
        if parameter is not None:
            raise ValueError("Omit parameter for status")
        return None
    if not config:
        raise gui.StudioError("This effect has no verified parameter control")
    if len(config) == 1 and parameter is None:
        return next(iter(config))
    if action == "reset" and len(config) > 1:
        if parameter != "all":
            raise ValueError("The reset arrow changes every effect parameter. Confirm with parameter='all'")
        return "all"
    if parameter not in config:
        raise ValueError("Choose a parameter from the Effects status response")
    return parameter


def desired(active, action, value, parameter=None):
    if action not in ("status", "set", "slider", "increase", "decrease", "reset"):
        raise ValueError("Unknown Effects inspector action")
    if (action in ("set", "slider")) != (value is not None):
        raise ValueError("Supply value only for set or slider")
    config = PARAMETERS.get(active["preset"])
    key = choose(config, action, parameter)
    if action == "status":
        return None
    if not active["enabled"]:
        raise ValueError("Enable the effect before editing its parameters")
    params = active.get("parameters", {})
    if set(params) != set(config) or any(
            not 0 <= v <= 1 or not math.isclose(v, round(v, 2), abs_tol=1e-6) for v in params.values()):
        raise gui.StudioError("Unexpected saved effect parameters")
    if action == "reset":
        return dict(config) if key == "all" else config[key]
    if action in ("increase", "decrease"):
        value = round(params[key]+(.01 if action == "increase" else -.01), 2)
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
    if key == "all":
        active["parameters"] = value
    else:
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


def slider_values(right, rows, config):
    if len(rows) != len(config):
        raise gui.StudioError("Unexpected number of Effects sliders")
    values = {}
    for i, (row, key) in enumerate(zip(rows, config)):
        y = 168+36*i
        if (not row["enabled"] or row["box"] != (right+93, y, right+197, y+12)
                or row.get("value") is None):
            raise gui.StudioError("Expected an enabled Effects slider in the selected row")
        values[key] = row["value"]
    return values


def check_labels(st, right, config):
    if len(config) == 1:
        return
    image = st.shot()
    for i, key in enumerate(config):
        y = 174+36*i
        lines = st.ocr((right+14, y-19, right+90, y+20), 3, image=image)
        if len(lines) != 1 or lines[0][0].casefold() not in LABELS[key]:
            raise gui.StudioError("Check the order of the Effects parameter labels")


def point(right, action, value, index=0):
    if action == "reset":
        return right+267, 106
    y = 174+36*index
    if action in ("increase", "decrease"):
        return right+271, y+(-6 if action == "increase" else 6)
    if action == "set":
        return right+237, y
    return right+99+round(value*92), y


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


def change(st, pid, clip_id, action, effect_id, value, parameter=None):
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, active = effects.target(before, "enable", clip_id, effect_id, None, None, False)
    old_node = node(doc, active)
    goal = desired(active, action, value, parameter)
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
    if config and active["enabled"] and set(active.get("parameters", {})) == set(config):
        check_labels(st, right, config)
        if slider_values(right, rows, config) != active["parameters"]:
            raise gui.StudioError("The Effects sliders differ from the saved parameters")
        result["controls"] = [{"parameter": key, "min": 0, "max": 1, "step": .01, "default": default}
                              for key, default in config.items()]
        if len(config) == 1:
            result["control"] = result["controls"][0]
    if action == "status":
        return dict(result, status="verified")
    if "controls" not in result:
        raise gui.StudioError("Cannot identify the selected effect control")
    key = choose(config, action, parameter)
    if key == "all":
        index = 0
        current = active["parameters"]
        edits = [] if current == goal else [("reset", goal)]
    else:
        index = list(config).index(key)
        current = active["parameters"][key]
        edits = steps(action, current, goal)
    if not edits:
        return dict(result, status="unchanged", edits=0)
    backup = str(draft.backup(pid))
    for method, wanted in edits:
        x, y = point(right, method, wanted, index)
        for _ in range(2):
            unchanged()
            check_labels(st, right, config)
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
            saved_params = new_node.get("effect_params")
            if (observed != right or slider_values(right, updated, config) != saved_params
                    or not verify(before, after, idx, old_node, new_node, key, wanted)):
                raise gui.StudioError(f"Unexpected change during {method}. Check the saved effect. Backup: {backup}")
            before, old_node, rows = after, new_node, updated
            break
        else:
            raise gui.StudioError(f"Unconfirmed effect parameter. Check Studio before retrying. Backup: {backup}")
    return dict(result, status="verified", previous_value=current, backup=backup, edits=len(edits),
                effect=timeline.tracks(before)[0][idx]["effect"])
