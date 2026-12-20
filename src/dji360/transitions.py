"""DJI Studio's native Basic transition library and cut inspector."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal, get_args

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player

Preset = Literal["slide_left", "slide_up", "zoom_out", "stretch_right", "stretch_left",
                 "twist_roll_right", "zoom_in_01", "slide_right_01", "slide_down_01", "roll_left_01"]
NAMES = get_args(Preset)
LABELS = ("slide", "slide", "zoomout", "stretchright", "stretchleft",
          "twistroll", "zoomin", "slide", "slide", "roll")
RESOURCES = ("TR_ShotMoveLeftN", "TR_ShotMoveUpN", "TR_ShotZoomOutN", "TR_StretchOffRightN",
             "TR_StretchOffLeftN", "TR_ShotMoveRotationRightN", "TR_ShotZoomInN",
             "TR_ShotMoveRightN", "TR_ShotMoveDownN", "TR_ShotMoveRotationLeftN")
Action = Literal["list", "add", "select", "duration", "remove"]


def catalog(lines, image):
    """Match the entire three-column layout. Direction arrows are unreliable in OCR."""
    if len(lines) != 11 or not any(gui.matches("basic transitions", t) for t, _ in lines):
        raise gui.StudioError("Open the top of Studio's Basic transition list")
    result = {}
    gray = image.convert("L")
    for idx, name in enumerate(NAMES):
        x, y = 141+92*(idx % 3), 128+112*(idx // 3)
        labels = [t.casefold() for t, r in lines if abs(r[0]-x) <= 3 and abs(r[1]-y-87) <= 4]
        if len(labels) != 1 or not labels[0].startswith(LABELS[idx]):
            raise gui.StudioError("Unrecognized transition layout or label")
        icon = gray.crop((x+58, y+59, x+74, y+75))
        white = sum(icon.histogram()[150:])
        if white < 12:
            ready = True
        elif (30 <= white <= 100 and sum(icon.crop((4, 10, 12, 14)).histogram()[150:]) >= 10
              and sum(icon.crop((6, 1, 10, 7)).histogram()[150:]) >= 6):
            ready = False
        else:
            raise gui.StudioError("Cannot determine whether a transition needs downloading")
        result[name] = {"ready": ready, "center": (x+40, y+40), "download": (x+66, y+67)}
    return result


def library(st, pid):
    state = ui.editor(st, pid)
    tabs = [i for i, _ in ui.controls(st) if i.get("panel") == "transitions" and i.get("selected")]
    if (len(tabs) != 1 or tabs[0]["box"] != (290, 38, 312, 79)
            or st.rel(st.by_id("playerOverlay"))[0] < 420 or st.s != .4):
        raise gui.StudioError("Expected the expanded transition library at 100% Windows scaling")
    image = st.shot()
    result = catalog(st.ocr((135, 90, 423, 584), 3, image=image), image)
    if ui.editor(st, pid) != state:
        raise gui.StudioError(ui.STALE)
    return result


def target(summary, left, right, action, transition_id):
    rows = timeline.tracks(summary)
    if len(rows) != 1 or any(c["type"] != "PanoramaVideo" for c in rows[0]):
        raise gui.StudioError("Use one visible OSV track")
    clips = rows[0]
    matches = [i for i, (a, b) in enumerate(zip(clips, clips[1:]))
               if (a["clip_id"], b["clip_id"]) == (left, right) and a["timeline"][1] == b["timeline"][0]]
    if not left or not right or left == right or len(matches) != 1:
        raise ValueError("Confirm two adjacent clip IDs without a gap")
    idx = matches[0]
    current = clips[idx].get("transition_out")
    if action == "add":
        if current or transition_id is not None:
            raise ValueError("This cut must have no transition before adding one")
    elif not current or not current["linked"] or not transition_id or current["id"] != transition_id:
        raise ValueError("Confirm the outgoing transition ID from dji_read_project")
    return idx, current


def confirmed(old, new, idx, action, preset=None, seconds=None):
    before, after = deepcopy(old), deepcopy(new)
    a = timeline.tracks(before)[0][idx].pop("transition_out", None)
    if not timeline.tracks(after) or len(timeline.tracks(after)[0]) <= idx:
        return False
    b = timeline.tracks(after)[0][idx].pop("transition_out", None)
    if before != after:
        return False
    if action == "remove":
        return a is not None and b is None
    if not b or not b.get("linked") or not b.get("id") or not b.get("seconds"):
        return False
    if action == "duration":
        return bool(a) and b == dict(a, seconds=seconds)
    return action == "add" and not a and b["resource"] == RESOURCES[NAMES.index(preset)]


def summary(pid):
    return draft.summarize(draft.load(pid)[1])


def outlined(image, x, top):
    gray = image.crop((x-10, top-3, x+11, top+68)).convert("L")
    return all(sum(gray.getpixel((u, v)) > 200 for u in range(21)) >= 8 for v in (0, 70))


def cut(st, clips, idx, player):
    if player.scale != 1:
        raise gui.StudioError("Set Windows scaling to 100%")
    boxes, active = framing.selection(st, clips, player.scale)
    x, top, _, _ = boxes[idx+1]
    if x-boxes[idx][0] < 85:
        raise gui.StudioError("Zoom in to separate the two clip headers")
    return x-22, top, active


def inspector(st, clips, idx, player, transition):
    x, top, active = cut(st, clips, idx, player)
    if active or not outlined(st.shot(), x, top):
        return None
    left = st.rel(st.by_id("playerOverlay"))[2]
    items = [(i, c) for i, c in ui.controls(st) if i["enabled"] and i["box"][0] > left
             and 65 < i["box"][1] < 390 and i["role"] in ("Edit", "Slider")]
    fields = [c for i, c in items if i["role"] == "Edit" and i["box"][0]-left == 216
              and i["box"][1] == 163 and i.get("value") == f'{transition["seconds"]:.1f}s']
    if len(fields) != 1 or len(items) != 2:
        return None
    lines = st.ocr((left+10, 37, left+295, 204), 3)
    if not all(any(gui.matches(k, t) for t, _ in lines) for k in ("transitions", "duration", "apply all")):
        return None
    return fields[0]


def check(player, before):
    player.check()
    if player.running() or summary(player.pid) != before:
        raise gui.StudioError(ui.STALE)


def select(st, clips, idx, player, transition, before):
    for offset in (0, 4, -5, None):
        field = inspector(st, clips, idx, player, transition)
        check(player, before)
        if field is not None:
            return field
        if offset is not None:
            x, top, _ = cut(st, clips, idx, player)
            st.click(x+offset, top+32)
            time.sleep(.65)
    raise gui.StudioError("Cannot verify the transition outline and duration inspector")


def tile(st, pid, preset, download):
    ui.panel(st, pid, "transitions")
    item = library(st, pid)[preset]
    if not item["ready"]:
        if not download:
            raise ValueError("This preset needs a download. Request download=true with permission")
        st.click(*item["download"])
        for _ in range(8):
            time.sleep(2.5)
            try:
                item = library(st, pid)[preset]
            except gui.StudioError:
                continue
            if item["ready"]:
                break
        if not item["ready"]:
            raise gui.StudioError("Studio did not confirm the requested download")
    return item


def validate(action, left, right, preset, transition_id, seconds, download):
    if action not in get_args(Action):
        raise ValueError("Unknown transition command")
    if action == "list" and any(v is not None for v in (left, right, transition_id)):
        raise ValueError("List takes no clip or transition IDs")
    if action == "add":
        if preset not in NAMES:
            raise ValueError("Choose a Basic transition preset")
    elif preset is not None or download:
        raise ValueError("Only add accepts a preset and optional download")
    if action == "duration":
        if seconds is None or not .1 <= seconds <= 1.5 or round(seconds, 1) != seconds:
            raise ValueError("Use 0.1 to 1.5 seconds in tenths")
    elif seconds is not None:
        raise ValueError("Use duration separately to adjust the length")


def change(st, pid, action="list", left=None, right=None, preset=None, transition_id=None,
           seconds=None, download=False):
    validate(action, left, right, preset, transition_id, seconds, download)
    player = Player(st, pid)
    if player.running():
        raise gui.StudioError("Pause Studio before using transitions")
    if action == "list":
        ui.panel(st, pid, "transitions")
        items = library(st, pid)
        return {"presets": {k: {"ready": i["ready"], "resource": r}
                            for (k, i), r in zip(items.items(), RESOURCES)}}
    before = summary(pid)
    idx, current = target(before, left, right, action, transition_id)
    clips = timeline.tracks(before)[0]
    result = {"left_clip_id": left, "right_clip_id": right, "transition_out": current}
    cut(st, clips, idx, player)
    if action == "add":
        item = tile(st, pid, preset, download)
        framing.select(st, pid, left)
    else:
        if action == "duration" and seconds > min(b-a for a, b in
                                                  (c["timeline"] for c in clips[idx:idx+2])):
            raise ValueError("Choose a duration within both clips")
        select(st, clips, idx, player, current, before)
        if action == "select" or (action == "duration" and seconds == current["seconds"]):
            return {**result, "status": "verified" if action == "select" else "unchanged"}
    backup = str(draft.backup(pid))
    if action == "add":
        if library(st, pid)[preset] != item:
            raise gui.StudioError(ui.STALE)
        x, top, active = cut(st, clips, idx, player)
        check(player, before)
        if active != [idx]:
            raise gui.StudioError(ui.STALE)
        ui._drag(st, st.hwnd, item["center"], (x, top+34))
    else:
        if action == "remove":
            if not gui._user32.PostMessageW(st.hwnd, 7, 0, 0):
                raise gui.StudioError("Cannot focus the Studio timeline")
            time.sleep(.4)
        field = inspector(st, clips, idx, player, current)
        check(player, before)
        if field is None:
            raise gui.StudioError(ui.STALE)
        if action == "duration":
            ui.enter(st, field, f"{seconds:.1f}")
        else:
            if field.HasKeyboardFocus or st.overlay():
                raise gui.StudioError("Cannot delete while a field or popup is active")
            for msg, param in ((256, 0x1530001), (257, 0xC1530001)):
                if not gui._user32.PostMessageW(st.hwnd, msg, 46, param):
                    raise gui.StudioError(f"Unconfirmed Delete. Inspect Studio. Backup: {backup}")
                time.sleep(.12)
    for _ in range(30):
        time.sleep(.5)
        try:
            after = summary(pid)
        except (ValueError, OSError):
            continue
        if confirmed(before, after, idx, action, preset, seconds):
            player.check()
            return {**result, "transition_out": timeline.tracks(after)[0][idx].get("transition_out"),
                    "backup": backup, "status": "verified"}
        if after != before:
            break
    raise gui.StudioError(f"Unconfirmed transition change. Inspect the cut before retrying. Backup: {backup}")
