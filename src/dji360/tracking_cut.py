"""Verify the independent copies of Smart Tracking paths created by Studio's Split."""
from __future__ import annotations

from copy import deepcopy

from . import gui, native, timeline, tracking_range, tracking_view


def visible(clip, group, fps):
    """The saved group can extend beyond either end of a split shot."""
    first, end = timeline.ranges([clip], fps)[0]
    a, b = tracking_range.bounds(clip, group, fps)
    lo, hi = max(first, a), min(end, b)
    return (lo, hi) if lo < hi else None


def edge_sample(clip, paths, frame, fps):
    """Use the exact visible sample at a cut, never the end of a hidden path."""
    if (clip.get("view_mode") != "free view" or clip.get("speed_type") == 3
            or clip.get("speed") != 1 or clip["type"] != "PanoramaVideo"):
        return None
    groups = clip.get("keyframe_groups", [])
    if not groups or any(g["type"] != 2 for g in groups):
        return None
    matches = [g for g in groups if (span := visible(clip, g, fps)) and span[0] <= frame < span[1]]
    if len(matches) != 1:
        return None
    group, = matches
    offset = round(clip["timeline"][0]*fps)
    low, high = (round(group[k]*1e6) for k in ("source_in", "source_out"))
    keys = [k for k in paths[group["id"]]["keyframes"] if low <= k["p"] < high
            and offset+round((k["p"]/1e6-clip["source_in"])*fps) == frame]
    if len(keys) != 1:
        return None
    return group["id"], tracking_view.pose(keys[0])


def joins(summary, index, paths, fps):
    """Compare adjacent tracked shots only when both boundary samples are known."""
    clips = timeline.tracks(summary)[0]
    result = []
    for i in (index-1, index):
        if not 0 <= i < len(clips)-1:
            continue
        left, right = clips[i:i+2]
        frame = round(right["timeline"][0]*fps)
        if left.get("transition_out") or round(left["timeline"][1]*fps) != frame:
            continue
        a = edge_sample(left, paths, frame-1, fps)
        b = edge_sample(right, paths, frame, fps)
        if not a or not b:
            continue
        changes = {k: round(tracking_view.delta(a[1][k], b[1][k], k), 5) for k in tracking_view.CHANNELS}
        same = bool(left.get("file")) and left.get("file") == right.get("file")
        result.append({"timeline_frame": frame, "previous_clip": left["clip_id"], "next_clip": right["clip_id"],
                       "previous_group": a[0], "next_group": b[0], "delta": changes, "same_source": same,
                       "continuous_source": same and abs(left["source_out"]-right["source_in"])*fps < .5})
    return result


def portions(clip, frame, fps):
    result = []
    for group in clip["keyframe_groups"]:
        interval = visible(clip, group, fps)
        left = right = None
        if interval:
            a, b = interval
            if a < frame:
                left = (a, min(frame, b))
            if frame < b:
                right = (max(frame, a), b)
        result.append({"group_id": group["id"], "recorded_samples": group["samples"],
                       "left_range": left, "right_range": right})
    return result


def snapshot(doc, summary, index):
    """Keep the original channel and all path samples, including those outside the cut."""
    clip = timeline.tracks(summary)[0][index]
    groups = clip["keyframe_groups"]
    channel = native.free_channel(doc, clip["clip_id"])
    refs = channel.get("group_refs", [])
    ids = [g["id"] for g in groups]
    others = [g for c in timeline.tracks(summary)[0] for g in c.get("keyframe_groups", [])]
    paths = native.originals(doc, others)
    if (len(paths) != len(others) or not all(paths) or channel.get("parent_id") != clip["clip_id"]
            or [ref.get("g") for ref in refs] != ids or channel.get("keyframes")):
        raise gui.StudioError("Cannot identify independent tracking paths")
    end = None
    for group in sorted(groups, key=lambda g: g["source_in"]):
        node = paths[group["id"]]
        samples = node.get("keyframes", [])
        if (node.get("parent_id") != channel["id"] or len(samples) < 2
                or end is not None and group["source_in"] < end
                or group["source_in"] >= group["source_out"]
                or any(type(k.get("p")) is not int for k in samples)
                or any(a["p"] >= b["p"] for a, b in zip(samples, samples[1:]))):
            raise gui.StudioError("Check tracking path ownership, sample times and range order")
        for sample in samples:
            tracking_view.pose(sample)
        end = group["source_out"]
    return channel, paths


def verified(expected, after, index, fps, original, saved, old_ids):
    """Accept new identities only for an exact copy of the right-hand tracking channel."""
    rows = timeline.tracks(after)
    if not rows or len(rows[0]) != len(timeline.tracks(expected)[0]):
        return False
    left, right = rows[0][index:index+2]
    first = left.get("keyframe_groups", [])
    second = right.get("keyframe_groups", [])
    if (not first or len(first) != len(second) or right.get("clip_id") in old_ids
            or [g["id"] for g in first] != [ref["g"] for ref in original[0]["group_refs"]]):
        return False
    channel, paths = original
    try:
        if native.free_channel(saved, left["clip_id"]) != channel:
            return False
        copy = native.free_channel(saved, right["clip_id"])
        replicas = native.originals(saved, second)
        if native.originals(saved, [{"id": k} for k in paths]) != paths:
            return False
    except gui.StudioError:
        return False
    created = {right["clip_id"], copy["id"], *replicas}
    if not all(created) or len(created) != len(second)+2 or created & old_ids:
        return False
    refs = []
    for ref, group in zip(channel["group_refs"], second):
        clone = group["id"]
        refs.append(dict(ref, g=clone))
        if replicas[clone] != dict(paths[ref["g"]], id=clone, parent_id=copy["id"]):
            return False
    if copy != dict(channel, id=copy["id"], parent_id=right["clip_id"], group_refs=refs):
        return False
    # Summary endpoints are relative to the new source in-point. The raw group
    # and its reference already matched exactly, including easing and hidden keys.
    adjusted = deepcopy(expected)
    timeline.tracks(adjusted)[0][index+1]["keyframe_groups"] = second
    return timeline.video_verified(adjusted, after, fps)
