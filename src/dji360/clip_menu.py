"""Verified context-menu actions for a selected clip on a visible video track."""
from __future__ import annotations

import hashlib
import json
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


def invoke(st, pid, old, clip_id, command, *, expected_magnet=None, clip_ids=None, expected_nodes=None):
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
    current = draft.load(pid)[1]
    if (ui.identity(st) != state or draft.summarize(current) != old
            or expected_nodes is not None and timeline.history_nodes(current) != expected_nodes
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


def removal_runs(clip_ids, remove_ids):
    """Group a strictly ordered subset into separate native selections."""
    positions = {key: i for i, key in enumerate(clip_ids)}
    if not all(clip_ids) or len(positions) != len(clip_ids):
        raise ValueError("Confirm unique video IDs")
    previous, runs = -2, []
    for key in remove_ids:
        index = positions.get(key)
        if index is None or index <= previous:
            raise ValueError("Provide distinct video IDs to remove in timeline order")
        if index != previous+1:
            runs.append([])
        runs[-1].append(key)
        previous = index
    return runs


def remaining_nodes(nodes, track_id, ids, close_gap):
    """Predict a single native removal at microsecond precision, including asset references."""
    track = nodes.get(track_id, {})
    if not nodes or track.get("__type__") != "Track" or track.get("type") != 1:
        raise gui.StudioError("Cannot verify the original video track")
    links = track.get("clips", [])
    order = [link["id"] for link in links]
    if not ids or len(ids) >= len(order) or removal_runs(order, ids) != [ids]:
        raise ValueError("Keep at least one shot and remove one consecutive selection per step")
    removed = set(ids)
    kept, shift, previous = [], 0, None
    expected = nodes.copy()
    for link in links:
        key = link["id"]
        clip = nodes.get(key, {})
        start, end = link.get("s", 0), link["e"]
        if (clip.get("parent_id") != track_id or clip.get("__type__") not in ("VideoClip", "PanoramaVideo")
                or type(start) is not int or type(end) is not int or not 0 <= start < end
                or clip.get("time_range") != [start, end]
                or previous is not None and (start < previous or close_gap and start != previous)):
            raise gui.StudioError("Cannot verify the saved video ranges and magnet")
        previous = end
        if key in removed:
            if close_gap:
                shift += end-start
            continue
        moved = dict(link)
        if shift:
            moved.update(s=start-shift, e=end-shift)
            if moved["s"] == 0:
                del moved["s"]
            expected[key] = dict(clip, time_range=[start-shift, end-shift])
        kept.append(moved)
    expected[track_id] = dict(track, clips=kept)
    return discard_clips(expected, ids)


def discard_clips(nodes, ids):
    """Remove owned filters, metadata and framing nodes, retaining the library assets."""
    expected = nodes.copy()
    removed = set(ids)
    children = {}
    for key, node in nodes.items():
        children.setdefault(node.get("parent_id"), []).append(key)
    queue = list(ids)
    while queue:
        for key in children.get(queue.pop(), []):
            if key not in removed:
                removed.add(key)
                queue.append(key)
    for key in removed:
        del expected[key]
    for key, node in list(expected.items()):
        if node["__type__"] == "Asset" and removed.intersection(node.get("ref_nodes", [])):
            refs = [ref for ref in node["ref_nodes"] if ref not in removed]
            asset = node.copy()
            if refs:
                asset["ref_nodes"] = refs
            else:
                del asset["ref_nodes"]
            expected[key] = asset
    return expected


def separate_steps(doc, runs, clip_ids, close_gap):
    """Preflight every native menu action before making the first selection."""
    old = draft.summarize(doc)
    populated = [track for track in old["tracks"] if track["clips"]]
    if len(populated) != 1 or populated[0].get("type") != 1:
        raise gui.StudioError("Use one populated video track")
    track_id = populated[0]["id"]
    nodes = timeline.history_nodes(doc)
    for ids in reversed(runs):
        # Validate markers, transitions, clip types and the current full ID list.
        planned = removal_plan(old, ids, clip_ids, close_gap)
        new = remaining_nodes(nodes, track_id, ids, close_gap)
        doc = dict(doc, data=dict(doc["data"], nodes=list(new.values())))
        after = draft.summarize(doc)
        for shot, link in zip(timeline.tracks(planned)[0], new[track_id]["clips"], strict=True):
            shot["timeline"] = [round(link.get("s", 0)/1e6, 3), round(link["e"]/1e6, 3)]
        if after != planned:
            raise gui.StudioError("Cannot verify the surviving video clips")
        yield ids, old, nodes, after, new
        old, nodes = after, new
        clip_ids = [c["clip_id"] for c in timeline.tracks(after)[0]]


def remove_separate(st, pid, runs, clip_ids, close_gap, confirm, expected_revision):
    doc = draft.load(pid)[1]
    final = None
    for _, _, _, after, _ in separate_steps(doc, runs, clip_ids, close_gap):
        final = after
    if final is None:
        raise ValueError("Choose shots to remove")
    player = Player(st, pid)
    if player.scale != 1 or player.running() or timeline.switches(st, player.scale)[1]["magnet"] != close_gap:
        raise gui.StudioError("Pause at 100% scaling and match close_gap to the main track magnet")
    original = timeline.history_nodes(doc)
    payload = json.dumps([pid, original, runs, close_gap], sort_keys=True, allow_nan=False)
    revision = hashlib.sha256(payload.encode()).hexdigest()
    kept = timeline.tracks(final)[0]
    common = dict(remaining=[c["clip_id"] for c in kept], ranges=[c["timeline"] for c in kept],
                  selections=list(reversed(runs)), undo_steps=len(runs))
    requested = [key for run in runs for key in run]
    if not confirm:
        return dict(common, status="preview", remove_ids=requested, close_gap=close_gap,
                    expected_revision=revision)
    if revision != expected_revision or timeline.history_nodes(draft.load(pid)[1]) != original:
        raise gui.StudioError("Preview the separate selections again and confirm their expected_revision")
    backup = str(draft.backup(pid))
    done = 0
    try:
        for ids, old, nodes, after, new in separate_steps(doc, runs, clip_ids, close_gap):
            player.check()
            if (player.running() or timeline.history_nodes(draft.load(pid)[1]) != nodes
                    or timeline.switches(st, player.scale)[1]["magnet"] != close_gap):
                raise gui.StudioError(ui.STALE)
            invoke(st, pid, old, ids[-1], "delete clip", expected_magnet=close_gap,
                   clip_ids=ids if len(ids) > 1 else None, expected_nodes=nodes)
            check_removed(st, pid, player, old, after, new)
            done += 1
    except Exception as exc:
        raise gui.StudioError(f"Stopped after {done} of {len(runs)} verified selections. "
                              f"Inspect the timeline before retrying. {exc} Backup: {backup}") from exc
    return dict(common, status="verified", removed_clips=requested, closed_gap=close_gap, backup=backup)


def delete_group(st, pid, remove_ids, clip_ids, close_gap, confirm=False, expected_revision=None):
    if len(remove_ids) < 2:
        raise ValueError("Use dji_delete_clip to remove one shot")
    runs = removal_runs(clip_ids, remove_ids)
    if len(runs) > 1:
        return remove_separate(st, pid, runs, clip_ids, close_gap, confirm, expected_revision)
    if expected_revision is not None:
        raise ValueError("A separate selection preview cannot confirm a consecutive group")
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
    try:
        check_removed(st, pid, player, old, expected)
    except gui.StudioError as exc:
        raise gui.StudioError(f"{exc} Backup: {backup}") from exc
    removed = {"removed_clips": remove_ids} if group else {"removed_clip": remove_ids[0]}
    return {"status": "verified", **removed, "closed_gap": close_gap,
            "remaining": [c["clip_id"] for c in kept], "backup": backup}


def check_removed(st, pid, player, old, expected, nodes=None):
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        doc = draft.load(pid)[1]
        new = draft.summarize(doc)
        if new == old or st.overlay() or st.dialogs():
            continue
        if (new == expected and timeline.saved_editor(st, pid, player.state, doc, deadline)
                and (nodes is None or timeline.history_nodes(doc) == nodes)):
            return
        break
    raise gui.StudioError("Unconfirmed clip deletion. Inspect the remaining timeline.")
