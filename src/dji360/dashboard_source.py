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
    framing.select_ids(st, pid, [clip_id], soundtrack=True)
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


def catalog():
    """Compare full registered paths internally, even for entries outside the viewport."""
    rows = draft._db_rows("SELECT filePath, fileName, fileDate, fileMD5 FROM fitDataList ORDER BY rowid")
    for path, name, stamp, key in rows:
        if (not all(isinstance(value, str) and value for value in (path, name, stamp, key))
                or Path(path).name != name or Path(name).suffix.lower() != ".fit"):
            raise gui.StudioError("Cannot verify the Studio activity list")
    return rows


def registered(rows, path, importing=False):
    matches = [row for row in rows if labels.key(gui.norm_text(row[1])) == labels.key(gui.norm_text(path.name))]
    if importing:
        if matches:
            raise ValueError("This filename is already listed. Select it or use a unique filename.")
    elif len(matches) != 1 or Path(matches[0][0]) != path:
        raise ValueError("Confirm the exact path and a unique FIT filename in Studio")


def popup(st, player, before, right):
    state = ui.identity(st)
    area = (right-236, 216, right+124, 614)
    if (state[:2] != player.state[:2] or state[3:5] != player.state[3:5] or state[-1] != (area,)
            or ui.file_dialog(st) or filters.read(player.pid) != before):
        raise gui.StudioError("Expected only the dashboard data source dialog")
    lines = st.ocr(area, 3)
    buttons = [i["box"] for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"]]
    if (not any(gui.matches("dashboard fit", t) and abs(ui.center(b)[1]-301) <= 6 for t, b in lines)
            or buttons.count((right+92, 228, right+108, 244)) != 1
            or buttons.count((right-208, 281, right+95, 344)) != 1):
        raise gui.StudioError("Cannot verify the FIT import and close buttons")
    return state, lines


def video_visible(lines):
    return any(gui.matches("dashboard video", t) and abs(ui.center(b)[1]-416) <= 6 for t, b in lines)


def listed_row(lines, right, path):
    rows = [box for text, box in lines if 418 <= box[1] <= 567
            and abs(box[0]-(right-163)) <= 4 and text.casefold() == gui.norm_text(path.name).casefold()]
    if len(rows) > 1:
        raise gui.StudioError("Ambiguous FIT filename in the activity list")
    return ui.center(rows[0])[1]-10 if rows else None


def row_button(st, right, y):
    buttons = [i["box"] for i, c in ui.controls(st) if i["role"] == "Button" and i["enabled"]
               and c.ClassName == "QQuickImage" and i["box"][0] == right+60
               and i["box"][2] == right+76 and i["box"][3]-i["box"][1] == 16
               and abs(ui.center(i["box"])[1]-y) <= 2]
    if len(buttons) != 1:
        raise gui.StudioError("Cannot verify the activity row")
    return ui.center(buttons[0])


def locate(st, player, before, right, action, path, entries):
    """Studio opens scrolled to the active FIT, sometimes hiding the video option."""
    state, lines = popup(st, player, before, right)
    seen = set()
    from_top = False
    for _ in range(min(64, len(entries)+3)):
        if action == "import" or (action == "video" and video_visible(lines)):
            return state, choice(lines, right, action, path)
        if action == "select" and listed_row(lines, right, path) is not None:
            point = choice(lines, right, action, path)
            row_button(st, right, point[1])
            return state, point
        from_top = from_top or video_visible(lines)
        signature = from_top, tuple((text, box[1]) for text, box in lines if 398 <= box[1] <= 570)
        if signature in seen:
            break
        seen.add(signature)
        if ui.identity(st) != state or catalog() != entries:
            raise gui.StudioError(ui.STALE)
        st.wheel(right-78, 500, -1 if from_top else 8)
        time.sleep(.65)
        current, lines = popup(st, player, before, right)
        if current != state:
            raise gui.StudioError(ui.STALE)
    raise gui.StudioError("Cannot locate a fully visible, unique data source")


def saved_source(doc, dashboard_id):
    hits = [n for n in doc["data"]["nodes"] if n.get("id") == dashboard_id and n["__type__"] == "CustomRenderFilter"]
    if len(hits) != 1:
        raise gui.StudioError("Cannot verify the saved dashboard")
    return json.loads(hits[0]["custom_data"]).get("fitDataPath")


def verified(before, after, idx, external):
    expected = deepcopy(before)
    rows = timeline.tracks(after)
    if len(rows) != len(timeline.tracks(before)) or len(rows[0]) <= idx:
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
        if not video_visible(lines):
            raise gui.StudioError("Video data source is not visible")
        return right-184, 423
    if action == "import":
        if any(labels.key(text) == labels.key(path.name) for text, box in lines if box[1] >= 398):
            raise ValueError("This filename is visible. Use select or supply a unique file.")
        return right-50, 301
    y = listed_row(lines, right, path)
    if y is None:
        raise gui.StudioError("Show a single matching FIT filename in the data source dialog")
    return right-184, y


def change(st, pid, clip_id, dashboard_id, action, file=None):
    if action not in ("import", "video", "select") or (file is None) != (action == "video"):
        raise ValueError("Import and select require a trusted local FIT file. Omit file for video.")
    external = action != "video"
    path, data = source(file) if external else (None, None)
    player, before, idx, active, right = prepare(st, pid, clip_id, dashboard_id)
    original = draft.load(pid)[1]
    protected = dashboard.protected_nodes(original, clip_id, active, action)
    previous = saved_source(original, dashboard_id)
    if active["external_data"] == external and (not external or previous and Path(previous) == path):
        return {"status": "unchanged", "dashboard": active, "clip_id": clip_id}
    entries = catalog()
    if external:
        registered(entries, path, action == "import")
    backup = str(draft.backup(pid))
    open_button(st, player, before, idx, right)
    state, _ = popup(st, player, before, right)
    try:
        current, point = locate(st, player, before, right, action, path, entries)
        if path and source(path)[1] != data:
            raise gui.StudioError(ui.STALE)
        fresh, lines = popup(st, player, before, right)
        if (current != state or fresh != state or choice(lines, right, action, path) != point
                or catalog() != entries or saved_source(draft.load(pid)[1], dashboard_id) != previous):
            raise gui.StudioError(ui.STALE)
        if action == "select":
            row_button(st, right, point[1])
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
        # Two recordings can expose the same metrics and timing. Their paths
        # are deliberately absent from the public summary.
        saved = saved_source(doc, dashboard_id)
        if after == before and saved == previous:
            continue
        if not verified(before, after, idx, external):
            break
        if ui.identity(st) != player.state:
            continue
        if (external and (not saved or Path(saved) != path or source(path)[1] != data)
                or not external and saved not in ("videoSource", "", None)):
            break
        current = timeline.tracks(after)[0][idx]["dashboard"]
        if dashboard.protected_nodes(doc, clip_id, current, action) != protected:
            break
        framing.select_ids(st, pid, [clip_id], soundtrack=True)
        dashboard.open_panel(st, player, after, idx)
        _, grid = dashboard.controls(st, current)
        filters.guard(st, player, after, idx)
        return {"status": "verified", "dashboard": current, "clip_id": clip_id, "indicators": grid, "backup": backup}
    raise gui.StudioError(f"Unconfirmed dashboard source. Inspect Studio before retrying. Backup: {backup}")
