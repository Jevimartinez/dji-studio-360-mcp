"""Operate the Manual Framing diamond in an untracked interval of a tracked shot."""
from __future__ import annotations

from copy import deepcopy
import time
from typing import Literal

from . import draft, framing, gui, native, player_drag, studio_ui as ui, timeline, tracking_range, tracking_view as view
from .playback import Player

Action = Literal["read", "add", "remove", "adjust"]


def gap(clip, frame, fps):
    groups = clip.get("keyframe_groups", [])
    if (not groups or any(g.get("type") != 2 or not g.get("id") for g in groups)
            or len({g["id"] for g in groups}) != len(groups) or clip.get("speed") != 1
            or clip.get("speed_type") == 3 or clip.get("view_mode") not in ("free view", "direction lock")):
        raise gui.StudioError("Use a normal-speed Free View or Direction Lock OSV shot with Smart Tracking")
    start, stop = (round(t*fps) for t in clip["timeline"])
    if not start <= frame < stop:
        raise gui.StudioError("Place the playhead on the specified clip")
    for group in groups:
        a, b = tracking_range.bounds(clip, group, fps)
        if a <= frame < b:
            raise gui.StudioError("This frame belongs to Smart Tracking. Use dji_tracking_view for that path")
        if frame < a:
            stop = min(stop, a)
        else:
            start = max(start, b)
    return start, stop


def at_frame(data, clip, frame, fps):
    left = round(clip["timeline"][0]*fps)
    frames = data.get("keyframes", [])
    if any(type(k.get("p")) is not int for k in frames):
        raise gui.StudioError("Cannot verify the framing key times")
    times = [left+round((k["p"]/1e6-clip["source_in"])*fps) for k in frames]
    if times != sorted(set(times)) or times != [left+round(k["t"]*fps) for k in clip["keyframes"]]:
        raise gui.StudioError("Ambiguous framing key times")
    return frames[times.index(frame)] if frame in times else None


def diamond(image, point):
    x, y = point
    icon = image.crop((x-12, y-12, x+12, y+12)).convert("RGB")
    corners = [icon.getpixel(p) for p in [(12, 7), (15, 9), (12, 16), (8, 11), (16, 11)]]
    center = icon.getpixel((12, 11))
    vertical = [icon.getpixel((12, row)) for row in (9, 10, 13, 14)]
    if all(min(rgb) > 180 for rgb in corners) and max(center) < 140:
        # A saved key can be white when the clip has just been reselected.
        # Distinguish the strokes of the plus and minus independently of hover.
        if all(max(pixel) < 150 for pixel in vertical):
            return "add"
        if all(min(pixel) > 180 for pixel in vertical):
            return "remove"
    if all(r > 180 and g < 95 and b < 125 for r, g, b in corners) and min(center) > 115:
        if all(min(pixel) > 115 for pixel in vertical):
            return "add"
        if all(r > 180 and g < 95 and b < 125 for r, g, b in vertical):
            return "remove"
    raise gui.StudioError("Cannot verify the Manual Framing key button")


def key_button(st, mode):
    x, y, _, _ = framing.switches(st)["rocksteady"]["box"]
    point = x+201, y+93
    if (not any("manual" in label.lower() for label, _ in st.ocr((x, y+74, x+150, y+113), 3))
            or not native._find(st, (x+66, y+392, x+269, y+429), "smart")
            or diamond(st.shot(), point) != mode):
        raise gui.StudioError("Check the selected shot, Manual Framing diamond and untracked frame")
    return point


def verified(before, after, idx, old, new, action, frame, fps, setting=None, value=None, drag=None):
    rows = timeline.tracks(after)
    if not rows or len(rows[0]) <= idx:
        return False
    expected = deepcopy(before)
    clip = timeline.tracks(expected)[0][idx]
    updated = rows[0][idx]
    if "keyframes" not in updated:
        return False
    a = at_frame(old, clip, frame, fps)
    clip["keyframes"] = updated["keyframes"]
    if expected != after:
        return False
    b = at_frame(new, updated, frame, fps)
    if dict(old, keyframes=[k for k in old.get("keyframes", []) if k is not a]) != dict(
            new, keyframes=[k for k in new.get("keyframes", []) if k is not b]):
        return False
    if action == "add":
        return a is None and b is not None and bool(view.pose(b))
    if action == "remove":
        return a is not None and b is None
    if not a or not b or dict(b, v=a["v"]) != a or a == b:
        return False
    if action == "angle":
        return view.pose_matches(b, value)
    if action == "drag":
        if not drag or max(map(abs, drag)) < 4:
            return False
        changes = view.uniform({"keyframes": [a]}, {"keyframes": [b]}, ("yaw", "pitch"))
        return bool(changes and view.direction(changes, *drag))
    _, channels = view.field_plan(a, setting, value)
    if any(abs(x-y) > .00001 for name, x, y in zip(view.CHANNELS, a["v"], b["v"]) if name not in channels):
        return False
    if setting in framing.PRESETS:
        return view.preset_matches(b, setting)
    if setting in ("zoom_plus", "zoom_minus"):
        return (b["v"][3]-a["v"][3])*(1 if setting == "zoom_plus" else -1) > 0
    return view.displayed(b)[setting] == value


def change(st, pid, clip_id, expected_frame, action="read", setting=None, value=None, preview=False, drag=None,
           *, via="control"):
    if via not in ("control", "input") or via == "input" and (action != "adjust" or setting not in view.CHANNELS):
        raise ValueError("Use input only to adjust a numeric field on a manual tracking gap key")
    if (action == "adjust") != (setting is not None) or (action != "adjust" and value is not None):
        raise ValueError("Provide a setting only for adjust")
    player = Player(st, pid)
    fps, frame = player.fps, expected_frame
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, clip = native.tracking_target(before, frame, fps, clip_id, frame, False, direction_lock=True, titles=True)
    start, stop = gap(clip, frame, fps)
    tracking_range.manual_frames(clip, fps, allow_hidden=True)
    groups = clip["keyframe_groups"]
    paths = native.originals(doc, groups)
    layers = native.tracking_layers(doc, before)
    protected = native.locked_channels(doc, clip, keys=True)
    old = native.tracking_channel(doc, clip)
    key = at_frame(old, clip, frame, fps)
    if action not in ("read", "add", "remove", "adjust", "drag") or (action == "add" and key) or (
            action in ("remove", "adjust", "drag") and not key):
        raise ValueError("Check the manual key at this frame before editing")
    entry = None
    if via == "input":
        from .tracking_input import Entry

        entry = Entry(doc, before, clip_id, None, frame, fps, setting, value)
        steps = entry.steps
    else:
        steps = view.field_plan(key, setting, value)[0] if setting else None
    info = {"clip_id": clip_id, "frame": frame, "gap": [start, stop], "action": action,
            "setting": setting, "view": view.displayed(key) if key else None}

    if action == "drag":
        if view.visible_title(before, frame, fps):
            raise gui.StudioError("Use the inspector while a title is visible")
        if not drag or max(map(abs, drag)) < 4:
            raise ValueError("Move at least four pixels to engage the Studio player drag")
        player_drag.points(st.rel(st.by_id("playerOverlay")), st.player()[0], *drag)
        info.update(mode="reframe", dx=drag[0], dy=drag[1])

    def guard(selected=True):
        player.check()
        if (player.scale != 1 or player.running() or player.frame() != frame
                or selected and framing.layer_selection(st, player, before)[1] != [idx]):
            raise gui.StudioError("Select the shot and pause on expected_frame at 100% Windows scaling")
        saved = draft.load(pid)[1]
        if ((layers and saved != doc) or draft.summarize(saved) != before or native.tracking_channel(saved, clip) != old
                or native.originals(saved, groups) != paths
                or native.locked_channels(saved, clip, keys=True) != protected):
            raise gui.StudioError(ui.STALE)

    guard()
    if entry:
        info.update(entry.details())
        if not preview and not entry.goals:
            return {**info, "status": "unchanged"}
    if preview or action == "read":
        return {**info, "status": "preview" if preview else "verified"}
    if not entry and (steps == 0 or setting in framing.PRESETS and view.preset_matches(key, setting)):
        return {**info, "status": "unchanged"}
    # Undo can leave the inspector showing a red minus after the saved key is gone.
    timeline.select_layer(st, player, before, [])
    guard(False)
    timeline.select_layer(st, player, before, [clip_id])
    ui.inspector(st, pid, "video")
    guard()
    mode = "remove" if key else "add"
    point = key_button(st, mode)
    backup = str(draft.backup(pid))
    if action == "drag":
        player_drag.reframe(st, player, guard, *drag)
    elif action == "adjust":
        field, end = view.panel_point(st, setting, steps, tracked=False)
        guard()
        if key_button(st, mode) != point or view.panel_point(st, setting, steps, tracked=False) != (field, end):
            raise gui.StudioError(ui.STALE)
        if entry:
            entry.apply(st, player, field, backup)
        elif setting in framing.PRESETS:
            view.select_preset(st, field, guard, lambda: native.tracking_channel(draft.load(pid)[1], clip) != old)
        elif end is None:
            st._send(st.hwnd, *field, hover=.03)
        else:
            view.scrub(st, field, end, setting, info["view"][setting])
    else:
        for _ in range(3):
            guard()
            if key_button(st, mode) != point:
                raise gui.StudioError(ui.STALE)
            st._send(st.hwnd, *point, hover=.12)
            time.sleep(1.25)
            if (st.overlay() or st.dialogs() or diamond(st.shot(), point) != mode
                    or draft.summarize(draft.load(pid)[1]) != before):
                break

    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        new = native.tracking_channel(saved, clip)
        if after == before and new == old:
            continue
        check_action, goal = action, value
        if entry:
            if len(entry.goals) == 2 and abs(entry.capture(saved)[0][setting]-entry.goals[0]) < .00004:
                continue
            if not entry.check_saved(saved):
                break
            check_action, goal = "angle", {**view.pose(key), setting: value}
        player.check()
        if (player.running() or player.frame() != frame or native.originals(saved, groups) != paths
                or native.locked_channels(saved, clip, keys=True) != protected
                or native.tracking_layers(saved, after) != layers
                or not verified(before, after, idx, old, new, check_action, frame, fps, setting, goal, drag)):
            break
        updated = at_frame(new, timeline.tracks(after)[0][idx], frame, fps)
        return {**info, "status": "verified", "previous_view": info["view"],
                "view": view.displayed(updated) if updated else None, "backup": backup}
    raise gui.StudioError(f"Unconfirmed gap key change. Inspect the saved shot before retrying. Backup: {backup}")
