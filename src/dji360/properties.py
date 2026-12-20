"""Selective Paste Properties through Studio's clip context menu."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import clip_menu, draft, gui, native, studio_ui as ui, timeline

Section = Literal["wheels", "hsl", "light", "color", "effect", "skin", "face", "makeup", "body"]
# Checkbox positions in the collapsed panorama properties dialog, including offscreen groups.
INDEX = {"wheels": 5, "hsl": 6, "light": 8, "color": 9, "effect": 10,
         "skin": 12, "face": 16, "makeup": 24, "body": 28}
LEAVES = {"wheels": (5,), "hsl": (6,), "light": (8,), "color": (9,), "effect": (10,),
          "skin": (13, 14, 15), "face": tuple(range(17, 24)), "makeup": (25, 26, 27), "body": (29, 30)}
FIELDS = {"light": draft.BASIC_FIELDS[:7], "color": draft.BASIC_FIELDS[7:11], "effect": draft.BASIC_FIELDS[11:],
          "skin": tuple(draft.BEAUTY)[:3], "face": tuple(draft.BEAUTY)[3:10],
          "makeup": tuple(draft.BEAUTY)[10:13], "body": tuple(draft.BEAUTY)[13:]}


def plan(old, source_id, target_id, sections):
    if (source_id == target_id or not sections or not set(sections) <= INDEX.keys()
            or len(set(sections)) != len(sections)):
        raise ValueError("Choose distinct source and target clips and unique property sections")
    si = clip_menu.index_of(old, source_id)
    ti = clip_menu.index_of(old, target_id)
    expected = deepcopy(old)
    clips = timeline.tracks(expected)[0]
    source, target = clips[si], clips[ti]
    for name in sections:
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


def checkboxes(st):
    items = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox"]
    if len(items) != 34 or not all(i["enabled"] and "checked" in i for i in items):
        raise gui.StudioError("Expected the collapsed OSV Paste Properties dialog")
    return items


def selected(items):
    return {i for leaf in LEAVES.values() for i in leaf if items[i]["checked"]} | {
        i for i in (1, 2, 3, 32) if items[i]["checked"]}


def paste(st, pid, source_id, target_id, sections):
    old = draft.summarize(draft.load(pid)[1])
    expected = plan(old, source_id, target_id, sections)
    result = {"source_id": source_id, "target_id": target_id, "sections": sections}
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

    def toggle(index):
        items = checkboxes(st)
        x, y = ui.center(items[index]["box"])
        if index != 33 and y > bottom-round(108*scale):
            guard()
            st.wheel(x, top+round(230*scale), -6)
            time.sleep(.65)
            items = checkboxes(st)
            x, y = ui.center(items[index]["box"])
        if not (left < x < right and top+55*scale < y < bottom-(20 if index == 33 else 98)*scale):
            raise gui.StudioError("Requested property is outside the visible panel")
        guard()
        # Qt TogglePattern alone can change a mark without updating the child properties.
        st._send(state[2], x, y, hover=.06)
        time.sleep(.4)

    submit = False
    footer = left+round(380*scale), bottom-round(76*scale), right, bottom
    try:
        for _ in range(2):
            if not selected(checkboxes(st)):
                break
            toggle(33)
        if selected(checkboxes(st)):
            raise gui.StudioError("Cannot clear Studio's previous property choices")
        wanted = set()
        for name in sorted(sections, key=INDEX.get):
            toggle(INDEX[name])
            wanted.update(LEAVES[name])
            if selected(checkboxes(st)) != wanted:
                raise gui.StudioError(f"Cannot confirm the {name} property selection")
        point = native._find(st, footer, "paste", contrast=True)
        guard()
        if not point or selected(checkboxes(st)) != wanted:
            raise gui.StudioError("Cannot verify Paste")
        submit = True
        st._send(state[2], *point, hover=.08)
    finally:
        if not submit and ui.identity(st) == state:
            cancel = native._find(st, footer, "cancel still", contrast=True)
            if cancel:
                st._send(state[2], *cancel, hover=.06)
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.4)
        if not st.overlay() and not st.dialogs() and draft.summarize(draft.load(pid)[1]) == expected:
            player.check()
            return {**result, "status": "verified", "backup": backup}
    raise gui.StudioError(f"Unconfirmed property paste. Check both clips before retrying. Backup: {backup}")
