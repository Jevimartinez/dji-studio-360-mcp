"""Operate the native heart controls on Studio library tiles."""
from __future__ import annotations

import json
import re
import time
from typing import Literal

from . import draft, effects, gui, movement, studio_ui as ui, transitions
from .playback import Player

Library = Literal["effects", "motion", "transitions"]
KINDS = {"effects": ("effect", "effect", r"FT_[A-Za-z0-9_]{1,90}"),
         "motion": ("camera_movement", "camera-movement", r"(?:WA)?Camera_360_[0-9]{2}"),
         "transitions": ("transition", "transition", r"TR_[A-Za-z0-9_]{1,90}")}


def read(library):
    """Read only identifiers. Never send Studio's resource URLs or metadata to clients."""
    folder, kind, pattern = KINDS[library]
    path = draft.DJI_ROOT / folder / "collect_resource.json"
    if path.resolve() != path.absolute():
        raise gui.StudioError("Refusing a redirected Studio collection")
    if not path.exists():
        return []
    if not path.is_file() or path.stat().st_size > 8_000_000:
        raise gui.StudioError("Unexpected Studio collection file")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = data["ResourceCollectList"] if library == "motion" else data
        if not isinstance(rows, list):
            raise ValueError
        ids = []
        for row in rows:
            key = row["slug"]
            if row["type"] != kind or not re.fullmatch(pattern, key) or key in ids:
                raise ValueError
            ids.append(key)
        return ids
    except (ValueError, KeyError, TypeError) as exc:
        raise gui.StudioError("Cannot verify Studio's saved favorites") from exc


def heart(image, x, y):
    """Check both lobes, the taper and the surrounding thumbnail at 100% scaling."""
    def red(dx, dy):
        r, g, b = image.getpixel((x+dx, y+dy))[:3]
        return abs(r-242) < 20 and g < 65 and b < 105

    if not (9 <= x < image.width-9 and 11 <= y < image.height-11):
        return False
    for shift in (0, -1, 1, -2, 2, -3, 3):
        inside = [(-4, -5), (4, -5), (-6, -2), (6, -2), (-4, 1), (4, 1), (0, 0), (0, 5)]
        outside = [(-7, 5), (7, 5), (-7, 7), (7, 7), (0, -8)]
        if (all(red(a, b+shift) for a, b in inside)
                and sum(red(a, b+shift) for a, b in outside) <= 1):
            return True
    return False


def public_id(library, key):
    if library == "transitions" and key in transitions.RESOURCES:
        return transitions.NAMES[transitions.RESOURCES.index(key)]
    return key


def enrich(st, library, report):
    ids = read(library)
    if ids:
        image = st.shot()
        heading = st.ocr((133, 87, 300, 123), 3, image=image)
        if (report["empty"] or not effects.favorites_selected(image)
                or not any(gui.matches("effect favorites", t) for t, _ in heading)
                or not heart(image, 207, 142)):
            raise gui.StudioError("Cannot reconcile the top of Favorites with the saved list")
    elif report["empty"] is not True:
        raise gui.StudioError("Cannot verify an empty Favorites page")
    if read(library) != ids:
        raise gui.StudioError(ui.STALE)
    return dict(report, library=library, empty=not ids, presets=[public_id(library, key) for key in ids])


def list_page(st, pid, library):
    if library == "effects":
        report, image = effects.favorites(st, pid)
    else:
        player = Player(st, pid)
        before = draft.summarize(draft.load(pid)[1])
        ui.panel(st, pid, library)

        def guard():
            if library == "transitions":
                transitions.panel_state(st, pid)
                transitions.check(player, before)
            else:
                movement.guard(st, player, before)

        report, image = effects.favorites_page(st, player, guard)
    return enrich(st, library, report), image


def identify(library, preset):
    if library == "transitions":
        if preset in transitions.NAMES:
            return transitions.RESOURCES[transitions.NAMES.index(preset)], "basic", None
    else:
        module = effects if library == "effects" else movement
        for category in module.CATEGORIES:
            for index, item in enumerate(module.catalog(category)):
                if item["preset"] == preset:
                    return preset, category, (index, item)
    raise ValueError("Choose a preset ID from this Studio library")


def locate(st, player, before, library, preset, category, entry):
    """Return a locator that rechecks the same caption and grid before pressing the heart."""
    if library == "effects":
        x, y, items = effects.locate(st, player, before, category, preset, False)

        def point():
            effects.check(st, player, before)
            image, _, matched = effects.page(st, items)
            if matched.get(preset) != (x-40, y-40) or not effects.cached(preset):
                raise gui.StudioError(ui.STALE)
            return x, y
    elif library == "motion":
        index, item = entry
        movement.show(st, player, before, category)

        def point():
            movement.guard(st, player, before)
            return movement.tile(st, category, item, index, st.shot())
    else:
        transitions.open_basic(st, player, before)

        def point():
            transitions.check(player, before)
            item = transitions.library(st, player.pid)[preset]
            if not item["ready"] or not transitions.cached(preset):
                raise ValueError("Download the transition in Studio before marking it")
            return item["center"]

    return point


def change(st, pid, library, preset=None, enabled=None):
    if library not in KINDS or (enabled is not None and (type(enabled) is not bool or not preset)):
        raise ValueError("Set enabled only with a specific library and preset")
    if preset is None:
        return list_page(st, pid, library)[0]
    key, category, entry = identify(library, preset)
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    origin = player.frame()
    ids = read(library)
    marked = key in ids
    result = dict(library=library, preset=preset, favorite=marked, timeline_frame=origin)
    if enabled is None or enabled == marked:
        page, _ = list_page(st, pid, library)
        if (read(library) != ids or page["timeline_frame"] != origin
                or draft.summarize(draft.load(pid)[1]) != before):
            raise gui.StudioError(ui.STALE)
        return dict(result, status="verified" if enabled is None else "unchanged")

    point = locate(st, player, before, library, preset, category, entry)
    x, y = point()
    at = x+26, y-26

    def guard():
        player.check()
        if (player.running() or player.frame() != origin or draft.summarize(draft.load(pid)[1]) != before):
            raise gui.StudioError(ui.STALE)

    guard()
    if point() != (x, y) or read(library) != ids or heart(st.shot(), *at) != marked:
        raise gui.StudioError(ui.STALE)
    guard()
    st._send(st.hwnd, *at, hover=.15)
    expected = set(ids) ^ {key}
    for _ in range(12):
        time.sleep(.45)
        guard()
        saved = read(library)
        if saved == ids:
            continue
        if set(saved) != expected:
            break
        if heart(st.shot(), *at) == enabled:
            report, _ = list_page(st, pid, library)
            guard()
            if report["timeline_frame"] == origin and read(library) == saved:
                return dict(result, status="verified", favorite=enabled)
            break
    raise gui.StudioError("Unconfirmed favorite change. Inspect Favorites before retrying")
