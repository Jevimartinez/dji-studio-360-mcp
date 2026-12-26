"""Read the Studio export preset registry. Only Studio writes this file."""
from __future__ import annotations

import hashlib
import json

from . import draft, gui


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def read():
    path = draft.DJI_ROOT / "export_presets.json"
    try:
        with path.open("rb") as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError
        data = json.loads(raw)
        rows = data["presets"]
        if data["version"] != 1 or not isinstance(rows, list) or len(rows) > 500:
            raise ValueError
        for row in rows:
            if (not isinstance(row["name"], str) or not row["name"].strip() or len(row["name"]) > 256
                    or not isinstance(row["id"], str) or not row["id"]
                    or type(row["mode"]) is not int or row["mode"] not in (0, 1)
                    or row["colorDepth"] not in (8, 10)
                    or type(row["waterMark"]["enabled"]) is not bool):
                raise ValueError
        if len({r["id"] for r in rows}) != len(rows):
            raise ValueError
        revision(rows)
        return rows
    except FileNotFoundError:
        return []
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise gui.StudioError("Cannot verify Studio's saved export presets") from exc


def token(row):
    return "saved_" + revision(row)


def describe(row):
    return {"saved_preset": token(row), "name": row["name"], "panorama": bool(row["mode"]),
            "ten_bit": row["colorDepth"] == 10, "watermark": row["waterMark"]["enabled"]}


def resolve(rows, key, panorama):
    found = [row for row in rows if token(row) == key and row["mode"] == int(bool(panorama))]
    if len(found) != 1:
        raise gui.StudioError("Saved export preset changed or belongs to the other video type. List presets again")
    return found[0]


def names(rows, panorama):
    result = {}
    seen = set()
    for row in rows:
        if row["mode"] == int(bool(panorama)):
            label = gui.norm_text(row["name"])
            if label.casefold() in seen:
                raise gui.StudioError("Ambiguous saved preset names in Studio")
            seen.add(label.casefold())
            result[label] = token(row)
    return result
