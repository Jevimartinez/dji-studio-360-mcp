"""Operate the dashboard time alignment popup in verified, signed steps."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal, get_args

from . import dashboard_source as source, draft, filters, gui, labels, studio_ui as ui, timeline

Unit = Literal["100ms", "1s", "10s", "1min", "10min", "60min"]
UNITS = get_args(Unit)
MILLIS = (100, 1000, 10000, 60000, 600000, 3600000)


def plan(active, unit, step, expected_offset_ms):
    if (not active["external_data"] or not active["time_alignment"]
            or type(active.get("offset_ms")) is not int or type(active.get("unit_index")) is not int
            or not 0 <= active["unit_index"] < len(UNITS)):
        raise ValueError("Confirm a dashboard with an active FIT source and time alignment")
    if type(step) is not int or step not in (-1, 0, 1) or unit not in UNITS:
        raise ValueError("Choose a time unit and a single step of -1, 0 or 1")
    if type(expected_offset_ms) is not int or active["offset_ms"] != expected_offset_ms:
        raise ValueError("Confirm the current offset_ms from dji_read_project")
    idx = UNITS.index(unit)
    return idx, expected_offset_ms+step*MILLIS[idx]


def popup(st, player, right, menu=False):
    state = ui.identity(st)
    boxes = ((right+23, 215, right+277, 400),)
    if menu:
        boxes += ((right+175, 255, right+265, 451),)
    if state[:-1] != player.state[:-1] or state[-1] != boxes:
        raise gui.StudioError("Unexpected time alignment popup")
    return state


def unit_caption(text):
    return labels.key(text).replace("i", "1").replace("l", "1").replace("o", "0").replace("m1n", "min")


def buttons(st, player, right, index):
    popup(st, player, right)
    boxes = [i["box"] for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"]]
    minus = (right+35, 271, right+67, 303)
    plus = (right+233, 271, right+265, 303)
    choices = [box for box in boxes if box[1:] == (227, right+265, 251) and right+180 <= box[0] < right+226]
    if minus not in boxes or plus not in boxes or len(choices) != 1:
        raise gui.StudioError("Cannot verify the alignment step controls")
    # Exclude the dropdown arrow when it obscures the short "1 s" caption.
    x, y, r, b = choices[0]
    image = st.shot()
    if not any(unit_caption(t) == UNITS[index] for box in ((x, y, r-19, b), choices[0])
               for scale in (4, 3, 2) for t, _ in st.ocr(box, scale, image=image)):
        raise gui.StudioError("Time unit differs from the saved project")
    return ui.center(choices[0]), ui.center(minus), ui.center(plus)


def option(st, player, right, index):
    popup(st, player, right, True)
    image = st.shot()
    hits = set()
    for i, unit in enumerate(UNITS):
        y = 273+32*i
        for scale in (3, 4, 2):
            words = st.ocr((right+197, y-13, right+262, y+13), scale, image=image)
            if any(unit_caption(t) == unit for t, _ in words):
                hits.add(i)
                break
    if len(hits) < 4 or index not in hits:
        raise gui.StudioError("Cannot verify the selected alignment unit")
    # The 10 min row straddles the bottom edge of the parent popup.
    return right+222, 395 if index == 4 else 273+32*index


def wait_saved(st, player, right, expected, before):
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.45)
        popup(st, player, right)
        actual = filters.read(player.pid)
        if actual == expected:
            return
        if actual != before:
            break
    raise gui.StudioError("Alignment did not save as expected")


def change(st, pid, clip_id, dashboard_id, unit, expected_offset_ms, step=0):
    player, before, idx, active, right = source.prepare(st, pid, clip_id, dashboard_id)
    index, offset = plan(active, unit, step, expected_offset_ms)
    if active["unit_index"] == index and not step:
        return {"status": "unchanged", "dashboard": active, "clip_id": clip_id, "unit": unit}
    backup = str(draft.backup(pid))
    source.open_button(st, player, before, idx, right, align=True)
    expected = deepcopy(before)
    try:
        selector, minus, plus = buttons(st, player, right, active["unit_index"])
        if filters.read(pid) != before:
            raise gui.StudioError(ui.STALE)
        if active["unit_index"] != index:
            st.click(*selector)
            time.sleep(.85)
            point = option(st, player, right, index)
            popup(st, player, right, True)
            if filters.read(pid) != before:
                raise gui.StudioError(ui.STALE)
            st.click(*point)
            time.sleep(.65)
            timeline.tracks(expected)[0][idx]["dashboard"]["unit_index"] = index
            wait_saved(st, player, right, expected, before)
            _, minus, plus = buttons(st, player, right, index)
        if step:
            if filters.read(pid) != expected:
                raise gui.StudioError(ui.STALE)
            popup(st, player, right)
            st.click(*(plus if step > 0 else minus))
            previous = deepcopy(expected)
            timeline.tracks(expected)[0][idx]["dashboard"]["offset_ms"] = offset
            wait_saved(st, player, right, expected, previous)
        popup(st, player, right)
        st.click(right+80, 137)
        time.sleep(.65)
        if ui.identity(st) != player.state or filters.read(pid) != expected:
            raise gui.StudioError(ui.STALE)
    except gui.StudioError as exc:
        raise gui.StudioError(f"{exc}. Inspect the alignment popup before retrying. Backup: {backup}") from exc
    return {"status": "verified", "dashboard": timeline.tracks(expected)[0][idx]["dashboard"],
            "clip_id": clip_id, "unit": unit, "backup": backup}
