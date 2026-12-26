"""Selective Paste Properties through Studio's clip context menu."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import apply_color, clip_menu, draft, gui, image_controls, native, studio_ui as ui, timeline

Section = Literal["image", "adjust", "basic", "beauty", "video", "all",
                  "filter", "perspective", "dashboard", "chromatic", "stitching", "spherical_correction",
                  "wheels", "hsl", "light", "color", "effect", "skin", "face", "makeup", "body",
                  "beauty_smooth", "beauty_brightness", "beauty_tan", "beauty_slim_face",
                  "beauty_eyes", "beauty_eye_bags", "beauty_nose", "beauty_mouth", "beauty_teeth",
                  "beauty_chin", "beauty_lipstick", "beauty_blush", "beauty_eyebrows",
                  "beauty_legs", "beauty_head",
                  "basic_exposure", "basic_brightness", "basic_contrast", "basic_highlights",
                  "basic_shadows", "basic_whites", "basic_blacks", "basic_temperature", "basic_tint",
                  "basic_saturation", "basic_vibrance", "basic_sharpness", "basic_vignette"]
# Stable logical IDs, independent of how many rows Studio currently exposes.
IMAGE = {"chromatic": 1, "stitching": 2, "spherical_correction": 3}
INDEX = {**IMAGE, "filter": 48, "perspective": 32, "dashboard": 34, "wheels": 5, "hsl": 6, "light": 8, "color": 9, "effect": 10,
         "skin": 12, "face": 16, "makeup": 24, "body": 28}
LEAVES = {"filter": (48,), "perspective": (32,), "dashboard": (34,), **{k: (v,) for k, v in IMAGE.items()},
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
HEADERS = {"image": 0, "adjust": 4, "basic": 7, "beauty": 11, "video": 31, "all": -1}
INDEX.update(HEADERS)
GROUPS = {"image": tuple(IMAGE), "basic": BASIC, "adjust": ("wheels", "hsl", "filter", *BASIC),
          "beauty": ("skin", "face", "makeup", "body"), "video": ("perspective",)}
GROUPS["all"] = (*GROUPS["image"], *GROUPS["adjust"], *GROUPS["beauty"], "perspective", "dashboard")
for group, members in GROUPS.items():
    LEAVES[group] = tuple(i for member in members for i in LEAVES[member])


def expand(sections):
    return [member for name in sections for member in GROUPS.get(name, (name,))]


def image_rows(image):
    """Studio omits disabled groups and combines active chromatic and deflicker settings."""
    rows = [IMAGE["stitching"]]
    if image["chromatic_correction"] or image["deflicker"] != "off":
        rows.insert(0, IMAGE["chromatic"])
    if image["spherical_correction"]:
        rows.append(IMAGE["spherical_correction"])
    return rows


def copy_image(source, target, name):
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
    selected = timeline.tracks(summary)[0][clip_menu.index_of(summary, target["clip_id"])]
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


def plan(old, source_id, target_id, sections, *, doc=None):
    if (source_id == target_id or not sections or not set(sections) <= INDEX.keys()
            or len(set(sections)) != len(sections)):
        raise ValueError("Choose distinct source and target clips and unique property sections")
    leaves = [index for name in sections for index in LEAVES[name]]
    if len(leaves) != len(set(leaves)):
        raise ValueError("Choose either a parent group or individual entries within that group")
    si = clip_menu.index_of(old, source_id)
    ti = clip_menu.index_of(old, target_id)
    expected = deepcopy(old)
    clips = timeline.tracks(expected)[0]
    source, target = clips[si], clips[ti]
    for name in expand(sections):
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
            copy_image(source, target, name)
            continue
        if name in ("wheels", "hsl"):
            group = name
        else:
            group = "basic" if name in BASIC or name.startswith("basic_") else "beauty"
        if not source[group]["enabled"] or not target[group]["enabled"]:
            raise ValueError(f"Enable {group} on both clips before pasting")
        if name == group:
            target[group] = deepcopy(source[group])
            if group == "wheels":
                target["log_wheels"] = deepcopy(source["log_wheels"])
        else:
            for field in FIELDS[name]:
                target[group][field] = source[group][field]
    return expected


def validate_layout(items, area, scale, rows, *, shift=0, has_filter=False):
    """Match the visible and offscreen columns, returning stable logical checkbox IDs."""
    if len(items)-len(rows)-int(has_filter) not in range(31, 47) or not all(i["enabled"] and "checked" in i for i in items):
        raise gui.StudioError("Expected the OSV Paste Properties dialog")
    left, top, _, _ = area
    boxes = {0: items[0], -1: items[-1], **dict(zip(rows, items[1:]))}
    tail = items[1+len(rows):-1]

    def at_x(item, dx):
        offset = 0 if item is items[-1] else shift
        return abs(ui.center(item["box"])[0]-left-(dx-offset)*scale) <= 3

    # A fully expanded Basic section inserts 7, 4 and 2 children respectively.
    # Require the correct indentation AND the exact child count for every open group.
    adjust = [4, 5, 6, INDEX["filter"], 7] if has_filter else [4, 5, 6, 7]
    for group in BASIC:
        adjust.append(INDEX[group])
        if at_x(tail[len(adjust)], 272):
            adjust.extend(LEAVES[group])
    rest = tail[len(adjust):]
    if len(rest) not in (22, 24):
        raise gui.StudioError("Unexpected number of property rows")
    boxes.update(zip(adjust, tail))
    boxes.update(enumerate(rest, 11))

    def check(i, dx, dy):
        if not at_x(boxes[i], dx) or abs(ui.center(boxes[i]["box"])[1]-top-dy*scale) > 3:
            raise gui.StudioError("Unexpected Paste Properties checkbox positions")

    def first_row(index, count):
        y = (ui.center(boxes[index]["box"])[1]-top)/scale
        if not min(118, 342-28*(count-1))-3 <= y <= 121:
            raise gui.StudioError("Unexpected Paste Properties scroll position")
        return y

    for index, dx in ((0, 48), (4, 232), (11, 416), (31, 600)):
        check(index, dx, 84)
    for position, i in enumerate(rows):
        check(i, 48, 118+28*position)
    y = first_row(5, len(adjust)-1)
    for position, i in enumerate(adjust[1:]):
        check(i, 232 if i < 8 or i == INDEX["filter"] else 252 if i <= 10 else 272, y+28*position)
    y = first_row(12, 19)
    for i in range(12, 31):
        check(i, 416 if i in (12, 16, 24, 28) else 436, y+28*(i-12))
    check(32, 600, 118)
    if 34 in boxes:
        check(33, 784, 84)
        check(34, 784, 118)
    check(-1, 36, 416)
    if shift and shift != scroll_distance(boxes):
        raise gui.StudioError("Unexpected Paste Properties horizontal scroll position")
    return boxes


def selected(boxes):
    leaves = {i for leaf in LEAVES.values() for i in leaf}
    result = {i for i in leaves & boxes.keys() if boxes[i]["checked"]}
    for group in BASIC:
        if LEAVES[group][0] not in boxes and boxes[INDEX[group]]["checked"]:
            result.update(LEAVES[group])
    return result


def scroll_distance(boxes):
    return 368 if 34 in boxes else 184


def verify_scrollbar(image, area, scale, distance):
    """Match the left-aligned thumb before dragging inside the modal."""
    left, top, _, _ = area
    gray = image.convert("L")

    def sample(x):
        return gray.getpixel((left+round(x*scale), top+round(369*scale)))

    background = sample(515)
    if (sample(110)-background < 12 or sample(335)-background < 12
            or (sample(400)-background >= 12) != (distance == 184)):
        raise gui.StudioError("Cannot verify the Paste Properties scrollbar")


def verify_labels(lines, boxes, scale):
    for index, name in ((32, "select perspective"), (34, "dashboard")):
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


def paste(st, pid, source_id, target_id, sections, *, preview=False):
    original = draft.load(pid)[1]
    old = draft.summarize(original)
    expected = plan(old, source_id, target_id, sections, doc=original)
    source = timeline.tracks(old)[0][clip_menu.index_of(old, source_id)]
    rows = image_rows(source["image"])
    members = expand(sections)
    skipped = [name for name in members if name in IMAGE and IMAGE[name] not in rows]
    idx = clip_menu.index_of(old, target_id)
    before, after = (timeline.tracks(doc)[0][idx] for doc in (old, expected))
    has_filter = bool(source.get("filter", {}).get("enabled"))
    if "filter" in members and not has_filter:
        skipped.append("filter")
    copy_filter = "filter" in members and has_filter
    result = {"source_id": source_id, "target_id": target_id, "sections": sections, "unavailable": skipped}
    layout = None
    if "dashboard" in members:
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
    grading, hidden = grading_plan(original, source, before, members)
    if hidden:
        result["additional_changes"] = hidden
    if any(name in GROUPS for name in sections):
        result["included"] = [name for name in members if name not in skipped]
    if preview:
        changes = {}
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
    if copy_filter:
        apply_color.protected(original, [target_id], "filter", ())
    only_wheels = list(sections) == ["wheels"]
    if only_wheels:
        image_controls.protected_nodes(original, [source_id, target_id], "both_wheels")
    backup = str(draft.backup(pid))
    clip_menu.invoke(st, pid, old, source_id, "copy properties").check()
    player = clip_menu.invoke(st, pid, old, target_id, "paste properties")
    state = ui.identity(st)
    if not state[2] or state[3] != (pid,) or len(state[-1]) != 1 or state[4] != player.state[4]:
        raise gui.StudioError("Expected one Paste Properties dialog")
    area = state[-1][0]
    left, top, right, bottom = area
    scale = player.scale
    if (abs(right-left-600*scale) > 3 or abs(bottom-top-460*scale) > 3
            or not native._find(st, area, "paste properties") or not native._find(st, area, "select all")):
        raise gui.StudioError("Cannot verify the OSV Paste Properties layout")

    def guard():
        if ui.identity(st) != state or draft.load(pid)[1] != original:
            raise gui.StudioError(ui.STALE)

    shift = 0

    def read():
        items = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox"]
        return validate_layout(items, area, scale, rows, shift=shift, has_filter=has_filter)

    def reveal():
        nonlocal shift
        items = read()
        distance = scroll_distance(items)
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
        region = left+round(236*scale), top+round(67*scale), right-round(30*scale), top+round(136*scale)
        verify_labels(st.ocr(region, 3), revealed, scale)

    def toggle(index, *, expand=False):
        items = read()
        x, y = ui.center(items[index]["box"])
        # Small steps keep the first clipped row from slipping under the fixed header.
        if 5 <= index <= 10 or 12 <= index <= 30 or index >= 35:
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
    footer = left+round(380*scale), bottom-round(76*scale), right, bottom
    try:
        # Open from the bottom so that inserting children leaves earlier buttons in place.
        for group in reversed(BASIC):
            children = LEAVES[group]
            if any(INDEX[name] in children for name in sections) and children[0] not in read():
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
        for name in sorted(sections, key=lambda n: (INDEX[n] in (31, 32, 34), INDEX[n])):
            if name in skipped or (name == "dashboard" and layout is None):
                continue
            if INDEX[name] in (31, 32, 34) and not shift:
                reveal()
            read_boxes = read()
            if INDEX[name] not in read_boxes:
                raise gui.StudioError(f"Studio omitted the {name} row")
            if name == "all" and (34 in read_boxes) != ("dashboard" in source):
                raise gui.StudioError("Dashboard column and source disagree")
            toggle(INDEX[name])
            # Verify individual rows even when a header checkbox is checked.
            for member in GROUPS.get(name, (name,)):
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
    check_channels = "perspective" in members or layout is not None
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.4)
        if st.overlay() or st.dialogs():
            continue
        saved = draft.load(pid)[1]
        resolved = (resolved_filter(original, saved, expected, idx, source, only_filter=sections == ["filter"])
                    if copy_filter else expected)
        if (resolved is not None and panels_verified(original, saved, resolved, idx, layout)
                and all(grade_payload(saved, after, key) == value for key, value in grading.items())
                and (not only_wheels or wheels_verified(original, saved, source, after))
                and draft.watermark_summary(saved) == draft.watermark_summary(original)
                and (not check_channels or channels_preserved(original, saved))):
            player.check()
            if copy_filter:
                result["filter_id"] = timeline.tracks(resolved)[0][idx]["filter"]["id"]
            return {**result, "status": "verified", "backup": backup}
    raise gui.StudioError(f"Unconfirmed property paste. Check both clips before retrying. Backup: {backup}")
