"""Read the four native keyboard profiles. Never edit Studio's shortcut.ini."""
from __future__ import annotations

import re

from . import draft, gui

PROFILES = ("premiere_pro", "final_cut_pro", "custom_1", "custom_2")
# Preserve Studio's spelling and Qt's escaped spaces. Only expose known names.
PAGES = {
    "player": (
        ("Pause", "FullScreen", "PreviousFrame", "NextFrame", "PreviousTenFrame", "NextTenFrame"),
        ("StartFrame", "EndFrame", "Up", "Down", "ScreenShot", "TogglePip"),
    ),
    "edit": (
        ("TrackEnlarge", "TrackShrink", "PreviwAxis", "Adsorption", "ApindleMagneticAttraction",
         "RoughIn", "RoughOut", "CutLeft", "CutRight", "Split"),
        ("addPanoramaKeyframe", "removePanoramaKeyframe", "openTrackingPopup", "AddDefaultText",
         "AddSuperSlow", "RemoveSuperSlow", "AudioHighlight", "AddMarkPoint", "RecognizeSpeech",
         "SeparationAudio"),
    ),
    "basic": (
        ("Delete", "Undo", "Redo", "Copy", "Paste", "CopyProperty", "PasteProperty"),
        ("newProject", "import", "export", "Close%20Project", "Quit", "Escape%20Full%20Screen"),
    ),
}
EXTRA = ("Cut", "SelectAll", "SecondFullScreen", "FrameCrop", "ReferenceLine",
         "addPanoramaRegionKeyframe", "removePanoramaRegionKeyframe")
SLOTS = {page: {f"{side}_{i}": name for side, names in zip(("left", "right"), columns)
                for i, name in enumerate(names, 1)} for page, columns in PAGES.items()}
ALL = frozenset(EXTRA).union(*(slots.values() for slots in SLOTS.values()))
INVALID = "Cannot verify Studio's version 19 keyboard profiles"
KEY = re.compile(r"(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|Space|Home|End|Left|Up|Right|Down|Del|Backspace|"
                 r"Esc|Tab|Ins|Return|Enter|PgUp|PgDown|[!-/:-@\[-`{-~\u00b7])")


def decode(value):
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    if not value:
        return None
    tail = value
    seen = set()
    while "+" in tail and tail != "+":
        modifier, tail = tail.split("+", 1)
        if modifier not in ("Meta", "Ctrl", "Alt", "Shift") or modifier in seen:
            raise gui.StudioError(INVALID)
        seen.add(modifier)
    if not KEY.fullmatch(tail):
        raise gui.StudioError(INVALID)
    return value


def parse(text):
    sections = {"General": {}, **{f"Type_{idx}": {} for idx in range(4)}}
    seen = set()
    name = None
    for line in text.splitlines():
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1]
            if name not in sections or name in seen:
                raise gui.StudioError(INVALID)
            seen.add(name)
            continue
        field, sep, value = line.partition("=")
        if not sep or name is None or field in sections[name]:
            raise gui.StudioError(INVALID)
        if name != "General" and field not in ALL:
            raise gui.StudioError(INVALID)
        sections[name][field] = value if name == "General" else decode(value)
    if sections["General"] != {"version": "19", "version_modify_shortkey": "1"}:
        raise gui.StudioError(INVALID)
    profiles = {profile: sections[f"Type_{i}"] for i, profile in enumerate(PROFILES)}
    # Empty bindings can be omitted from a custom section. Built-in profiles
    # supply the reset targets and must account for every known command.
    premiere, final, first, second = profiles.values()
    if (premiere.keys() | final.keys() != ALL or not first or not second
            or not all(p.get("Undo") == "Ctrl+Z" and p.get("Redo") == "Ctrl+Shift+Z"
                       for p in profiles.values())):
        raise gui.StudioError(INVALID)
    return {p: {k: values.get(k) for k in sorted(ALL)} for p, values in profiles.items()}


def read():
    path = draft.DJI_ROOT / "media_db" / "shortcut.ini"
    try:
        if path.resolve() != path.absolute() or not path.is_file():
            raise gui.StudioError(INVALID)
        with path.open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise gui.StudioError(INVALID)
        return parse(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, RuntimeError) as exc:
        raise gui.StudioError(INVALID) from exc


def matches(rows, page, values):
    return ([r["slot"] for r in rows] == list(SLOTS[page])
            and all(r["assigned"] == bool(values[SLOTS[page][r["slot"]]]) for r in rows))


def describe(result):
    page, profile = result["page"], result["profile"]
    rows = result["bindings"]
    try:
        profiles = read()
    except gui.StudioError:
        result["saved_map"] = "unavailable"
        return
    values = profiles[profile]
    if not matches(rows, page, values):
        result["saved_map"] = "layout_mismatch"
        return
    result["saved_map"] = "read"
    for row in rows:
        name = SLOTS[page][row["slot"]]
        row.update(command=name.replace("%20", " "), saved_key=values[name])
    result["additional_bindings"] = {name: values[name] for name in EXTRA}
