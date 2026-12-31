"""Preview native adjustments to reduce a Smart Tracking pose discontinuity."""
from __future__ import annotations

import math
from typing import Literal

from . import draft, gui, native, timeline, tracking_cut, tracking_range, tracking_reset, tracking_view as view
from .playback import Player

Method = Literal["auto", "inspector", "player", "input", "both"]
AXES = ("yaw", "pitch")


def copied_step(outgoing, incoming, index, fps):
    """Measure the original one-frame motion when a split retained two complete copies."""
    a, b = outgoing.get("keyframes", []), incoming.get("keyframes", [])
    if not 0 < index < len(a) or len(a) != len(b):
        return None
    if (outgoing.get("type") != 2 or not outgoing.get("parent_id") or not incoming.get("parent_id")
            or outgoing["parent_id"] == incoming["parent_id"] or not incoming.get("id")
            or abs((a[index]["p"]-a[index-1]["p"])*fps/1e6-1) > .01):
        return None
    # Compare every source timestamp, ease and pose, including samples hidden by the cut.
    aligned = dict(incoming, id=outgoing["id"], parent_id=outgoing["parent_id"])
    if aligned != outgoing and view.uniform(outgoing, aligned, AXES) is None:
        return None
    first, last = view.pose(a[index-1]), view.pose(a[index])
    return {k: view.delta(first[k], last[k], k) for k in AXES}


def boundary(summary, paths, clip_id, group_id, frame, fps, *, doc=None):
    idx, clip = native.tracking_target(summary, frame, fps, clip_id, frame, False, direction_lock=True, titles=True)
    local = {g["id"]: paths[g["id"]] for g in clip.get("keyframe_groups", []) if g["id"] in paths}
    clock = None
    if clip.get("speed", 1) != 1 and doc is not None:
        clock = view.TrackingTime(doc, clip, fps)
    _, _, group, index = view.target(summary, local, clip_id, group_id, frame, fps, clock=clock)
    if clock:
        start, stop = clock.bounds(group)
        span = max(clock.left, start), min(clock.end, stop)
    else:
        span = tracking_cut.visible(clip, group, fps)
    if not span or span[0] != frame:
        raise gui.StudioError("Pause on the first visible frame of the incoming tracking group")
    previous = clip
    if round(clip["timeline"][0]*fps) == frame:
        cuts = tracking_cut.joins(summary, idx, paths, fps)
        if not idx or not any(c["timeline_frame"] == frame and c["continuous_source"]
                              and c["next_group"] == group_id for c in cuts):
            raise gui.StudioError("Use a continuous cut on the same source without a transition")
        previous = timeline.tracks(summary)[0][idx-1]
    if clock:
        # Speed changes can skip the last saved sample of the outgoing path.
        # Compare the two displayed frames, requiring an exact sample on each.
        outgoing = [g for g in clip["keyframe_groups"] if clock.bounds(g)[1] == frame
                    and abs(g["source_out"]-group["source_in"])*1e6 <= 1]
        if len(outgoing) != 1 or previous is not clip:
            raise gui.StudioError("Use adjacent paths on the same constant-speed shot")
        gid = outgoing[0]["id"]
        _, _, _, last = view.target(summary, local, clip_id, gid, frame-1, fps, clock=clock)
        left = gid, view.pose(paths[gid]["keyframes"][last])
        right = group_id, view.pose(paths[group_id]["keyframes"][index])
    else:
        left = tracking_cut.edge_sample(previous, paths, frame-1, fps)
        right = tracking_cut.edge_sample(clip, paths, frame, fps)
    if not left or not right or left[0] == group_id or right[0] != group_id:
        raise gui.StudioError("Use adjoining tracked frames")
    if previous is not clip:
        tracking_range.manual_frames(previous, fps, allow_hidden=True)
    jump = {k: view.delta(left[1][k], right[1][k], k) for k in view.CHANNELS}
    if (any(abs(jump[k]) > .0002 for k in ("roll", "fov", "distortion"))
            or any(abs(jump[k]) > 10 for k in AXES)):
        raise gui.StudioError("Match roll and lens settings first and keep yaw and pitch jumps within 10 degrees")
    info = {"previous_clip": previous["clip_id"], "previous_group": left[0],
            "clip_id": clip_id, "group_id": group_id, "frame": frame, "visible_range": span,
            "recorded_samples": group["samples"], "scope": "whole_incoming_group",
            "review_next_boundary": span[1] if span[1] < round(timeline.tracks(summary)[0][-1]["timeline"][1]*fps)
            else None}
    if clock:
        info.update(speed=float(clock.rate), previous_sample_index=last, sample_index=index)
    if previous is not clip:
        step = copied_step(paths[left[0]], paths[group_id], index, fps)
        if step is not None:
            info["original_step"] = step
    return info, paths[group_id]["keyframes"][index], {k: jump[k] for k in AXES}


# (drag width, height, absolute yaw and pitch change in degrees).
# Studio absorbs different opening movements on straight and diagonal drags.
# Keep the measured lengths instead of fitting a single degrees-per-pixel scale.
COMPACT_DRAGS = (
    (6, 0, 1.581, 0.),
    (0, 4, 0., .885),
    (6, 4, 1.977, 1.331),
    (8, 4, 2.771, 1.334),
    (4, 6, 1.186, 2.220),
    (7, 2, 1.980, .886),
)


MEDIUM_DRAGS = (
    (7, 0, 1.621, 0.),
    (0, 5, 0., 1.213),
    (6, 4, 1.621, 1.216),
    (7, 4, 1.946, 1.215),
    (7, 5, 1.624, 1.621),
    (4, 6, .972, 2.027),
    (9, 3, 2.273, .812),
)
DRAGS_BY_SIZE = {(868, 488): COMPACT_DRAGS, (949, 534): MEDIUM_DRAGS}


def measured_drag(jump, method, gestures):
    yaw, pitch = (abs(jump[k]) for k in AXES)
    best = math.hypot(yaw, pitch)
    if method == "auto":
        # The inspector can already correct the larger axis in whole degrees.
        large, small = sorted((yaw, pitch), reverse=True)
        best = math.hypot(large-round(large), small)
    drag = None
    for dx, dy, horizontal, vertical in gestures:
        error = math.hypot(yaw-horizontal, pitch-vertical)
        if error < best:
            best = error
            drag = (dx if jump["yaw"] < 0 else -dx, dy if jump["pitch"] < 0 else -dy)
    return drag


def gesture(sample, jump, box, method):
    if method not in ("auto", "player", "inspector"):
        raise ValueError("Choose auto, player or inspector")
    current = view.pose(sample)
    # Measured at this lens and viewport. Studio consumes the opening pixels
    # before the globe starts rotating. Never extrapolate to other layouts.
    size = (box[2]-box[0], box[3]-box[1])
    calibrated = ((size == (1234, 694) or size in DRAGS_BY_SIZE)
                  and abs(current["pitch"]) < 5 and abs(current["roll"]) < .001
                  and abs(current["fov"]-60) < .001 and abs(current["distortion"]-1) < .001
                  and abs(jump["yaw"]) <= 3 and abs(jump["pitch"]) <= 2.5)
    if method == "player" and not calibrated:
        raise gui.StudioError("Use the inspector for this viewer, pose or jump")
    if calibrated and method != "inspector":
        def pixels(angle, unit, start):
            steps = round(abs(angle)/unit)
            return int(math.copysign(steps+start, -angle)) if steps else 0

        if size in DRAGS_BY_SIZE:
            drag = measured_drag(jump, method, DRAGS_BY_SIZE[size])
        else:
            dx = pixels(jump["yaw"], .25, 2)
            dy = pixels(jump["pitch"], .312, 1)
            drag = (dx, dy) if max(abs(dx), abs(dy)) >= 4 else None
        if drag:
            return {"drag": drag}
        if method == "player":
            return None
    for axis in sorted(AXES, key=lambda a: -abs(jump[a])):
        steps = round(-jump[axis])
        if not steps:
            continue
        value = round(view.displayed(sample)[axis]+steps, 1)
        if axis == "yaw":
            value = round(view.delta(0, value, axis), 1)
            if abs(value-current[axis]) > 10.1:
                raise gui.StudioError("Use manual player reframing across the yaw wrap")
        view.field_plan(sample, axis, value)
        return {"setting": axis, "value": value}
    return None


def numeric_fields(sample, path, error, *, both=False):
    """Check all intermediate poses before touching either inspector field."""
    from .tracking_input import targets

    current = view.pose(sample)
    choices = []
    blocked = None
    for axis in AXES:
        target = current[axis]-error[axis]
        if axis == "yaw":
            target = view.delta(0., target, axis)
        value = round(target, 1)
        change = view.delta(current[axis], value, axis)
        remaining = view.delta(0., error[axis]+change, axis)
        if abs(remaining)+.0002 >= abs(error[axis]):
            continue
        if both and abs(value-current[axis]) > 10.1:
            raise gui.StudioError("Use manual player reframing across the yaw wrap")
        try:
            _, _, goals = targets(sample, axis, value, path)
        except (ValueError, gui.StudioError) as exc:
            blocked = exc
            continue
        if goals:
            gain = error[axis]**2-remaining**2
            choices.append((gain, dict(setting=axis, targets=goals, value=value), remaining))
    if blocked and (both or not choices):
        raise gui.StudioError("Numeric correction would exceed a recorded path limit") from blocked
    choices.sort(key=lambda c: -c[0])
    fields, predicted = [], dict(error)
    for _, field, remaining in choices:
        fields.append(field)
        predicted[field["setting"]] = remaining
        if not both:
            break
    return fields, predicted


def numeric_action(sample, path, error):
    fields, _ = numeric_fields(sample, path, error)
    if not fields:
        return None, []
    field, = fields
    return dict(setting=field["setting"], value=field["value"], via="input"), field["targets"]


def plan(pid, summary, paths, clip_id, group_id, frame, fps, box, method, *, doc=None):
    info, sample, jump = boundary(summary, paths, clip_id, group_id, frame, fps, doc=doc)
    step = info.get("original_step", {})
    error = {k: view.delta(step.get(k, 0), jump[k], k) for k in AXES}
    if any(abs(v) > 10 for v in error.values()):
        raise gui.StudioError("Keep the relative path offset within 10 degrees per axis")
    if method == "both":
        fields, remaining = numeric_fields(sample, paths[group_id], error, both=True)
        action = {"fields": fields, "via": "input"} if fields else None
        info.update(edits=sum(len(f["targets"]) for f in fields), predicted_remaining_error=remaining)
    elif method == "input":
        action, goals = numeric_action(sample, paths[group_id], error)
        info.update(targets=goals, edits=len(goals))
    else:
        visible_title = view.visible_title(summary, frame, fps)
        if visible_title and method == "player":
            raise gui.StudioError("Use the inspector while a title is visible")
        action = gesture(sample, error, box, "inspector" if visible_title and method == "auto" else method)
    if method not in ("input", "both") and action and ("drag" in action or action.get("setting") == "pitch"):
        margin = abs(error["pitch"])+1
        if any(abs(view.pose(k)["pitch"])+margin >= 90 for k in paths[group_id]["keyframes"]):
            raise gui.StudioError("This adjustment could reach the pitch limit on the recorded path")
    size = (box[2]-box[0], box[3]-box[1])
    info["player_size"] = size
    if action and "drag" in action and size in DRAGS_BY_SIZE:
        dx, dy = action["drag"]
        yaw, pitch = next((h, v) for x, y, h, v in DRAGS_BY_SIZE[size] if (x, y) == (abs(dx), abs(dy)))
        info["predicted_remaining_error"] = {
            "yaw": error["yaw"]+math.copysign(yaw, dx),
            "pitch": error["pitch"]+math.copysign(pitch, dy),
        }
    revision_data = [paths, group_id, fps, box, method, action, step]
    if method == "input":
        revision_data.append(info["targets"])
    if method == "both":
        revision_data.append(doc)
    revision = tracking_reset.revision(pid, clip_id, frame, summary, revision_data)
    return {**info, "expected_revision": revision, "action": action, "before": jump, "alignment_error": error}


def apply_fields(st, player, pid, doc, summary, paths, box, result):
    """Stop on the first unverified save. Each field is a separate Studio edit."""
    clip_id, group_id, frame = result["clip_id"], result["group_id"], result["frame"]
    completed = []
    backups = []
    for field in result["action"]["fields"]:
        axis = field["setting"]
        try:
            player.check()
            if player.running() or player.frame() != frame or st.player()[0] != box:
                raise gui.StudioError("The playhead or viewer changed")
            edit = view.change(st, pid, clip_id, group_id, frame, setting=axis, value=field["value"],
                               via="input", expected_state=(summary, paths, box), expected_doc=doc)
            if edit["status"] != "verified":
                raise gui.StudioError("The inspector did not confirm the requested field")
            backups.append(edit["backup"])
            saved = draft.load(pid)[1]
            old, new = timeline.history_nodes(doc), timeline.history_nodes(saved)
            if (group_id not in old or old.keys() != new.keys()
                    or any(old[k] != new[k] for k in old if k != group_id)
                    or not view.uniform(old[group_id], new[group_id], (axis,))):
                raise gui.StudioError("Unexpected change outside the requested tracking field")
            summary = draft.summarize(saved)
            paths = native.originals(saved, native.paths_on_track(summary))
            _, sample, residual = boundary(summary, paths, clip_id, group_id, frame, player.fps, doc=saved)
            if (abs(view.pose(sample)[axis]-field["value"]) > .00004
                    or edit["targets"] != field["targets"]):
                raise gui.StudioError("The saved angle or intermediate steps did not match the preview")
            step = result.get("original_step", {})
            remaining = {k: view.delta(step.get(k, 0), residual[k], k) for k in AXES}
            if abs(remaining[axis]-result["predicted_remaining_error"][axis]) > .0002:
                raise gui.StudioError("The new alignment differs from the preview")
            completed.append(axis)
            doc = saved
        except (gui.StudioError, ValueError, KeyError, IndexError, OSError) as exc:
            if not backups:
                raise
            return {**result, "status": "partial" if completed else "unconfirmed",
                    "completed_axes": completed, "check_axis": axis, "backups": backups,
                    "warning": f"Stopped during {axis}. Inspect the saved path before a new preview. {exc}"}
    delta = {k: view.delta(result["before"][k], residual[k], k) for k in completed}
    improved = math.hypot(*remaining.values()) < math.hypot(*result["alignment_error"].values())
    return {**result, "status": "verified" if improved else "review", "completed_axes": completed,
            "backup": backups[0], "backups": backups, "residual": residual, "remaining_error": remaining,
            "delta": delta, "joins": edit["joins"], "cut_joins": edit["cut_joins"]}


def change(st, pid, clip_id, group_id, frame, method="auto", expected_revision=None, confirm=False):
    player = Player(st, pid)
    if player.scale != 1 or player.running() or player.frame() != frame:
        raise gui.StudioError("Pause on the incoming tracking frame at 100% Windows scaling")
    doc = draft.load(pid)[1]
    summary = draft.summarize(doc)
    paths = native.originals(doc, native.paths_on_track(summary))
    box = st.player()[0]
    result = plan(pid, summary, paths, clip_id, group_id, frame, player.fps, box, method, doc=doc)
    if not confirm:
        return {**result, "status": "preview"}
    if expected_revision != result["expected_revision"]:
        raise gui.StudioError("Preview the current tracking join and confirm its expected_revision")
    if not result["action"]:
        return {**result, "status": "unchanged"}
    if method == "both":
        return apply_fields(st, player, pid, doc, summary, paths, box, result)
    edit = view.change(st, pid, clip_id, group_id, frame, **result["action"],
                       expected_state=(summary, paths, box))
    if edit["status"] != "verified":
        return {**result, "status": "unchanged"}
    # Deltas come from the verified uniform shift of every saved sample.
    residual = {k: view.delta(0, result["before"][k]+edit["sample_delta"].get(k, 0), k) for k in AXES}
    step = result.get("original_step", {})
    remaining = {k: view.delta(step.get(k, 0), residual[k], k) for k in AXES}
    improved = math.hypot(*remaining.values()) < math.hypot(*result["alignment_error"].values())
    return {**result, "status": "verified" if improved else "review", "residual": residual,
            "remaining_error": remaining,
            "delta": edit["delta"], "backup": edit["backup"], "joins": edit["joins"],
            "cut_joins": edit["cut_joins"]}
