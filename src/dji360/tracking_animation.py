"""Native keyframe animation in untracked intervals of a Free View or Direction Lock shot."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import time

from . import animation_grid, draft, framing, gui, move_key, native, studio_ui as ui, tracking_key, tracking_range
from .playback import Player


def interval(clip, frame, fps):
    """Studio treats the preceding tracking path as one outgoing curve owner."""
    start, stop = tracking_key.gap(clip, frame, fps)
    manual = tracking_range.manual_frames(clip, fps)
    inside = [f for f in manual if start <= f < stop]
    previous = max((f for f in inside if f < frame), default=None)
    following = min((f for f in inside if f > frame), default=None)
    groups = clip["keyframe_groups"]
    left = [g for g in groups if tracking_range.bounds(clip, g, fps)[1] == start]
    right = [g for g in groups if tracking_range.bounds(clip, g, fps)[0] == stop]
    if len(left) > 1 or len(right) > 1:
        raise gui.StudioError("Cannot identify unique tracking boundaries")
    return {"gap": [start, stop], "previous": previous, "next": following, "on_key": frame in inside,
            "from_frame": previous if previous is not None else start-1 if left else None,
            "to_frame": following if following is not None else stop if right else None,
            "outgoing_group": left[0]["id"] if previous is None and left else None}


def paths(doc, clip):
    groups = clip.get("keyframe_groups", [])
    ids = {g["id"] for g in groups}
    if (len(ids) != len(groups) or any(g.get("type") != 2 for g in groups)
            or clip.get("view_mode") not in ("free view", "direction lock")
            or clip.get("speed_type") == 3 or clip.get("speed") != 1):
        raise gui.StudioError("Use normal-speed Free View or Direction Lock shots with manual keys or Smart Tracking")
    tracks = native.originals(doc, groups)
    for group in groups:
        native.locked_channels(doc, clip, group["id"])
        node = tracks[group["id"]]
        if (node.get("type") != 2 or not node.get("keyframes")
                or len(node["keyframes"]) != group["samples"]):
            raise gui.StudioError("Cannot verify every recorded tracking sample")
    return tracks


def plan(doc, before, pid, clip_id, frame, fps, command):
    idx, clip = native.tracking_target(before, frame, fps, clip_id, frame, False, direction_lock=True)
    info = {"clip_id": clip_id, "frame": frame, "command": command, **interval(clip, frame, fps)}
    if command in ("previous", "next"):
        if info[command] is None:
            raise ValueError(f"No {command} manual key in this tracking gap")
        return idx, info, None
    if command not in framing.EASING and command != "apply_all":
        raise ValueError("Choose a native animation curve or apply_all")
    if info["on_key"] or info["from_frame"] is None or info["to_frame"] is None:
        raise ValueError("Pause strictly between two manual keys or tracking boundaries")

    expected = deepcopy(doc)
    groups = paths(expected, clip)
    group_id = info["outgoing_group"]
    if group_id is not None:
        targets = groups[group_id]["keyframes"]
        manual_count, recorded = 0, len(targets)
    else:
        channel = native.tracking_channel(expected, clip)
        key = tracking_key.at_frame(channel, clip, info["from_frame"], fps)
        if key is None:
            raise gui.StudioError("Cannot verify the outgoing manual key")
        targets = [key]
        manual_count, recorded = 1, 0
    current = {key.get("e", 0) for key in targets}
    if len(current) != 1:
        raise gui.StudioError("Cannot identify a single outgoing curve for the recorded path")
    active = current.pop()
    code = active if command == "apply_all" else framing.EASING[command][1]
    if command == "apply_all":
        targets, affected = [], []
        manual_count, recorded = 0, 0
        for shot in framing.video_layer(before):
            if shot.get("view_mode") != clip["view_mode"]:
                raise gui.StudioError("Apply all requires one shared perspective across the video track")
            saved = paths(expected, shot)
            manual = tracking_range.manual_keys(expected, shot)
            if not manual and not saved:
                raise gui.StudioError("Apply all requires keys or tracking on every shot")
            affected.append(shot["clip_id"])
            manual_count += len(manual)
            targets.extend(manual)
            for path in saved.values():
                recorded += len(path["keyframes"])
                targets.extend(path["keyframes"])
        info.update(scope="all_clips", clip_ids=affected)
    else:
        info["scope"] = "tracking_group" if group_id else "manual_key"
    payload = json.dumps([pid, before, info, move_key.nodes(doc)], allow_nan=False, sort_keys=True)
    info.update(current_ease=active, ease=code, manual_keys=manual_count, recorded_samples=recorded,
                expected_revision=hashlib.sha256(payload.encode()).hexdigest())
    for key in targets:
        if key.get("e", 0) != code:
            key["e"] = code
    return idx, info, expected


def matches(expected, actual):
    """Check all framing channels at full precision including inactive samples."""
    def views(doc):
        return {n["id"]: n for n in doc["data"]["nodes"]
                if n["__type__"] in ("PanoramaVideo", "PanoramaViewData", "CustomRenderFilter")}

    if draft.summarize(expected) != draft.summarize(actual) or views(expected) != views(actual):
        return False
    old, new = move_key.nodes(expected), move_key.nodes(actual)
    if old == new:
        return True
    # Studio can omit the default zero ease field in the saved JSON.
    def normalized(nodes):
        result = deepcopy(nodes)
        for node in result.values():
            for sample in node.get("keyframes", []):
                sample.setdefault("e", 0)
        return result
    return normalized(old) == normalized(new)


def arrow_ready(image, point, command):
    # Enabled arrows are white or red (hovered). Disabled arrows are gray.
    x, y = point
    sign = -1 if command == "previous" else 1
    if command == "next":
        x -= 1
    red = image.getchannel("R")
    return all(red.getpixel((x+sign*dx, y+dy)) > 160 for dx, dy in
               ((-1, -4), (0, -3), (1, -2), (2, -1), (2, 0), (1, 1), (0, 2), (-1, 3)))


def change(st, pid, clip_id, expected_frame, command, expected_revision=None, confirm=False):
    player = Player(st, pid)
    frame = expected_frame
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, result, expected = plan(doc, before, pid, clip_id, frame, player.fps, command)
    navigation = expected is None
    if navigation and (confirm or expected_revision is not None):
        raise ValueError("Omit confirmation for previous and next")
    if not navigation and (confirm or expected_revision is not None) and expected_revision != result["expected_revision"]:
        raise ValueError("Confirm the exact expected_revision from a fresh animation preview")

    def guard(position=frame):
        player.check()
        if (player.scale != 1 or player.running() or player.frame() != position
                or framing.video_selection(st, before, 1)[1] != [idx]
                or not matches(doc, draft.load(pid)[1])):
            raise gui.StudioError("Verify the paused frame, selected shot, saved paths and 100% Windows scaling")

    guard()
    if not navigation:
        if move_key.nodes(doc) == move_key.nodes(expected):
            return {**result, "status": "unchanged"}
        if not confirm:
            return {**result, "status": "preview"}

    ui.inspector(st, pid, "video")
    x, y = tracking_key.key_button(st, "remove" if result["on_key"] else "add")
    x, y = x-201, y-93
    guard()
    if navigation:
        goal = result[command]
        point = x+(182 if command == "previous" else 222), y+93
        frames = tracking_range.manual_frames(framing.video_layer(before)[idx], player.fps)
        # A first press can be consumed by hover. Only retry at a terminal key,
        # where another relative step cannot skip over the intended destination.
        terminal = goal == (frames[0] if command == "previous" else frames[-1])
        method = "arrow"
        for _ in range(2 if terminal else 1):
            if not arrow_ready(st.shot(), point, command):
                break
            guard()
            st._send(st.hwnd, *point, hover=.22)
            time.sleep(1.05)
            if player.frame() != frame:
                break
        if player.frame() == frame:
            guard()
            player.move(goal)
            method = "seek"
        guard(goal)
        return {**result, "status": "verified", "frame": goal, "previous_frame": frame, "method": method}

    with animation_grid.reveal(st, player, (x, y), guard) as read:
        origin, selected = read()
        if framing.EASING_BY_INDEX[selected] != result["current_ease"]:
            raise gui.StudioError("Studio's active animation does not match the saved outgoing curve")

        def location():
            if read() != (origin, selected):
                raise gui.StudioError(ui.STALE)
            if command == "apply_all":
                a, b = origin
                labels = st.ocr((a+183, b+445, a+257, b+479), 3)
                if not any(gui.matches("apply all", label) for label, _ in labels):
                    raise gui.StudioError("Cannot verify the Apply to all button")
                return a+222, b+462
            return animation_grid.point(origin, 1, framing.EASING[command][0])

        point = ui.check_point(location(), st.shot().size)
        backup = str(draft.backup(pid))
        for _ in range(3):
            if location() != point:
                raise gui.StudioError(ui.STALE)
            guard()
            st._send(st.hwnd, *point, hover=.06)
            time.sleep(1.25)
            if st.overlay() or st.dialogs() or not matches(doc, draft.load(pid)[1]):
                break
            if command != "apply_all" and animation_grid.highlighted(st.shot(), origin, 1, framing.EASING[command][0]):
                break
        # Wait for the Apply to all notification to close before restoring the inspector.
        deadline = time.monotonic()+18
        while time.monotonic() < deadline:
            time.sleep(.4)
            if st.overlay() or st.dialogs():
                continue
            saved = draft.load(pid)[1]
            if matches(doc, saved):
                continue
            if not matches(expected, saved):
                break
            player.check()
            if player.running() or player.frame() != frame:
                break
            return {**result, "status": "verified", "backup": backup}
        raise gui.StudioError(f"Unconfirmed animation. Check the saved paths before retrying. Backup: {backup}")
