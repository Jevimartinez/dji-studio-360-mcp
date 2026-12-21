"""Trim or restore an interior Smart Tracking edge through Studio's green timeline handles."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import clip_menu, draft, framing, gui, native, studio_ui as ui, timeline
from .playback import Player

Edge = Literal["start", "end"]


def bounds(clip, group, fps):
    left = round(clip["timeline"][0]*fps)
    return tuple(left+round((group[key]-clip["source_in"])*fps) for key in ("source_in", "source_out"))


def plan(clip, group_id, edge, expected_frame, frame, fps):
    groups = clip.get("keyframe_groups", [])
    if (clip.get("view_mode") != "free view" or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1
            or clip["keyframes"] or not groups or any(g["type"] != 2 for g in groups)
            or len({g["id"] for g in groups}) != len(groups)):
        raise ValueError("Use a normal-speed Free View OSV shot with only Smart Tracking ranges")
    hits = [g for g in groups if g["id"] == group_id]
    if len(hits) != 1 or edge not in ("start", "end") or type(frame) is not int or type(expected_frame) is not int:
        raise ValueError("Confirm the tracking group, edge and frame numbers")
    group = hits[0]
    start, stop = bounds(clip, group, fps)
    current = start if edge == "start" else stop
    if current != expected_frame:
        raise ValueError("The chosen edge is no longer at expected_frame")
    left, right = [round(t*fps) for t in clip["timeline"]]
    if not left < current < right or not left < frame < right:
        raise ValueError("Only adjust interior handles away from the clip trim edges")
    a, b = (frame, stop) if edge == "start" else (start, frame)
    low = left+round(group["first"]["t"]*fps)
    high = left+round(group["last"]["t"]*fps)+1
    if not low <= a < b <= high or b-a < 2:
        raise ValueError("Keep at least two frames within the recorded tracking samples")
    for other in groups:
        if other is group:
            continue
        x, y = bounds(clip, other, fps)
        if max(x, a) < min(y, b):
            raise ValueError("Tracking ranges cannot overlap")
    return group, (start, stop), (a, b)


def green(rgb):
    r, g, b = rgb[:3]
    return g-r > 55 and b-r > 27 and g > b


def geometry(image, header, clip, limits, fps):
    x, top = header[:2]
    left = x-22
    pixels = image.load()
    if left < 80 or top+70 >= image.height:
        raise gui.StudioError("Fit the full shot in Studio's timeline")
    # Read the selected shot's white border, not the width of its truncated filename.
    def border(u):
        return all(min(pixels[u, top+dy][:3]) > 200 for dy in (8, 24, 45, 57))

    ends = [u for u in range(x+24, image.width-5) if border(u)
            and max(pixels[u+2, top+57][:3]) < 100 and min(pixels[u+4, top-3][:3]) < 175]
    if not ends or not border(left+1):
        raise gui.StudioError("Cannot verify the selected shot outline")
    right = ends[0]+2
    first, last = (round(t*fps) for t in clip["timeline"])
    scale = (right-left)/(last-first)
    if scale < 1.2 or not all(min(pixels[u, top-3][:3]) > 175 for u in range(left+6, right-6, 6)):
        raise gui.StudioError("Zoom in and show the whole selected clip")
    a, b = [left+round((f-first)*scale) for f in limits]
    if b-a < 30:
        raise gui.StudioError("Zoom in to see the tracking handles")
    samples = list(range(a+7, b-6, 3))

    def bar(y):
        return sum(green(pixels[u, y]) for u in samples) >= .9*len(samples)

    if not bar(top+32):
        raise gui.StudioError("Cannot verify the green tracking range")
    selected = bar(top+57)
    if selected:
        for u in (a-6, b+6):
            if left < u < right and green(pixels[u, top+57]):
                raise gui.StudioError("Selected tracking range does not match the saved bounds")
    return left, right, a, b, top+32, selected


def verified(before, after, idx, group_id, edge, limits, fps, old_nodes, new_nodes):
    expected = deepcopy(before)
    rows = timeline.tracks(after)
    if len(rows) != 1 or len(rows[0]) <= idx:
        return False
    clip = timeline.tracks(expected)[0][idx]
    matches = [g for g in rows[0][idx].get("keyframe_groups", []) if g["id"] == group_id]
    if len(matches) != 1 or bounds(clip, matches[0], fps) != limits or matches[0].get("active_samples", 0) < 2:
        return False
    current = matches[0]
    target = next(g for g in clip["keyframe_groups"] if g["id"] == group_id)
    key = "source_start" if edge == "start" else "source_end"
    field = "source_in" if edge == "start" else "source_out"
    target[field] = current[field]
    for name in ("active_first", "active_last", "active_samples"):
        target.pop(name, None)
        if name in current:
            target[name] = current[name]
    if after != expected or set(old_nodes) != set(new_nodes):
        return False
    nodes = dict(old_nodes)
    nodes[group_id] = dict(nodes[group_id], **{key: round(current[field]*1e6)})
    return nodes == new_nodes


def change(st, pid, clip_id, group_id, edge, expected_frame, frame):
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx = clip_menu.index_of(before, clip_id)
    clips = timeline.tracks(before)[0]
    clip = clips[idx]
    group, limits, desired = plan(clip, group_id, edge, expected_frame, frame, player.fps)
    groups = clip["keyframe_groups"]
    old_nodes = native.originals(doc, groups)
    result = {"clip_id": clip_id, "edge": edge, "frame": frame}
    if limits == desired:
        return dict(result, status="unchanged", group=group)

    def guard():
        player.check()
        current = draft.load(pid)[1]
        boxes, selected = framing.selection(st, clips, 1)
        if (selected != [idx] or player.running() or draft.summarize(current) != before
                or native.originals(current, groups) != old_nodes):
            raise gui.StudioError(ui.STALE)
        return geometry(st.shot(), boxes[idx], clip, limits, player.fps)

    framing.select(st, pid, clip_id)
    left, right, a, b, y, selected = guard()
    first, last = (round(t*player.fps) for t in clip["timeline"])
    shift = round((frame-expected_frame)*(right-left)/(last-first))
    x = a+2 if edge == "start" else b-2
    if (abs(shift) < 8 or not left+10 <= min(x, x+shift) <= max(x, x+shift) <= right-10
            or (desired[1]-desired[0])*(right-left)/(last-first) < 30):
        raise gui.StudioError("Zoom in or choose a larger move away from the shot edges")
    backup = str(draft.backup(pid))
    if not selected:
        st._send(st.hwnd, (a+b)//2, y, hover=.15)
        time.sleep(.8)
    if guard() != (left, right, a, b, y, True):
        raise gui.StudioError("Select the green tracking range first")
    ui._drag(st, st.hwnd, (x, y), (x+shift, y))
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        nodes = native.originals(saved, groups)
        if verified(before, after, idx, group_id, edge, desired, player.fps, old_nodes, nodes):
            player.check()
            current = timeline.tracks(after)[0][idx]
            updated = next(g for g in current["keyframe_groups"] if g["id"] == group_id)
            return dict(result, status="verified", group=updated, backup=backup,
                        joins=native.tracking_joins(current, player.fps))
        break
    raise gui.StudioError(f"Unconfirmed tracking edge. Check the actual range before retrying. Backup: {backup}")
