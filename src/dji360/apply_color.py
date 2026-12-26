"""Operate the Apply to all button in a single native Adjust section."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import beauty, curves, draft, effects, framing, gui, image_controls, studio_ui as ui, timeline

Section = Literal["basic", "curves", "hsl", "wheels", "beauty", "filter"]
FILTERS = {"basic": "ColorAdjustFilter", "curves": "CurveColorFilter", "hsl": "HslFilter", "wheels": "PrimaryWheelsFilter",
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
        if section == "wheels":
            # A Log-only source may also acquire an empty Primary counterpart.
            content.pop("__type__", None)
            log = [f["v"] for f in node.get("filters", []) if f["k"] == "LogWheelsFilter"]
            if len(log) > 1:
                raise gui.StudioError("Ambiguous Log wheel settings")
            # Studio materializes an empty Log filter on the destination even
            # when only Primary has been edited on the source.
            if log:
                settings = {k: v for k, v in by[log[0]].items() if k not in ignore and k != "__type__"}
                if settings:
                    content["log_wheels"] = settings
        result.append(content)
    return result


def has_saved_wheels(doc, clip_id):
    clip = next(node for node in doc["data"]["nodes"] if node["id"] == clip_id)
    return any(row["k"] in ("PrimaryWheelsFilter", "LogWheelsFilter") for row in clip.get("filters", []))


def plan(clips, ids, idx, section):
    if (len(clips) < 2 or [c["clip_id"] for c in clips] != ids or len(ids) != len(set(ids))
            or any(c["type"] not in ("PanoramaVideo", "VideoClip") for c in clips)):
        raise ValueError("Confirm the entire video track by listing every video clip ID in timeline order")
    if section not in FILTERS or not clips[idx].get(section, {}).get("enabled"):
        raise ValueError("Select an enabled color section")
    if section == "filter":
        for clip in clips:
            if "filter" in clip and not clip["filter"].get("linked"):
                raise ValueError("Confirm all existing filter links first")
    return clips[idx][section]


def button(st, scale, section):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    label = "basic correction" if section == "basic" else section
    checks = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox" and i["box"][0] > right
              and top <= i["box"][1] < bottom and gui.matches(label, i.get("name", ""))]
    if len(checks) != 1 or not checks[0]["enabled"] or not checks[0].get("checked"):
        raise gui.StudioError("Cannot verify the active adjustment")
    x, y = checks[0]["box"][0], ui.center(checks[0]["box"])[1]
    area = x+round(151*scale), y-round(16*scale), x+round(261*scale), y+round(15*scale)
    if section in ("basic", "beauty"):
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
    if not rows or len(rows[0]) != len(clips):
        return False
    seen = set()
    for i, clip in enumerate(clips):
        clip[section] = deepcopy(source)
        if section == "wheels":
            clip["log_wheels"] = deepcopy(clips[idx]["log_wheels"])
        if section == "filter":
            # Studio creates a separate StyleFilter on every shot, including the source.
            identifier = rows[0][i].get(section, {}).get("id")
            if not identifier or identifier in seen:
                return False
            seen.add(identifier)
            clip[section]["id"] = identifier
    return expected == after


def protected(doc, ids, section, retained):
    if section == "filter":
        for key in ids:
            keep = effects.protected_nodes(doc, key, "apply", style=True, retained=retained)
            doc = {"data": {"nodes": list(keep.values())}}
        return keep
    return image_controls.protected_nodes(doc, ids, "both_wheels" if section == "wheels" else section)


def preserved(original, saved, ids, section):
    def assets(doc):
        return {n["id"] for n in doc["data"]["nodes"] if n["__type__"] == "Asset"}

    retained = assets(original) & assets(saved) if section == "filter" else ()
    before = protected(original, ids, section, retained)
    after = protected(saved, ids, section, retained)
    return image_controls.preserved(before, after, "both_wheels" if section == "wheels" else section)


def apply(st, pid, clip_id, ids, section, preview=False):
    inspector = "beauty" if section == "beauty" else "adjust"
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, inspector, allow_flat=True)
    source = plan(clips, ids, idx, section)
    frame = player.frame()
    if section == "beauty":
        beauty.scroll(st, player, False)
        if beauty.read(st, player.scale) != source:
            raise gui.StudioError(ui.STALE)
    else:
        curves.tab(st, pid, section)
        if section == "basic":
            image_controls.scroll_image(st, player, bottom=False)
            if image_controls.read_levels(st) != source:
                raise gui.StudioError(ui.STALE)
    doc = draft.load(pid)[1]
    if draft.summarize(doc) != old:
        raise gui.StudioError(ui.STALE)
    before = payloads(doc, clips, section)
    # Reset All leaves an explicit pair of empty filters. This is a valid
    # source for clearing other shots even though there are no channel values.
    if not before[idx] and not (section == "wheels" and has_saved_wheels(doc, clip_id)):
        raise gui.StudioError("Set the source adjustment before applying it to other clips")
    result = {"source_id": clip_id, "clip_ids": ids, "section": section}
    expected = [before[idx]] * len(ids)
    protected(doc, ids, section, ())
    if preview:
        player.check()
        if (player.running() or player.frame() != frame or draft.load(pid)[1] != doc
                or framing.video_selection(st, old, player.scale)[1] != [idx]):
            raise gui.StudioError(ui.STALE)
        changed = [key for key, current in zip(ids, before) if current != before[idx]]
        if section == "wheels":
            result["source_log_wheels"] = clips[idx]["log_wheels"]
        return {**result, "status": "preview", "different_clip_ids": changed, "source": source}
    if before == expected:
        return {**result, "status": "unchanged"}
    original = doc
    backup = str(draft.backup(pid))
    # Studio can consume the first click as hover. Never repeat a confirmed
    # click, or retry after a notification or a partial save.
    for attempt in range(3):
        point = button(st, player.scale, section)
        player.check()
        doc = draft.load(pid)[1]
        if doc != original:
            if attempt:
                break
            raise gui.StudioError(ui.STALE)
        if (player.running() or player.frame() != frame
                or framing.video_selection(st, old, player.scale)[1] != [idx]):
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
            if (verified(old, draft.summarize(saved), section, idx)
                    and payloads(saved, clips, section) == expected
                    and preserved(original, saved, ids, section)):
                # The success notification briefly appears as a modal Qt popup.
                if not st.dialogs():
                    player.check()
                    if player.running() or player.frame() != frame:
                        break
                    return {**result, "status": "verified", "backup": backup}
        except (ValueError, OSError):
            continue
    raise gui.StudioError(f"Unconfirmed Apply to all. Check each clip before retrying. Backup: {backup}")
