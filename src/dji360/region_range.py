"""Adjust the blue Camera View region handles without moving individual keys."""
from copy import deepcopy
import time

from . import clip_menu, draft, framing, gui, native, regions, studio_ui as ui, timeline
from .playback import Player
from .tracking_range import bounds, drag_points, refine, shot_geometry


def region(clip, group_id, fps):
    groups = clip.get("keyframe_groups", [])
    if (clip.get("view_mode") != "camera view" or clip["keyframes"] or clip.get("speed_type") == 3
            or clip.get("speed", 1) != 1 or any(g["type"] != 3 or not g.get("keyframes") for g in groups)
            or len({g["id"] for g in groups}) != len(groups)):
        raise ValueError("Use a normal-speed Camera View shot with region keys only")
    group = next((g for g in groups if g["id"] == group_id), None)
    if not group:
        raise ValueError("Confirm the region ID")
    return group, bounds(clip, group, fps)


def plan(clip, group_id, edge, expected_frame, frame, fps):
    group, (start, stop) = region(clip, group_id, fps)
    if edge not in ("start", "end") or type(frame) is not int or type(expected_frame) is not int:
        raise ValueError("Confirm the region ID, edge and frame numbers")
    first, last = (round(t*fps) for t in clip["timeline"])
    if ((start if edge == "start" else stop) != expected_frame or not first <= expected_frame <= last
            or not first <= frame <= last or max(first, start) >= min(last, stop)):
        raise ValueError("Check the visible region handle and expected_frame")
    a, b = (frame, stop) if edge == "start" else (start, frame)
    positions = [first+round(k["t"]*fps) for k in group["keyframes"]]
    if (not a <= min(positions) <= max(positions) < b
            or max(first, a) >= min(last, b)):
        raise ValueError("Keep all keys in the region and its edited handle inside the shot")
    for other in clip["keyframe_groups"]:
        if other is group:
            continue
        x, y = bounds(clip, other, fps)
        if max(x, a) < min(y, b):
            raise ValueError("Camera View regions cannot overlap")
    return group, (start, stop), (a, b)


def protected(doc, clip, group_id, edge):
    """Exclude only the changed handle from the full region and reference checks."""
    from .tracking_cut import framing_nodes

    channel = regions.channel(doc, clip)
    keep = framing_nodes(doc)
    ref = deepcopy(channel)
    entry, = [r for r in ref["group_refs"] if r["g"] == group_id]
    entry.pop("ss" if edge == "start" else "se", None)
    keep[ref["id"]] = ref
    keep[group_id] = keep[group_id].copy()
    keep[group_id].pop("source_"+edge, None)
    return keep


def verified(before, after, idx, group_id, edge, desired, fps, old_nodes, new_nodes):
    expected = deepcopy(before)
    rows = timeline.tracks(after)
    if not rows or len(rows) != len(timeline.tracks(before)) or idx >= len(rows[0]) or set(old_nodes) != set(new_nodes):
        return False
    clip = timeline.tracks(expected)[0][idx]
    matches = [g for g in rows[0][idx].get("keyframe_groups", []) if g["id"] == group_id]
    if len(matches) != 1 or bounds(clip, matches[0], fps) != desired:
        return False
    group = next(g for g in clip["keyframe_groups"] if g["id"] == group_id)
    field = "source_in" if edge == "start" else "source_out"
    group[field] = matches[0][field]
    nodes = deepcopy(old_nodes)
    key = "source_"+edge
    value = round(group[field]*1e6)
    if value or key in new_nodes[group_id]:
        nodes[group_id][key] = value
    else:
        nodes[group_id].pop(key, None)
    return after == expected and nodes == new_nodes


def geometry(image, header, clip, limits, fps):
    left, right, a, b = shot_geometry(image, header, clip, limits, fps)
    first, last = (round(t*fps) for t in clip["timeline"])
    if (right-left)/(last-first) < 1.95:
        raise gui.StudioError("Zoom to at least two pixels per frame and show the whole shot")
    top = header[1]
    samples = range(a+7, b-6, 2)

    def bar(y, color):
        return sum(all(abs(c-base) < 9 for c, base in zip(image.getpixel((x, y)), color))
                   for x in samples) >= .8*len(samples)

    color = (39, 110, 195)
    selected = bar(top+57, color)
    if selected:
        for u in (a-6, b+6):
            if left < u < right and image.getpixel((u, top+57))[:3] == color:
                raise gui.StudioError("Selected blue region extends beyond the expected bounds")
    elif not all(bar(top+dy, (51, 146, 255)) for dy in (25, 43)):
        raise gui.StudioError("Cannot verify the blue region in the timeline")
    return left, right, a, b, top+32, selected


def select_point(group, left, right, first, last, a, b, fps):
    # A click on a diamond selects the key. Pick a clear spot between diamonds.
    scale = (right-left)/(last-first)
    keys = [left+round(k["t"]*fps*scale) for k in group["keyframes"]]
    points = [x for x in range(a+12, b-11) if all(abs(x-key) > 12 for key in keys)]
    if not points:
        raise gui.StudioError("Zoom in to separate the region from its keyframes")
    return min(points, key=lambda x: abs(x-(a+b)//2))


def change(st, pid, clip_id, group_id, edge, expected_frame, frame):
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    clips = framing.video_layer(before)
    idx = clip_menu.index_of({"tracks": [{"clips": clips}]}, clip_id, allow_flat=True)
    clip = clips[idx]
    group, limits, desired = plan(clip, group_id, edge, expected_frame, frame, player.fps)
    groups = clip["keyframe_groups"]
    old_nodes = native.originals(doc, groups)
    state = protected(doc, clip, group_id, edge)
    first, last = timeline.ranges([clip], player.fps)[0]
    visible = max(first, limits[0]), min(last, limits[1])
    target = max(first, desired[0]), min(last, desired[1])
    result = {"clip_id": clip_id, "edge": edge, "frame": frame}
    if limits == desired:
        return dict(result, status="unchanged", group=group)

    def guard():
        player.check()
        current = draft.load(pid)[1]
        boxes, selected = framing.video_selection(st, before, 1)
        if (selected != [idx] or player.running() or draft.summarize(current) != before
                or native.originals(current, groups) != old_nodes
                or protected(current, clip, group_id, edge) != state):
            raise gui.StudioError(ui.STALE)
        return geometry(st.shot(), framing.osv_header(boxes[idx], clips), clip, visible, player.fps)

    framing.select_ids(st, pid, [clip_id], soundtrack=True)
    left, right, a, b, y, selected = guard()
    x, end = drag_points(left, right, a, b, first, last, edge, expected_frame, frame, target)
    if not selected:
        point = select_point(group, left, right, first, last, a, b, player.fps)
        st._send(st.hwnd, point, y, hover=.15)
        time.sleep(.8)
    backup = str(draft.backup(pid))
    if guard() != (left, right, a, b, y, True):
        raise gui.StudioError("Select the blue Camera View region first")
    try:
        ui._drag(st, st.hwnd, (x, y), (end, y),
                 refine_x=lambda u: refine(player, frame, left, right, u))
    except Exception as exc:
        raise gui.StudioError(f"Check the region before retrying. Backup: {backup}. {exc}") from exc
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
            if protected(saved, current, group_id, edge) != state:
                break
            return dict(result, status="verified", group=updated, backup=backup,
                        **regions.portion(current, updated, player.fps))
        break
    raise gui.StudioError(f"Unconfirmed Camera View edge. Check the range before retrying. Backup: {backup}")
