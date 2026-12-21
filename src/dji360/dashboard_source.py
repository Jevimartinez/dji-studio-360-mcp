"""Confirm the data source of a native General dashboard and switch through its popup."""
from __future__ import annotations

import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Literal

from . import dashboard, draft, filters, framing, gui, labels, media, studio_ui as ui, timeline
from .playback import Player

Action = Literal["import", "video", "select"]


def validate(data):
    if (len(data) < 15 or data[0] not in (12, 14) or data[8:12] != b".FIT"
            or data[0]+int.from_bytes(data[4:8], "little")+2 != len(data)):
        raise ValueError("Expected a complete local FIT activity file")
    return len(data)


def source(file):
    path = Path(media.source(file, (".fit",)))
    if not 15 <= path.stat().st_size <= 16*1024*1024:
        raise ValueError("Use a FIT activity up to 16 MiB")
    data = path.read_bytes()
    validate(data)
    return path, data


def prepare(st, pid, clip_id, dashboard_id):
    before = filters.read(pid)
    idx, active = dashboard.target(before, clip_id, "status", dashboard_id, None, False)
    if not dashboard_id or not active["enabled"]:
        raise ValueError("Confirm the ID of an enabled dashboard")
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    framing.select(st, pid, clip_id)
    filters.guard(st, player, before, idx)
    dashboard.open_panel(st, player, before, idx)
    right, _ = dashboard.controls(st, active)
    filters.guard(st, player, before, idx)
    return player, before, idx, active, right


def open_button(st, player, before, idx, right, align=False):
    box = (right+132, 187, right+277, 211) if align else (right+21, 187, right+124, 211)
    items = [i for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"] and i["box"] == box]
    label = "dashboard alignment" if align else "dashboard source"
    if len(items) != 1 or not any(gui.matches(label, t) for t, _ in st.ocr(box, 3)):
        raise gui.StudioError("Cannot verify the dashboard data control")
    for _ in range(3):
        filters.guard(st, player, before, idx)
        if not any(gui.matches(label, t) for t, _ in st.ocr(box, 3)):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *ui.center(box), hover=.15)
        time.sleep(.85)
        if ui.identity(st) != player.state:
            return
    raise gui.StudioError("Studio did not open the dashboard popup")


def popup(st, player, before, right):
    state = ui.identity(st)
    area = (right-236, 216, right+124, 614)
    if (state[:2] != player.state[:2] or state[3:5] != player.state[3:5] or state[-1] != (area,)
            or ui.file_dialog(st) or filters.read(player.pid) != before):
        raise gui.StudioError("Expected only the dashboard data source dialog")
    lines = st.ocr(area, 3)
    for name, y in (("dashboard fit", 301), ("dashboard video", 416)):
        if not any(gui.matches(name, t) and abs(ui.center(b)[1]-y) <= 6 for t, b in lines):
            raise gui.StudioError("Cannot identify the FIT and video choices")
    return state, lines


def saved_source(doc, dashboard_id):
    hits = [n for n in doc["data"]["nodes"] if n.get("id") == dashboard_id and n["__type__"] == "CustomRenderFilter"]
    if len(hits) != 1:
        raise gui.StudioError("Cannot verify the saved dashboard")
    return json.loads(hits[0]["custom_data"]).get("fitDataPath")


def verified(before, after, idx, external):
    expected = deepcopy(before)
    rows = timeline.tracks(after)
    if len(rows) != 1 or len(rows[0]) <= idx:
        return False
    current = rows[0][idx].get("dashboard")
    item = timeline.tracks(expected)[0][idx]
    if (not current or not current["enabled"] or not current["linked"]
            or current["id"] != item["dashboard"]["id"] or current["external_data"] != external):
        return False
    item["dashboard"] = current
    return expected == after


def choice(lines, right, action, path):
    if action == "video":
        return right-184, 423
    rows = [box for name, box in lines if box[1] > 460 and labels.key(name) == labels.key(path.name)]
    if action == "import":
        if rows:
            raise ValueError("This filename is visible. Use select or supply a unique file.")
        return right-50, 301
    if len(rows) != 1 or not 485 <= rows[0][1] <= 555:
        raise gui.StudioError("Show a single matching FIT filename in the data source dialog")
    return right-184, ui.center(rows[0])[1]-10


def change(st, pid, clip_id, dashboard_id, action, file=None):
    if action not in ("import", "video", "select") or (file is None) != (action == "video"):
        raise ValueError("Import and select require a trusted local FIT file. Omit file for video.")
    external = action != "video"
    path, data = source(file) if external else (None, None)
    player, before, idx, active, right = prepare(st, pid, clip_id, dashboard_id)
    if active["external_data"] == external:
        if external:
            saved = saved_source(draft.load(pid)[1], dashboard_id)
            if not saved or Path(saved) != path:
                raise ValueError("Return to the video source before switching activity files")
        return {"status": "unchanged", "dashboard": active, "clip_id": clip_id}
    backup = str(draft.backup(pid))
    open_button(st, player, before, idx, right)
    state, lines = popup(st, player, before, right)
    try:
        point = choice(lines, right, action, path)
        if path and source(path)[1] != data:
            raise gui.StudioError(ui.STALE)
    except (ValueError, OSError, gui.StudioError):
        if ui.identity(st) == state:
            st.click(right+100, 236)
        raise
    if ui.identity(st) != state or filters.read(pid) != before:
        raise gui.StudioError(ui.STALE)
    st.click(*point)
    if action == "import":
        ui.pick_open_file(st, pid, str(path))
    deadline = time.monotonic()+35
    while time.monotonic() < deadline:
        time.sleep(.6)
        doc = draft.load(pid)[1]
        after = draft.summarize(doc)
        if after == before:
            continue
        if not verified(before, after, idx, external):
            break
        if ui.identity(st) != player.state:
            continue
        saved = saved_source(doc, dashboard_id)
        if (external and (not saved or Path(saved) != path or source(path)[1] != data)
                or not external and saved not in ("videoSource", "", None)):
            break
        current = timeline.tracks(after)[0][idx]["dashboard"]
        framing.select(st, pid, clip_id)
        dashboard.open_panel(st, player, after, idx)
        _, grid = dashboard.controls(st, current)
        filters.guard(st, player, after, idx)
        return {"status": "verified", "dashboard": current, "clip_id": clip_id, "indicators": grid, "backup": backup}
    raise gui.StudioError(f"Unconfirmed dashboard source. Inspect Studio before retrying. Backup: {backup}")
