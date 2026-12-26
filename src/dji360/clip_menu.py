"""Verified context-menu actions for a selected clip on a visible video track."""
from __future__ import annotations

import time
from copy import deepcopy

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player

ROWS = ("copy properties", "paste properties", "replace clip", "delete clip",
        "export selected clips", "show in media", "extract audio")


def menu_item(lines, command):
    hits = {name: [box for text, box in lines if gui.matches(name, text)] for name in ROWS}
    if command not in ROWS or len(hits[command]) != 1 or any(len(r) > 1 for r in hits.values()):
        raise gui.StudioError("Cannot identify a unique clip menu command")
    rows = [r[0] for r in hits.values() if r]
    if len(rows) < 5 or any(a[3] >= b[1] for a, b in zip(rows, rows[1:])):
        raise gui.StudioError("Unexpected clip context menu")
    return hits[command][0]


def index_of(summary, clip_id, *, allow_flat=False):
    rows = timeline.tracks(summary)
    types = ("PanoramaVideo", "VideoClip") if allow_flat else ("PanoramaVideo",)
    if len(rows) != 1 or any(c["type"] not in types for c in rows[0]):
        raise gui.StudioError("Use one populated video track" if allow_flat else "Use one populated OSV track")
    hits = [i for i, c in enumerate(rows[0]) if c["clip_id"] == clip_id]
    if len(hits) != 1:
        raise ValueError("Confirm the clip ID from dji_read_project")
    return hits[0]


def invoke(st, pid, old, clip_id, command, *, expected_magnet=None, clip_ids=None):
    if command == "delete clip" and expected_magnet is None:
        raise ValueError("Confirm the magnet before deleting a shot")
    allow_flat = command in ("show in media", "delete clip", "export selected clips",
                             "copy properties", "paste properties")
    index = index_of(old, clip_id, allow_flat=allow_flat)
    clips = timeline.tracks(old)[0]
    if clip_ids is None:
        expected = [index]
        framing.select(st, pid, clip_id, allow_flat=allow_flat)
    else:
        if command not in ("export selected clips", "delete clip") or len(clip_ids) < 2 or clip_ids[-1] != clip_id:
            raise ValueError("Group commands require the last selected shot as the menu anchor")
        expected = framing.selection_indices(clips, clip_ids)
        framing.select_ids(st, pid, clip_ids)
    player = Player(st, pid)
    boxes, selected = framing.selection(st, clips, player.scale, allow_flat=allow_flat)
    if selected != expected or player.running() or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    x, _, right, bottom = boxes[index]
    # On a mixed track the popup can open over the leading icon. Keep its
    # left edge beyond the pixels used to confirm the selection outline.
    anchor = right if clip_ids or any(c["type"] == "VideoClip" for c in clips) else (x+right)//2
    point = anchor, bottom+round(21*player.scale)
    player.check()
    if expected_magnet is not None and timeline.switches(st, player.scale)[1]["magnet"] != expected_magnet:
        raise gui.StudioError(ui.STALE)
    frame = player.frame()
    st.right_click(*point)
    time.sleep(.65)
    state = ui.identity(st)
    dialogs = st.dialogs()
    if (state[:-1] != player.state[:-1] or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"):
        raise gui.StudioError("Expected Studio's clip context menu")
    area = st.rel(dialogs[0])
    image = st.shot()
    box = menu_item(st.ocr(area, 3, image=image), command)
    if image.crop(box).convert("L").getextrema()[1] < 155:
        raise gui.StudioError("Studio disabled this clip command")
    if (ui.identity(st) != state or draft.summarize(draft.load(pid)[1]) != old
            or player.frame() != frame or framing.selection(st, clips, player.scale, allow_flat=allow_flat) != (boxes, selected)):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *ui.center(box), hover=.06)
    time.sleep(.85)
    return player


def deletion_plan(old, clip_id, clip_ids, close_gap):
    return removal_plan(old, [clip_id], clip_ids, close_gap)


def removal_plan(old, remove_ids, clip_ids, close_gap):
    if not remove_ids:
        raise ValueError("Choose shots to remove")
    index_of(old, remove_ids[0], allow_flat=True)
    expected = deepcopy(old)
    clips = timeline.tracks(expected)[0]
    if (len(clips) < 2 or [c["clip_id"] for c in clips] != clip_ids
            or len(set(clip_ids)) != len(clip_ids) or old["markers"]):
        raise ValueError("Confirm the full video clip list in order, with at least two shots and no markers")
    if close_gap and any(a["timeline"][1] != b["timeline"][0] for a, b in zip(clips, clips[1:])):
        raise ValueError("Use contiguous clips with the main track magnet enabled")
    indices = framing.selection_indices(clips, remove_ids)
    if len(indices) >= len(clips):
        raise ValueError("Keep at least one video clip on the track")
    first, last = indices[0], indices[-1]
    if any(c.get("transition_out") for c in clips[max(0, first-1):last+1]):
        raise ValueError("Remove transitions touching the selected shots before deleting them")
    left, right = clips[first]["timeline"][0], clips[last]["timeline"][1]
    del clips[first:last+1]
    if close_gap:
        for clip in clips[first:]:
            clip["timeline"] = [round(t-right+left, 3) for t in clip["timeline"]]
    return expected


def delete_clip(st, pid, clip_id, clip_ids, close_gap):
    return _remove(st, pid, [clip_id], clip_ids, close_gap, True)


def delete_group(st, pid, remove_ids, clip_ids, close_gap, confirm=False):
    if len(remove_ids) < 2:
        raise ValueError("Use dji_delete_clip to remove one shot")
    return _remove(st, pid, remove_ids, clip_ids, close_gap, confirm)


def _remove(st, pid, remove_ids, clip_ids, close_gap, confirm):
    old = draft.summarize(draft.load(pid)[1])
    expected = removal_plan(old, remove_ids, clip_ids, close_gap)
    player = Player(st, pid)
    if player.running() or timeline.switches(st, player.scale)[1]["magnet"] != close_gap:
        raise gui.StudioError("Pause and match close_gap to the current main track magnet")
    group = len(remove_ids) > 1
    kept = timeline.tracks(expected)[0]
    if not confirm:
        return {"status": "preview", "remove_ids": remove_ids, "close_gap": close_gap,
                "remaining": [c["clip_id"] for c in kept], "ranges": [c["timeline"] for c in kept]}
    backup = str(draft.backup(pid))
    invoke(st, pid, old, remove_ids[-1], "delete clip", expected_magnet=close_gap,
           clip_ids=remove_ids if group else None)
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        new = draft.summarize(draft.load(pid)[1])
        if new == old or st.overlay() or st.dialogs():
            continue
        if new == expected and ui.editor(st, pid) == player.state:
            removed = {"removed_clips": remove_ids} if group else {"removed_clip": remove_ids[0]}
            return {"status": "verified", **removed, "closed_gap": close_gap,
                    "remaining": [c["clip_id"] for c in kept], "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed clip deletion. Inspect the remaining timeline. Backup: {backup}")
