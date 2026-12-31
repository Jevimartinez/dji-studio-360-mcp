"""Operate the native player globe switch and drag on the player overlay."""
from __future__ import annotations

import math
import time
from typing import Literal

from . import display, draft, framing, gui, studio_ui as ui, timeline
from .playback import Player

Mode = Literal["reframe", "translate"]


def mode(st, player, overlay, want):
    _, _, right, bottom = st.rel(overlay)
    at = right-round(132*player.scale), bottom+round(32*player.scale)
    for attempt in range(2):
        player.check()
        selected = timeline.switch_state(st.shot(), at, player.scale)
        if selected == (want == "translate"):
            return bool(attempt)
        if not attempt:
            st._send(st.hwnd, *at, hover=.04)
            time.sleep(.65)
    raise gui.StudioError("Cannot verify the player drag mode")


def manual_pose(clip, offset, fps):
    """Allow a separate manual key only outside all linked movement ranges."""
    if not clip.get("keyframe_groups"):
        return framing.pose_at(clip, offset, fps)
    framing.motion_navigation(clip, fps)  # Reject ambiguous, overlapping or incomplete templates.
    try:
        return framing.key_at(dict(clip, keyframe_groups=[]), offset, fps)
    except gui.StudioError as exc:
        raise gui.StudioError("Pause on a manual key or supply the movement group_id at its exact key") from exc


def confirm(clip, actual, action, offset, fps, delta):
    if actual["clip_id"] != clip["clip_id"]:
        return False
    if action == "translate":
        t, after = clip["transform"], actual.get("transform", {})
        expect = {**t, "translate_x": t["translate_x"]+delta[0], "translate_y": t["translate_y"]+delta[1]}
        if set(expect) != set(after) or any(not math.isclose(expect[k], after[k], abs_tol=.0001) for k in expect):
            return False
        return {**clip, "transform": after} == actual
    key = manual_pose(clip, offset, fps)
    updated = manual_pose(actual, offset, fps)
    if (key["yaw"], key["pitch"]) == (updated["yaw"], updated["pitch"]):
        return False
    if clip.get("static_view"):
        expected = {**key, "yaw": updated["yaw"], "pitch": updated["pitch"]}
        return {**clip, "static_view": expected} == actual
    keys = [{**k, "yaw": updated["yaw"], "pitch": updated["pitch"]} if k is key else k
            for k in clip["keyframes"]]
    return {**clip, "keyframes": keys} == actual


def translation(width, height, dx, dy, ratio=(16, 9), *, viewport=None):
    """Convert player pixels to Studio's normalized coordinates on the fitted canvas."""
    a, b = display.canvas_ratio(ratio)
    # The render window rounds each edge to integer pixels. Fit the exact
    # aspect to the overlay before rounding (e.g. 274.5 x 488 at 9:16).
    available_w, available_h = viewport if viewport is not None else (width, height)
    unit = min(available_w/a, available_h/b)
    logical_w, logical_h = a*unit, b*unit
    if (unit <= 0 or width <= 0 or height <= 0
            or abs(width-logical_w) > 1 or abs(height-logical_h) > 1):
        raise gui.StudioError("The player dimensions do not match the project canvas")
    return 2*dx/logical_w, 2*dy/logical_h


def grouped_key(doc, clip, group_id, offset, fps):
    """Match one visible diamond to its full-precision sample and active source channel."""
    from . import native, regions

    view = framing.pose_view(clip, group_id, offset, fps)
    try:
        key = framing.key_at(view, offset, fps)
    except gui.StudioError as exc:
        raise gui.StudioError("Pause exactly on one key in the selected normal-speed region or movement") from exc
    index = view["keyframes"].index(key)
    if clip["view_mode"] == "camera view":
        channel = regions.channel(doc, clip)
    else:
        channel = native.free_channel(doc, clip["clip_id"])
        _, saved_index = framing.movement_snapshot(doc, clip, group_id, offset, fps)
        shot = next(n for n in doc["data"]["nodes"] if n["id"] == clip["clip_id"])
        if (saved_index != index or channel.get("parent_id") != clip["clip_id"]
                or channel.get("view_type", 0) != 0 or shot.get("view_type", 0) != 0):
            raise gui.StudioError("Cannot verify the active Free View movement channel")
    if any(n.get("__type__") == "PanoramaViewKeyframes" and n.get("id") != channel["id"]
           and any(r.get("g") == group_id for r in n.get("group_refs", [])) for n in doc["data"]["nodes"]):
        raise gui.StudioError("Cannot reframe a group shared with another view")
    node = next(n for n in doc["data"]["nodes"] if n["id"] == group_id)
    keys = node.get("keyframes", [])
    times = [round((k.get("p", 0)/1e6-clip["source_in"])*fps) for k in keys]
    if (node.get("parent_id") != channel["id"]
            or node.get("type") != (3 if clip["view_mode"] == "camera view" else 1)
            or times != [round(k["t"]*fps) for k in view["keyframes"]]
            or times != sorted(set(times)) or times[index] != offset):
        raise gui.StudioError("Cannot verify the saved group and its key times")
    return node, index


def changed_key(before, after, idx, group_id, offset, fps, dx, dy):
    """Only yaw and pitch of the requested diamond may change, including endpoint copies."""
    from . import tracking_view

    def pose(summary):
        clip = timeline.tracks(summary)[0][idx]
        return framing.key_at(framing.pose_view(clip, group_id, offset, fps), offset, fps)

    old, new = pose(before), pose(after)
    changes = {k: tracking_view.delta(old[k], new[k], k) for k in ("yaw", "pitch")}
    if (dict(old, yaw=new["yaw"], pitch=new["pitch"]) != new
            or not tracking_view.direction(changes, dx, dy)
            or not framing.region_change(before, after, idx, group_id, offset, fps, new)):
        return None
    return new


def protected(doc, clip, action, offset, fps, *, predict=False, group_id=None):
    """Compare every saved node outside the drag axes and the requested globe setting."""
    nodes = doc["data"]["nodes"]
    keep = {n["id"]: n for n in nodes}
    cid = clip["clip_id"]
    shot = keep.get(cid, {})
    if not cid or len(keep) != len(nodes) or shot.get("__type__") != clip["type"]:
        raise gui.StudioError("Cannot identify a unique player drag target")
    # Studio can persist the globe switch alongside the next edit, and Undo
    # restores the pose without restoring that switch. Predict only this flag.
    settings = [n for n in nodes if n["__type__"] == "DraftSettings"]
    if len(settings) != 1:
        raise gui.StudioError("Cannot identify the player gesture setting")
    item, = settings
    setting = item.get("panorama_gesture_mode", 0)
    if type(setting) is not int or setting not in (0, 1):
        raise gui.StudioError("Unknown player gesture setting")
    if predict and clip["type"] == "PanoramaVideo":
        setting = int(action == "translate")
    keep[item["id"]] = dict(item, panorama_gesture_mode=setting)
    if action == "translate":
        matches = [n for n in nodes if n.get("parent_id") == cid and n["__type__"] == "TransformFilter"]
        if len(matches) != 1:
            raise gui.StudioError("Cannot identify a unique image transform")
        transform, = matches
        keep[transform["id"]] = {k: v for k, v in transform.items() if k not in ("translate_x", "translate_y")}
        return keep

    static = group_id is None and bool(clip.get("static_view"))
    if group_id is not None:
        channel, index = grouped_key(doc, clip, group_id, offset, fps)
    else:
        pose = manual_pose(clip, offset, fps)
        prefix = {"free view": "freedom", "direction lock": "dir_lock"}[clip["view_mode"]]
        channel = keep.get(shot.get(prefix + ("_view_id" if static else "_kfs_id")), {})
        kind = "PanoramaViewData" if static else "PanoramaViewKeyframes"
        if (channel.get("parent_id") != cid or channel.get("__type__") != kind
                or channel.get("view_type", 0) != shot.get("view_type", 0)):
            raise gui.StudioError("Cannot identify the active view channel")
        if not static:
            if len(channel.get("keyframes", [])) != len(clip["keyframes"]):
                raise gui.StudioError("Cannot match the saved framing keys")
            index = clip["keyframes"].index(pose)
            if clip.get("keyframe_groups"):
                from . import movement

                groups = clip["keyframe_groups"]
                linked = movement.saved_groups(doc, cid, groups)
                if (len(channel.get("group_refs", [])) != len(groups)
                        or any(n.get("parent_id") != channel["id"] for n, _ in linked.values())
                        or any(round((k.get("p", 0)/1e6-clip["source_in"])*fps) != round(v["t"]*fps)
                               for k, v in zip(channel["keyframes"], clip["keyframes"]))):
                    raise gui.StudioError("Cannot verify the manual key and movement references")
    if static:
        vector = channel.get("view_offset", [0] * 5)
    else:
        keys = list(channel["keyframes"])
        vector = keys[index].get("v")
    if (not isinstance(vector, list) or len(vector) != 5
            or not all(type(v) in (float, int) and math.isfinite(v) for v in vector)):
        raise gui.StudioError("Cannot verify all five view components")
    if static:
        keep[channel["id"]] = dict(channel, view_offset=vector[2:])
    else:
        keys[index] = dict(keys[index], v=vector[2:])
        keep[channel["id"]] = dict(channel, keyframes=keys)
    return keep


def drag(st, overlay, start, end):
    hwnd = overlay.NativeWindowHandle
    if not hwnd or overlay.ProcessId != st.root().ProcessId or overlay.AutomationId != "playerOverlay":
        raise gui.StudioError("Unexpected player overlay")

    def send(msg, flags, x, y):
        if (st.overlay() or not gui._user32.IsWindowVisible(hwnd)
                or gui.uia.ControlFromHandle(hwnd).ProcessId != overlay.ProcessId
                or not gui._user32.PostMessageW(hwnd, msg, flags, (y<<16) | x)):
            raise gui.StudioError("Studio drag target changed")
        time.sleep(.035)

    x, y = start
    send(0x200, 0, x, y)
    send(0x201, 1, x, y)
    try:
        for i in range(1, 21):
            x, y = (round(a+(b-a)*i/20) for a, b in zip(start, end))
            send(0x200, 1, x, y)
    finally:
        gui._user32.PostMessageW(hwnd, 0x202, 0, (y<<16) | x)


def points(box, render, dx, dy):
    x, y = ui.center(render)
    width, height = render[2]-render[0], render[3]-render[1]
    if abs(dx) > width*.4 or abs(dy) > height*.4 or not (
            box[0] <= render[0] < render[2] <= box[2] and box[1] <= render[1] < render[3] <= box[3]):
        raise ValueError("Use a centered visible player and distances within 40 percent of its dimensions")
    start = (x-box[0], y-box[1])
    return start, (start[0]+dx, start[1]+dy)


def reframe(st, player, guard, dx, dy):
    overlay = st.by_id("playerOverlay")
    box = st.rel(overlay)
    render, _ = st.player()
    start, end = points(box, render, dx, dy)
    mode(st, player, overlay, "reframe")
    guard()
    if st.rel(overlay) != box or st.player()[0] != render:
        raise gui.StudioError(ui.STALE)
    drag(st, overlay, start, end)


def change(st, pid, clip_id, action, frame, dx, dy, group_id=None):
    from . import tracking_key, tracking_view

    if group_id is not None and (not group_id or action != "reframe" or max(abs(dx), abs(dy)) < 4):
        raise ValueError("Reframe a group with its ID and at least four pixels on one axis")
    player = Player(st, pid)
    original = draft.load(pid)[1]
    old = draft.summarize(original)

    if action == "reframe" and tracking_view.layered_path(old, clip_id, group_id) == "tracking":
        if group_id is None:
            return tracking_key.change(st, pid, clip_id, frame, action="drag", drag=(dx, dy))
        return tracking_view.change(st, pid, clip_id, group_id, frame, drag=(dx, dy))
    clips = timeline.layer_video(old)
    idx, clip, left, _ = timeline.clip_at({"tracks": [{"clips": clips}]}, frame, player.fps)
    groups = clip.get("keyframe_groups", [])
    if group_id is not None:
        matches = [g for g in groups if g.get("id") == group_id]
        if len(matches) != 1 or matches[0].get("type") not in (1, 2, 3):
            raise gui.StudioError("Confirm the group_id on the shot under the playhead")
        if matches[0]["type"] == 2:
            return tracking_view.change(st, pid, clip_id, group_id, frame, drag=(dx, dy))
    elif action == "reframe" and groups:
        if all(g.get("type") == 2 for g in groups):
            return tracking_key.change(st, pid, clip_id, frame, action="drag", drag=(dx, dy))
        if any(g.get("type") != 1 for g in groups) or clip.get("static_view"):
            raise ValueError("Supply the Camera View region or movement group_id at its exact key")
    flat = clip["type"] == "VideoClip"
    if framing.video_index(old, clip_id, layers=True) != idx:
        raise gui.StudioError("Pause on the specified video clip")
    if (dx or dy) and tracking_view.visible_title(old, frame, player.fps):
        raise gui.StudioError("Use the inspector while a title is visible")
    if flat and action != "translate":
        raise ValueError("Flat video clips support only whole-image translation")
    overlay = st.by_id("playerOverlay")
    box = st.rel(overlay)

    def guard(switched=False):
        player.check()
        if (player.running() or player.frame() != frame or st.rel(overlay) != box
                or framing.layer_selection(st, player, old)[1] != [idx]):
            raise gui.StudioError("Pause on the specified frame and select only its video clip")
        current = draft.load(pid)[1]
        if current != original:
            # Studio sometimes saves the globe immediately, before the drag.
            entry = timeline.gesture_history(original, current) if switched else None
            if not entry or entry["mode"] != action:
                raise gui.StudioError(ui.STALE)

    guard()
    static = action == "reframe" and group_id is None and bool(clip.get("static_view"))
    if group_id is not None:
        if clip.get("view_mode") not in ("free view", "camera view"):
            raise ValueError("Choose a Camera View region or a Free View movement")
    elif action == "reframe":
        if clip.get("view_mode") not in ("free view", "direction lock"):
            raise ValueError("Reframe requires Free View or Direction Lock")
    elif action != "translate" or "transform" not in clip:
        raise ValueError("Translate requires an existing image transform")
    keep = protected(original, clip, action, frame-left, player.fps, predict=True, group_id=group_id)
    render, _ = st.player()
    start, end = points(box, render, dx, dy)
    width, height = render[2]-render[0], render[3]-render[1]
    delta = None
    if action == "translate":
        delta = translation(width, height, dx, dy, old.get("ratio"),
                            viewport=(box[2]-box[0], box[3]-box[1]))
    # Flat clips have no globe button. Their player drag always moves the image.
    backup = str(draft.backup(pid)) if dx or dy or not flat else None
    switched = not flat and mode(st, player, overlay, action)
    result = {"mode": action, "frame": frame, "clip_id": clip_id, "width": width, "height": height,
              "globe": not flat}
    if delta is not None:
        result.update(ratio=old["ratio"], translation_delta={"x": delta[0], "y": delta[1]})
    if group_id is not None:
        view = framing.pose_view(clip, group_id, frame-left, player.fps)
        scope = "region_key" if clip["view_mode"] == "camera view" else "movement_key"
        result.update(scope=scope, group_id=group_id, previous=framing.key_at(view, frame-left, player.fps))
    elif not static and action == "reframe":
        result.update(scope="manual_key", previous=manual_pose(clip, frame-left, player.fps))
    elif static:
        result.update(scope="static", previous=clip["static_view"])
    guard(switched)
    if st.player()[0] != render:
        raise gui.StudioError(ui.STALE)
    if not dx and not dy:
        if switched:
            result["backup"] = backup
        return {**result, "status": "verified"}
    drag(st, overlay, start, end)
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.45)
        try:
            saved = draft.load(pid)[1]
            new = draft.summarize(saved)
        except (ValueError, OSError):
            continue
        if new == old:
            continue
        rows = timeline.tracks(new)
        if len(rows) != len(timeline.tracks(old)) or len(rows[0]) != len(clips):
            break
        actual = rows[0][idx]
        if static and not actual.get("static_view"):
            break
        try:
            if protected(saved, clip, action, frame-left, player.fps, group_id=group_id) != keep:
                break
            if group_id is not None:
                value = changed_key(old, new, idx, group_id, frame-left, player.fps, dx, dy)
                if value is None:
                    break
            else:
                if not confirm(clip, actual, action, frame-left, player.fps, delta):
                    break
                clips[idx] = actual
                if new != old:
                    break
                value = (actual["transform"] if action == "translate"
                         else manual_pose(actual, frame-left, player.fps))
        except (gui.StudioError, IndexError, KeyError, ValueError, TypeError):
            break
        player.check()
        if player.running() or player.frame() != frame:
            break
        return {**result, "status": "verified", "saved": value, "backup": backup}
    raise gui.StudioError(f"Unconfirmed player drag. Check the saved clip before retrying. Backup: {backup}")
