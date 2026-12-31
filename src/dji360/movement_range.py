"""Resize a linked Free View template with Studio's orange timeline handles."""
from copy import deepcopy
import time

from . import draft, framing, gui, move_key, movement, movement_remove, native
from . import studio_ui as ui, timeline, tracking_range
from .playback import Player


def plan(shot, group_id, edge, expected_frame, frame, fps):
    if (shot.get("view_mode") != "free view" or shot.get("speed_type") == 3 or shot.get("speed") != 1
            or edge not in ("start", "end") or type(expected_frame) is not int or type(frame) is not int):
        raise ValueError("Confirm integer edge frames on a normal-speed Free View shot")
    first, last = timeline.ranges([shot], fps)[0]
    ranges = movement.group_ranges(shot, fps)
    target = next((span for span in ranges if span[2]["id"] == group_id), None)
    if not target:
        raise ValueError("Confirm the saved camera movement ID")
    start, stop, group = target
    if (start if edge == "start" else stop) != expected_frame:
        raise ValueError("The chosen edge is no longer at expected_frame")
    a, b = (frame, stop) if edge == "start" else (start, frame)
    if not first <= a < b <= last:
        raise ValueError("Keep the full movement inside the shot")
    if any(x <= b and a <= y for x, y, g in ranges if g is not group):
        raise ValueError("Do not overlap another movement, including its endpoint keys")
    manual = [first+round(k["t"]*fps) for k in shot["keyframes"]]
    if any(a <= t <= b or any(x <= t <= y for x, y, _ in ranges) for t in manual):
        raise ValueError("A movement cannot cover a manual key")
    keys = [first+round(k["t"]*fps) for k in group["keyframes"]]
    projected = [a+round((k-start)*(b-a)/(stop-start)) for k in keys]
    if len(set(projected)) != len(keys):
        raise ValueError("Leave enough frames for each key in this template")
    return group, (start, stop), (a, b), keys


def verified(doc, saved, clip_id, group_id, edge, desired, fps):
    """Allow only the edge, its source reference and proportionally retimed key timestamps."""
    expected = deepcopy(doc)
    old = move_key.nodes(expected)
    new = move_key.nodes(saved)
    if set(old) != set(new) or group_id not in old:
        return False
    node, updated = old[group_id], new[group_id]
    channel = native.free_channel(expected, clip_id)
    refs = [r for r in channel.get("group_refs", []) if r.get("g") == group_id]
    if len(refs) != 1:
        return False
    ref = refs[0]
    a, b = ref.get("ss", 0), ref["se"]
    field = "source_"+edge
    value = updated.get(field, 0)
    if value or field in updated:
        node[field] = value
    else:
        node.pop(field, None)
    key = "ss" if edge == "start" else "se"
    if value or key != "ss":
        ref[key] = value
    else:
        ref.pop(key, None)
    x, y = ref.get("ss", 0), ref["se"]
    if not a < b or not x < y or (x, y) == (a, b):
        return False
    for original, current in zip(node["keyframes"], updated.get("keyframes", [])):
        t = current.get("p", 0)
        projected = x+(original.get("p", 0)-a)*(y-x)/(b-a)
        # A template's original last sample may sit one microsecond before its endpoint.
        if abs(t-projected) > 2+(y-x)/(b-a):
            return False
        if t or "p" in current:
            original["p"] = t
        else:
            original.pop("p", None)
    if old != new or draft.summarize(expected) != draft.summarize(saved):
        return False
    clip = next(c for c in timeline.layer_video(draft.summarize(saved)) if c["clip_id"] == clip_id)
    return any(g["id"] == group_id and (start, stop) == desired
               for start, stop, g in movement.group_ranges(clip, fps))


def change(st, pid, clip_id, group_id, edge, expected_frame, frame, preview=False):
    player = Player(st, pid)
    fps = player.fps
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, clips = movement.picture_target(before, clip_id)
    shot = clips[idx]
    group, limits, desired, keys = plan(shot, group_id, edge, expected_frame, frame, fps)
    groups = shot["keyframe_groups"]
    refs = native.free_channel(doc, clip_id).get("group_refs", [])
    if len(refs) != len(groups) or group_id not in movement.saved_groups(doc, clip_id, groups):
        raise gui.StudioError("Cannot verify every saved camera movement")
    result = dict(clip_id=clip_id, group_id=group_id, preset=group["movement"]["preset"], edge=edge,
                  previous_frame=expected_frame, frame=frame, start_frame=desired[0], end_frame=desired[1],
                  previous_keys=keys)
    if preview:
        return dict(result, status="preview")
    if limits == desired:
        return dict(result, status="unchanged", group=group)
    paused = player.frame()
    info = dict(start_frame=limits[0], end_frame=limits[1], key_frames=keys, frame=paused)

    def guard():
        player.check()
        boxes, selected = framing.layer_selection(st, player, before)
        current = draft.load(pid)[1]
        if (selected != [idx] or player.running() or player.frame() != paused or st.overlay()
                or draft.summarize(current) != before or move_key.nodes(current) != move_key.nodes(doc)):
            raise gui.StudioError(ui.STALE)
        header = framing.osv_header(boxes[idx], clips)
        return movement_remove.geometry(st.shot(), header, shot, info, fps)

    shape, selected = guard()
    left, right, a, b, point, row = shape
    first, last = timeline.ranges([shot], fps)[0]
    x, end = tracking_range.drag_points(left, right, a, b, first, last, edge, expected_frame, frame, desired,
                                        movement=True)
    if not selected:
        st._send(st.hwnd, point, row, hover=.15)
        time.sleep(.8)
    backup = str(draft.backup(pid))
    if guard() != (shape, True):
        raise gui.StudioError("Cannot verify the selected orange movement")
    # Use the bottom of the highlight, away from the endpoint diamonds.
    try:
        ui._drag(st, st.hwnd, (x, row+22), (end, row+22),
                 refine_x=lambda u: tracking_range.refine(player, frame, left, right, u))
    except Exception as exc:
        raise gui.StudioError(f"Check the movement before retrying. Backup: {backup}. {exc}") from exc
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.45)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        player.check()
        if not player.running() and verified(doc, saved, clip_id, group_id, edge, desired, fps):
            clip = timeline.tracks(after)[0][idx]
            updated = next(g for g in clip["keyframe_groups"] if g["id"] == group_id)
            return dict(result, status="verified", group=updated, backup=backup, playhead=player.frame(),
                        key_frames=[first+round(k["t"]*fps) for k in updated["keyframes"]],
                        joins=movement.joins(clip, fps, group_id))
        # The playhead can show the requested end until mouse-up, yet Studio
        # can serialize its neighbor. Report only fully verified near misses.
        for adjacent in (frame-1, frame+1):
            actual = (adjacent, desired[1]) if edge == "start" else (desired[0], adjacent)
            if verified(doc, saved, clip_id, group_id, edge, actual, fps):
                raise gui.StudioError(
                    f"Studio saved the movement {edge} at frame {adjacent}, requested {frame}. "
                    f"Read the new range before adjusting it or using Undo. Backup: {backup}")
        break
    raise gui.StudioError(f"Unconfirmed movement timing. Inspect all keys before retrying. Backup: {backup}")
