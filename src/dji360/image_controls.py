"""Native image inspector for video clips and panorama-specific controls."""
from __future__ import annotations

import time
from PIL import ImageChops
from typing import Literal

from . import display, draft, flight_mode, framing, gui, level_controls, studio_ui as ui, timeline
from .playback import Player


def image_panel(st, pid, clip_id, section="image", *, allow_flat=False, require_osv=False):
    player = Player(st, pid)
    old = draft.summarize(draft.load(pid)[1])
    rows = timeline.tracks(old)
    if player.running() or (not allow_flat and len(rows) != 1):
        raise gui.StudioError("Pause on a fully visible video track")
    if allow_flat:
        clips = timeline.layer_video(old)
        _, active = framing.layer_selection(st, player, old)
    else:
        clips = rows[0]
        _, active = framing.selection(st, clips, player.scale, allow_flat=False)
    if len(active) != 1 or clips[active[0]]["clip_id"] != clip_id:
        raise gui.StudioError("First select the specified clip with dji_select_clip")
    if require_osv and clips[active[0]]["type"] != "PanoramaVideo":
        raise ValueError("Select an OSV for the panorama Image controls")
    ui.inspector(st, pid, section)
    return player, old, clips, active[0]


FILTER_TYPES = {"basic": "ColorAdjustFilter", "beauty": "BytedEffectsFilter", "hsl": "HslFilter",
                "curves": "CurveColorFilter", "wheels": "PrimaryWheelsFilter", "transform": "TransformFilter",
                "log_wheels": "LogWheelsFilter"}


PANORAMA_FIELDS = {"chromatic_correction": "stitcher_color_adjust", "stitching": "stitcher_precise",
                   "composition_correction": "eis_intrinsic_extrinsic", "spherical_correction": "de_distortion"}


def protected_nodes(doc, ids, field):
    """Exclude only the selected inspector section. Preserve other shots and raw audio values."""
    if field == "both_wheels":
        primary = protected_nodes(doc, ids, "wheels")
        return protected_nodes({"data": {"nodes": list(primary.values())}}, ids, "log_wheels")
    hsl_color = field.removeprefix("hsl_range_") if field.startswith("hsl_range_") else None
    if hsl_color in draft.HSL_COLORS:
        field = "hsl"
    position = field in ("translate_x", "translate_y")
    if position:
        kind = "TransformFilter"
    elif field in PANORAMA_FIELDS:
        kind = "PanoramaFilter"
    elif field == "deflicker":
        kind = "DeflickerFilter"
    else:
        kind = FILTER_TYPES[field]
    nodes = doc["data"]["nodes"]
    by = {node["id"]: node for node in nodes}
    if len(by) != len(nodes):
        raise gui.StudioError("Ambiguous inspector nodes")
    for cid in ids:
        shot = by.get(cid, {})
        if shot.get("__type__") not in ("VideoClip", "PanoramaVideo"):
            raise gui.StudioError("Cannot identify the selected video clip")
        if (field in PANORAMA_FIELDS or field == "deflicker") and shot["__type__"] != "PanoramaVideo":
            raise gui.StudioError("Expected a panorama video")
        rows = shot.get("filters", [])
        refs = [row["v"] for row in rows if row["k"] == kind]
        if not refs:
            if position:
                raise gui.StudioError("Cannot verify the selected image transform")
            if field in PANORAMA_FIELDS:
                raise gui.StudioError("Missing panorama filter")
            continue
        node = by.get(refs[0], {})
        if len(refs) != 1 or node.get("__type__") != kind or node.get("parent_id") != cid:
            raise gui.StudioError("Cannot verify ownership of the selected adjustment")
        if position:
            # A position edit must preserve the other axis, even below display precision.
            by[refs[0]] = {k: v for k, v in node.items() if k != field}
            continue
        if field in PANORAMA_FIELDS:
            # Preserve every other flag, even inactive flight and stabilization settings.
            by[refs[0]] = {k: v for k, v in node.items() if k != PANORAMA_FIELDS[field]}
            continue
        if field == "beauty":
            aid = node.get("resource_asset")
            asset = by.get(aid, {})
            links = asset.get("ref_nodes", [])
            roots = [n for n in by.values() if n["__type__"] == "Draft"]
            name = "FT_ImageBeauty"
            if (not aid or len(roots) != 1 or roots[0].get("assets", []).count(aid) != 1
                    or links.count(refs[0]) != 1 or len(links) != len(set(links))
                    or asset != dict(id=aid, __type__="Asset", type=7, scheme=5, name=name,
                                     locator=name, ref_nodes=links)):
                raise gui.StudioError("Cannot verify the native Beauty resource")
            if len(links) > 1:
                by[aid] = dict(asset, ref_nodes=[k for k in links if k != refs[0]])
            else:
                root = roots[0]
                by[root["id"]] = dict(root, assets=[k for k in root["assets"] if k != aid])
                del by[aid]
        if hsl_color and node.get("metadata_id"):
            mid = node["metadata_id"]
            meta = by.get(mid, {})
            if (meta.get("__type__") != "Metadata" or meta.get("parent_id") != refs[0]
                    or set(meta) != {"__type__", "id", "parent_id", "entries"}
                    or any(n.get("metadata_id") == mid and n["id"] != refs[0] for n in nodes)):
                raise gui.StudioError("Cannot verify HSL selection metadata")
            entries = meta["entries"].copy()
            key = "pc.hsl.analytics.preset_ranges."+hsl_color
            if key in entries:
                raw = entries.pop(key)
                if (not isinstance(raw, str) or len(raw) > 400 or len(raw.split()) != 9
                        or any(not -360 <= float(v) <= 360 for v in raw.split())):
                    raise gui.StudioError("Unexpected HSL selection metadata")
            if entries:
                by[mid] = dict(meta, entries=entries)
            else:
                del by[mid]
        if field == "curves" and node.get("metadata_id"):
            meta = by.get(node["metadata_id"], {})
            entries = meta.get("entries", {})
            channel = entries.get("filter.curveColorChannel")
            if (meta.get("__type__") != "Metadata" or meta.get("parent_id") != refs[0]
                    or set(entries) != {"filter.curveColorChannel"}
                    or type(channel) is not int or not 0 <= channel <= 4):
                raise gui.StudioError("Cannot verify the curve channel metadata")
            del by[node["metadata_id"]]
        by[cid] = dict(shot, filters=[row for row in rows if row["k"] != kind])
        del by[refs[0]]
    return by


def preserved(before, after, field):
    """Studio can register its built-in wheel resource on first use."""
    if before == after:
        return True
    allowed = {"wheels": {"FT_PrimaryWheel"}, "log_wheels": {"FT_LogWheel"},
               "both_wheels": {"FT_PrimaryWheel", "FT_LogWheel"}}.get(field, set())
    extra = after.keys()-before.keys()
    if not before.keys() < after.keys() or len(extra) > len(allowed):
        return False
    for key in extra:
        name = after[key].get("locator")
        if (not key or name not in allowed or any(n.get("locator") == name for n in before.values())
                or after[key] != dict(id=key, __type__="Asset", type=7, scheme=5, name=name, locator=name)):
            return False
        allowed.remove(name)
    changed = [n for n in before if before[n] != after[n]]
    if len(changed) != 1 or before[changed[0]]["__type__"] != "Draft":
        return False
    old, new = before[changed[0]], after[changed[0]]
    ids = new.get("assets", [])
    return (all(ids.count(key) == 1 and key not in old.get("assets", []) for key in extra)
            and dict(new, assets=[n for n in ids if n not in extra]) == old)


class PictureEdit:
    """Check selection and playback throughout an edit, even with separate audio below the shot."""

    def __init__(self, st, player, summary, idx, field):
        self.st, self.player, self.summary, self.idx = st, player, summary, idx
        self.field = field
        clips = timeline.layer_video(summary)
        self.ids = [clips[idx]["clip_id"]]
        self.frame = player.frame()
        original = draft.load(player.pid)[1]
        if draft.summarize(original) != summary:
            raise gui.StudioError(ui.STALE)
        self.keep = protected_nodes(original, self.ids, field)

    def check(self, *, popup=False):
        p = self.player
        if popup:
            if ui.identity(self.st)[:-1] != p.state[:-1]:
                raise gui.StudioError(ui.STALE)
        else:
            p.check()
        if (p.running() or p.frame() != self.frame
                or framing.layer_selection(self.st, p, self.summary)[1] != [self.idx]):
            raise gui.StudioError(ui.STALE)
        return self.read()

    def read(self, doc=None):
        if doc is None:
            doc = draft.load(self.player.pid)[1]
        if not preserved(self.keep, protected_nodes(doc, self.ids, self.field), self.field):
            raise gui.StudioError("A different adjustment or track changed. Check the saved project")
        return draft.summarize(doc)


def scroll_image(st, player, *, bottom):
    """Reveal the stitching or Transform controls on shorter inspector panels."""
    _, top, right, end = st.rel(st.by_id("playerOverlay"))
    _, _, edge, _ = ui._header(st)
    inset = round(40*player.scale)
    if edge-right < 2*inset or end-top < 2*inset:
        raise gui.StudioError("Expand the Image inspector")
    player.check()
    st.wheel(right+inset, (top+end)//2, -8 if bottom else 8)
    time.sleep(.65)
    player.check()


def group(st, scale):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [(i, c) for i, c in ui.controls(st) if i["box"][0] > right and top <= i["box"][1] and i["box"][3] <= bottom]
    boxes = [i for i, c in items if i["role"] == "ComboBox"]
    toggles = [i for i, c in items if i["role"] == "CheckBox" and c.ClassName.startswith("LightBaseSwitch_")]
    if len(boxes) != 1:
        raise gui.StudioError("Scroll to the stitching controls in the Image inspector")
    combo = boxes[0]
    x, y = ui.center(combo["box"])
    found = {}
    for key, offset in (("chromatic_correction", -35), ("optical_flow", 85), ("high_precision", 118),
                        ("composition_correction", 151), ("spherical_correction", 230)):
        matches = [i for i in toggles if abs(ui.center(i["box"])[1]-y-round(offset*scale)) < 3*scale
                   and ui.center(i["box"])[0] > x]
        if len(matches) != 1 or "checked" not in matches[0]:
            raise gui.StudioError("Cannot verify the stitching control layout")
        found[key] = matches[0]
    if found["optical_flow"]["checked"] == found["high_precision"]["checked"]:
        raise gui.StudioError("Ambiguous stitching method")
    return combo, found


Setting = Literal["flight_mode", "chromatic_correction", "deflicker", "stitching", "composition_correction",
                  "spherical_correction"]
Value = bool | Literal["fpv", "follow", "status", "off", "default", "high", "optical_flow", "high_precision"]
LEVELS = ("off", "default", "high")
METHODS = ("optical_flow", "high_precision")


def validate(setting, value):
    if value == "status" and (setting in PANORAMA_FIELDS or setting == "deflicker"):
        return
    if setting == "flight_mode" and value in ("fpv", "follow", "status"):
        return
    if setting == "deflicker" and value in LEVELS:
        return
    if setting == "stitching" and value in METHODS:
        return
    if setting in ("chromatic_correction", "composition_correction", "spherical_correction") and type(value) is bool:
        return
    raise ValueError("Check the value type and allowed options for this image setting")


def choose_level(st, pid, combo, value, scale, edit):
    choose_menu(st, pid, combo, value, scale, "reduction ", LEVELS, edit=edit)


def choose_menu(st, pid, combo, value, scale, prefix, choices, *, edit=None):
    st.click(*ui.center(combo["box"]))
    time.sleep(.45)
    dialogs = st.dialogs()
    if (st.overlay() or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
            or draft.open_project_ids() != [pid]):
        raise gui.StudioError("Cannot verify the inspector menu")
    a, b, r, d = st.rel(dialogs[0])
    x, _, right, _ = combo["box"]
    if abs(a-x) > 3*scale or abs(r-right) > 3*scale:
        raise gui.StudioError("Unexpected inspector menu layout")
    lines = st.ocr((a+round(32*scale), b, r, d), 3)
    options = {k: framing.mode_label(lines, prefix+k) for k in choices}
    rows = [options[k][1] for k in choices]
    if (rows != sorted(set(rows))
            or st.rel(dialogs[0]) != (a, b, r, d) or not st.dialogs()):
        raise gui.StudioError(ui.STALE)
    for _ in range(3):
        if edit is not None and edit.check(popup=True) != edit.summary:
            raise gui.StudioError(ui.STALE)
        live = st.dialogs()
        if (len(live) != 1 or live[0].ClassName != "QQuickPopupItem" or st.rel(live[0]) != (a, b, r, d)
                or st.overlay() or draft.open_project_ids() != [pid]):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *ui.center(options[value]), hover=.03)
        time.sleep(.45)
        if st.overlay() or not st.dialogs():
            break


def matches(combo, toggles, setting, value):
    if setting == "deflicker":
        return gui.matches("reduction "+value, combo.get("name", ""))
    if setting == "stitching":
        return toggles[value]["checked"]
    return toggles[setting]["checked"] == value


def change(st, pid, clip_id, setting, value):
    validate(setting, value)
    player, old, clips, idx = image_panel(st, pid, clip_id, allow_flat=True, require_osv=True)
    if setting == "flight_mode":
        scroll_image(st, player, bottom=False)
        return flight_mode.change(st, player, old, clips, idx, value)
    edit = PictureEdit(st, player, old, idx, setting)
    scroll_image(st, player, bottom=True)
    combo, toggles = group(st, player.scale)
    saved = clips[idx]["image"]
    before = saved[setting]
    if not matches(combo, toggles, setting, before):
        raise gui.StudioError("Image inspector and saved clip disagree. Wait for Studio to save.")
    if value == "status" or before == value:
        if edit.check() != old or group(st, player.scale) != (combo, toggles):
            raise gui.StudioError(ui.STALE)
        return {"clip_id": clip_id, "status": "verified" if value == "status" else "unchanged", "image": saved}
    target = combo if setting == "deflicker" else toggles[value if setting == "stitching" else setting]
    if not target["enabled"]:
        raise gui.StudioError("This image setting is disabled")
    backup = str(draft.backup(pid))
    if edit.check() != old or group(st, player.scale) != (combo, toggles):
        raise gui.StudioError(ui.STALE)
    if setting == "deflicker":
        choose_level(st, pid, combo, value, player.scale, edit)
    else:
        st.click(*ui.center(target["box"]))
    saved[setting] = value
    deadline = time.monotonic()+25
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            if st.overlay() or st.dialogs() or edit.read() != old:
                continue
        except (ValueError, OSError):
            continue
        if edit.check() == old and matches(*group(st, player.scale), setting, value):
            return {"clip_id": clip_id, "status": "verified", "image": saved, "backup": backup}
    raise gui.StudioError(f"Unconfirmed image setting. Check Studio before retrying. Backup: {backup}")


Transform = Literal["scale", "width", "height", "proportional_on", "proportional_off",
                    "x", "y", "rotate", "left", "center_x", "right", "top", "center_y", "bottom", "reset"]
ALIGN = ("left", "center_x", "right", "top", "center_y", "bottom")
LIMITS = {"scale": (1, 500), "width": (1, 500), "height": (1, 500), "x": (-1920, 1920),
          "y": (-1080, 1080), "rotate": (-180, 180)}


def transform_target(before, ratio, action, value):
    """Convert inspector units to the normalized transform stored by Studio."""
    if action in LIMITS:
        low, high = LIMITS[action]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{action} requires a whole number from {low} through {high}")
    elif value is not None:
        raise ValueError("Omit value for a button")
    target = before.copy()
    if action == "scale":
        if not before["proportional"]:
            raise ValueError("Turn on proportional scaling first")
        target.update(scale_x=value, scale_y=value)
    elif action in ("width", "height"):
        if before["proportional"]:
            raise ValueError("Turn off proportional scaling first")
        target["scale_x" if action == "width" else "scale_y"] = value
    elif action == "rotate":
        target["rotation"] = value
    elif action in ("proportional_off", "proportional_on"):
        target["proportional"] = action == "proportional_on"
    elif action in ("x", "y"):
        # The inspector uses the same reference units across aspect ratios.
        # Its positive Y points up, opposite to player pixels and the saved value.
        display.canvas_ratio(ratio)
        target["translate_"+action] = value / (1920 if action == "x" else -1080)
    elif action in ALIGN:
        if before["rotation"]:
            raise ValueError("Reset rotation to zero before using verified edge alignment")
        index = ALIGN.index(action)
        axis = "x" if index < 3 else "y"
        target["translate_"+axis] = (index % 3 - 1) * (1-before["scale_"+axis]/100)
    elif action == "reset":
        target.update(scale_x=100, scale_y=100, proportional=True, translate_x=0, translate_y=0, rotation=0)
    else:
        raise ValueError("Unknown Transform command")
    return target


def same_transform(target, saved):
    return all(k in saved and abs(saved[k]-v) < 1e-5 for k, v in target.items())


def enter_number(st, pid, point, number, scale, *, compact=False, selection=False):
    """Studio selects numeric text in a QQuickPopupItem without exposing an Edit control."""
    st.click(*point)
    time.sleep(.35)
    dialogs = st.dialogs()
    if len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem" or st.overlay():
        raise gui.StudioError("Expected a single Studio numeric popup")
    a, b, r, d = st.rel(dialogs[0])
    x, y = point
    if selection:
        fits = scale == 1 and (a, b, r, d) == (x-18, y-8, x+18, y+8)
    elif compact:
        fits = 13*scale <= d-b <= 19*scale and 24*scale <= r-a <= 34*scale
    else:
        fits = 19*scale <= d-b <= 30*scale and 40*scale <= r-a <= 100*scale
    if not fits or not a <= x < r or not b <= y < d or draft.open_project_ids() != [pid]:
        raise gui.StudioError("Unexpected numeric field bounds")
    # Require the selection highlight before sending any digits to the Studio window.
    im = st.shot().crop((a, b, r, d)).convert("L")
    if sum(im.histogram()[200:]) < 30*scale*scale:
        raise gui.StudioError("Cannot verify the field text is selected")
    for ch in str(number):
        if (st.overlay() or not st.dialogs() or st.rel(dialogs[0]) != (a, b, r, d)
                or not gui._user32.PostMessageW(st.hwnd, 0x102, ord(ch), 1)):
            raise gui.StudioError("Studio numeric field changed")
        time.sleep(.03)
    if st.overlay() or st.rel(dialogs[0]) != (a, b, r, d) or not st.dialogs():
        raise gui.StudioError("Studio popup closed while typing")
    st.press_enter()


def transform(st, pid, clip_id, action, value):
    player, old, clips, idx = image_panel(st, pid, clip_id, allow_flat=True)
    before = clips[idx].get("transform")
    if not before:
        raise gui.StudioError("This legacy clip lacks a Transform filter. Import a fresh copy in Studio.")
    field = "translate_"+action if action in ("x", "y") else "transform"
    edit = PictureEdit(st, player, old, idx, field)
    target = transform_target(before, old["ratio"], action, value)
    if same_transform(target, before):
        return {"status": "unchanged", "clip_id": clip_id, "transform": before}
    scroll_image(st, player, bottom=False)
    scale = player.scale
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [i for i, c in ui.controls(st) if i["box"][0] > right and top <= i["box"][1] < bottom
             and c.ClassName.startswith("LightBaseSlider_") and i["enabled"]]
    items.sort(key=lambda i: i["box"][1])
    if len(items) != (1 if before["proportional"] else 2):
        raise gui.StudioError("Cannot verify the Image scale controls")
    x, y = items[0]["box"][0], ui.center(items[0]["box"])[1]
    area = (x-round(76*scale), y-round(51*scale), x+round(70*scale), y-round(15*scale))
    if not any(t.lower().startswith("transform") for t, _ in st.ocr(area, 3)):
        raise gui.StudioError("Cannot confirm the Transform section")
    dy = 0 if before["proportional"] else 36
    points = {"scale": (152, 0), "width": (152, 0), "height": (152, 36),
              "x": (29, 64+dy), "y": (125, 64+dy), "rotate": (29, 100+dy),
              "proportional_on": (177, 32+dy), "proportional_off": (177, 32+dy),
              "reset": (178, -33)}
    if action in ALIGN:
        dx, dy = 15+32*ALIGN.index(action), 136+dy
    else:
        dx, dy = points[action]
    point = x+round(dx*scale), y+round(dy*scale)
    ui.check_point(point, st.shot().size)
    backup = str(draft.backup(pid))
    edit.check()
    if edit.read() != old:
        raise gui.StudioError(ui.STALE)
    if action in LIMITS:
        enter_number(st, pid, point, value, scale)
    elif action in ALIGN or action == "reset":
        # Alignment buttons sometimes ignore the first background click. Stop on any
        # visible change in the numeric fields, before the next autosave.
        area = (x, y-round(12*scale), x+round(190*scale), y+round(113*scale)+round(36*scale)*(len(items)-1))
        initial = st.shot().crop(area)
        for _ in range(4):
            edit.check()
            st._send(st.hwnd, *point, hover=.03)
            time.sleep(.5)
            if ImageChops.difference(initial, st.shot().crop(area)).getbbox():
                break
    else:
        st._send(st.hwnd, *point, hover=.03)
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            saved = edit.read()
        except (OSError, ValueError):
            continue
        rows = timeline.tracks(saved)
        if not rows or len(rows[0]) != len(clips) or rows[0][idx]["clip_id"] != clip_id:
            break
        after = rows[0][idx].get("transform", {})
        clips[idx]["transform"] = after
        if same_transform(target, after) and saved == old:
            edit.check()
            return {"status": "verified", "clip_id": clip_id, "transform": after, "backup": backup}
    raise gui.StudioError(f"Unconfirmed transform. Check the saved clip. Backup: {backup}")


Basic = Literal["status", "reset_field", "slider", "set", "enable", "disable", "reset"]


def correction(st, *, allow_hidden=False):
    """Read the whole Basic column, including Qt rows clipped by the fixed footer."""
    _, _, right, _ = st.rel(st.by_id("playerOverlay"))
    items = [(i, c) for i, c in ui.controls(st) if i["box"][0] > right]
    checks = [i for i, _ in items if i["role"] == "CheckBox"
              and gui.matches("basic correction", i.get("name", ""))]
    sliders = sorted((i for i, c in items if i["role"] == "Slider"
                      and c.ClassName.startswith("LightCenterSlider_")), key=lambda i: i["box"][1])
    # Expanded Log styles insert three wider sliders before Basic. Some or all can
    # be clipped when scrolling to the last correction, so check the visible suffix.
    extra = len(sliders)-len(draft.BASIC_FIELDS)
    if not 0 <= extra <= 3:
        raise gui.StudioError("Cannot identify the Basic correction panel")
    scale = st.s/.4
    # Studio can render all three section headers in a compact layout.
    gap_pixels = sliders[extra+7]["box"][1]-sliders[extra+6]["box"][1]
    section_gap = 60 if abs(gap_pixels-60*scale) <= 3 else 75
    if extra:
        first = sliders[extra]["box"]
        for index, row in enumerate(sliders[:extra]):
            y = first[1]-round((63+section_gap+28*(extra-index-1))*scale)
            expected = (first[0]-round(8*st.s/.4), y, first[2], y+first[3]-first[1])
            if any(abs(a-b) > 2 for a, b in zip(row["box"], expected)):
                raise gui.StudioError("Unexpected sliders above Basic correction")
        sliders = sliders[extra:]
    if len(checks) > 1 or (not checks and not allow_hidden):
        raise gui.StudioError("Cannot identify the Basic correction panel")
    check = checks[0] if checks else None
    if check and (not check["enabled"] or "checked" not in check or check["box"][3] >= sliders[0]["box"][1]):
        raise gui.StudioError("Unexpected Basic correction switch")
    enabled = check["checked"] if check else sliders[0]["enabled"]
    for index, item in enumerate(sliders):
        gap = section_gap if index in (7, 11) else 28
        if (item["box"][0] != sliders[0]["box"][0] or item.get("value") is None
                or item["enabled"] != enabled
                or (index and abs(item["box"][1]-sliders[index-1]["box"][1]-gap*scale) > 3)):
            raise gui.StudioError("Unexpected basic correction slider layout")
    return check, dict(zip(draft.BASIC_FIELDS, sliders))


def basic_field(st, player, name, guard):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    scale = player.scale
    for attempt in range(7):
        guard()
        _, sliders = correction(st, allow_hidden=True)
        box = sliders[name]["box"]
        if top+45*scale <= box[1] and box[3] < bottom+22*scale:
            return box[2]+round(22*scale), ui.center(box)[1]
        if attempt < 6:
            player.check()
            st.wheel(right+round(40*scale), (top+bottom)//2, -1 if box[3] >= bottom+22*scale else 1)
            time.sleep(.65)
    raise gui.StudioError("Cannot reveal the requested Basic adjustment")


def basic_target(before, action, values, field=None, slider_percent=None):
    individual = level_controls.plan(before, "basic", action, field, slider_percent, values)
    if individual is not None:
        return individual
    result = before.copy()
    if action == "set":
        if not before["enabled"]:
            raise ValueError("Enable basic correction first")
        if not values or set(values)-set(draft.BASIC_FIELDS):
            raise ValueError("Choose one or more basic correction fields")
        if any(type(v) is not int or not -100 <= v <= 100 for v in values.values()):
            raise ValueError("Use integer correction levels from -100 to 100")
        result.update(values)
    elif values is not None:
        raise ValueError("Only set accepts values")
    elif action == "status":
        return result
    elif action in ("enable", "disable"):
        result["enabled"] = action == "enable"
    elif action == "reset" and before["enabled"]:
        result = draft.basic_values({})
    else:
        raise ValueError("Enable correction before resetting")
    return result


def read_levels(st):
    check, sliders = correction(st, allow_hidden=True)
    return {"enabled": check["checked"] if check else sliders["exposure"]["enabled"], **{k: i["value"] for k, i in sliders.items()}}


def adjust(st, pid, clip_id, action, values, *, preview=False, field=None, slider_percent=None):
    from .curves import tab

    if action == "status" and (values is not None or preview or field is not None or slider_percent is not None):
        raise ValueError("Omit edit parameters for Basic status")
    player, old, clips, idx = image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    edit = PictureEdit(st, player, old, idx, "basic")
    tab(st, pid, "basic")
    scroll_image(st, player, bottom=False)
    check, _ = correction(st)
    _, top, _, bottom = st.rel(st.by_id("playerOverlay"))
    if check["box"][1] < top+45*player.scale or check["box"][3] >= bottom+22*player.scale:
        raise gui.StudioError("Expand the Basic inspector to show the correction switch")
    before = clips[idx]["basic"]
    goal = basic_target(before, action, values, field, slider_percent)
    if action in level_controls.ACTIONS and player.scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for slider and reset_field")
    if read_levels(st) != before:
        raise gui.StudioError("The live correction controls differ from the saved clip")
    if preview or goal == before:
        if edit.check() != old or read_levels(st) != before:
            raise gui.StudioError(ui.STALE)
        if preview:
            changed = [key for key in ("enabled", *draft.BASIC_FIELDS) if before[key] != goal[key]]
            return {"status": "preview", "clip_id": clip_id, "basic": before, "target": goal,
                    "changed_fields": changed}
        status = "verified" if action == "status" else "unchanged"
        return {"status": status, "clip_id": clip_id, "basic": before}
    backup = str(draft.backup(pid))
    scale = player.scale
    current = before.copy()

    def guard():
        edit.check()
        if read_levels(st) != current:
            raise gui.StudioError(ui.STALE)

    try:
        if action in level_controls.ACTIONS:
            point = basic_field(st, player, field, guard)
            guard()
            slider = correction(st, allow_hidden=True)[1][field]
            box = slider["box"]
            if point != (box[2]+22, ui.center(box)[1]) or edit.read() != old:
                raise gui.StudioError(ui.STALE)
            level_controls.operate(st, "basic", slider, slider_percent)
        elif action == "set":
            for name in draft.BASIC_FIELDS:
                if current[name] == goal[name]:
                    continue
                point = basic_field(st, player, name, guard)
                enter_number(st, pid, point, goal[name], scale, compact=True)
                time.sleep(.35)
                current[name] = goal[name]
                if read_levels(st) != current:
                    raise gui.StudioError(f"Studio rejected {name}")
        else:
            guard()
            live_check, sliders = correction(st)
            if live_check != check:
                raise gui.StudioError(ui.STALE)
            x = check["box"][0]+round(7*scale)
            y = ui.center(check["box"])[1]
            if action == "reset":
                x = sliders["exposure"]["box"][2]+round(25*scale)
                for _ in range(4):
                    guard()
                    st._send(st.hwnd, x, y, hover=.03)
                    time.sleep(.55)
                    if read_levels(st) != current:
                        break
            else:
                st.click(x, y)
        clips[idx]["basic"] = goal
        deadline = time.monotonic()+16
        while time.monotonic() < deadline:
            time.sleep(.35)
            try:
                new = edit.read()
            except (OSError, ValueError):
                continue
            if new == old and read_levels(st) == goal:
                if edit.check() != new:
                    raise gui.StudioError(ui.STALE)
                return {"status": "verified", "clip_id": clip_id, "basic": goal, "backup": backup}
        raise gui.StudioError("Cannot verify saved correction levels")
    except Exception as exc:
        raise gui.StudioError(f"{exc}. Check for partial changes. Backup: {backup}") from exc
