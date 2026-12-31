"""Slide a native framing diamond along a paused OSV timeline."""
import time
from copy import deepcopy

from . import clip_menu, draft, framing, gui, region_range, studio_ui as ui, timeline
from .playback import Player
from .tracking_key import gap
from .tracking_range import manual_frames, shot_geometry


def plan(clip, group_id, expected_frame, frame, fps):
    if (clip.get("speed_type") == 3 or clip.get("speed", 1) != 1
            or type(expected_frame) is not int or type(frame) is not int):
        raise ValueError("Confirm integer timeline frames and use a normal-speed shot")
    first, last = (round(t*fps) for t in clip["timeline"])
    if group_id is not None:
        group, (start, end) = region_range.region(clip, group_id, fps)
        # A cut can retain the complete source region and hidden neighbors on both sides.
        limits = max(first, start), min(last, end)
        keys = group["keyframes"]
    else:
        if clip.get("view_mode") not in ("free view", "direction lock"):
            raise ValueError("Use Free View, Direction Lock or supply a Camera View region ID")
        if clip["view_mode"] == "direction lock" and any(
                g.get("type") != 2 for g in clip.get("keyframe_groups", [])):
            raise ValueError("Direction Lock timing only supports manual keys and Smart Tracking")
        group, limits, keys = None, (first, last), clip["keyframes"]
        if clip.get("keyframe_groups"):
            limits = gap(clip, expected_frame, fps)
            manual_frames(clip, fps, allow_hidden=True)
    frames = [first+round(k["t"]*fps) for k in keys]
    if frames != sorted(set(frames)) or expected_frame not in frames:
        raise ValueError("Choose one existing key at expected_frame")
    idx = frames.index(expected_frame)
    lower = max(limits[0], frames[idx-1]+1 if idx else first)
    upper = min(limits[1], frames[idx+1] if idx+1 < len(keys) else last)
    if not lower <= expected_frame < upper or not lower <= frame < upper:
        raise ValueError("Keep the key inside its interval without crossing another key")
    return group, limits, idx, frames


def nodes(doc):
    return {n["id"]: n for n in doc["data"]["nodes"]
            if n["__type__"] in ("PanoramaKeyframeGroup", "PanoramaViewKeyframes")}


def channel(doc, clip_id, group_id):
    if group_id is not None:
        return group_id
    target = next(n for n in doc["data"]["nodes"] if n["id"] == clip_id)
    if target.get("view_type") == 1:
        return target.get("dir_lock_kfs_id")
    return target.get("freedom_kfs_id")


def verified(doc, saved, channel_id, idx, source_start, offset, fps, *, layered=False):
    original = nodes(doc)
    current = nodes(saved)
    if set(original) != set(current) or channel_id not in current:
        return False
    expected = deepcopy(doc)
    target = nodes(expected)[channel_id]
    keys = current[channel_id].get("keyframes", [])
    if idx >= len(keys) or idx >= len(target.get("keyframes", [])):
        return False
    micros = keys[idx].get("p", 0)
    if round((micros/1e6-source_start)*fps) != offset:
        return False
    if "p" in keys[idx]:
        target["keyframes"][idx]["p"] = micros
    else:
        target["keyframes"][idx].pop("p", None)
    if layered:
        expected_nodes = timeline.history_nodes(expected)
        return bool(expected_nodes) and expected_nodes == timeline.history_nodes(saved)
    return nodes(expected) == current and draft.summarize(expected) == draft.summarize(saved)


def diamond(image, x, y, free=False):
    if free:
        def red(dy):
            row = (image.getpixel((x+dx, y+dy))[:3] for dx in range(-10, 11))
            return sum(r > 215 and g < 80 and b < 120 for r, g, b in row)

        if (min(red(-4), red(4)) >= 8 and red(0) >= 10 and max(red(-12), red(12)) < 4
                and red(-14) == red(14) == 0):
            return

    def width(dy):
        return sum(min(image.getpixel((x+dx, y+dy))[:3]) > 220 for dx in range(-9, 10))
    if (min(width(-3), width(3)) < 8 or width(0) < 10 or max(width(-10), width(10)) > 9
            or max(width(-14), width(14)) > 3):
        raise gui.StudioError("Cannot verify the framing diamond")


def move(st, pid, clip_id, expected_frame, frame, group_id=None):
    player = Player(st, pid)
    fps = player.fps
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    clips = timeline.layer_video(before)
    layered = len(before["tracks"]) > 1
    index = clip_menu.index_of({"tracks": [{"clips": clips}]}, clip_id, allow_flat=True)
    clip = clips[index]
    group, limits, idx, frames = plan(clip, group_id, expected_frame, frame, fps)
    channel_id = channel(doc, clip_id, group_id)
    locked = clip["view_mode"] == "direction lock"
    protected = framing.manual_channels(doc, clip_id, keys=True) if locked else None
    keys = nodes(doc).get(channel_id, {}).get("keyframes", [])
    first, last = (round(t*fps) for t in clip["timeline"])
    if [first+round((k.get("p", 0)/1e6-clip["source_in"])*fps) for k in keys] != frames:
        raise gui.StudioError("Cannot confirm all saved key times")
    result = {"clip_id": clip_id, "group_id": group_id, "previous_frame": expected_frame, "frame": frame}
    if expected_frame == frame:
        return dict(result, status="unchanged")

    def guard():
        player.check()
        current = draft.load(pid)[1]
        boxes, selected = framing.layer_selection(st, player, before)
        if (selected != [index] or player.running() or draft.summarize(current) != before
                or nodes(current) != nodes(doc) or (locked or layered) and current != doc):
            raise gui.StudioError(ui.STALE)
        image = st.shot()
        header = framing.osv_header(boxes[index], clips)
        if group:
            return region_range.geometry(image, header, clip, limits, fps)
        return (*shot_geometry(image, header, clip, limits, fps), header[1]+32, True)

    timeline.select_layer(st, player, before, [clip_id])
    left, right, a, b, row, selected = guard()
    scale = (right-left)/(last-first)
    x = left+round((expected_frame-first)*scale)
    end = left+round((frame-first)*scale)
    y = row+2
    # A mixed timeline can clip its last header at the next zoom step.
    # A Free View diamond has its own shape check and live frame correction.
    if (scale < (1.95 if group else 1.85) or abs(end-x) < 8 or min(x-a, b-x, end-a, b-end) < 13
            or any(min(abs(expected_frame-k), abs(frame-k))*scale < 19 for k in frames if k != expected_frame)):
        raise gui.StudioError("Zoom in and leave space around both key positions and the handles")
    if not selected:
        point = region_range.select_point(group, left, right, first, last, a, b, fps)
        st._send(st.hwnd, point, row, hover=.15)
        time.sleep(.8)
    backup = str(draft.backup(pid))
    if guard() != (left, right, a, b, row, True):
        raise gui.StudioError(ui.STALE)
    image = st.shot()
    try:
        diamond(image, x, y, free=group is None)
    except gui.StudioError:
        # A bright thumbnail can touch the bottom sampling row. Keep the same
        # horizontal frame and require the complete icon one pixel lower.
        if group is not None:
            raise
        y += 1
        diamond(image, x, y, free=True)
    try:
        ui._drag(st, st.hwnd, (x, y), (end, y),
                 refine_x=lambda u: region_range.refine(player, frame, a, b, u))
    except Exception as exc:
        raise gui.StudioError(f"Inspect the key before retrying. Backup: {backup}. {exc}") from exc
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        if nodes(saved) == nodes(doc):
            continue
        if locked and framing.manual_channels(saved, clip_id, keys=True) != protected:
            break
        if verified(doc, saved, channel_id, idx, clip["source_in"], frame-first, fps, layered=layered):
            player.check()
            return dict(result, status="verified", backup=backup)
        break
    raise gui.StudioError(f"Unconfirmed key position. Inspect the shot before retrying. Backup: {backup}")
