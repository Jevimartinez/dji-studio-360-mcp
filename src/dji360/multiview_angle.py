"""Preview native side panes and verify Free View angle edits."""
from __future__ import annotations

import time
from copy import deepcopy

from . import draft, framing, gui, multiview, native, player_drag, regions, studio_ui as ui, timeline
from . import tracking_key, tracking_range, tracking_reset, tracking_view as view
from .playback import Player


ANGLES = (0, 180, -90, 90)


def target(pane):
    if type(pane) is not int or not 1 <= pane <= 4:
        raise ValueError("Choose a side view from 1 to 4, top to bottom")
    return dict(yaw=ANGLES[pane-1], pitch=0, roll=0, fov=60, distortion=.6)


def static_state(doc, clip, channel):
    """Keep the other channels, clip metadata and soundtrack at native precision."""
    cid = clip["clip_id"]
    nodes = doc["data"]["nodes"]
    keep = {n["id"]: n for n in nodes}
    shot = keep.get(cid, {}).copy()
    mode = {"free view": 0, "direction lock": 1}[clip["view_mode"]]
    prefix = "dir_lock" if mode else "freedom"
    ref = shot.get(f"{prefix}_view_id")
    pose = keep.get(ref, {})
    if (len(keep) != len(nodes) or shot.get("__type__") != "PanoramaVideo"
            or shot.get("view_type", 0) != mode or not ref or pose.get("__type__") != "PanoramaViewData"
            or pose.get("parent_id") != cid or pose.get("view_type", 0) != mode
            or channel.get("parent_id") != cid or channel.get("view_type", 0) != mode
            or channel.get("keyframes") or channel.get("group_refs")):
        raise gui.StudioError("Cannot verify the static framing channel")
    base, offset = pose.get("view_param"), pose.get("view_offset", [0]*5)
    for values in (base, offset):
        view.pose({"v": values})
    sample = {"v": [a+b for a, b in zip(base, offset)]}
    keep[ref] = {k: v for k, v in pose.items() if k != "view_offset"}
    mid = shot.get("metadata_id")
    angle = None
    if mid:
        meta = keep.get(mid, {})
        if (meta.get("__type__") != "Metadata" or meta.get("parent_id") != cid
                or not isinstance(meta.get("entries"), dict)):
            raise gui.StudioError("Cannot verify the selected shot's angle metadata")
        entries = meta["entries"].copy()
        angle = entries.pop("clip.multiAngleIndex", None)
        if not entries and set(meta) == {"id", "__type__", "parent_id", "entries"}:
            del keep[mid], shot["metadata_id"]
        else:
            keep[mid] = dict(meta, entries=entries)
    keep[cid] = shot
    return {"sample": sample, "angle": angle, "metadata_id": mid, "protected": keep}


def saved(doc, clip_id):
    summary = draft.summarize(doc)
    paths = native.originals(doc, native.paths_on_track(summary))
    shots = [c for c in framing.video_layer(summary) if c.get("clip_id") == clip_id]
    if len(shots) != 1:
        raise gui.StudioError("Choose one visible panoramic shot")
    clip = shots[0]
    if clip.get("view_mode") == "camera view":
        channel = regions.channel(doc, clip)
        return summary, native.originals(doc, clip.get("keyframe_groups", [])), channel, None
    channel = native.tracking_channel(doc, clip)
    static = static_state(doc, clip, channel) if clip.get("static_view") else None
    return summary, paths, channel, static


def camera_preview(before, paths, clip_id, group_id, frame, fps, pane):
    """Report only saved region keys. Never infer the flight camera's live pose."""
    idx, clip = tracking_reset.camera_target(before, frame, fps)
    if not clip_id or clip["clip_id"] != clip_id:
        raise gui.StudioError("Confirm the Camera View shot at this frame")
    active = []
    for group in clip.get("keyframe_groups", []):
        part = regions.portion(clip, group, fps)
        bounds = part["visible_range"]
        if bounds and bounds[0] <= frame < bounds[1]:
            active.append((group, part))
    if len(active) > 1 or group_id is not None and (not active or group_id != active[0][0]["id"]):
        raise gui.StudioError("Check the Camera View region at this frame")
    result = dict(frame=frame, clip_id=clip_id, group_id=None, pane=pane, view_mode="camera view",
                  can_apply=False, scope="preview_only", visible_frames=[], visible_range=None, hidden_count=0)
    if active:
        group, part = active[0]
        result.update(group_id=group["id"], **part)
        if frame in part["visible_frames"]:
            node = paths[group["id"]]
            key = tracking_key.at_frame(node, dict(clip, keyframes=group["keyframes"]), frame, fps)
            result["previous_view"] = view.displayed(key)
    tool = "dji_view" if "previous_view" in result else "dji_region_keyframe"
    result["reason"] = f"Camera View side panes are preview-only. Return to single view and use {tool}."
    return idx, result


def plan(pid, original, clip_id, group_id, frame, fps, pane, windows):
    goal = target(pane)
    before, paths, channel, static = original
    if channel.get("view_type") == 2:
        return camera_preview(before, paths, clip_id, group_id, frame, fps, pane)
    idx, clip = native.tracking_target(before, frame, fps, clip_id, frame, False, direction_lock=True)
    groups = clip.get("keyframe_groups", [])
    if not clip_id or clip.get("speed_type") == 3 or clip.get("speed") != 1:
        raise gui.StudioError("Choose a normal-speed Free View or Direction Lock OSV shot")
    result = {"frame": frame, "clip_id": clip_id, "group_id": group_id, "pane": pane,
              "view_mode": clip["view_mode"], "can_apply": clip["view_mode"] == "free view"}
    if group_id is not None:
        local = {g["id"]: paths[g["id"]] for g in groups if g["id"] in paths}
        _, _, group, index = view.target(before, local, clip_id, group_id, frame, fps)
        samples = paths[group_id]["keyframes"]
        sample = samples[index]
    elif static is not None:
        if groups or clip.get("keyframes") or not clip.get("static_view"):
            raise gui.StudioError("Cannot verify a shot without manual keys or tracking")
        sample = static["sample"]
    else:
        left, right = (round(t*fps) for t in clip["timeline"])
        if groups:
            left, right = tracking_key.gap(clip, frame, fps)
        keys = tracking_range.manual_frames(clip, fps, allow_hidden=not groups)
        sample = tracking_key.at_frame(channel, clip, frame, fps)
        if sample is None:
            if not clip.get("keyframes") and not groups:
                raise gui.StudioError("Cannot verify the static framing of the selected shot")
            visible = [f for f in keys if left <= f < right]
            tool = "dji_tracking_keyframe" if groups else "dji_timeline"
            result.update(scope="preview_only", can_apply=False,
                          previous_key_frame=max((f for f in visible if f < frame), default=None),
                          next_key_frame=min((f for f in visible if f > frame), default=None),
                          reason="No manual key at this frame. Return to single view and seek to an existing "
                                 f"key or add one with {tool} before choosing an angle.")
            return idx, result
    result["previous_view"] = view.displayed(sample)
    if not result["can_apply"]:
        tool = "dji_tracking_view" if group_id is not None else "dji_view"
        result.update(scope="preview_only",
                      reason="Studio did not save side pane changes in Direction Lock. "
                             f"Return to single view and use {tool} to adjust the framing.")
        return idx, result
    if group_id is not None:
        old = view.pose(sample)
        for key in samples:
            pose = view.pose(key)
            for axis in ("pitch", "fov", "distortion"):
                low, high = framing.FIELDS[axis][2:4]
                if not low-.0001 <= pose[axis]+goal[axis]-old[axis] <= high+.0001:
                    raise gui.StudioError("This angle could exceed the lens or pitch limits on part of the path")
        result.update(scope="whole_tracking_group", recorded_samples=group["samples"],
                      active_samples=group["active_samples"])
    elif static is not None:
        result.update(scope="whole_shot", timeline=clip["timeline"])
    else:
        result.update(scope="manual_key")
    revision = tracking_reset.revision(pid, clip_id, frame, before,
                                       [paths, channel, static, group_id, fps, pane, windows, goal])
    return idx, {**result, "target": goal, "expected_revision": revision,
                 "already_set": view.pose_matches(sample, goal)}


def verified(original, updated, idx, result, fps):
    before, paths, channel, static = original
    after, new, current, updated_static = updated
    frame, group_id = result["frame"], result["group_id"]
    rows = timeline.tracks(after)
    if not rows or len(rows[0]) <= idx:
        return False
    clip = rows[0][idx]
    if static is not None:
        if (result["scope"] != "whole_shot" or group_id is not None or not updated_static
                or channel != current or paths != new or static["protected"] != updated_static["protected"]
                or static["metadata_id"] and static["metadata_id"] != updated_static["metadata_id"]
                or updated_static["angle"] != str(result["pane"]-1)):
            return False
        expected = deepcopy(before)
        timeline.tracks(expected)[0][idx]["static_view"] = clip.get("static_view")
        return expected == after and view.pose_matches(updated_static["sample"], result["target"])
    if group_id is not None:
        if channel != current or not view.verified(before, after, idx, group_id, paths, new, view.CHANNELS):
            return False
        local = {g["id"]: new[g["id"]] for g in clip["keyframe_groups"]}
        _, _, _, index = view.target(after, local, result["clip_id"], group_id, frame, fps)
        sample = new[group_id]["keyframes"][index]
        return view.pose_matches(sample, result["target"])
    return paths == new and tracking_key.verified(before, after, idx, channel, current, "angle",
                                                 frame, fps, value=result["target"])


def choose(st, pid, clip_id, group_id, frame, pane, expected_revision=None, confirm=False):
    player = Player(st, pid)
    if player.scale != 1 or player.running() or player.frame() != frame:
        raise gui.StudioError("Pause on the expected frame at 100% Windows scaling")
    original = saved(draft.load(pid)[1], clip_id)
    windows = multiview.pane_windows(st, player)
    idx, result = plan(pid, original, clip_id, group_id, frame, player.fps, pane, windows)
    if not result["can_apply"] and (confirm or expected_revision is not None):
        raise gui.StudioError(result["reason"])
    box, overlay, render = windows[pane-1]
    width, height = box[2]-box[0], box[3]-box[1]
    if width < 120 or height < 60:
        raise gui.StudioError("Enlarge the four side views")

    def guard():
        player.check()
        current = draft.load(pid)[1]
        if (player.running() or player.frame() != frame or multiview.pane_windows(st, player) != windows
                or framing.video_selection(st, original[0], 1, overlay_bottom=player.box[1])[1] != [idx]
                or saved(current, clip_id) != original):
            raise gui.StudioError("Check the selected shot, layout and frame, then preview again")

    if not confirm:
        guard()
        image = st._capture(render)
        guard()
        if image.size != (width, height):
            raise gui.StudioError(ui.STALE)
        if image.getbbox() is None:
            result["preview_warning"] = "The side view capture is entirely black. The image cannot confirm the angle."
        return {**result, "status": "preview"}, image
    if expected_revision != result["expected_revision"]:
        raise gui.StudioError("Confirm the expected_revision from a fresh angle preview")
    guard()
    if result["already_set"]:
        return {**result, "status": "unchanged"}, None
    backup = str(draft.backup(pid))
    guard()
    # A click alone can be ignored. Keep the gesture inside the chosen child window.
    x, y = width//2, height//2
    player_drag.drag(st, gui.uia.ControlFromHandle(overlay), (x, y), (x+40, y+10))
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.45)
        try:
            updated = saved(draft.load(pid)[1], clip_id)
        except (OSError, ValueError):
            continue
        if original == updated:
            continue
        player.check()
        if (player.running() or player.frame() != frame or multiview.pane_windows(st, player) != windows
                or not verified(original, updated, idx, result, player.fps)):
            break
        return {**result, "status": "verified", "backup": backup}, None
    raise gui.StudioError(f"Unconfirmed side view. Inspect the saved framing before retrying. Backup: {backup}")
