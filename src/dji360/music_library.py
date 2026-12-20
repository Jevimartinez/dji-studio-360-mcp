"""Browse Studio's local audio, music and sound effect lists without downloading assets."""
from __future__ import annotations

import re
import time
from typing import Literal, get_args

from . import draft, gui, studio_ui as ui
from .playback import Player

Library = Literal["local", "music", "effects"]
Category = Literal["recommended", "travel", "vlog", "romantic", "happy", "tempo", "cute", "relaxed",
                   "dji", "style", "nature", "voice", "animal", "transition", "variety"]
CATEGORIES = {"music": get_args(Category)[:8], "effects": get_args(Category)[8:], "local": ()}


def validate(library, category, query):
    if library not in CATEGORIES or (category is not None and category not in CATEGORIES[library]):
        raise ValueError("Choose a category in the requested audio library")
    if query is not None and (library == "local" or category is not None or not query.strip()
                              or len(query) > 80 or not query.isprintable() or any(ord(c) > 65535 for c in query)):
        raise ValueError("Use a short music or effect search without a category")


def red(image, y):
    rgb = image.crop((30, y-9, 121, y+9)).convert("RGB")
    pixels = rgb.load()
    return sum(1 for u in range(rgb.width) for v in range(rgb.height)
               if pixels[u, v][0] > 170 and pixels[u, v][1] < 100 and pixels[u, v][2] < 140) >= 14


def visible(words):
    """Retain word boundaries and pair each visible title with the duration below it."""
    lines = []
    for text, rect in sorted(words, key=lambda a: ui.center(a[1])[1]):
        if not lines or abs(ui.center(lines[-1][0][1])[1]-ui.center(rect)[1]) > 5:
            lines.append([])
        lines[-1].append((text, rect))
    out = []
    for line in lines:
        label = " ".join(t for t, _ in sorted(line, key=lambda a: a[1][0]))
        y = ui.center(line[0][1])[1]
        if out and 14 <= y-out[-1]["y"] <= 29:
            if re.fullmatch(r"[0-9]{1,3}:[0-5][0-9]", label):
                out[-1]["duration"] = label
        elif not re.fullmatch(r"[0-9]{1,3}:[0-5][0-9]", label):
            out.append({"title": label, "y": y})
    return [{k: v for k, v in item.items() if k != "y"} for item in out]


def selected(st, state):
    tabs = [i for i, _ in ui.controls(st) if i.get("panel") == "music" and i.get("selected")]
    if (len(tabs) != 1 or tabs[0]["box"] != (74, 38, 96, 79)
            or ui.editor(st, state[3][0]) != state):
        raise gui.StudioError("Expected the Music tab at 100% Windows scaling")


def activate(st, state, y):
    for _ in range(3):
        selected(st, state)
        image = st.shot()
        if red(image, y):
            return image
        st._send(st.hwnd, 65, y, hover=.15)
        time.sleep(1)
    raise gui.StudioError("Studio did not highlight the requested audio category")


def search(st, state, query):
    fields = [c for i, c in ui.controls(st) if i["role"] == "Edit" and i["enabled"]
              and i["box"] == (141, 96, 398, 120)]
    if len(fields) != 1 or fields[0].IsPassword or fields[0].GetValuePattern().IsReadOnly:
        raise gui.StudioError("Cannot identify the audio search field")
    field = fields[0]
    selected(st, state)
    st.click(221, 107)
    time.sleep(.4)
    if not field.HasKeyboardFocus or ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    field.GetValuePattern().SetValue(query)
    time.sleep(.4)
    if (not field.HasKeyboardFocus or field.GetValuePattern().Value != query
            or ui.identity(st) != state):
        raise gui.StudioError("Studio did not accept the search term")
    st.press_enter()
    time.sleep(1.4)
    if field.GetValuePattern().Value != query:
        raise gui.StudioError("Search field changed before reading the results")


def browse(st, pid, library, category=None, query=None):
    validate(library, category, query)
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause and use 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    ui.panel(st, pid, "music")
    state = ui.editor(st, pid)
    # Start with the local page. Expanding one collection moves the other header.
    if not any(t.casefold().startswith("impor") for t, _ in st.ocr((14, 84, 135, 524), 3)):
        raise gui.StudioError("Cannot identify the local audio page")
    image = activate(st, state, 110)
    rows = st.ocr((30, 91, 129, 240), 3, image=image)
    if not all(any(t.casefold().startswith(("bibli", "libra", "music", "sound"))
                   and abs(ui.center(r)[1]-y) < 6 for t, r in rows) for y in (154, 198)):
        raise gui.StudioError("Expected both Studio audio collections to be collapsed")
    choices = CATEGORIES[library]
    if library != "local":
        top = 154 if library == "music" else 198
        activate(st, state, top)
        if query is not None:
            search(st, state, query)
        else:
            category = category or choices[0]
            y = top+36+36*choices.index(category)
            activate(st, state, y)
            time.sleep(.55)
            image = st.shot()
            labels = st.ocr((133, 123, 401, 225), 3, image=image)
            side = st.ocr((30, 91, 129, 524), 3, image=image)
            if not any(gui.matches("music "+category, t) and abs(ui.center(r)[1]-target_y) < 12
                       for target_y, group in ((144, labels), (y, side)) for t, r in group):
                raise gui.StudioError("Cannot confirm the active audio category")
    selected(st, state)
    image = st.shot()
    # Category pages have a heading at y=144. Do not treat its tail as a song.
    start = 164 if category is not None else 128
    words = st.ocr((200, start, 386, 808), 3, words=True, image=image)
    if ui.identity(st) != state or draft.summarize(draft.load(pid)[1]) != before:
        raise gui.StudioError(ui.STALE)
    result = {"library": library, "categories": choices, "category": category, "query": query,
              "visible_ocr": visible(words)}
    return result, image.crop((8, 80, 434, 818))
