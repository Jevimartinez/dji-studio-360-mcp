"""Preview native side panes and verify Free View angle edits."""
from __future__ import annotations

import time

from . import draft, framing, gui, multiview, native, player_drag, studio_ui as ui, timeline
from . import tracking_key, tracking_range, tracking_reset, tracking_view as view
from .playback import Player


ANGLES = (0, 180, -90, 90)


def target(pane):
    if type(pane) is not int or not 1 <= pane <= 4:
        raise ValueError("Choose a side view from 1 to 4, top to bottom")
    return dict(yaw=ANGLES[pane-1], pitch=0, roll=0, fov=60, distortion=.6)


def saved(doc, clip_id):
    summary = draft.summarize(doc)
    paths = native.originals(doc, native.paths_on_track(summary))
    shots = [c for c in framing.video_layer(summary) if c.get("clip_id") == clip_id]
    if len(shots) != 1:
        raise gui.StudioError("Choose one visible panoramic shot")
    return summary, paths, native.tracking_channel(doc, shots[0])


def plan(pid, original, clip_id, group_id, frame, fps, pane, windows):
    goal = target(pane)
    before, paths, channel = original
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
    else:
        if groups:
            tracking_key.gap(clip, frame, fps)
            tracking_range.manual_frames(clip, fps)
        sample = tracking_key.at_frame(channel, clip, frame, fps)
        if sample is None:
            raise gui.StudioError("Pause on an existing manual key or supply the active tracking group ID")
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
    else:
        result.update(scope="manual_key")
    revision = tracking_reset.revision(pid, clip_id, frame, before,
                                       [paths, channel, group_id, fps, pane, windows, goal])
    return idx, {**result, "target": goal, "expected_revision": revision,
                 "already_set": view.pose_matches(sample, goal)}


def verified(original, updated, idx, result, fps):
    before, paths, channel = original
    after, new, current = updated
    frame, group_id = result["frame"], result["group_id"]
    rows = timeline.tracks(after)
    if not rows or len(rows[0]) <= idx:
        return False
    clip = rows[0][idx]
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
        if image.size != (width, height) or multiview.pane_windows(st, player) != windows:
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
