"""Preview one native adjustment to reduce a Smart Tracking pose discontinuity."""
from __future__ import annotations

import math
from typing import Literal

from . import draft, gui, native, timeline, tracking_cut, tracking_reset, tracking_view as view
from .playback import Player

Method = Literal["auto", "inspector", "player"]
AXES = ("yaw", "pitch")


def boundary(summary, paths, clip_id, group_id, frame, fps):
    idx, clip = native.tracking_target(summary, frame, fps, clip_id, frame, False)
    local = {g["id"]: paths[g["id"]] for g in clip.get("keyframe_groups", []) if g["id"] in paths}
    _, _, group, index = view.target(summary, local, clip_id, group_id, frame, fps)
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
    left = tracking_cut.edge_sample(previous, paths, frame-1, fps)
    right = tracking_cut.edge_sample(clip, paths, frame, fps)
    if (not left or not right or left[0] == group_id or right[0] != group_id
            or previous["keyframes"] or clip["keyframes"]):
        raise gui.StudioError("Use adjoining tracked frames without separate manual keys")
    jump = {k: view.delta(left[1][k], right[1][k], k) for k in view.CHANNELS}
    if (any(abs(jump[k]) > .0002 for k in ("roll", "fov", "distortion"))
            or any(abs(jump[k]) > 10 for k in AXES)):
        raise gui.StudioError("Match roll and lens settings first and keep yaw and pitch jumps within 10 degrees")
    info = {"previous_clip": previous["clip_id"], "previous_group": left[0],
            "clip_id": clip_id, "group_id": group_id, "frame": frame, "visible_range": span,
            "recorded_samples": group["samples"], "scope": "whole_incoming_group",
            "review_next_boundary": span[1] if span[1] < round(timeline.tracks(summary)[0][-1]["timeline"][1]*fps)
            else None}
    return info, paths[group_id]["keyframes"][index], {k: jump[k] for k in AXES}


def gesture(sample, jump, box, method):
    if method not in ("auto", "player", "inspector"):
        raise ValueError("Choose auto, player or inspector")
    current = view.pose(sample)
    # Measured at this lens and viewport. Studio consumes the opening pixels
    # before the globe starts rotating. Never extrapolate to other layouts.
    size = (box[2]-box[0], box[3]-box[1])
    calibrated = (size == (1234, 694) and abs(current["pitch"]) < 5 and abs(current["roll"]) < .001
                  and abs(current["fov"]-60) < .001 and abs(current["distortion"]-1) < .001
                  and abs(jump["yaw"]) <= 3 and abs(jump["pitch"]) <= 2.5)
    if method == "player" and not calibrated:
        raise gui.StudioError("Use the inspector for this viewer, pose or jump")
    if calibrated and method != "inspector":
        def pixels(angle, unit, start):
            steps = round(abs(angle)/unit)
            return int(math.copysign(steps+start, -angle)) if steps else 0

        dx = pixels(jump["yaw"], .25, 2)
        dy = pixels(jump["pitch"], .312, 1)
        if max(abs(dx), abs(dy)) >= 4:
            return {"drag": (dx, dy)}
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


def plan(pid, summary, paths, clip_id, group_id, frame, fps, box, method):
    info, sample, jump = boundary(summary, paths, clip_id, group_id, frame, fps)
    action = gesture(sample, jump, box, method)
    if action and ("drag" in action or action.get("setting") == "pitch"):
        margin = abs(jump["pitch"])+1
        if any(abs(view.pose(k)["pitch"])+margin >= 90 for k in paths[group_id]["keyframes"]):
            raise gui.StudioError("This adjustment could reach the pitch limit on the recorded path")
    revision = tracking_reset.revision(pid, clip_id, frame, summary,
                                       [paths, group_id, fps, box, method, action])
    return {**info, "expected_revision": revision, "action": action, "before": jump}


def change(st, pid, clip_id, group_id, frame, method="auto", expected_revision=None, confirm=False):
    player = Player(st, pid)
    if player.scale != 1 or player.running() or player.frame() != frame:
        raise gui.StudioError("Pause on the incoming tracking frame at 100% Windows scaling")
    doc = draft.load(pid)[1]
    summary = draft.summarize(doc)
    paths = native.originals(doc, native.paths_on_track(summary))
    box = st.player()[0]
    result = plan(pid, summary, paths, clip_id, group_id, frame, player.fps, box, method)
    if not confirm:
        return {**result, "status": "preview"}
    if expected_revision != result["expected_revision"]:
        raise gui.StudioError("Preview the current tracking join and confirm its expected_revision")
    if not result["action"]:
        return {**result, "status": "unchanged"}
    edit = view.change(st, pid, clip_id, group_id, frame, **result["action"],
                       expected_state=(summary, paths, box))
    if edit["status"] != "verified":
        return {**result, "status": "unchanged"}
    # Deltas come from the verified uniform shift of every saved sample.
    residual = {k: view.delta(0, result["before"][k]+edit["sample_delta"].get(k, 0), k) for k in AXES}
    improved = math.hypot(*residual.values()) < math.hypot(*result["before"].values())
    return {**result, "status": "verified" if improved else "review", "residual": residual,
            "delta": edit["delta"], "backup": edit["backup"], "joins": edit["joins"],
            "cut_joins": edit["cut_joins"]}
