"""Inspect Studio's shared FIT list and remove an unused registration through its row button."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Literal

from . import dashboard_source as source, draft, filters, gui, studio_ui as ui

Action = Literal["list", "remove"]


def describe(entries, saved, include_filenames):
    rows = []
    for path, name, _, _ in entries:
        item = {"selected": bool(saved and Path(path) == Path(saved))}
        if include_filenames:
            item["filename"] = name
        rows.append(item)
    return {"shared_library": True, "count": len(rows), "activities": rows,
            "source": "video" if saved in (None, "", "videoSource") else "activity",
            "source_listed": any(item["selected"] for item in rows)}


def references(path):
    """Count saved local Nova projects with a dashboard pointing to this file."""
    used = checked = 0
    for project in draft.list_projects():
        if project.format == "unavailable":
            raise gui.StudioError("Cannot check references in unavailable Studio project storage")
        if project.format != "nova":
            continue
        if Path(project.path) != draft.project_dir(project.id):
            raise gui.StudioError("Cannot check a relocated project for activity references")
        nodes = draft.load(project.id)[1]["data"]["nodes"]
        checked += 1
        for node in nodes:
            if node.get("__type__") != "CustomRenderFilter":
                continue
            try:
                saved = json.loads(node["custom_data"]).get("fitDataPath")
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise gui.StudioError("Cannot check an existing dashboard for activity references") from exc
            if saved and Path(saved) == path:
                used += 1
                break
    return used, checked


def validate(action, file, include_filenames, confirm, expected_preview):
    if action == "list":
        if file is not None or confirm or expected_preview is not None:
            raise ValueError("List accepts only the project, clip and dashboard IDs and include_filenames")
    elif action != "remove" or not file or include_filenames:
        raise ValueError("Use remove with an exact local FIT path and omit include_filenames")
    elif (confirm and not expected_preview) or (not confirm and expected_preview is not None):
        raise ValueError("Preview removal first, then pass both confirm and expected_preview")


def token(pid, clip_id, dashboard_id, frame, entries, path, content, counts):
    request = [pid, clip_id, dashboard_id, frame, entries, str(path),
               hashlib.sha256(content).hexdigest(), counts]
    return hashlib.sha256(json.dumps(request).encode()).hexdigest()


def trash_icon(image, point):
    """Match the lid, hollow centre, side walls and base inside the native 16 px button."""
    x, y = point
    gray = image.crop((x-8, y-8, x+8, y+8)).convert("L")
    background = gray.getpixel((0, 0))
    solid = [(6, 2), (9, 2), (4, 7), (11, 7), (4, 11), (11, 11), (6, 12), (9, 12)]
    empty = [(7, 7), (8, 10), (1, 8), (14, 8), (8, 15)]
    return (all(gray.getpixel(p) >= background+20 for p in solid)
            and all(abs(gray.getpixel(p)-background) <= 10 for p in empty))


def remove_point(st, lines, right, path):
    y = source.choice(lines, right, "select", path)[1]
    point = source.row_button(st, right, y)
    # The left radio must be inactive. Studio removes the row immediately.
    image = st.shot()
    if not trash_icon(image, point):
        raise gui.StudioError("Cannot verify the activity trash icon")
    red, green, blue = image.getpixel((right-184, point[1]))[:3]
    if not (45 <= red <= 100 and max(red, green, blue)-min(red, green, blue) <= 12):
        raise gui.StudioError("Cannot confirm an unselected FIT activity")
    return point


def change(st, pid, clip_id, dashboard_id, action="list", file=None, include_filenames=False,
           confirm=False, expected_preview=None):
    validate(action, file, include_filenames, confirm, expected_preview)
    path, content = source.source(file) if file else (None, None)
    if path and Path(file) != path:
        raise ValueError("Use the original, unlinked FIT path")
    entries = source.catalog()
    if path:
        source.registered(entries, path)
    player, before, idx, active, right = source.prepare(st, pid, clip_id, dashboard_id)
    frame = player.frame()
    saved = source.saved_source(draft.load(pid)[1], dashboard_id)
    if path and active["external_data"]:
        raise ValueError("Return this shot to video data before managing activity registrations")
    counts = references(path) if path else None
    if path:
        preview = token(pid, clip_id, dashboard_id, frame, entries, path, content, counts)
        if confirm and expected_preview != preview:
            raise gui.StudioError("The activity or project changed. Preview removal again")
        if confirm and (counts[0] or not counts[1]):
            raise gui.StudioError("Cannot remove an activity referenced by a saved project")

    def guard(expected):
        if (source.catalog() != expected or filters.read(pid) != before
                or source.saved_source(draft.load(pid)[1], dashboard_id) != saved
                or path and source.source(path)[1] != content):
            raise gui.StudioError(ui.STALE)

    guard(entries)
    source.open_button(st, player, before, idx, right)
    state, _ = source.popup(st, player, before, right)
    expected = entries
    try:
        if path:
            current, _ = source.locate(st, player, before, right, "select", path, entries)
            fresh, lines = source.popup(st, player, before, right)
            if current != state or fresh != state:
                raise gui.StudioError(ui.STALE)
            point = remove_point(st, lines, right, path)
            guard(entries)
            if confirm:
                if references(path) != counts:
                    raise gui.StudioError(ui.STALE)
                fresh, lines = source.popup(st, player, before, right)
                if fresh != state or remove_point(st, lines, right, path) != point:
                    raise gui.StudioError(ui.STALE)
                guard(entries)
                if ui.identity(st) != state:
                    raise gui.StudioError(ui.STALE)
                expected = [entry for entry in entries if Path(entry[0]) != path]
                st.click(*point)
                for _ in range(20):
                    time.sleep(.4)
                    actual = source.catalog()
                    if actual != entries:
                        break
                if actual != expected:
                    raise gui.StudioError("Unconfirmed removal. Inspect the Studio activity list before retrying")
                guard(expected)
            result = {"status": "verified" if confirm else "preview", "shared_library": True,
                      "checked_projects": counts[1], "referencing_projects": counts[0],
                      "count": len(expected), "file_unchanged": True}
            if not confirm:
                result["preview"] = preview
        else:
            result = dict(describe(entries, saved, include_filenames), status="verified")
    finally:
        if ui.identity(st) == state:
            st.click(right+100, 236)
            time.sleep(.7)
    filters.guard(st, player, before, idx)
    guard(expected)
    if player.frame() != frame:
        raise gui.StudioError(ui.STALE)
    return result
