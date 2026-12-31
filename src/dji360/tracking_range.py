"""Trim or restore a Smart Tracking edge through Studio's green timeline handles."""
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


def manual_frames(clip, fps, *, allow_hidden=False):
    """Keep manual keys outside the active portions of all tracked paths."""
    left, right = (round(t*fps) for t in clip["timeline"])
    frames = [left+round(k["t"]*fps) for k in clip["keyframes"]]
    if not frames:
        return frames
    limits = [bounds(clip, group, fps) for group in clip.get("keyframe_groups", [])]
    if (frames != sorted(set(frames)) or (not allow_hidden and not left <= frames[0] <= frames[-1] < right)
            or any(a <= f < b for a, b in limits for f in frames)):
        raise gui.StudioError("Manual keys must occupy distinct frames outside Smart Tracking")
    return frames


def manual_keys(doc, clip):
    if not clip["keyframes"]:
        return []
    keys = native.tracking_channel(doc, clip).get("keyframes", [])
    if len(keys) != len(clip["keyframes"]):
        raise gui.StudioError("Cannot verify all manual keys on the tracked shot")
    return keys


def plan(clip, group_id, edge, expected_frame, frame, fps):
    groups = clip.get("keyframe_groups", [])
    if (clip.get("view_mode") not in ("free view", "direction lock")
            or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1
            or not groups or any(g["type"] != 2 for g in groups)
            or len({g["id"] for g in groups}) != len(groups)):
        raise ValueError("Use a normal-speed Free View or Direction Lock OSV shot with only Smart Tracking ranges")
    hits = [g for g in groups if g["id"] == group_id]
    if len(hits) != 1 or edge not in ("start", "end") or type(frame) is not int or type(expected_frame) is not int:
        raise ValueError("Confirm the tracking group, edge and frame numbers")
    group = hits[0]
    start, stop = bounds(clip, group, fps)
    current = start if edge == "start" else stop
    if current != expected_frame:
        raise ValueError("The chosen edge is no longer at expected_frame")
    left, right = [round(t*fps) for t in clip["timeline"]]
    if not left <= start < stop <= right or not left <= frame <= right:
        raise ValueError("Keep the full tracking range inside the clip")
    a, b = (frame, stop) if edge == "start" else (start, frame)
    low = left+round(group["first"]["t"]*fps)
    high = left+round(group["last"]["t"]*fps)+1
    if not low <= a < b <= high or b-a < 2:
        raise ValueError("Keep at least two frames within the recorded tracking samples")
    if any(a <= f < b for f in manual_frames(clip, fps)):
        raise ValueError("A tracking range cannot cover a manual key")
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


def shot_geometry(image, header, clip, limits, fps):
    x, top = header[:2]
    left = x-22
    pixels = image.load()
    if left < 80 or top+70 >= image.height:
        raise gui.StudioError("Fit the full shot in Studio's timeline")
    # Read the selected shot's white border, not the width of its truncated filename.
    def border(u):
        return all(min(pixels[u, top+dy][:3]) > 200 for dy in (8, 24, 45, 57))

    def outside(u):
        # The two-pixel playhead can sit over the right edge after restoring the last frame.
        value = pixels[u, top+57][:3]
        return max(value) < 100 or (
            min(value) >= 120 and max(value) <= 150 and max(value)-min(value) < 5
            and min(pixels[u, top-12][:3]) >= 120 and max(pixels[u+2, top+57][:3]) < 100)

    ends = [u for u in range(x+24, image.width-5) if border(u)
            and outside(u+2) and min(pixels[u+4, top-3][:3]) < 175]
    # A fractional zoom can place the full-height white line one pixel
    # farther inside the shot. Verify the adjacent dim edge before adjusting.
    # The thumbnail beneath the middle of the stroke can be brighter than the header.
    if (not border(left+1) and border(left+2)
            and all(100 <= min(pixels[left+1, top+dy][:3]) <= 200 for dy in (8, 57))
            and all(100 <= min(pixels[left+1, top+dy][:3]) < min(pixels[left+2, top+dy][:3])
                    for dy in (24, 45))):
        left += 1
    if not ends or not border(left+1):
        raise gui.StudioError("Cannot verify the selected shot outline")
    right = ends[0]+2
    first, last = (round(t*fps) for t in clip["timeline"])
    scale = (right-left)/(last-first)
    # With stacked titles the header can round up by one pixel. Require a
    # continuous bright outline on a single row that ends at this clip.
    if scale < 1.2 or not any(
            min(pixels[right+2, row][:3]) < 175
            and all(min(pixels[u, row][:3]) > 175 for u in range(left+6, right-6, 6))
            for row in (top-3, top-2)):
        raise gui.StudioError("Zoom in and show the whole selected clip")
    a, b = [left+round((f-first)*scale) for f in limits]
    if b-a < 30:
        raise gui.StudioError("Zoom in to see the range handles")
    return left, right, a, b


def geometry(image, header, clip, limits, fps):
    left, right, a, b = shot_geometry(image, header, clip, limits, fps)
    top = header[1]
    pixels = image.load()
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


def drag_points(left, right, a, b, first, last, edge, current, frame, desired, *, movement=False):
    scale = (right-left)/(last-first)
    shift = round((frame-current)*scale)
    # Start five pixels inside the green highlight when it touches the white shot border.
    # Moving from an interior handle back to the border uses the usual two-pixel inset.
    outer = current in (first, last)
    inset = 5 if outer else 2
    x = a+inset if edge == "start" else b-inset
    end = x+shift
    minimum = 5 if movement and abs(current-frame) == 1 and not outer else 8
    if (abs(shift) < minimum or (desired[1]-desired[0])*scale < 30
            or not left+inset <= x <= right-inset or not left+2 <= end <= right-2
            or not outer and min(x-left, right-x) < 10
            or frame not in (first, last) and min(end-left, right-end) < 10):
        raise gui.StudioError("Zoom in or choose a larger move away from the shot edges")
    return x, end


def verified(before, after, idx, group_id, edge, limits, fps, old_nodes, new_nodes, *, backup=None):
    expected = deepcopy(before)
    rows = timeline.tracks(after)
    if not rows or len(rows) != len(timeline.tracks(before)) or len(rows[0]) <= idx:
        return False
    clip = timeline.tracks(expected)[0][idx]
    matches = [g for g in rows[0][idx].get("keyframe_groups", []) if g["id"] == group_id]
    if len(matches) != 1 or matches[0].get("active_samples", 0) < 2:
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
    if nodes != new_nodes:
        return False
    actual = bounds(clip, current, fps)
    if actual != limits and backup:
        index = 0 if edge == "start" else 1
        raise gui.StudioError(
            f"Studio saved the {edge} edge at frame {actual[index]} instead of {limits[index]}. "
            f"Read the saved range with dji_read_project and zoom in before adjusting it. Backup: {backup}")
    return actual == limits


def refine(player, frame, left, right, x, *, right_edge=False):
    """Prefer the second matching pixel. Either outer pixel can round to a neighbor."""
    origin = x
    visited = set()
    matches = []
    for _ in range(7):
        time.sleep(.16)
        player.check()
        current = player.frame()
        if abs(current-frame) > 3 or player.running():
            return
        # The exclusive end can sit beyond the last interior pixel. Only
        # extend a captured end handle to the verified boundary of its shot.
        if right_edge and x == right-2 and current == frame-1:
            yield right
            time.sleep(.25)
            return
        if current == frame:
            matches.append(x)
        if len(matches) == 3 or (matches and current != frame):
            x = matches[len(matches)//2]
            yield x
            # Reversing the drag by a pixel can leave Studio on the adjacent
            # frame even when this same pixel matched in the forward pass.
            direction = 0
            for _ in range(3):
                time.sleep(.25)
                player.check()
                actual = player.frame()
                if abs(actual-frame) != 1 or player.running():
                    return
                if direction and direction != frame-actual:
                    return
                direction = frame-actual
                x += direction
                if not left+2 <= x <= right-2 or abs(x-origin) > 5:
                    return
                yield x
            time.sleep(.25)
            return
        visited.add(x)
        x += 1 if current <= frame else -1
        if not left+2 <= x <= right-2 or x in visited or abs(x-origin) > 5:
            return
        yield x


def selected_geometry(before, after, at_clip_end):
    left, right, a, b, y, selected = before
    if after == (left, right, a, b, y, True):
        return after
    # At the exclusive end the vertical playhead can extend the white outline
    # by one pixel. Selecting the path moves the playhead away from the border.
    l, r, start, stop, row, active = after
    if (at_clip_end and not selected and active and l == left and y == row and r == right-1
            and 0 <= a-start <= 1 and 0 <= b-stop <= 1):
        return after
    raise gui.StudioError("Select the green tracking range first")


def change(st, pid, clip_id, group_id, edge, expected_frame, frame, *, expected_doc=None):
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    doc = draft.load(pid)[1]
    if expected_doc is not None and doc != expected_doc:
        raise gui.StudioError(ui.STALE)
    before = draft.summarize(doc)
    clips = timeline.layer_video(before)
    layers = native.tracking_layers(doc, before)
    idx = clip_menu.index_of({"tracks": [{"clips": clips}]}, clip_id, allow_flat=True)
    clip = clips[idx]
    group, limits, desired = plan(clip, group_id, edge, expected_frame, frame, player.fps)
    groups = clip["keyframe_groups"]
    old_nodes = native.originals(doc, groups)
    locked = native.locked_channels(doc, clip)
    retained = native.locked_channels(doc, clip, group_id)
    manual = manual_keys(doc, clip)
    result = {"clip_id": clip_id, "edge": edge, "frame": frame}
    if limits == desired:
        return dict(result, status="unchanged", group=group)

    def guard():
        player.check()
        current = draft.load(pid)[1]
        boxes, selected = framing.layer_selection(st, player, before)
        if (selected != [idx] or player.running() or draft.summarize(current) != before
                or ((layers or expected_doc is not None) and current != doc)
                or native.originals(current, groups) != old_nodes or manual_keys(current, clip) != manual
                or native.locked_channels(current, clip) != locked):
            raise gui.StudioError(ui.STALE)
        return geometry(st.shot(), framing.osv_header(boxes[idx], clips), clip, limits, player.fps)

    timeline.select_layer(st, player, before, [clip_id])
    initial = guard()
    left, right, a, b, y, selected = initial
    first, last = (round(t*player.fps) for t in clip["timeline"])
    x, end = drag_points(left, right, a, b, first, last, edge, expected_frame, frame, desired)
    backup = str(draft.backup(pid))
    at_end = player.frame() == last
    if not selected:
        st._send(st.hwnd, (a+b)//2, y, hover=.15)
        time.sleep(.8)
    active = guard()
    left, right, a, b, y, _ = selected_geometry(initial, active, at_end and player.frame() != last)
    if initial[:5] != active[:5]:
        x, end = drag_points(left, right, a, b, first, last, edge, expected_frame, frame, desired)
        if guard() != active:
            raise gui.StudioError(ui.STALE)
    if expected_frame in (first, last) and not green(st.shot().getpixel((x, y+25))):
        raise gui.StudioError("Cannot verify the selected green handle at the shot boundary")
    try:
        ui._drag(st, st.hwnd, (x, y), (end, y),
                 refine_x=lambda u: refine(player, frame, left, right, u, right_edge=edge == "end" and frame == last))
    except Exception as exc:
        raise gui.StudioError(f"Check the tracking range before retrying. Backup: {backup}. {exc}") from exc
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        nodes = native.originals(saved, groups)
        if (native.tracking_layers(saved, after) == layers and manual_keys(saved, clip) == manual
                and native.locked_channels(saved, clip, group_id) == retained
                and verified(before, after, idx, group_id, edge, desired, player.fps, old_nodes, nodes,
                             backup=backup)):
            player.check()
            current = timeline.tracks(after)[0][idx]
            updated = next(g for g in current["keyframe_groups"] if g["id"] == group_id)
            return dict(result, status="verified", group=updated, backup=backup,
                        joins=native.tracking_joins(current, player.fps))
        break
    raise gui.StudioError(f"Unconfirmed tracking edge. Check the actual range before retrying. Backup: {backup}")
