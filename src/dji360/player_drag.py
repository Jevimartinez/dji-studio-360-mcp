"""Operate the native player globe switch and drag on the player overlay."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player

Mode = Literal["reframe", "translate"]


def mode(st, player, overlay, want):
    _, _, right, bottom = st.rel(overlay)
    at = right-round(132*player.scale), bottom+round(32*player.scale)
    for attempt in range(2):
        player.check()
        selected = timeline.switch_state(st.shot(), at, player.scale)
        if selected == (want == "translate"):
            return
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
        if set(expect) != set(after) or any(abs(expect[k]-after[k]) > .0001 for k in expect):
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
    if action == "reframe":
        from . import tracking_key

        _, target, _, _ = timeline.clip_at({"tracks": [{"clips": framing.video_layer(old)}]}, frame, player.fps)
        if target.get("view_mode") == "direction lock" and target.get("keyframe_groups"):
            raise ValueError("Choose Direction Lock without linked groups")
        if target.get("keyframe_groups"):
            return tracking_key.change(st, pid, clip_id, frame, action="drag", drag=(dx, dy))
    idx, clip, left, _ = timeline.clip_at(old, frame, player.fps)
    clips = timeline.tracks(old)[0]
    overlay = st.by_id("playerOverlay")
    box = st.rel(overlay)

    def guard():
        player.check()
        if (player.running() or player.frame() != frame or st.rel(overlay) != box
                or clip["clip_id"] != clip_id or framing.selection(st, clips, player.scale)[1] != [idx]
                or draft.summarize(draft.load(pid)[1]) != old):
            raise gui.StudioError("Pause on the specified frame and select its OSV shot")

    guard()
    static = action == "reframe" and bool(clip.get("static_view"))
    locked = action == "reframe" and clip.get("view_mode") == "direction lock"
    if action == "reframe":
        if clip.get("view_mode") not in ("free view", "direction lock"):
            raise ValueError("Reframe requires Free View or Direction Lock")
        framing.pose_at(clip, frame-left, player.fps)
        if static or locked:
            channels = framing.manual_channels(original, clip_id, keys=not static, offset=static)
    elif "transform" not in clip or old["ratio"] != [16, 9]:
        raise ValueError("Translate requires a 16:9 canvas with an existing transform")
    render, _ = st.player()
    start, end = points(box, render, dx, dy)
    width, height = render[2]-render[0], render[3]-render[1]
    mode(st, player, overlay, action)
    result = {"mode": action, "frame": frame, "clip_id": clip_id, "width": width, "height": height}
    if static:
        result.update(scope="static", previous=clip["static_view"])
    if not dx and not dy:
        return {**result, "status": "verified"}
    backup = str(draft.backup(pid))
    guard()
    if st.player()[0] != render or ((static or locked) and draft.load(pid)[1] != original):
        raise gui.StudioError(ui.STALE)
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
        if len(rows) != 1 or len(rows[0]) != len(clips):
            break
        actual = rows[0][idx]
        if static and not actual.get("static_view"):
            break
        if (static or locked) and framing.manual_channels(saved, clip_id, keys=not static, offset=static) != channels:
            break
        if not confirm(clip, actual, action, frame-left, player.fps, (2*dx/width, 2*dy/height)):
            break
        clips[idx] = actual
        if new == old:
            player.check()
            value = (actual["transform"] if action == "translate"
                     else framing.pose_at(actual, frame-left, player.fps))
            return {**result, "status": "verified", "saved": value, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed player drag. Check the saved clip before retrying. Backup: {backup}")
