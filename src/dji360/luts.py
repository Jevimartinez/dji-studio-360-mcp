"""Import and apply custom 3D LUT files through Studio's native Filters library."""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from typing import Literal

from . import draft, filter_library as library, filters, framing, gui, labels, media, studio_ui as ui
from .playback import Player

Action = Literal["list", "import", "apply"]
LIMIT = 16 * 1024 * 1024
UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.I)


def triple(parts):
    if len(parts) != 3:
        raise ValueError("Expected three LUT values")
    values = tuple(map(float, parts))
    if any(not math.isfinite(v) or abs(v) > 65504 for v in values):
        raise ValueError("Invalid LUT values")
    return values


def validate(data):
    size = None
    samples = 0
    headers = {}
    for raw in data.decode("utf-8-sig").splitlines():
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        if len(line) > 512 or "\0" in line:
            raise ValueError("Invalid LUT line")
        key, *args = line.split()
        if key in ("TITLE", "LUT_3D_SIZE", "DOMAIN_MIN", "DOMAIN_MAX"):
            if key in headers or samples:
                raise ValueError("Misplaced or repeated LUT header")
            if key == "LUT_3D_SIZE":
                if len(args) != 1 or not args[0].isdigit() or not 2 <= int(args[0]) <= 65:
                    raise ValueError("Use a 3D LUT grid size from 2 to 65")
                size = int(args[0])
            elif key.startswith("DOMAIN_"):
                headers[key] = triple(args)
            headers.setdefault(key, True)
        else:
            if size is None or samples >= size**3:
                raise ValueError("Expected a single 3D LUT table")
            triple([key, *args])
            samples += 1
    low = headers.get("DOMAIN_MIN", (0, 0, 0))
    high = headers.get("DOMAIN_MAX", (1, 1, 1))
    if not size or samples != size**3 or any(a >= b for a, b in zip(low, high)):
        raise ValueError("Incomplete LUT or invalid input domain")
    return size


def read(path):
    if path.resolve() != path.absolute() or not path.is_file():
        raise ValueError("Missing or linked LUT file")
    with path.open("rb") as handle:
        data = handle.read(LIMIT+1)
    if not 0 < len(data) <= LIMIT:
        raise ValueError("Use a nonempty LUT up to 16 MiB")
    return data


def catalog():
    index = draft.DJI_ROOT / "local_filter" / "data.json"
    if not index.exists():
        return {}
    rows = json.loads(read(index).decode("utf-8-sig"))["custom_filter"]
    result = {}
    for row in rows:
        key, name = row["slug"], row["name"]
        if (row.get("type") != "filter" or not UUID.fullmatch(key) or key in result
                or not name.isprintable() or not name.lower().endswith(".cube") or len(name) > 255):
            raise gui.StudioError("Unexpected local filter catalog entry")
        result[key] = name
    return result


def content(key):
    if not UUID.fullmatch(key):
        raise ValueError("Invalid LUT resource ID")
    return read(draft.DJI_ROOT / "local_filter" / key / "filter.cube")


def import_button(st, entries):
    if entries:
        hits = [i["box"] for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"]
                and gui.matches("import", i.get("name", "")) and i["box"][0:2] == (141, 96)]
    else:
        area = (133, 84, 430, min(820, st.rel(st.by_id("playerOverlay"))[3]+48))
        lines = st.ocr(area, 3)
        hits = [box for title, box in lines if labels.key(title) in ("importlut", "importarlut")]
        if not any(".cube" in text.casefold() for text, _ in lines):
            raise gui.StudioError("Cannot verify the empty LUT panel")
    if len(hits) != 1:
        raise gui.StudioError("Cannot identify the LUT import button")
    return ui.center(hits[0])


def existing(entries, path, data):
    for key, name in entries.items():
        same = content(key) == data
        if same:
            return key
        if labels.key(name) == labels.key(path.name):
            raise ValueError("A different LUT already has this name. Choose a unique filename.")
    return None


def add(st, player, old, entries, file):
    path = Path(media.source(file, (".cube",)))
    data = read(path)
    size = validate(data)
    key = existing(entries, path, data)
    if key:
        return {"status": "already listed", "lut_id": key, "name": entries[key], "size": size}
    point = import_button(st, entries)
    library.check(st, player, old)
    if ui.file_dialog(st) or read(path) != data or catalog() != entries:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *point, hover=.15)
    ui.pick_open_file(st, player.pid, str(path))
    deadline = time.monotonic()+25
    while time.monotonic() < deadline:
        time.sleep(.6)
        if ui.file_dialog(st):
            continue
        try:
            now = catalog()
        except (OSError, ValueError, KeyError):
            continue
        new = now.keys()-entries.keys()
        if not new:
            continue
        if len(new) != 1 or not entries.items() <= now.items():
            break
        key, = new
        if now[key] != path.name:
            break
        try:
            if content(key) != data:
                continue
        except (OSError, ValueError):
            continue
        if ui.identity(st) != player.state:
            continue
        library.check(st, player, old)
        return {"status": "verified", "lut_id": key, "name": path.name, "size": size}
    raise gui.StudioError("Unconfirmed LUT import. Inspect the local filter catalog before retrying.")


def caption(text, entries, key):
    parts = text.replace("…", "...").split("...")
    if len(parts) == 1:
        return labels.key(text) == labels.key(entries[key])
    if len(parts) != 2:
        return False
    first, last = map(labels.key, parts)
    if len(first) < 4 or len(last) < 4:
        return False
    hits = [k for k, name in entries.items() if labels.key(name).startswith(first)
            and labels.key(name).endswith(last)]
    return hits == [key]


def locate(st, entries, key):
    name = labels.key(entries[key])
    if not name or sum(labels.key(v) == name for v in entries.values()) != 1:
        raise gui.StudioError("Ambiguous LUT name")
    image = st.shot()
    bottom = min(st.rel(st.by_id("playerOverlay"))[3]+48, image.height)
    points = []
    for x in (141, 233, 325):
        for text, box in st.ocr((x-3, 126, x+84, bottom), 3, image=image):
            if abs(box[0]-x) <= 5 and box[1] >= 215 and caption(text, entries, key):
                points.append((x+40, box[1]-45))
    if len(points) != 1:
        raise gui.StudioError("Show a uniquely identifiable LUT filename in the grid and retry")
    return points[0]


def change(st, pid, action="list", file=None, lut_id=None, clip_id=None, filter_id=None):
    if action not in ("list", "import", "apply") or (file is not None) != (action == "import"):
        raise ValueError("Supply a local .cube file only for import")
    if action == "apply":
        if not lut_id or not clip_id:
            raise ValueError("Confirm the LUT ID and shot ID")
    elif any(x is not None for x in (lut_id, clip_id, filter_id)):
        raise ValueError("Supply IDs only for apply")
    player = Player(st, pid)
    old = filters.read(pid)
    entries = catalog()
    if action == "apply":
        if lut_id not in entries:
            raise ValueError("Choose a local LUT from the current catalog")
        data = content(lut_id)
        validate(data)
        idx, active = library.target(old, clip_id, filter_id)
        if active and active["resource"] == lut_id:
            current = filters.change(st, pid, clip_id, filter_id=filter_id)
            if not caption(current["name_ocr"], entries, lut_id):
                raise gui.StudioError(ui.STALE)
            return dict(current, status="unchanged", lut_id=lut_id)
        framing.select(st, pid, clip_id)
        filters.guard(st, player, old, idx)
    library.browse(st, pid, "lut")
    library.check(st, player, old)
    if catalog() != entries:
        raise gui.StudioError(ui.STALE)
    if action == "list":
        return {"luts": [{"lut_id": key, "name": name} for key, name in entries.items()]}
    if action == "import":
        return add(st, player, old, entries, file)
    point = locate(st, entries, lut_id)
    backup = str(draft.backup(pid))
    library.check(st, player, old)
    if locate(st, entries, lut_id) != point or catalog() != entries or content(lut_id) != data:
        raise gui.StudioError(ui.STALE)
    current = library.drag(st, player, old, idx, point, {lut_id}, backup)
    if not caption(current["name_ocr"], entries, lut_id):
        raise gui.StudioError(f"Check the saved LUT name before retrying. Backup: {backup}")
    return dict(current, lut_id=lut_id, backup=backup)
