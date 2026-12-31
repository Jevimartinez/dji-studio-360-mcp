"""Operate the HSL eyedropper and the seven custom swatches inside DJI Studio."""
from __future__ import annotations

from copy import deepcopy
import math
import time
from typing import Literal, get_args

from . import curves, draft, gui, hsl, image_controls as ic, labels, studio_ui as ui

Action = Literal["status", "pick", "select", "set", "range", "reset", "delete",
                 "expand", "collapse", "mask_on", "mask_off", "reset_range"]
Axis = Literal["hue", "saturation", "lightness"]
Field = Literal["center", "range", "softness"]
FIELDS = get_args(Field)


# Native defaults measured after editing each preset on Studio 1.2.46.
HUE = {
    "red": (.9381018877029419, .029789239168167114),
    "orange": (.03128402307629585, .03561514616012573),
    "yellow": (.1464352309703827, .051758285611867905),
    "green": (.2844111919403076, .05843989551067352),
    "cyan": (.4445955455303192, .07396667450666428),
    "blue": (.613598108291626, .0672580897808075),
    "purple": (.749552309513092, .04091837257146835),
    "magenta": (.8493916988372803, .031143181025981903),
}


def default_preset(color):
    center, width = HUE[color]
    return {"preset": draft.HSL_COLORS.index(color)+4, "hsl": [0., 0., 0.],
            "selection": {"h": {"center": center, "range": width, "softness": .02777777798473835},
                          "s": {"center": .5, "range": 1.}, "l": {"center": .5, "range": 1.}}}


def preset(node, color):
    default = default_preset(color)
    rows = [r for r in node.get("presets", []) if r.get("preset") == default["preset"]]
    if len(rows) > 1:
        raise gui.StudioError("Ambiguous HSL preset")
    return rows[0] if rows else default


def range_changed(before, after, axis, field, value):
    key = "hsl"[draft.HSL_FIELDS.index(axis)]
    target = value/100
    if key == "h" and field == "center":
        target = (target-.25) % 1
    actual = after["selection"][key]
    if abs(actual.get(field, 0)-target) > 1e-6:
        return False
    expected = deepcopy(before)
    row = expected["selection"][key]
    row.pop(field, None)
    if field in actual:
        row[field] = actual[field]
    return expected == after


def preset_verified(old, new, action, color, axis, field, value):
    before, after = preset(old, color), preset(new, color)
    if action == "reset_range":
        if dict(before, selection=default_preset(color)["selection"]) != after:
            return False
    elif action != "range" or not range_changed(before, after, axis, field, value):
        return False
    expected = deepcopy(old)
    if not old:
        expected = {k: new[k] for k in ("id", "__type__", "parent_id", "layer", "local_range") if k in new}
    if "metadata_id" not in expected and new.get("metadata_id"):
        expected["metadata_id"] = new["metadata_id"]
    rows = expected.setdefault("presets", [])
    if before in rows:
        rows[rows.index(before)] = after
    else:
        rows.append(after)
    return new == expected


def visible_color(st, origin):
    image = st.shot()
    hits = [c for i, c in enumerate(draft.HSL_COLORS)
            if min(image.getpixel((origin+12+i*33, 190))[:3]) > 215]
    return hits[0] if len(hits) == 1 else None


def reset_range(st, origin, guard, doc, pid):
    from .tracking_reset import arrow

    x, y = origin+245, 324
    for _ in range(2):
        guard()
        if not arrow(st.shot().crop((x-9, y-9, x+10, y+10))):
            raise gui.StudioError("Cannot verify the HSL selection reset arrow")
        st._send(st.hwnd, x, y, hover=.15)
        time.sleep(1)
        if draft.load(pid)[1] != doc or not arrow(st.shot().crop((x-9, y-9, x+10, y+10))):
            return


def plan(action, samples, sample_id, axis, field, value, x, y, color=None):
    if action not in get_args(Action):
        raise ValueError("Unknown HSL selection action")
    ids = [row["id"] for row in samples]
    if len(ids) > 7 or len(ids) != len(set(ids)) or not all(ids):
        raise gui.StudioError("Cannot identify unique HSL samples")
    if action == "pick":
        if len(ids) == 7:
            raise ValueError("Studio already has seven custom HSL samples")
        if any(type(n) not in (float, int) or not 0 <= n <= 1 for n in (x, y)):
            raise ValueError("Use normalized player coordinates from 0 to 1")
    elif x is not None or y is not None:
        raise ValueError("Only pick accepts x and y")
    if color is not None:
        if (sample_id is not None or color not in HUE
                or action not in ("select", "range", "reset_range", "mask_on", "mask_off")):
            raise ValueError("Choose one preset color for select, range, reset_range or mask controls")
    elif action in ("pick", "status", "expand", "collapse"):
        if sample_id is not None:
            raise ValueError("Omit sample_id for this action")
    elif sample_id not in ids:
        raise ValueError("Confirm a custom sample ID from this clip")
    if action in ("set", "range"):
        if axis not in draft.HSL_FIELDS or type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError("Specify the HSL axis and a numeric value")
        if action == "set":
            if field is not None or not -100 <= value <= 100 or int(value) != value:
                raise ValueError("Set a whole adjustment level from -100 to 100 and omit field")
        elif (field not in FIELDS or not 0 <= value <= 100
              or value != round(value, 1 if axis == "hue" else 0)):
            raise ValueError("Choose center, range or softness, 0 to 100. Only hue accepts tenths")
    elif any(v is not None for v in (axis, field, value)):
        raise ValueError("Only set and range take adjustment arguments")
    index = ids.index(sample_id) if sample_id is not None else None
    if index is not None and action == "range" and axis == "hue" and not samples[index].get("hue_available", True):
        raise ValueError("This neutral selection has no adjustable hue range")
    return index


def node(doc, cid):
    nodes = doc["data"]["nodes"]
    by = {n["id"]: n for n in nodes}
    keys = [f["v"] for f in by[cid].get("filters", []) if f["k"] == "HslFilter"]
    if not keys:
        return {}
    if (len(keys) != 1 or by.get(keys[0], {}).get("parent_id") != cid
            or by[keys[0]]["__type__"] != "HslFilter" or any(
                f["v"] == keys[0] for n in nodes if n["id"] != cid for f in n.get("filters", []))):
        raise gui.StudioError("Cannot verify ownership of the HSL filter")
    return by[keys[0]]


def initial(row):
    """Check Studio's default custom ranges against the original sample, not the current RGB."""
    values = row.get("init_hsl", [])
    if len(values) != 3 or row.get("hsl") != [0, 0, 0]:
        return False
    # Near-neutral pixels have no adjustable hue in Studio.
    neutral = row.get("hue_invalid", False)
    widths = (.5, .01, .4) if neutral else (1/18, .3, .4)
    for axis, center, width in zip("hsl", values, widths):
        softness = 0 if neutral and axis == "h" else width/2
        current = row["selection"][axis]
        if (not 0 <= center <= 1 or abs(center-current.get("center", 0)) > 1e-6
                or abs(current.get("range", 0)-width) > 1e-6
                or abs(current.get("softness", 0)-softness) > 1e-6):
            return False
    return True


def verified(old, new, action, index=None, axis=None, field=None, value=None):
    """Compare every saved preset, neighboring sample and unrelated selection field."""
    expected = deepcopy(old)
    rows, saved = expected.get("customs", []), new.get("customs", [])
    if action == "pick":
        if (len(saved) != len(rows)+1 or len(saved) > 7 or not saved[-1].get("id")
                or saved[-1]["id"] in {row["id"] for row in rows} or not initial(saved[-1])):
            return False
        if not old:
            expected = {k: new[k] for k in ("id", "__type__", "parent_id", "layer", "local_range") if k in new}
        expected["customs"] = rows+[saved[-1]]
    elif action == "delete":
        rows.pop(index)
        if not rows:
            expected.pop("customs")
    else:
        if len(rows) != len(saved):
            return False
        before, after = rows[index], saved[index]
        if action == "reset":
            if not initial(after):
                return False
            before.update(selection=after["selection"], hsl=after["hsl"])
        elif action == "set":
            i = draft.HSL_FIELDS.index(axis)
            if abs(after["hsl"][i]*100-value) > .001:
                return False
            before["hsl"][i] = after["hsl"][i]
        elif action == "range":
            if not range_changed(before, after, axis, field, value):
                return False
            before["selection"] = after["selection"]
        elif action == "reset_range":
            if not initial(dict(after, hsl=[0., 0., 0.])):
                return False
            before["selection"] = after["selection"]
        else:
            return False
    return expected == new


def swatches(image, x, samples):
    """Map the native selection outline and swatch pixels to the saved order."""
    selected = []
    for i, sample in enumerate(samples):
        cx = x+12+33*i
        color = image.getpixel((cx, 269))[:3]
        if tuple(sample["rgb"]) != color:
            raise gui.StudioError("The visible HSL colors and saved sample order disagree")
        # A near-white swatch can be brighter than the actual selection rule.
        edge = [image.getpixel(pt)[:3] for pt in ((cx, 257), (cx-12, 269))]
        if color == (238,)*3:
            raise gui.StudioError("The swatch matches the selection border exactly")
        if all(pixel == (238,)*3 for pixel in edge):
            selected.append(i)
    presets = [i for i in range(8) if min(image.getpixel((x+12+33*i, 190))[:3]) > 215]
    if len(selected)+len(presets) != 1:
        raise gui.StudioError("Cannot verify a single active HSL swatch")
    return selected[0] if selected else None


def dropper(image, point):
    x, y = point
    crop = image.crop((x-12, y-12, x+13, y+13)).convert("RGB")
    pixels = zip(*(c.tobytes() for c in crop.split()))
    red = sum(r > 165 and g < 100 and b < 120 for r, g, b in pixels)
    white = sum(crop.convert("L").histogram()[175:])
    if 38 <= red <= 86 and white < 8:
        return True
    if 32 <= white <= 86 and red < 8:
        return False
    raise gui.StudioError("Cannot verify the HSL eyedropper icon")


def mask(image, x):
    left, right = (image.getpixel((x+dx, 575))[:3] for dx in (239, 249))
    if min(left) > 230 and max(right) < 110:
        return False
    if min(right) > 230 and left[0] > 180 and left[1] < 100:
        return True
    raise gui.StudioError("Cannot verify the HSL selection preview switch")


def layout(st, samples):
    _, _, right, bottom = st.rel(st.by_id("playerOverlay"))
    x = right+21
    items = [(i, c) for i, c in ui.controls(st) if i["box"][0] > right]
    checks = [i for i, _ in items if i["role"] == "CheckBox" and i.get("name") == "HSL"]
    controls = sorted((i for i, c in items if i["role"] == "Slider"
                       and c.ClassName.startswith("LightCenterSlider_")), key=lambda i: i["box"][1])
    if (len(checks) != 1 or not checks[0]["enabled"] or not checks[0].get("checked")
            or checks[0]["box"][:2] != (x, 128) or len(controls) != 3):
        raise gui.StudioError("Enable HSL and show the top of the panel at 100% Windows scaling")
    expanded = controls[0]["box"][1] == 675
    top = 675 if expanded else 377
    if (bottom+58 < (621 if expanded else 464) or any(
            row["box"] != (x+85, top+i*32, x+182, top+i*32+20) or not row["enabled"]
            for i, row in enumerate(controls))):
        raise gui.StudioError("Show the full HSL controls and reduce timeline height if needed")
    image = st.shot()
    words = st.ocr((x-3, 221, x+178, 252), 3, image=image)
    if not any(labels.key(t) in (f"custom{len(samples)}7", f"personalizado{len(samples)}7")
               and abs(b[0]-x) <= 3 for t, b in words):
        raise gui.StudioError("Cannot match Studio's custom sample count")
    active = swatches(image, x, samples)
    if active is not None and hsl.levels(controls) != samples[active]["levels"]:
        raise gui.StudioError("HSL levels differ from the selected sample")
    return x, active, expanded, mask(image, x) if expanded else None


def point(render, overlay, x, y):
    l, t, r, b = render
    if not (overlay[0] <= l < r <= overlay[2] and overlay[1] <= t < b <= overlay[3]):
        raise gui.StudioError("Fit the entire picture in the Studio player")
    return l+round((r-l-1)*x), t+round((b-t-1)*y)


def caption(st, x, y, options):
    lines = st.ocr((x-3, y-15, x+262, y+15), 3)
    if not any(labels.key(t) in options and abs(ui.center(box)[1]-y) <= 5 for t, box in lines):
        raise gui.StudioError("Cannot verify the HSL selection control label")


def menu(st, player, doc, x, action, player_frame):
    box = (x, 269, x+160, 349)
    st.right_click(x, 269)
    time.sleep(.6)
    dialogs = st.dialogs()
    if (st.overlay() or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
            or st.rel(dialogs[0]) != box):
        raise gui.StudioError("Cannot verify the HSL sample menu")
    lines = st.ocr(box, 3)
    expected = (("resetselection", "restablecerseleccion"), ("deleteselection", "eliminarseleccion"))
    if (len(lines) != 2 or any(labels.key(t) not in names or abs(ui.center(rect)[1]-cy) > 4
                               for (t, rect), names, cy in zip(lines, expected, (290, 327)))
            or player.running() or player.frame() != player_frame or draft.load(player.pid)[1] != doc
            or st.overlay() or len(st.dialogs()) != 1 or st.rel(st.dialogs()[0]) != box):
        raise gui.StudioError("Check the HSL context menu and paused frame")
    st.click(x+45, 290 if action == "reset" else 327)


def pick(st, guard, origin, count, x, y):
    overlay = st.by_id("playerOverlay")
    hwnd = overlay.NativeWindowHandle
    render = st.player()[0]
    target = point(render, st.rel(overlay), x, y)
    picker = origin+12+33*count, 269

    def check():
        guard()
        if (st.by_id("playerOverlay").NativeWindowHandle != hwnd or not hwnd
                or overlay.ProcessId != st.root().ProcessId or not gui._user32.IsWindowVisible(hwnd)
                or st.player()[0] != render or point(render, st.rel(overlay), x, y) != target):
            raise gui.StudioError(ui.STALE)

    check()
    if dropper(st.shot(), picker):
        raise gui.StudioError("Exit the active eyedropper before sampling")
    st._send(st.hwnd, *picker, hover=.15)
    time.sleep(.55)
    check()
    if not dropper(st.shot(), picker):
        raise gui.StudioError("Studio did not activate its eyedropper")
    st._send(hwnd, *target, hover=.4)


def change(st, pid, clip_id, expected_frame, action, sample_id=None, axis=None, field=None,
           value=None, x=None, y=None, color=None):
    player, old, clips, idx = ic.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    clip = clips[idx]
    samples = clip["hsl"].get("samples", [])
    index = plan(action, samples, sample_id, axis, field, value, x, y, color)
    if (player.scale != 1 or type(expected_frame) is not int or player.frame() != expected_frame
            or not clip["hsl"]["enabled"]):
        raise gui.StudioError("Confirm the paused frame and enable HSL at 100% Windows scaling")
    if action == "pick":
        if st.rel(st.by_id("playerOverlay"))[3]+58 < 621:
            raise gui.StudioError("Make room for Studio to expand the selection settings after sampling")
        start, stop = (round(n*player.fps) for n in clip["timeline"])
        if not start <= expected_frame < stop:
            raise ValueError("Pause on the selected shot to pick a sample")
    doc = draft.load(pid)[1]
    before = node(doc, clip_id)
    edit = ic.PictureEdit(st, player, old, idx, "hsl_range_"+color if color else "hsl")
    curves.tab(st, pid, "hsl")
    state = layout(st, samples)
    chosen = None

    def guard():
        if (edit.check() != old or player.frame() != expected_frame or draft.load(pid)[1] != doc
                or layout(st, samples) != state or chosen and visible_color(st, origin) != chosen):
            raise gui.StudioError(ui.STALE)

    def result(status, rows, current, saved_filter=before):
        _, active, expanded, preview = current
        return {"status": status, "clip_id": clip_id, "frame": expected_frame, "samples": rows,
                "selected_id": rows[active]["id"] if active is not None else None,
                "expanded": expanded, "mask": preview, "color": visible_color(st, origin),
                "preset_ranges": {key: draft.hsl_selection(preset(saved_filter, key)) for key in HUE}}

    def press(px, py):
        guard()
        st._send(st.hwnd, px, py, hover=.15)
        time.sleep(.8)
        return layout(st, samples)

    def expand(want):
        nonlocal state
        if state[2] == want:
            return
        if not want and state[3]:
            raise ValueError("Turn the selection mask off before collapsing the ranges")
        if want and st.rel(st.by_id("playerOverlay"))[3]+58 < 621:
            raise gui.StudioError("Make the inspector taller before expanding selection settings")
        cy = 306 if want else 604
        caption(st, origin, cy, ("expandselectionsettings", "desplegarconfiguraciondelaseleccion")
                if want else ("collapseselectionsettings", "contraerconfiguraciondelaseleccion"))
        state = press(origin+231, cy)
        if state[2] != want:
            raise gui.StudioError("Cannot confirm the selection panel state")

    origin = state[0]
    if color:
        if visible_color(st, origin) != color:
            state = press(origin+12+33*draft.HSL_COLORS.index(color), 202)
            if state[1] is not None or visible_color(st, origin) != color:
                raise gui.StudioError("Cannot verify the HSL preset selection")
        chosen = color
    if index is not None and state[1] != index:
        state = press(origin+12+33*index, 269)
        if state[1] != index:
            raise gui.StudioError("Cannot confirm the requested custom swatch")
    if action in ("expand", "range", "reset_range", "mask_on", "mask_off", "collapse", "set"):
        expand(action not in ("collapse", "set"))
    if index is not None and state[1] != index:
        raise gui.StudioError(ui.STALE)
    if action in ("mask_on", "mask_off") and state[3] != (action == "mask_on"):
        caption(st, origin, 575, ("showselectionpreview", "mostrarvistapreviadelaseleccion"))
        state = press(origin+244, 575)
        if state[3] != (action == "mask_on") or state[1] != index:
            raise gui.StudioError("Cannot confirm the selection preview")
    guard()
    if action in ("status", "select", "expand", "collapse", "mask_on", "mask_off"):
        return result("verified", samples, state)
    if action == "pick" and state[3]:
        raise ValueError("Switch off the selection preview before sampling")
    row = None
    if color:
        row = preset(before, color)
    elif index is not None:
        row = before["customs"][index]
    if (action == "set" and samples[index]["levels"][axis] == value
            or action == "range" and draft.hsl_selection(row)[axis][field] == value
            or action == "reset_range" and (row["selection"] == default_preset(color)["selection"]
                                            if color else initial(dict(row, hsl=[0., 0., 0.])))
            or action == "reset" and initial(before["customs"][index])):
        return result("unchanged", samples, state)
    backup = str(draft.backup(pid))
    if action == "pick":
        pick(st, guard, origin, len(samples), x, y)
    elif action == "reset_range":
        reset_range(st, origin, guard, doc, pid)
    elif action in ("reset", "delete"):
        guard()
        menu(st, player, doc, origin+12+33*index, action, expected_frame)
    elif action == "set":
        guard()
        cy = 387+32*draft.HSL_FIELDS.index(axis)
        ic.enter_number(st, pid, (origin+219, cy), int(value), 1)
    elif action == "range":
        line = draft.HSL_FIELDS.index(axis)
        captions = (("huerange", "rangodetono"), ("saturationrange", "rangodesaturacion"),
                    ("lightnessrange", "rangodeluminosidad"))
        caption(st, origin, 355+74*line, captions[line])
        point = origin+(57, 143, 238)[FIELDS.index(field)], 400+74*line
        guard()
        ic.enter_number(st, pid, point, value if axis == "hue" else int(value), 1, selection=True)
    else:
        raise ValueError("Unknown HSL selection action")

    deadline = time.monotonic()+15
    time.sleep(.7)
    while time.monotonic() < deadline:
        saved = draft.load(pid)[1]
        if saved == doc:
            time.sleep(.35)
            continue
        after = node(saved, clip_id)
        if not (preset_verified(before, after, action, color, axis, field, value) if color
                else verified(before, after, action, index, axis, field, value)):
            break
        updated = draft.hsl_values(after)
        clip["hsl"] = updated
        rows = updated.get("samples", [])
        current = layout(st, rows)
        active = len(rows)-1 if action == "pick" else index
        if ((action != "delete" and current[1] != active) or edit.check() != old
                or draft.load(pid)[1] != saved or player.frame() != expected_frame):
            break
        if color and visible_color(st, origin) != color:
            break
        return dict(result("verified", rows, current, after), backup=backup)
    raise gui.StudioError(f"Unconfirmed HSL edit. Check the saved samples before retrying. Backup: {backup}")
