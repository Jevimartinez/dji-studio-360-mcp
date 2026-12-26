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


def confirm(clip, actual, action, offset, fps, delta):
    if actual["clip_id"] != clip["clip_id"]:
        return False
    if action == "translate":
        t, after = clip["transform"], actual.get("transform", {})
        expect = {**t, "translate_x": t["translate_x"]+delta[0], "translate_y": t["translate_y"]+delta[1]}
        if set(expect) != set(after) or any(not math.isclose(expect[k], after[k], abs_tol=.0001) for k in expect):
            return False
        return {**clip, "transform": after} == actual
    key = framing.pose_at(clip, offset, fps)
    updated = framing.pose_at(actual, offset, fps)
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


def protected(doc, clip, action, offset, fps, *, predict=False):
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

    pose = framing.pose_at(clip, offset, fps)
    static = bool(clip.get("static_view"))
    prefix = {"free view": "freedom", "direction lock": "dir_lock"}[clip["view_mode"]]
    channel = keep.get(shot.get(prefix + ("_view_id" if static else "_kfs_id")), {})
    kind = "PanoramaViewData" if static else "PanoramaViewKeyframes"
    if (channel.get("parent_id") != cid or channel.get("__type__") != kind
            or channel.get("view_type", 0) != shot.get("view_type", 0)):
        raise gui.StudioError("Cannot identify the active view channel")
    if static:
        vector = channel.get("view_offset", [0] * 5)
    else:
        keys = list(channel.get("keyframes", []))
        if len(keys) != len(clip["keyframes"]):
            raise gui.StudioError("Cannot match the saved framing keys")
        index = clip["keyframes"].index(pose)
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
    if group_id is not None:
        from . import tracking_view

        if action != "reframe":
            raise ValueError("Use reframe to adjust a Smart Tracking group")
        return tracking_view.change(st, pid, clip_id, group_id, frame, drag=(dx, dy))
    player = Player(st, pid)
    original = draft.load(pid)[1]
    old = draft.summarize(original)
    clips = framing.video_layer(old)
    idx, clip, left, _ = timeline.clip_at({"tracks": [{"clips": clips}]}, frame, player.fps)
    if action == "reframe" and clip.get("keyframe_groups"):
        from . import tracking_key

        return tracking_key.change(st, pid, clip_id, frame, action="drag", drag=(dx, dy))
    flat = clip["type"] == "VideoClip"
    if framing.video_index(old, clip_id) != idx:
        raise gui.StudioError("Pause on the specified video clip")
    if flat and action != "translate":
        raise ValueError("Flat video clips support only whole-image translation")
    overlay = st.by_id("playerOverlay")
    box = st.rel(overlay)

    def guard(switched=False):
        player.check()
        if (player.running() or player.frame() != frame or st.rel(overlay) != box
                or framing.video_selection(st, old, player.scale)[1] != [idx]):
            raise gui.StudioError("Pause on the specified frame and select only its video clip")
        current = draft.load(pid)[1]
        if current != original:
            # Studio sometimes saves the globe immediately, before the drag.
            entry = timeline.gesture_history(original, current) if switched else None
            if not entry or entry["mode"] != action:
                raise gui.StudioError(ui.STALE)

    guard()
    static = action == "reframe" and bool(clip.get("static_view"))
    if action == "reframe":
        if clip.get("view_mode") not in ("free view", "direction lock"):
            raise ValueError("Reframe requires Free View or Direction Lock")
    elif action != "translate" or "transform" not in clip:
        raise ValueError("Translate requires an existing image transform")
    keep = protected(original, clip, action, frame-left, player.fps, predict=True)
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
    if static:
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
            if protected(saved, clip, action, frame-left, player.fps) != keep:
                break
            if not confirm(clip, actual, action, frame-left, player.fps, delta):
                break
        except (gui.StudioError, KeyError, ValueError, TypeError):
            break
        clips[idx] = actual
        if new == old:
            player.check()
            if player.running() or player.frame() != frame:
                break
            value = (actual["transform"] if action == "translate"
                     else framing.pose_at(actual, frame-left, player.fps))
            return {**result, "status": "verified", "saved": value, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed player drag. Check the saved clip before retrying. Backup: {backup}")
