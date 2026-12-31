"""Operate the Filter subsection of Studio's Adjust inspector."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import curves, draft, effects, framing, gui, studio_ui as ui, timeline
from .playback import Player

Action = Literal["status", "strength", "enable", "disable", "reset"]


def read(pid):
    return draft.summarize(draft.load(pid)[1])


def target(before, clip_id, action, filter_id, value):
    idx = framing.video_index(before, clip_id, layers=True)
    active = timeline.tracks(before)[0][idx].get("filter")
    if not active or not active["linked"] or not active.get("id"):
        raise gui.StudioError("Choose a shot with a linked Studio filter")
    if (action != "status" or filter_id is not None) and active["id"] != filter_id:
        raise ValueError("Confirm the filter ID from the selected clip")
    if action == "strength":
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError("Set strength with an integer from 0 to 100")
    elif action not in ("status", "enable", "disable", "reset") or value is not None:
        raise ValueError("Only strength takes a value")
    if action in ("strength", "reset") and not active["enabled"]:
        raise ValueError("Enable the filter first")
    return idx, active


def controls(st):
    right = st.rel(st.by_id("playerOverlay"))[2]
    items = [i for i, _ in ui.controls(st) if i["box"][0] > right and 130 < i["box"][1] < 272]
    checks = [i for i in items if i["role"] == "CheckBox" and i["enabled"]
              and i["box"][:2] == (right+21, 141) and gui.matches("filter", i.get("name", ""))]
    sliders = [i for i in items if i["role"] == "Slider"
               and i["box"] == (right+91, 239, right+247, 251)]
    if len(checks) != 1 or len(sliders) != 1 or not isinstance(checks[0].get("checked"), bool):
        raise gui.StudioError("Cannot verify the Filter switch and slider")
    enabled = checks[0]["checked"]
    if enabled and not sliders[0]["enabled"]:
        raise gui.StudioError("Studio disabled the filter slider")
    return right, enabled, sliders[0].get("value")


def verify(before, after, idx, action, want):
    expected = deepcopy(before)
    item = timeline.tracks(expected)[0][idx]["filter"]
    item["enabled" if action in ("enable", "disable") else "strength"] = want
    return expected == after


def guard(st, player, before, idx):
    player.check()
    if (player.running() or player.scale != 1 or read(player.pid) != before
            or framing.layer_selection(st, player, before)[1] != [idx]):
        raise gui.StudioError(ui.STALE)


def change(st, pid, clip_id, action="status", filter_id=None, value=None, *, preview=False):
    if preview and action == "status":
        raise ValueError("Use status without preview")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, active = target(before, clip_id, action, filter_id, value)
    protected = effects.protected_nodes(doc, clip_id, action, style=True)
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause and use 100% Windows scaling")
    frame = player.frame()
    timeline.select_layer(st, player, before, [clip_id])
    curves.tab(st, pid, "filter")
    guard(st, player, before, idx)
    if draft.load(pid)[1] != doc or player.frame() != frame:
        raise gui.StudioError(ui.STALE)
    right, enabled, strength = controls(st)
    if (enabled, strength) != (active["enabled"], active["strength"]):
        raise gui.StudioError("Filter inspector differs from the saved project")
    from . import filter_library

    name, preset = filter_library.inspector_caption(st, right, active["resource"])
    result = {"clip_id": clip_id, "filter": active, "name_ocr": name, "library_preset": preset}
    switch = action in ("enable", "disable")
    if action == "status":
        return dict(result, status="verified")
    unchanged = (switch and enabled == (action == "enable")) or (action == "strength" and value == strength)
    if unchanged and not preview:
        return dict(result, status="unchanged")
    if switch:
        point = right+28, 155
    else:
        words = st.ocr((right+14, 228, right+88, 265), 3)
        if not any(gui.matches("filter strength", t) for t, _ in words):
            raise gui.StudioError("Cannot verify the filter strength label")
        if action == "reset":
            point = right+160, 155
        else:
            point = right+97+round(144*value/100), 245

    def recheck():
        guard(st, player, before, idx)
        if (controls(st) != (right, enabled, strength) or player.frame() != frame
                or draft.load(pid)[1] != doc):
            raise gui.StudioError(ui.STALE)
        if action == "reset":
            from .tracking_reset import arrow

            if not arrow(st.shot().crop((right+151, 146, right+170, 165))):
                raise gui.StudioError("Reset is unavailable. Check the current strength.")

    recheck()
    if preview:
        # The reset arrow restores Studio's own default, which may depend on the resource.
        proposed = dict(active, enabled=action == "enable") if switch else dict(active, strength=value)
        return dict(result, status="preview", frame=frame, operation=action, target=proposed,
                    edits=int(not unchanged))
    backup = str(draft.backup(pid))
    recheck()
    st._send(st.hwnd, *point, hover=.35 if action == "reset" else .15)
    for _ in range(6):
        time.sleep(.4)
        _, on, level = controls(st)
        if (on, level) != (enabled, strength):
            break
    want = (action == "enable") if switch else (level if action == "reset" else value)
    if (on, level) != ((want, strength) if switch else (enabled, want)) or (on, level) == (enabled, strength):
        raise gui.StudioError(f"Check the Filter slider and switch before retrying. Backup: {backup}")
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.45)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        if (verify(before, after, idx, action, want) and controls(st) == (right, on, level)
                and effects.protected_nodes(saved, clip_id, action, style=True) == protected
                and player.frame() == frame and not player.running()):
            player.check()
            return dict(result, status="verified", filter=timeline.tracks(after)[0][idx]["filter"], backup=backup)
        break
    raise gui.StudioError(f"Unconfirmed filter edit. Inspect the shot before retrying. Backup: {backup}")
