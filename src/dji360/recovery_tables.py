"""Read the independent Color Recovery LUT library without trusting paths in its manifests."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PureWindowsPath

from . import draft, gui, luts, media


def checked_name(name):
    if (not isinstance(name, str) or not name.isprintable() or not 1 <= len(name) <= 255
            or name.startswith((".", " ")) or re.search(r'[<>:"/\\|?*]', name)
            or PureWindowsPath(name).suffix.lower() not in (".cube", ".3dl")
            or re.fullmatch(r"(?i)CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
                            name.split(".")[0].rstrip())):
        raise ValueError("Expected one local recovery LUT filename")
    return name


def grid_size(data):
    """Integer 3DL with a single input grid followed by N cubed RGB triplets."""
    grid = None
    samples = 0
    for raw in data.decode("utf-8-sig").splitlines():
        if len(raw) > 1024 or "\0" in raw:
            raise ValueError("Invalid 3DL line")
        row = raw.partition("#")[0].split()
        if not row:
            continue
        if any(not value.isascii() or not value.isdecimal() or len(value) > 5 for value in row):
            raise ValueError("Expected integer 3DL samples")
        values = list(map(int, row))
        if max(values) > 65535:
            raise ValueError("Out-of-range 3DL sample")
        if grid is None:
            if not 2 <= len(values) <= 65 or values[0] != 0 or sorted(set(values)) != values:
                raise ValueError("Expected one increasing 3DL grid starting at zero")
            grid = len(values)
        else:
            samples += 1
            if len(values) != 3 or samples > grid**3:
                raise ValueError("Expected a single 3DL table")
    if grid is None or samples != grid**3:
        raise ValueError("Incomplete 3DL table")
    return grid


def describe(name, data):
    checked_name(name)
    size = grid_size(data) if name.lower().endswith(".3dl") else luts.validate(data)
    return {"name": name, "size": size, "sha256": hashlib.sha256(data).hexdigest(),
            "custom_id": draft.recovery_id("LOG_CUSTOM/"+name)}


def source(file):
    path = Path(media.source(file, (".cube", ".3dl")))
    if path != Path(file).absolute():
        raise ValueError("Use an unlinked local LUT file")
    data = luts.read(path)
    return path, data, describe(path.name, data)


def root():
    folder = draft.DJI_ROOT / "filter" / "LUT" / "LOG_CUSTOM"
    if not folder.is_absolute() or folder.resolve() != folder:
        raise gui.StudioError("Unexpected Color Recovery library path")
    return folder


def catalog():
    folder = root()
    index = folder / "_order.json"
    if not index.exists():
        if folder.exists() and any(folder.iterdir()):
            raise gui.StudioError("Missing recovery LUT index")
        return ()
    names = json.loads(luts.read(index).decode("utf-8-sig"))
    if (not isinstance(names, list) or len(names) > 4096
            or len({checked_name(name).casefold() for name in names}) != len(names)):
        raise gui.StudioError("Unexpected recovery LUT index")
    return tuple(names)


def content(name):
    """Use only the known table filenames. Check both filter manifests against the selected name."""
    folder = root() / checked_name(name)
    if folder.resolve() != folder:
        raise gui.StudioError("Linked recovery LUT directory")
    filename = "filter"+Path(name).suffix.lower()
    try:
        config = json.loads(luts.read(folder / "config.json").decode("utf-8-sig"))["filter"]
        layer, = json.loads(luts.read(folder / "filter.json").decode("utf-8-sig"))["filter"]
        if (config["slug"] != "LOG_CUSTOM/"+name or config["service"] != "mika.style_json"
                or config["input"] != "filter.json" or layer["service"] != "mika.lut2"
                or layer["input"] != filename):
            raise ValueError("Mismatched recovery LUT resource")
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise gui.StudioError("Cannot verify installed recovery LUT manifests") from exc
    return luts.read(folder / filename)


def import_status(name, data, names):
    matches = [item for item in names if luts.caption_key(item) == luts.caption_key(name)]
    if matches:
        if matches == [name] and content(name) == data:
            return "already listed"
        raise ValueError("Choose a distinct recovery LUT filename")
    target = root() / name
    if target.resolve() != target or target.exists():
        raise gui.StudioError("An unlisted recovery LUT directory already exists")
    return "preview"


def matches_mode(name, names, mode):
    """The Log selector can truncate a filename before its extension."""
    key = luts.caption_key(mode)
    hits = [n for n in names if luts.caption_key(n) == key or
            len(key) >= 6 and luts.caption_key(n).startswith(key)]
    return hits == [name]


def active(saved, mode):
    if not saved.get("manual") or saved.get("profile") is not None:
        return False
    names = catalog()
    for name in names:
        if draft.recovery_id("LOG_CUSTOM/"+name) == saved.get("custom_id") and matches_mode(name, names, mode):
            describe(name, content(name))
            return True
    return False


def references(name):
    """Check all active local Nova drafts, including detached assets in their latest saved state."""
    folder = root() / checked_name(name)
    expected = {"config.json", "filter.json", "filter"+Path(name).suffix.lower()}
    if (folder.resolve() != folder or {p.name for p in folder.iterdir()} != expected
            or any(not p.is_file() or p.resolve() != p for p in folder.iterdir())):
        raise gui.StudioError("Unexpected recovery LUT files. Inspect the library before removal.")
    return luts.references("LOG_CUSTOM/"+name)
