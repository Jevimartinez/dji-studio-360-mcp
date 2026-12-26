"""Selective Paste Properties through Studio's clip context menu."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import clip_menu, draft, gui, image_controls, native, studio_ui as ui, timeline

Section = Literal["chromatic", "stitching", "spherical_correction",
                  "wheels", "hsl", "light", "color", "effect", "skin", "face", "makeup", "body",
                  "beauty_smooth", "beauty_brightness", "beauty_tan", "beauty_slim_face",
                  "beauty_eyes", "beauty_eye_bags", "beauty_nose", "beauty_mouth", "beauty_teeth",
                  "beauty_chin", "beauty_lipstick", "beauty_blush", "beauty_eyebrows",
                  "beauty_legs", "beauty_head"]
# Checkbox positions in the collapsed panorama properties dialog, including offscreen groups.
IMAGE = {"chromatic": 1, "stitching": 2, "spherical_correction": 3}
INDEX = {**IMAGE, "wheels": 5, "hsl": 6, "light": 8, "color": 9, "effect": 10,
         "skin": 12, "face": 16, "makeup": 24, "body": 28}
LEAVES = {**{k: (v,) for k, v in IMAGE.items()},
          "wheels": (5,), "hsl": (6,), "light": (8,), "color": (9,), "effect": (10,),
          "skin": (13, 14, 15), "face": tuple(range(17, 24)), "makeup": (25, 26, 27), "body": (29, 30)}
FIELDS = {"light": draft.BASIC_FIELDS[:7], "color": draft.BASIC_FIELDS[7:11], "effect": draft.BASIC_FIELDS[11:],
          "skin": tuple(draft.BEAUTY)[:3], "face": tuple(draft.BEAUTY)[3:10],
          "makeup": tuple(draft.BEAUTY)[10:13], "body": tuple(draft.BEAUTY)[13:]}


for group in ("skin", "face", "makeup", "body"):
    for field, position in zip(FIELDS[group], LEAVES[group], strict=True):
        name = "beauty_"+field
        INDEX[name] = position
        LEAVES[name] = (position,)
        FIELDS[name] = (field,)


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


def plan(old, source_id, target_id, sections):
    if (source_id == target_id or not sections or not set(sections) <= INDEX.keys()
            or len(set(sections)) != len(sections)):
        raise ValueError("Choose distinct source and target clips and unique property sections")
    leaves = [index for name in sections for index in LEAVES[name]]
    if len(leaves) != len(set(leaves)):
        raise ValueError("Choose either a Beauty group or individual entries within that group")
    si = clip_menu.index_of(old, source_id)
    ti = clip_menu.index_of(old, target_id)
    expected = deepcopy(old)
    clips = timeline.tracks(expected)[0]
    source, target = clips[si], clips[ti]
    for name in sections:
        if name in IMAGE:
            copy_image(source, target, name)
            continue
        if name in ("wheels", "hsl"):
            group = name
        else:
            group = "basic" if name in ("light", "color", "effect") else "beauty"
        if not source[group]["enabled"] or not target[group]["enabled"]:
            raise ValueError(f"Enable {group} on both clips before pasting")
        if name == group:
            target[group] = deepcopy(source[group])
        else:
            for field in FIELDS[name]:
                target[group][field] = source[group][field]
    return expected


def validate_layout(items, area, scale, rows):
    """Match the visible and offscreen columns, returning stable logical checkbox IDs."""
    if len(items)-len(rows) not in (31, 33) or not all(i["enabled"] and "checked" in i for i in items):
        raise gui.StudioError("Expected the collapsed OSV Paste Properties dialog")
    left, top, _, _ = area
    # Studio removes disabled corrections and renumbers every later checkbox.
    # Pin the start of Adjust to logical index 4 regardless of the visible Image rows.
    tail = items[1+len(rows):-1]
    boxes = {0: items[0], -1: items[-1], **dict(zip(rows, items[1:]))}
    boxes.update(enumerate(tail, 4))

    def check(i, dx, dy):
        x, y = ui.center(boxes[i]["box"])
        if abs(x-left-dx*scale) > 3 or abs(y-top-dy*scale) > 3:
            raise gui.StudioError("Unexpected Paste Properties checkbox positions")

    for index, dx in ((0, 48), (4, 232), (11, 416), (31, 600)):
        check(index, dx, 84)
    for position, i in enumerate(rows):
        check(i, 48, 118+28*position)
    for i in range(5, 11):
        check(i, 232 if i < 8 else 252, 118+28*(i-5))
    first_y = (ui.center(boxes[12]["box"])[1]-top)/scale
    if not -175 <= first_y <= 121:
        raise gui.StudioError("Unexpected Beauty scroll position")
    for i in range(12, 31):
        check(i, 416 if i in (12, 16, 24, 28) else 436, first_y+28*(i-12))
    check(32, 600, 118)
    if 34 in boxes:
        check(33, 784, 84)
        check(34, 784, 118)
    check(-1, 36, 416)
    return boxes


def selected(boxes):
    leaves = {i for leaf in LEAVES.values() for i in leaf}
    # Perspective and the optional Dashboard must stay clear even when off screen.
    return {i for i in (leaves | {32, 34}) & boxes.keys() if boxes[i]["checked"]}


def paste(st, pid, source_id, target_id, sections, *, preview=False):
    old = draft.summarize(draft.load(pid)[1])
    expected = plan(old, source_id, target_id, sections)
    source = timeline.tracks(old)[0][clip_menu.index_of(old, source_id)]
    rows = image_rows(source["image"])
    skipped = [name for name in sections if name in IMAGE and IMAGE[name] not in rows]
    result = {"source_id": source_id, "target_id": target_id, "sections": sections, "unavailable": skipped}
    if preview:
        idx = clip_menu.index_of(old, target_id)
        before, after = (timeline.tracks(doc)[0][idx] for doc in (old, expected))
        changes = {}
        for group in ("image", "basic", "beauty", "wheels", "hsl"):
            if before.get(group) != after.get(group):
                changes[group] = {field: {"before": before[group][field], "after": value}
                                  for field, value in after[group].items() if before[group][field] != value}
        return {**result, "status": "preview", "changes": changes}
    if expected == old:
        return {**result, "status": "unchanged"}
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
        if ui.identity(st) != state or draft.summarize(draft.load(pid)[1]) != old:
            raise gui.StudioError(ui.STALE)

    def read():
        items = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox"]
        return validate_layout(items, area, scale, rows)

    def toggle(index):
        items = read()
        x, y = ui.center(items[index]["box"])
        # Small steps keep the first clipped row from slipping under the fixed header.
        if 12 <= index <= 30:
            for _ in range(8):
                if top+108*scale <= y <= top+352*scale:
                    break
                guard()
                st.wheel(x, top+round(230*scale), -1 if y > top+352*scale else 1)
                time.sleep(.65)
                items = read()
                x, y = ui.center(items[index]["box"])
            else:
                raise gui.StudioError("Cannot reveal the requested Beauty setting")
        if not (left < x < right and top+55*scale < y < bottom-(20 if index == -1 else 98)*scale):
            raise gui.StudioError("Requested property is outside the visible panel")
        guard()
        # Qt TogglePattern alone can change a mark without updating the child properties.
        st._send(state[2], x, y, hover=.06)
        time.sleep(.4)

    submit = False
    footer = left+round(380*scale), bottom-round(76*scale), right, bottom
    try:
        for _ in range(2):
            if not selected(read()):
                break
            toggle(-1)
        if selected(read()):
            raise gui.StudioError("Cannot clear Studio's previous property choices")
        wanted = set()
        for name in sorted(sections, key=INDEX.get):
            if name in skipped:
                continue
            toggle(INDEX[name])
            wanted.update(LEAVES[name])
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
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.4)
        if not st.overlay() and not st.dialogs() and draft.summarize(draft.load(pid)[1]) == expected:
            player.check()
            return {**result, "status": "verified", "backup": backup}
    raise gui.StudioError(f"Unconfirmed property paste. Check both clips before retrying. Backup: {backup}")
