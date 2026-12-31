"""Read the native Effects inspector and edit its verified numeric controls."""
from __future__ import annotations

from copy import deepcopy
import math
import time

from . import draft, effects, framing, gui, image_controls, studio_ui as ui, timeline
from .playback import Player
from .tracking_reset import arrow

LABELS = {"strength": ("strength", "intensity", "intensidad"), "speed": ("speed", "velocidad"),
          "horizon": ("horizontal", "horizon"), "vertical": ("vertical",)}


def bounds(preset, key):
    # Allow wider ranges only after checking the field, slider and arrows in Studio.
    return (1, 10) if (preset, key) == ("FT_RollingFilm", "speed") else (0, 1)


def configuration(preset):
    """Keep the installed order. Require every control to have a checked UI mapping."""
    rows = effects.parameter_info(preset)
    if not rows or any((row["min"], row["max"]) != bounds(preset, row["parameter"]) for row in rows):
        return {}
    single = {"FT_Mosaic": "blur", "FT_FocusV2": "blurSize"}.get(preset)
    if single:
        if [row["parameter"] for row in rows] != [single]:
            return {}
        return {single: rows[0]["default"]}
    if any(effects.TITLES[row["parameter"]].casefold() not in LABELS for row in rows):
        return {}
    return {row["parameter"]: row["default"] for row in rows}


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


def desired(active, action, value, parameter=None, *, config=None):
    if action not in ("status", "set", "slider", "increase", "decrease", "reset", "reset_parameter"):
        raise ValueError("Unknown Effects inspector action")
    if (action in ("set", "slider")) != (value is not None):
        raise ValueError("Supply value only for set or slider")
    if config is None:
        config = configuration(active["preset"])
    key = choose(config, action, parameter)
    if action == "status":
        return None
    if not active["enabled"]:
        raise ValueError("Enable the effect before editing its parameters")
    params = active.get("parameters", {})
    if set(params) != set(config):
        raise gui.StudioError("Unexpected saved effect parameters")
    for name, v in params.items():
        low, high = bounds(active["preset"], name)
        if not low <= v <= high or not math.isclose(v, round(v, 2), rel_tol=0, abs_tol=1e-12):
            raise gui.StudioError("Unexpected saved effect parameters")
    if action == "reset":
        return dict(config) if key == "all" else config[key]
    if action == "reset_parameter":
        value = config[key]
    if action in ("increase", "decrease"):
        value = round(params[key]+(.01 if action == "increase" else -.01), 2)
    low, high = bounds(active["preset"], key)
    if type(value) not in (int, float) or not low <= value <= high or round(value, 2) != value:
        raise ValueError(f"Choose a value from {low} to {high} in steps of 0.01")
    return value


def node(doc, active):
    hits = [n for n in doc["data"]["nodes"] if n.get("id") == active["id"]]
    if len(hits) != 1 or hits[0].get("__type__") != "EffectFilter":
        raise gui.StudioError("Cannot verify a unique effect on the selected shot")
    return hits[0]


def verify(before, after, idx, old_node, new_node, key, value):
    expected = deepcopy(before)
    active = timeline.tracks(expected)[0][idx]["effect"]
    # Studio can serialize 70 hundredths as 0.7000000000000001. Accept this only
    # on the controls we targeted. Every other parameter must match exactly.
    saved = new_node.get("effect_params")
    goals = value if key == "all" else {key: value}
    if not isinstance(saved, dict) or not goals or (key == "all" and set(goals) != set(active["parameters"])):
        return False
    for name, goal in goals.items():
        if (name not in active["parameters"] or type(saved.get(name)) not in (int, float)
                or not math.isclose(saved[name], goal, rel_tol=0, abs_tol=1e-12)):
            return False
        active["parameters"][name] = saved[name]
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
    controls = ui.controls(st)
    x, _ = effects.switch(st, active, controls)
    right = x-28
    if not name_visible(st, right, name):
        raise gui.StudioError("Cannot verify the effect name in Studio")
    rows = [i for i, c in controls if i["role"] == "Slider" and i["box"][0] > right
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


def sliders_match(values, saved):
    # The UI and the draft can encode the same hundredth differently.
    return (isinstance(saved, dict) and values.keys() == saved.keys()
            and all(type(v) in (float, int) and type(saved[k]) in (float, int)
                    and math.isfinite(v) and math.isclose(v, saved[k], rel_tol=0, abs_tol=1e-12)
                    for k, v in values.items()))


def check_labels(st, right, config):
    image = st.shot()
    for i, key in enumerate(config):
        y = 174+36*i
        lines = st.ocr((right+14, y-19, right+90, y+20), 3, image=image)
        label = lines[0][0].casefold() if len(lines) == 1 else ""
        if key in ("blur", "blurSize"):
            # This build shows the same truncated internal string for both effects.
            # Require the exact effect name, one slider and the preset-specific key.
            if len(config) == 1 and label.replace("_", "").replace("…", "...") in (
                    "pccuteff...", effects.TITLES[key].casefold()):
                continue
        elif label in LABELS[effects.TITLES[key].casefold()]:
            continue
        raise gui.StudioError("Check the order of the Effects parameter labels")


def position(value, limits):
    low, high = limits
    return round((value-low)*92/(high-low))


def point(right, action, value, index=0, limits=(0, 1)):
    if action == "reset":
        return right+267, 106
    y = 174+36*index
    if action in ("increase", "decrease"):
        return right+271, y+(-6 if action == "increase" else 6)
    if action == "set":
        return right+237, y
    return right+99+position(value, limits), y


def steps(action, current, goal, limits=(0, 1)):
    """Studio truncates typed values to tenths. Refine the closest slider pixel with the arrows."""
    if math.isclose(goal, current, rel_tol=0, abs_tol=1e-12):
        return []
    if action not in ("set", "slider") or (action == "set" and round(goal, 1) == goal):
        return [(action, goal)]
    low, high = limits
    snapped = round(low+position(goal, limits)*(high-low)/92, 2)
    offset = round((goal-snapped)*100)
    method = "increase" if offset > 0 else "decrease"
    sign = 1 if offset > 0 else -1
    edits = [] if math.isclose(snapped, current, rel_tol=0, abs_tol=1e-12) else [("slider", snapped)]
    edits.extend((method, round(snapped+sign*i/100, 2)) for i in range(1, abs(offset)+1))
    return edits


def saved_progress(pid, active):
    """Report only a matching effect's saved numeric values after a partial change."""
    try:
        doc = draft.load(pid)[1]
        params = node(doc, active)["effect_params"]
        if (isinstance(params, dict) and set(params) == set(active["parameters"])
                and all(type(v) in (float, int) and math.isfinite(v) for v in params.values())):
            return ", ".join(f"{key}={params[key]:.2f}" for key in active["parameters"])
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError):
        pass
    return "unavailable"


def plan(active, config, action, parameter, value, values):
    """Validate all requested rows before interacting with the inspector."""
    if values is not None:
        if (action not in ("set", "slider") or parameter is not None or value is not None
                or not isinstance(values, dict) or not values or not values.keys() <= config.keys()):
            raise ValueError("Use set or slider with a nonempty values map of editable parameters only")
        requests = [(key, values[key]) for key in config if key in values]
    else:
        requests = [(parameter, value)]
    edits = []
    previous = {}
    for selected, number in requests:
        goal = desired(active, action, number, selected, config=config)
        if action == "status":
            return None, []
        key = choose(config, action, selected)
        if key == "all":
            current = active["parameters"]
            if not sliders_match(current, goal):
                edits.append((key, "reset", goal))
            return current, edits
        current = active["parameters"][key]
        previous[key] = current
        limits = bounds(active["preset"], key)
        # Studio's reset arrow resets the entire effect. Restore one row
        # through the same verified numeric controls used for a manual edit.
        operation = "set" if action == "reset_parameter" else action
        edits.extend((key, method, wanted) for method, wanted in steps(operation, current, goal, limits))
    return (previous if values is not None else current), edits


def change(st, pid, clip_id, action, effect_id, value, parameter=None, *, values=None, preview=False):
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, active = effects.target(before, "enable", clip_id, effect_id, None, None, False)
    old_node = node(doc, active)
    protected = effects.protected_nodes(doc, clip_id, action)
    config = configuration(active["preset"])
    previous, edits = plan(active, config, action, parameter, value, values)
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
        if (player.running() or player.frame() != frame or framing.layer_selection(st, player, before)[1] != [idx]):
            raise gui.StudioError(ui.STALE)

    def unchanged():
        guard()
        saved = draft.load(pid)[1]
        if (draft.summarize(saved) != before or node(saved, active) != old_node
                or effects.protected_nodes(saved, clip_id, action) != protected
                or list(configuration(active["preset"]).items()) != list(config.items())):
            raise gui.StudioError(ui.STALE)

    timeline.select_layer(st, player, before, [clip_id])
    unchanged()
    ui.inspector(st, pid, "effects")
    right, rows = inspector(st, active, name)
    unchanged()
    result = {"clip_id": clip_id, "effect": active, "name": name, "sliders": len(rows)}
    if config and active["enabled"] and set(active.get("parameters", {})) == set(config):
        check_labels(st, right, config)
        if not sliders_match(slider_values(right, rows, config), active["parameters"]):
            raise gui.StudioError("The Effects sliders differ from the saved parameters")
        result["controls"] = []
        for key, default in config.items():
            low, high = bounds(active["preset"], key)
            result["controls"].append({"parameter": key, "min": low, "max": high, "step": .01, "default": default})
        if len(config) == 1:
            result["control"] = result["controls"][0]
    if action == "status":
        return dict(result, status="verified")
    if "controls" not in result:
        raise gui.StudioError("Cannot identify the selected effect control")
    if preview:
        unchanged()
        return dict(result, status="preview", previous_value=previous, edits=len(edits),
                    steps=[dict(parameter=k, method=m, value=v) for k, m, v in edits])
    if not edits:
        return dict(result, status="unchanged", edits=0)
    backup = str(draft.backup(pid))
    try:
        for key, method, wanted in edits:
            index = 0 if key == "all" else list(config).index(key)
            limits = bounds(active["preset"], key)
            x, y = point(right, method, wanted, index, limits)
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
                if (observed != right or not sliders_match(slider_values(right, updated, config), saved_params)
                        or effects.protected_nodes(saved, clip_id, action) != protected
                        or not verify(before, after, idx, old_node, new_node, key, wanted)):
                    raise gui.StudioError(f"Unexpected change during {method}.")
                before, old_node, rows = after, new_node, updated
                break
            else:
                raise gui.StudioError("Unconfirmed effect parameter.")
    except Exception as exc:
        saved = saved_progress(pid, active)
        raise gui.StudioError(f"{exc} Saved effect values: {saved}. Check dji_read_project before retrying. "
                              f"Backup: {backup}") from exc
    return dict(result, status="verified", previous_value=previous, backup=backup, edits=len(edits),
                effect=timeline.tracks(before)[0][idx]["effect"])
