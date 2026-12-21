"""Operate the Apply to all button in a single native Adjust section."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import beauty, curves, draft, framing, gui, image_controls, studio_ui as ui, timeline

Section = Literal["curves", "hsl", "wheels", "beauty", "filter"]
FILTERS = {"curves": "CurveColorFilter", "hsl": "HslFilter", "wheels": "PrimaryWheelsFilter",
           "beauty": "BytedEffectsFilter", "filter": "StyleFilter"}


def payloads(doc, clips, section):
    # Compare complete curves including tangents, and HSL selections including custom swatches.
    by = {n["id"]: n for n in doc["data"]["nodes"]}
    ignore = {"id", "parent_id", "metadata_id", "resource_asset", "local_range", "layer"}
    result = []
    for clip in clips:
        node = by[clip["clip_id"]]
        ids = [f["v"] for f in node.get("filters", []) if f["k"] == FILTERS[section]]
        if len(ids) > 1:
            raise gui.StudioError("Ambiguous color filters")
        filter_node = by[ids[0]] if ids else {}
        content = {k: v for k, v in filter_node.items() if k not in ignore}
        if section == "filter" and filter_node:
            resource = by.get(filter_node.get("resource_asset"), {})
            if (not resource.get("locator") or resource.get("type") != 7
                    or ids[0] not in resource.get("ref_nodes", [])
                    or filter_node.get("parent_id") != clip["clip_id"]):
                raise gui.StudioError("Cannot verify the filter link")
            content["resource"] = resource["locator"]
        result.append(content)
    return result


def plan(clips, ids, idx, section):
    if (len(clips) < 2 or [c["clip_id"] for c in clips] != ids or len(ids) != len(set(ids))
            or any(c["type"] != "PanoramaVideo" for c in clips)):
        raise ValueError("Confirm the entire OSV track by listing every clip ID in timeline order")
    if section not in FILTERS or not clips[idx].get(section, {}).get("enabled"):
        raise ValueError("Select an enabled color section")
    if section == "filter":
        for clip in clips:
            if "filter" in clip and not clip["filter"].get("linked"):
                raise ValueError("Confirm all existing filter links first")
    return clips[idx][section]


def button(st, scale, section):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    checks = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox" and i["box"][0] > right
              and top <= i["box"][1] < bottom and gui.matches(section, i.get("name", ""))]
    if len(checks) != 1 or not checks[0]["enabled"] or not checks[0].get("checked"):
        raise gui.StudioError("Cannot verify the active adjustment")
    x, y = checks[0]["box"][0], ui.center(checks[0]["box"])[1]
    area = x+round(151*scale), y-round(16*scale), x+round(261*scale), y+round(15*scale)
    if section == "beauty":
        area = x+round(151*scale), bottom+round(25*scale), x+round(261*scale), bottom+round(58*scale)
    labels = [box for name, box in st.ocr(area, 3) if gui.matches("apply all", name)]
    if len(labels) != 1:
        raise gui.StudioError("Cannot locate Apply to all in this section")
    return ui.center(labels[0])


def verified(old, after, section, idx):
    expected = deepcopy(old)
    clips = timeline.tracks(expected)[0]
    source = clips[idx][section]
    rows = timeline.tracks(after)
    if len(rows) != 1 or len(rows[0]) != len(clips):
        return False
    seen = set()
    for i, clip in enumerate(clips):
        clip[section] = deepcopy(source)
        if section == "filter":
            # Studio creates a separate StyleFilter on every shot, including the source.
            identifier = rows[0][i].get(section, {}).get("id")
            if not identifier or identifier in seen:
                return False
            seen.add(identifier)
            clip[section]["id"] = identifier
    return expected == after


def apply(st, pid, clip_id, ids, section):
    inspector = "beauty" if section == "beauty" else "adjust"
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, inspector)
    source = plan(clips, ids, idx, section)
    if section == "beauty":
        beauty.scroll(st, player, False)
        if beauty.read(st, player.scale) != source:
            raise gui.StudioError(ui.STALE)
    else:
        curves.tab(st, pid, section)
    doc = draft.load(pid)[1]
    if draft.summarize(doc) != old:
        raise gui.StudioError(ui.STALE)
    before = payloads(doc, clips, section)
    if not before[idx]:
        raise gui.StudioError("Set the source adjustment before applying it to other clips")
    result = {"source_id": clip_id, "clip_ids": ids, "section": section}
    expected = [before[idx]] * len(ids)
    if before == expected:
        return {**result, "status": "unchanged"}
    backup = str(draft.backup(pid))
    # Studio can consume the first click as hover. Never repeat a confirmed
    # click, or retry after a notification or a partial save.
    for attempt in range(3):
        point = button(st, player.scale, section)
        player.check()
        doc = draft.load(pid)[1]
        if draft.summarize(doc) != old or payloads(doc, clips, section) != before:
            if attempt:
                break
            raise gui.StudioError(ui.STALE)
        if player.running() or framing.selection(st, clips, player.scale)[1] != [idx]:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.06)
        time.sleep(.65)
        if st.dialogs() or st.overlay():
            break
    end = time.monotonic()+16
    while time.monotonic() < end:
        time.sleep(.4)
        try:
            saved = draft.load(pid)[1]
            if verified(old, draft.summarize(saved), section, idx) and payloads(saved, clips, section) == expected:
                # The success notification briefly appears as a modal Qt popup.
                if not st.dialogs():
                    player.check()
                    return {**result, "status": "verified", "backup": backup}
        except (ValueError, OSError):
            continue
    raise gui.StudioError(f"Unconfirmed Apply to all. Check each clip before retrying. Backup: {backup}")
