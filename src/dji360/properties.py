"""Selective Paste Properties through Studio's clip context menu."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import apply_color, clip_menu, draft, flight_mode, gui, image_controls, native, property_speed, studio_ui as ui, timeline

Section = Literal["image", "adjust", "basic", "beauty", "video", "all", "speed", "speed_group",
                  "filter", "perspective", "dashboard", "flight_mode", "chromatic", "stitching", "spherical_correction",
                  "wheels", "hsl", "light", "color", "effect", "skin", "face", "makeup", "body",
                  "beauty_smooth", "beauty_brightness", "beauty_tan", "beauty_slim_face",
                  "beauty_eyes", "beauty_eye_bags", "beauty_nose", "beauty_mouth", "beauty_teeth",
                  "beauty_chin", "beauty_lipstick", "beauty_blush", "beauty_eyebrows",
                  "beauty_legs", "beauty_head",
                  "basic_exposure", "basic_brightness", "basic_contrast", "basic_highlights",
                  "basic_shadows", "basic_whites", "basic_blacks", "basic_temperature", "basic_tint",
                  "basic_saturation", "basic_vibrance", "basic_sharpness", "basic_vignette"]
# Stable logical IDs, independent of how many rows Studio currently exposes.
IMAGE = {"flight_mode": 51, "chromatic": 1, "stitching": 2, "spherical_correction": 3}
INDEX = {**IMAGE, "speed": 50, "filter": 48, "perspective": 32, "dashboard": 34, "wheels": 5, "hsl": 6, "light": 8, "color": 9, "effect": 10,
         "skin": 12, "face": 16, "makeup": 24, "body": 28}
LEAVES = {"speed": (50,), "filter": (48,), "perspective": (32,), "dashboard": (34,), **{k: (v,) for k, v in IMAGE.items()},
          "wheels": (5,), "hsl": (6,), "light": (8,), "color": (9,), "effect": (10,),
          "skin": (13, 14, 15), "face": tuple(range(17, 24)), "makeup": (25, 26, 27), "body": (29, 30)}
FIELDS = {"light": draft.BASIC_FIELDS[:7], "color": draft.BASIC_FIELDS[7:11], "effect": draft.BASIC_FIELDS[11:],
          "skin": tuple(draft.BEAUTY)[:3], "face": tuple(draft.BEAUTY)[3:10],
          "makeup": tuple(draft.BEAUTY)[10:13], "body": tuple(draft.BEAUTY)[13:]}


BASIC = ("light", "color", "effect")
# Expanding a disclosure inserts rows in the middle of the UI Automation tree.
# Give their children separate IDs above the optional Dashboard column.
for position, field in enumerate(draft.BASIC_FIELDS, 35):
    name = "basic_"+field
    INDEX[name] = position
    LEAVES[name] = (position,)
    FIELDS[name] = (field,)
for group in BASIC:
    LEAVES[group] = tuple(INDEX["basic_"+field] for field in FIELDS[group])

for group in ("skin", "face", "makeup", "body"):
    for field, position in zip(FIELDS[group], LEAVES[group], strict=True):
        name = "beauty_"+field
        INDEX[name] = position
        LEAVES[name] = (position,)
        FIELDS[name] = (field,)


# Map the actual column headers and Select All to their independent rows.
# The Basic header is nested inside Adjust. Optional rows are resolved per source.
HEADERS = {"image": 0, "adjust": 4, "basic": 7, "beauty": 11, "video": 31, "speed_group": 49, "all": -1}
INDEX.update(HEADERS)
GROUPS = {"image": tuple(IMAGE), "basic": BASIC, "adjust": ("wheels", "hsl", "filter", *BASIC),
          "beauty": ("skin", "face", "makeup", "body"), "video": ("perspective",), "speed_group": ("speed",)}
GROUPS["all"] = (*GROUPS["image"], *GROUPS["adjust"], *GROUPS["beauty"], "perspective", "dashboard", "speed")
for group, members in GROUPS.items():
    LEAVES[group] = tuple(i for member in members for i in LEAVES[member])


def expand(sections):
    return [member for name in sections for member in GROUPS.get(name, (name,))]


def can_paste_flight(source, target, members):
    # Studio evaluates the destination perspective before applying Flight mode.
    return (panorama_pair(source, target) and source.get("view_mode") == "camera view"
            and (target.get("view_mode") == "camera view" or "perspective" in members))


def image_rows(image, *, camera=False):
    """Studio omits disabled groups and combines active chromatic and deflicker settings."""
    rows = [IMAGE["stitching"]]
    if image["chromatic_correction"] or image["deflicker"] != "off":
        rows.insert(0, IMAGE["chromatic"])
    if image["spherical_correction"]:
        rows.append(IMAGE["spherical_correction"])
    if camera:
        rows.insert(0, IMAGE["flight_mode"])
    return rows


def copy_image(source, target, name, *, read_auto=None):
    if name == "flight_mode":
        if any(c.get("image", {}).get(name) not in draft.FLIGHT_MODES.values() for c in (source, target)):
            raise ValueError("Check both saved Camera View flight modes")
        mode = source["image"][name]
        if mode == "auto":
            if read_auto is None or (mode := read_auto()) not in ("follow", "fpv"):
                raise ValueError("Check the active flight mode on the source OSV")
        target["image"][name] = mode
        return
    fields = ("chromatic_correction", "deflicker") if name == "chromatic" else (name,)
    for key in fields:
        for clip in (source, target):
            image_controls.validate(key, clip.get("image", {}).get(key))
        value = source["image"][key]
        # Inactive corrections are absent from Studio's copy buffer.
        if value is not False and value != "off":
            target["image"][key] = value


MODES = {"free view": (0, "freedom"), "direction lock": (1, "dir_lock"), "camera view": (2, "viewing")}
VIEW_FIELDS = ("view_mode", "static_view", "keyframes", "keyframe_groups")


def project_mode(doc, target, mode):
    """Select the destination's own channel, including dormant keys. Never write the draft."""
    if mode not in MODES or target.get("view_mode") not in MODES:
        raise ValueError("Both shots need a recognized Studio perspective")
    if mode == target["view_mode"]:
        return
    value, prefix = MODES[mode]
    projected = deepcopy(doc)
    nodes = projected["data"]["nodes"]
    shot, = [n for n in nodes if n.get("id") == target["clip_id"]]
    shot["view_type"] = value
    summary = draft.summarize(projected)
    selected = timeline.tracks(summary)[0][clip_menu.index_of(summary, target["clip_id"], allow_flat=True)]
    if not shot.get(prefix+"_view_id") and mode != "camera view" and not shot.get(prefix+"_kfs_id"):
        # Studio creates a neutral pose on first use of a static channel.
        selected["static_view"] = draft._kf_out({}, 0)
    for field in VIEW_FIELDS:
        if field in selected:
            target[field] = selected[field]
        else:
            target.pop(field, None)


def channels_preserved(original, saved):
    """Existing poses, movement groups and keys must survive even on inactive channels."""
    by_id = {n["id"]: n for n in saved["data"]["nodes"] if "id" in n}
    for node in original["data"]["nodes"]:
        current = by_id.get(node.get("id"), {})
        if node["__type__"] in ("PanoramaViewData", "PanoramaViewKeyframes", "PanoramaKeyframeGroup"):
            if node != current:
                return False
        elif node["__type__"] == "PanoramaVideo":
            if any(current.get(k) != v for k, v in node.items() if k.endswith(("_kfs_id", "_view_id"))):
                return False
    return True


def panel_layout(doc, clip):
    """Studio reflows text widths and reads telemetry locally for the receiving clip."""
    panel = clip.get("dashboard")
    if panel is None:
        return None
    if (not panel.get("linked") or not panel.get("enabled") or panel.get("template") != "general"
            or panel.get("external_data") or panel.get("time_alignment") or not panel.get("metrics")):
        raise ValueError("Use enabled General dashboards with visible indicators and video data")
    from . import dashboard_layout

    data = dashboard_layout.read(doc, clip["clip_id"], panel)
    layout = dashboard_layout.layout(data)
    for indicator in layout.values():
        del indicator["width"], indicator["template_width"]
    return layout


def speed_nodes(doc):
    return {n["id"]: n for n in doc.get("data", {}).get("nodes", [])
            if n["__type__"] == "SourceRangeFilter"}


def dashboard_nodes(doc, exclude=None):
    return {n["id"]: n for n in doc.get("data", {}).get("nodes", [])
            if n["__type__"] == "CustomRenderFilter" and n["id"] != exclude}


def panels_verified(original, saved, expected, target_index, layout):
    """Require a new destination filter. Never reuse another shot's ID."""
    actual = draft.summarize(saved)
    if layout is None:
        return actual == expected and dashboard_nodes(original) == dashboard_nodes(saved)
    clips = timeline.tracks(actual)
    if len(clips) != 1 or len(clips[0]) <= target_index:
        return False
    target = clips[0][target_index]
    planned = timeline.tracks(expected)[0][target_index]["dashboard"]
    panel = target.get("dashboard", {})
    current = panel.get("id")
    if not current or {**panel, "id": planned["id"]} != planned:
        return False
    if any(n["id"] == current for n in original["data"]["nodes"]):
        return False

    if dashboard_nodes(original) != dashboard_nodes(saved, current):
        return False
    try:
        if panel_layout(saved, target) != layout:
            return False
    except (ValueError, gui.StudioError):
        return False
    target["dashboard"] = planned
    return actual == expected


def adjustment_group(name):
    if name in ("wheels", "hsl"):
        return name
    if name in BASIC or name.startswith("basic_"):
        return "basic"
    if name in FIELDS:
        return "beauty"
    return None


def panorama_pair(source, target):
    return source["type"] == target["type"] == "PanoramaVideo"


def panorama_only(name):
    return name in IMAGE or name in ("perspective", "dashboard")


def plan(old, source_id, target_id, sections, *, doc=None):
    return prepare(old, source_id, target_id, sections, doc=doc)[0]


def offers_speed(source):
    return source.get("speed_type") == 3 or source.get("speed", 1) != 1


def prepare(old, source_id, target_id, sections, *, doc, read_auto=None):
    if (source_id == target_id or not sections or not set(sections) <= INDEX.keys()
            or len(set(sections)) != len(sections)):
        raise ValueError("Choose distinct source and target clips and unique property sections")
    leaves = [index for name in sections for index in LEAVES[name]]
    if len(leaves) != len(set(leaves)):
        raise ValueError("Choose either a parent group or individual entries within that group")
    si = clip_menu.index_of(old, source_id, allow_flat=True)
    ti = clip_menu.index_of(old, target_id, allow_flat=True)
    expected = deepcopy(old)
    clips = timeline.tracks(expected)[0]
    source, target = clips[si], clips[ti]
    retime = None
    members = expand(sections)
    flight = can_paste_flight(source, target, members)
    for name in members:
        if name == "flight_mode" and not flight:
            continue
        if name == "speed":
            if offers_speed(source):
                retime = property_speed.project(doc, expected, clips, source, ti)
            continue
        if panorama_only(name) and not panorama_pair(source, target):
            continue
        if name == "filter":
            style = source.get("filter", {})
            if style.get("enabled"):
                for item in (style, target.get("filter")):
                    if item is not None and (not item.get("linked") or not item.get("id")):
                        raise ValueError("Check the filter links on both shots")
                existing = target.get("filter", {}).get("id")
                if dict(style, id=existing) != target.get("filter"):
                    target["filter"] = dict(style, id=None)
            continue
        if name == "dashboard":
            if "dashboard" in source and "dashboard" not in target:
                target["dashboard"] = {**source["dashboard"], "id": None}
            continue
        if name == "perspective":
            project_mode(doc, target, source.get("view_mode"))
            continue
        if name in IMAGE:
            copy_image(source, target, name, read_auto=read_auto)
            continue
        group = adjustment_group(name)
        if not source[group]["enabled"]:
            continue
        target[group]["enabled"] = True
        if name == group:
            target[group] = deepcopy(source[group])
            if group == "wheels":
                target["log_wheels"] = deepcopy(source["log_wheels"])
        else:
            for field in FIELDS[name]:
                target[group][field] = source[group][field]
    return expected, retime


def validate_layout(items, area, scale, rows, *, shift=0, has_filter=False, disabled=(),
                    video=True, dashboard=None, speed=False):
    """Match only the columns and rows Studio exposes for this source."""
    if not items or not all(i["enabled"] and "checked" in i for i in items):
        raise gui.StudioError("Expected the Paste Properties checkboxes")
    left, top, right, bottom = area
    adjust = [i for name, i in (("wheels", 5), ("hsl", 6)) if name not in disabled]
    if has_filter:
        adjust.append(INDEX["filter"])
    if "basic" not in disabled:
        adjust.append(7)
    columns = []
    if rows:
        columns.append((0, list(rows)))
    if adjust:
        columns.append((4, adjust))
    if "beauty" not in disabled:
        columns.append((11, list(range(12, 31))))
    if speed:
        columns.append((49, [50]))
    if video:
        columns.append((31, [32]))
    # The last two rows identify the optional dashboard column.
    # Live reads always specify whether the source has this column.
    if dashboard:
        columns.append((33, [34]))
    stride = 210 if len(columns) < 3 else 184
    if abs(bottom-top-460*scale) > 3 or abs(right-left-(468 if len(columns) < 3 else 600)*scale) > 3:
        raise gui.StudioError("Unexpected Paste Properties dimensions")

    def check(i, dx, dy):
        if i >= len(items):
            raise gui.StudioError("Missing Paste Properties checkbox")
        x, y = ui.center(items[i]["box"])
        if abs(x-left-dx*scale) > 3 or abs(y-top-dy*scale) > 3:
            raise gui.StudioError("Unexpected Paste Properties checkbox positions")

    boxes = {}
    pos = 0
    for col, (header, children) in enumerate(columns):
        x = 48+stride*col-shift
        check(pos, x, 84)
        boxes[header] = items[pos]
        pos += 1
        if header == 4 and 7 in adjust:
            # Expanded Basic groups add exactly seven, four and two nested rows.
            for group in BASIC:
                children.append(INDEX[group])
                nxt = pos+len(children)
                if nxt < len(items) and abs(ui.center(items[nxt]["box"])[0]-left-(x+40)*scale) <= 3:
                    children.extend(LEAVES[group])
        if pos+len(children) >= len(items):
            raise gui.StudioError("Missing Paste Properties rows")
        first = (ui.center(items[pos]["box"])[1]-top)/scale
        if not min(118, 342-28*(len(children)-1))-3 <= first <= 121:
            raise gui.StudioError("Unexpected Paste Properties scroll position")
        for offset, key in enumerate(children):
            indent = 0
            if header == 4:
                indent = 40 if 35 <= key < INDEX["filter"] else 20 if 8 <= key <= 10 else 0
            if header == 11 and key not in (12, 16, 24, 28):
                indent = 20
            check(pos, x+indent, first+28*offset)
            boxes[key] = items[pos]
            pos += 1
    if dashboard is None and len(items) == pos+3:
        x = 48+stride*len(columns)-shift
        check(pos, x, 84)
        check(pos+1, x, 118)
        boxes[33], boxes[34] = items[pos:pos+2]
        pos += 2
    if pos != len(items)-1:
        raise gui.StudioError("Unexpected number of property rows")
    check(pos, 36, 416)
    boxes[-1] = items[pos]
    if shift and shift != scroll_distance(boxes):
        raise gui.StudioError("Unexpected Paste Properties horizontal scroll position")
    return boxes


def selected(boxes):
    leaves = {i for leaf in LEAVES.values() for i in leaf}
    result = {i for i in leaves & boxes.keys() if boxes[i]["checked"]}
    for group in BASIC:
        if INDEX[group] in boxes and LEAVES[group][0] not in boxes and boxes[INDEX[group]]["checked"]:
            result.update(LEAVES[group])
    return result


def scroll_distance(boxes):
    return 184*max(0, sum(key in boxes for key in (0, 4, 11, 49, 31, 33))-3)


def verify_scrollbar(image, area, scale, distance):
    """Match the left-aligned thumb before dragging inside the modal."""
    left, top, _, _ = area
    gray = image.convert("L")

    def sample(x):
        return gray.getpixel((left+round(x*scale), top+round(369*scale)))

    background = sample(515)
    # Each extra 184 px column shortens the thumb. With Speed and Dashboard
    # both present it ends before the sample at x=335.
    if (distance not in (184, 368, 552) or sample(110)-background < 12 or sample(280)-background < 12
            or (sample(335)-background >= 12) != (distance < 552)
            or (sample(400)-background >= 12) != (distance == 184)):
        raise gui.StudioError("Cannot verify the Paste Properties scrollbar")


def verify_labels(lines, boxes, scale):
    for index, name in ((49, "speed"), (50, "speed"), (32, "select perspective"), (34, "dashboard")):
        if index not in boxes:
            continue
        x, y = ui.center(boxes[index]["box"])
        hits = [r for text, r in lines if gui.matches(name, text)
                and 6*scale < r[0]-x < 30*scale and abs(ui.center(r)[1]-y) < 9*scale]
        if len(hits) != 1:
            raise gui.StudioError(f"Cannot verify the {name} row")


def disclosure(controls, parent, scale):
    x, y = ui.center(parent["box"])
    points = [ui.center(item["box"]) for item, control in controls
              if item["role"] == "Button" and item["enabled"] and control.ClassName.startswith("UIIconButton_")]
    hits = [(a, b) for a, b in points if abs(b-y) <= 3 and 20*scale < a-x < 130*scale]
    if len(hits) != 1:
        raise gui.StudioError("Cannot identify a unique Basic disclosure button")
    return hits[0]


def grade_payload(doc, clip, group):
    """Compare precise wheel channels and custom HSL samples, not just the rounded presets."""
    payload, = apply_color.payloads(doc, [clip], group)
    payload.pop("__type__", None)
    return payload


def grading_plan(original, source, target, members):
    # The source and destination curves must stay independent. The dialog
    # offers no curve checkbox, even when both clips contain curve data.
    desired = {}
    hidden = []
    for group in ("wheels", "hsl"):
        if group not in members:
            continue
        desired[group] = grade_payload(original, source, group)
        same = source[group] == target[group]
        if group == "wheels":
            same = same and source["log_wheels"] == target["log_wheels"]
        if same and desired[group] != grade_payload(original, target, group):
            hidden.append(group)
    if desired:
        desired["curves"] = grade_payload(original, target, "curves")
    return desired, hidden


def wheels_verified(original, saved, source, target):
    """Match both raw grading filters and preserve all other nodes, including camera movements."""
    expected, = apply_color.payloads(original, [source], "wheels")
    actual, = apply_color.payloads(saved, [target], "wheels")
    return expected == actual and apply_color.preserved(original, saved, [target["clip_id"]], "wheels")


def resolved_filter(original, saved, expected, idx, source, *, only_filter):
    """Match the copied style by exact payload and bind its destination ID."""
    target = timeline.tracks(expected)[0][idx]
    rows = timeline.tracks(draft.summarize(saved))
    if not rows or len(rows[0]) <= idx:
        return None
    style = rows[0][idx].get("filter", {})
    fid = style.get("id")
    if (not fid or fid == source["filter"]["id"] or not style.get("linked")
            or dict(style, id=None) != dict(target["filter"], id=None)):
        return None
    if apply_color.payloads(original, [source], "filter") != apply_color.payloads(saved, [target], "filter"):
        return None
    if only_filter and not apply_color.preserved(original, saved, [target["clip_id"]], "filter"):
        return None
    result = deepcopy(expected)
    timeline.tracks(result)[0][idx]["filter"]["id"] = fid
    return result


def paste(st, pid, source_id, target_id, sections, *, preview=False, confirm_speed=False):
    original = draft.load(pid)[1]
    old = draft.summarize(original)

    def read_auto():
        return flight_mode.read_source(st, pid, old, source_id)

    expected, retime = prepare(old, source_id, target_id, sections, doc=original, read_auto=read_auto)
    source = timeline.tracks(old)[0][clip_menu.index_of(old, source_id, allow_flat=True)]
    video = source["type"] == "PanoramaVideo"
    rows = image_rows(source["image"], camera=source.get("view_mode") == "camera view") if video else []
    members = expand(sections)
    if "all" in sections and not offers_speed(source):
        members.remove("speed")
    disabled = {key for key in ("wheels", "hsl", "basic", "beauty") if not source[key]["enabled"]}
    idx = clip_menu.index_of(old, target_id, allow_flat=True)
    before, after = (timeline.tracks(doc)[0][idx] for doc in (old, expected))
    pair = panorama_pair(source, before)
    skipped = [name for name in members if adjustment_group(name) in disabled
               or panorama_only(name) and not pair or name in IMAGE and IMAGE[name] not in rows
               or name == "flight_mode" and not can_paste_flight(source, before, members)]
    if "speed" in members and not offers_speed(source):
        skipped.append("speed")
    has_filter = bool(source.get("filter", {}).get("enabled"))
    if "filter" in members and not has_filter:
        skipped.append("filter")
    copy_filter = "filter" in members and has_filter
    result = {"source_id": source_id, "target_id": target_id, "sections": sections, "unavailable": skipped}
    layout = None
    if "dashboard" in members and pair:
        layout = panel_layout(original, source)
        if layout is None:
            skipped.append("dashboard")
        elif "dashboard" in before:
            # Studio accepts the checkbox but keeps an existing panel, even if a
            # metric differs. Do not promise a change or overwrite a custom layout.
            previous = panel_layout(original, before)
            if previous != layout or before["dashboard"]["metrics"] != source["dashboard"]["metrics"]:
                skipped.append("dashboard")
                result["existing_dashboard"] = {
                    "current": previous, "source": layout,
                    "hint": "Studio keeps an existing panel. Use dji_dashboard and dji_dashboard_layout.",
                }
            layout = None
    included = [name for name in members if name not in skipped]
    if "flight_mode" in included and source["image"]["flight_mode"] == "auto":
        result["active_flight_mode"] = after["image"]["flight_mode"]
    grading, hidden = grading_plan(original, source, before, included)
    if hidden:
        result["additional_changes"] = hidden
    if any(name in GROUPS for name in sections):
        result["included"] = included
    if retime:
        result["retiming"] = retime["changes"]
        result["requires_magnet"] = idx+1 < len(timeline.tracks(old)[0])
        if "all" in sections:
            result["requires_confirm_speed"] = True
    if preview:
        changes = {}
        if retime:
            changes["speed"] = {"before": before.get("curve_speeds", before.get("speed", 1)),
                                "after": after.get("curve_speeds", after.get("speed"))}
        if copy_filter and before.get("filter") != after["filter"]:
            changes["filter"] = {"before": before.get("filter"), "after": after["filter"]}
        if layout is not None:
            changes["dashboard"] = {"before": None, "after": layout,
                                    "metrics": after["dashboard"]["metrics"]}
        for group in ("image", "basic", "beauty", "wheels", "log_wheels", "hsl"):
            if before.get(group) != after.get(group):
                changes[group] = {field: {"before": before[group][field], "after": value}
                                  for field, value in after[group].items() if before[group][field] != value}
        if before.get("view_mode") != after.get("view_mode"):
            changes["perspective"] = {field: {"before": before.get(field), "after": after.get(field)}
                                      for field in VIEW_FIELDS if before.get(field) != after.get(field)}
        return {**result, "status": "preview", "changes": changes}
    if expected == old and not hidden:
        return {**result, "status": "unchanged"}
    if retime and "all" in sections and not confirm_speed:
        raise ValueError("Review retiming in the preview and set confirm_speed=true for Select All")
    magnet = result.get("requires_magnet") or None
    if copy_filter:
        apply_color.protected(original, [target_id], "filter", ())
    flight_nodes = None
    if included == ["flight_mode"]:
        flight_nodes = flight_mode.projected_nodes(original, target_id, after["image"]["flight_mode"])
    only_wheels = list(sections) == ["wheels"]
    if only_wheels:
        image_controls.protected_nodes(original, [source_id, target_id], "both_wheels")
    backup = str(draft.backup(pid))
    clip_menu.invoke(st, pid, old, source_id, "copy properties").check()
    player = clip_menu.invoke(st, pid, old, target_id, "paste properties", expected_magnet=magnet)
    state = ui.identity(st)
    if not state[2] or state[3] != (pid,) or len(state[-1]) != 1 or state[4] != player.state[4]:
        raise gui.StudioError("Expected one Paste Properties dialog")
    area = state[-1][0]
    left, top, right, bottom = area
    scale = player.scale
    if (min(abs(right-left-width*scale) for width in (468, 600)) > 3 or abs(bottom-top-460*scale) > 3
            or not native._find(st, area, "paste properties") or not native._find(st, area, "select all")):
        raise gui.StudioError("Cannot verify the Paste Properties layout")

    def guard():
        if ui.identity(st) != state or draft.load(pid)[1] != original:
            raise gui.StudioError(ui.STALE)

    shift = 0

    def read():
        items = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox"]
        # A scrolled child can be hidden behind its fixed header.
        headers = {round((ui.center(i["box"])[0]-left+shift*scale-48*scale)/(184*scale))
                   for i in items if abs(ui.center(i["box"])[1]-top-84*scale) <= 3}
        adjust = has_filter or not {"wheels", "hsl", "basic"}.issubset(disabled)
        count = 2*int(video)+int(adjust)+int("beauty" not in disabled)+int("dashboard" in source)
        return validate_layout(items, area, scale, rows, shift=shift, has_filter=has_filter,
                               disabled=disabled, video=video, dashboard="dashboard" in source,
                               speed=len(headers) == count+1)

    def check_labels(items):
        region = left+round(51*scale), top+round(67*scale), right-round(30*scale), top+round(136*scale)
        verify_labels(st.ocr(region, 3), items, scale)

    def reveal():
        nonlocal shift
        items = read()
        distance = scroll_distance(items)
        if not distance:
            if 50 in items:
                check_labels(items)
            return
        verify_scrollbar(st.shot(), area, scale, distance)
        y = top+round(369*scale)
        guard()
        ui._drag(st, state[2], (left+round(110*scale), y), (left+round(515*scale), y))
        time.sleep(.8)
        shift = distance
        guard()
        revealed = read()
        if selected(items) != selected(revealed) or items.keys() != revealed.keys():
            raise gui.StudioError("The property selection changed during the scroll")
        check_labels(revealed)

    def toggle(index, *, expand=False):
        items = read()
        x, y = ui.center(items[index]["box"])
        # Small steps keep the first clipped row from slipping under the fixed header.
        if 5 <= index <= 10 or 12 <= index <= 30 or 35 <= index <= 48:
            for _ in range(8):
                if top+108*scale <= y <= top+352*scale:
                    break
                guard()
                st.wheel(x, top+round(230*scale), -1 if y > top+352*scale else 1)
                time.sleep(.65)
                items = read()
                x, y = ui.center(items[index]["box"])
            else:
                raise gui.StudioError("Cannot reveal the requested property")
        if not (left < x < right and top+55*scale < y < bottom-(20 if index == -1 else 98)*scale):
            raise gui.StudioError("Requested property is outside the visible panel")
        if expand:
            x, y = disclosure(ui.controls(st), items[index], scale)
        guard()
        # Qt TogglePattern alone can change a mark without updating the child properties.
        st._send(state[2], x, y, hover=.06)
        time.sleep(.4)

    submit = False
    footer = right-round(220*scale), bottom-round(76*scale), right, bottom
    try:
        # A missing correction can leave the same count with a different first row.
        if video:
            column = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox"
                      and abs(ui.center(i["box"])[0]-left-48*scale) <= 3]
            first = (left+round(55*scale), top+round(104*scale),
                     left+round(201*scale), top+round(132*scale))
            if (len(column) != len(rows)+1
                    or bool(native._find(st, first, "flight mode")) != (IMAGE["flight_mode"] in rows)):
                raise gui.StudioError("Image rows and Camera View flight mode disagree")
        # Open from the bottom so that inserting children leaves earlier buttons in place.
        for group in reversed(BASIC):
            children = LEAVES[group]
            if any(INDEX[name] in children for name in sections if name not in skipped) and children[0] not in read():
                toggle(INDEX[group], expand=True)
                if children[0] not in read():
                    raise gui.StudioError(f"Cannot expand the {group} properties")
        for _ in range(2):
            if not selected(read()):
                break
            toggle(-1)
        if selected(read()):
            raise gui.StudioError("Cannot clear Studio's previous property choices")
        wanted = set()
        # Expanded Basic children have IDs above 34 but are in the left columns.
        # Studio shows the source's full list even for a flat target. Use the
        # shared headers so no panorama-only control is selected.
        choices = ("adjust", "beauty", "speed_group") if video and not pair and "all" in sections else sections
        right_columns = (31, 32, 34, 49, 50)
        for name in sorted(choices, key=lambda n: (INDEX[n] in right_columns, INDEX[n])):
            if (name in skipped or (name == "dashboard" and layout is None)
                    or name in GROUPS and not set(GROUPS[name]).intersection(included)):
                continue
            if (INDEX[name] in right_columns or name == "all" and "speed" in included) and not shift:
                reveal()
            read_boxes = read()
            if INDEX[name] not in read_boxes:
                raise gui.StudioError(f"Studio omitted the {name} row")
            if name == "all" and (50 in read_boxes) != ("speed" in included):
                raise gui.StudioError("Speed column and source disagree")
            if name == "all" and (34 in read_boxes) != ("dashboard" in source):
                raise gui.StudioError("Dashboard column and source disagree")
            toggle(INDEX[name])
            # Verify individual rows even when a header checkbox is checked.
            components = members if name == "all" else GROUPS.get(name, (name,))
            for member in components:
                if INDEX[member] not in read_boxes:
                    if member in skipped:
                        continue
                    raise gui.StudioError(f"Studio omitted the {member} row")
                wanted.update(LEAVES[member])
            if selected(read()) != wanted:
                raise gui.StudioError(f"Cannot confirm the {name} property selection")
        point = native._find(st, footer, "paste", contrast=True)
        guard()
        if not point or not wanted or selected(read()) != wanted:
            raise gui.StudioError("Cannot verify Paste")
        guard()
        submit = True
        st._send(state[2], *point, hover=.08)
    finally:
        if not submit and ui.identity(st) == state:
            cancel = native._find(st, footer, "cancel still", contrast=True)
            if cancel and ui.identity(st) == state:
                st._send(state[2], *cancel, hover=.06)
    check_channels = (retime is not None or not pair or "perspective" in members
                      or "flight_mode" in included or layout is not None)
    rates = speed_nodes(original)
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.4)
        if st.overlay() or st.dialogs():
            continue
        saved = draft.load(pid)[1]
        if flight_nodes is not None:
            nodes = saved["data"]["nodes"]
            if len(nodes) != len(flight_nodes) or {n["id"]: n for n in nodes} != flight_nodes:
                continue
        resolved, timing = property_speed.resolve(original, saved, old, expected, idx, retime)
        if resolved is not None and copy_filter:
            resolved = resolved_filter(original, saved, resolved, idx, source, only_filter=sections == ["filter"])
        if (resolved is not None and panels_verified(original, saved, resolved, idx, layout)
                and all(grade_payload(saved, after, key) == value for key, value in grading.items())
                and (not only_wheels or wheels_verified(original, saved, source, after))
                and (property_speed.verified(original, saved, timing, only_speed=included == ["speed"])
                     if retime else speed_nodes(saved) == rates)
                and draft.watermark_summary(saved) == draft.watermark_summary(original)
                and (not check_channels or channels_preserved(original, saved))):
            player.check()
            if timing:
                result["retiming"] = timing["changes"]
            if copy_filter:
                result["filter_id"] = timeline.tracks(resolved)[0][idx]["filter"]["id"]
            return {**result, "status": "verified", "backup": backup}
    raise gui.StudioError(f"Unconfirmed property paste. Check both clips before retrying. Backup: {backup}")
