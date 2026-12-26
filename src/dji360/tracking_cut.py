"""Check manual keys, tracking paths, Camera View regions and dashboards across native cuts."""
from __future__ import annotations

from copy import deepcopy

from . import gui, native, regions, timeline, tracking_range, tracking_view


def visible(clip, group, fps):
    """The saved group can extend beyond either end of a split shot."""
    first, end = timeline.ranges([clip], fps)[0]
    a, b = tracking_range.bounds(clip, group, fps)
    lo, hi = max(first, a), min(end, b)
    return (lo, hi) if lo < hi else None


def edge_sample(clip, paths, frame, fps):
    """Use the exact visible sample at a cut, never the end of a hidden path."""
    if (clip.get("view_mode") not in ("free view", "direction lock") or clip.get("speed_type") == 3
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
        if (left.get("transition_out") or round(left["timeline"][1]*fps) != frame
                or left.get("view_mode") != right.get("view_mode")):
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


def retained(shot, fps):
    """Report the trimmed timeline range after accounting for the main track magnet."""
    return [{"group_id": g["id"], "recorded_samples": g["samples"], "retained_range": visible(shot, g, fps)}
            for g in shot["keyframe_groups"]]


def manual_portions(expected, index, command, fps):
    """Report visible timeline frames separately from keys retained outside each shot."""
    shots = timeline.tracks(expected)[0]
    sides = ("left", "right") if command == "split" else ("retained",)
    result = {}
    for i, side in enumerate(sides, index):
        shot = shots[i]
        start, end = timeline.ranges([shot], fps)[0]
        frames = [start+f for f in timeline.key_positions(shot, fps)]
        active = [f for f in frames if start <= f < end]
        result[side] = {"visible_frames": active, "hidden_count": len(frames)-len(active)}
    return result


def region_portions(expected, index, command, fps):
    shots = timeline.tracks(expected)[0]
    sides = ("left", "right") if command == "split" else ("retained",)
    result = []
    for j, group in enumerate(shots[index]["keyframe_groups"]):
        item = {"group_id": group["id"], "recorded_keys": group["samples"]}
        for i, side in enumerate(sides, index):
            shot = shots[i]
            item[side] = regions.portion(shot, shot["keyframe_groups"][j], fps)
        result.append(item)
    return result


def framing_nodes(doc):
    """Include inactive perspectives and native dashboard data omitted from the shot summary."""
    result = {}
    for node in doc["data"]["nodes"]:
        kind = node["__type__"]
        if kind == "PanoramaVideo":
            refs = {k: v for k, v in node.items() if k.endswith(("_kfs_id", "_view_id"))}
            for item in node.get("filters", []):
                if item.get("k") == "CustomRenderFilter":
                    if "dashboard" in refs:
                        raise gui.StudioError("Ambiguous dashboard on a panoramic shot")
                    refs["dashboard"] = item.get("v")
            data = {"mode": node.get("view_type", 0), "refs": refs}
        elif kind in ("PanoramaViewData", "PanoramaViewKeyframes", "PanoramaKeyframeGroup", "CustomRenderFilter"):
            data = node
        else:
            continue
        if not node.get("id") or node["id"] in result:
            raise gui.StudioError("Cannot identify unique framing nodes")
        result[node["id"]] = data
    return result


def independent_copy(before, after, left, right, old_ids):
    """Accept only a new shot with independent exact copies of all its framing nodes."""
    if any(after.get(k) != v for k, v in before.items()):
        return False
    source, clone = left["clip_id"], right["clip_id"]
    a, b = before.get(source, {}), after.get(clone, {})
    if not a.get("refs") or a.get("mode") != b.get("mode") or a["refs"].keys() != b.get("refs", {}).keys():
        return False
    created = {clone}
    for key, old in a["refs"].items():
        new = b["refs"][key]
        current, copied = before.get(old, {}), after.get(new, {})
        if not new or new in created or current.get("parent_id") != source:
            return False
        created.add(new)
        expected = dict(current, id=new, parent_id=clone)
        if key == "dashboard":
            if (current.get("__type__") != "CustomRenderFilter" or left.get("dashboard", {}).get("id") != old
                    or right.get("dashboard", {}).get("id") != new):
                return False
        elif key.endswith("_kfs_id"):
            if current.get("__type__") != "PanoramaViewKeyframes":
                return False
            refs, copies = current.get("group_refs", []), copied.get("group_refs", [])
            if len(refs) != len(copies):
                return False
            for ref, duplicate in zip(refs, copies):
                gid = duplicate.get("g")
                group = before.get(ref.get("g"), {})
                if (not gid or gid in created or duplicate != dict(ref, g=gid)
                        or group.get("__type__") != "PanoramaKeyframeGroup" or group.get("parent_id") != old
                        or after.get(gid) != dict(group, id=gid, parent_id=new)):
                    return False
                created.add(gid)
            if refs:
                expected["group_refs"] = copies
        elif current.get("__type__") != "PanoramaViewData":
            return False
        if copied != expected:
            return False
    return not created & old_ids and set(after) == set(before) | created


def active_channel(doc, clip):
    if clip.get("view_mode") == "camera view":
        return regions.channel(doc, clip)
    return native.tracking_channel(doc, clip)


def snapshot(doc, summary, index):
    """Keep the original channel and all path samples, including those outside the cut."""
    clip = timeline.tracks(summary)[0][index]
    groups = clip.get("keyframe_groups", [])
    channel = active_channel(doc, clip)
    keys = channel.get("keyframes", [])
    if (len(keys) != len(clip.get("keyframes", []))
            or any(type(k.get("p")) is not int for k in keys)
            or any(a["p"] >= b["p"] for a, b in zip(keys, keys[1:]))):
        raise gui.StudioError("Cannot verify manual key times")
    for key in keys:
        tracking_view.pose(key)
    refs = channel.get("group_refs", [])
    ids = [g["id"] for g in groups]
    others = [g for c in timeline.tracks(summary)[0] for g in c.get("keyframe_groups", [])]
    paths = native.originals(doc, others)
    if (len(paths) != len(others) or not all(paths) or channel.get("parent_id") != clip["clip_id"]
            or [ref.get("g") for ref in refs] != ids):
        raise gui.StudioError("Cannot identify independent tracking paths")
    end = None
    for group in sorted(groups, key=lambda g: g["source_in"]):
        node = paths[group["id"]]
        samples = node.get("keyframes", [])
        camera = clip["view_mode"] == "camera view"
        if (node.get("parent_id") != channel["id"] or len(samples) < (1 if camera else 2)
                or end is not None and group["source_in"] < end
                or group["source_in"] >= group["source_out"]
                or any(type(k.get("p", 0 if camera else None)) is not int for k in samples)
                or any(a.get("p", 0) >= b.get("p", 0) for a, b in zip(samples, samples[1:]))):
            raise gui.StudioError("Check tracking path ownership, sample times and range order")
        for sample in samples:
            tracking_view.pose(sample)
        end = group["source_out"]
    framing = framing_nodes(doc)
    if clip.get("dashboard"):
        did = clip["dashboard"].get("id")
        if (not did or framing[clip["clip_id"]]["refs"].get("dashboard") != did
                or framing.get(did, {}).get("parent_id") != clip["clip_id"]):
            raise gui.StudioError("Cannot verify the linked dashboard")
    return channel, paths, framing


def manual_times(target, actual, channel, fps):
    """Allow millisecond display rounding only after checking exact native keys."""
    keys = channel.get("keyframes", [])
    planned, saved = target.get("keyframes", []), actual.get("keyframes", [])
    if len(keys) != len(planned) or len(keys) != len(saved):
        return False
    for raw, want, got in zip(keys, planned, saved):
        if (abs(got["t"]-want["t"]) > .00101 or round(got["t"]*fps) != round(want["t"]*fps)
                or abs(got["t"]+actual["source_in"]-raw["p"]/1e6) > .00101):
            return False
        want["t"] = got["t"]
    return True


def group_times(target, actual, fps):
    """Allow display rounding after exact raw node and reference checks."""
    planned = target.get("keyframe_groups", [])
    groups = actual.get("keyframe_groups", [])
    if len(planned) != len(groups):
        return False
    for want, got in zip(planned, groups):
        for key, actual_key in zip(want.get("keyframes", []), got.get("keyframes", [])):
            if (abs(key["t"]-actual_key["t"]) > .00101
                    or round(key["t"]*fps) != round(actual_key["t"]*fps)):
                return False
            key["t"] = actual_key["t"]
        for name in ("first", "last", "active_first", "active_last"):
            if want.get(name) and got.get(name):
                if abs(want[name]["t"]-got[name]["t"]) > .00101:
                    return False
                want[name]["t"] = got[name]["t"]
    return True


def trim_verified(expected, after, index, fps, original, saved):
    """Trimming shifts the origin without changing any framing or dashboard nodes."""
    rows = timeline.tracks(after)
    if not rows or len(rows[0]) <= index:
        return False
    try:
        if snapshot(saved, after, index) != original:
            return False
    except gui.StudioError:
        return False
    adjusted = deepcopy(expected)
    target = timeline.tracks(adjusted)[0][index]
    # The entire channel, path nodes and group references matched above. Only
    # the clip-relative endpoint times may shift when the source in-point moves.
    actual = rows[0][index]
    if not group_times(target, actual, fps):
        return False
    return (manual_times(target, actual, original[0], fps)
            and timeline.video_verified(adjusted, after, fps))


def verified(expected, after, index, fps, original, saved, old_ids):
    """Accept new identities only for an exact copy of the right-hand tracking channel."""
    rows = timeline.tracks(after)
    if not rows or len(rows[0]) != len(timeline.tracks(expected)[0]):
        return False
    left, right = rows[0][index:index+2]
    first = left.get("keyframe_groups", [])
    second = right.get("keyframe_groups", [])
    if (len(first) != len(second) or right.get("clip_id") in old_ids
            or [g["id"] for g in first] != [ref["g"] for ref in original[0].get("group_refs", [])]):
        return False
    channel, paths, framing = original
    try:
        if not independent_copy(framing, framing_nodes(saved), left, right, old_ids):
            return False
        copy = active_channel(saved, right)
        if (active_channel(saved, left) != channel
                or [ref.get("g") for ref in copy.get("group_refs", [])] != [g["id"] for g in second]
                or native.originals(saved, [{"id": k} for k in paths]) != paths):
            return False
    except gui.StudioError:
        return False
    # Summary endpoints are relative to the new source in-point. The raw group
    # and its reference already matched exactly, including easing and hidden keys.
    adjusted = deepcopy(expected)
    target = timeline.tracks(adjusted)[0][index+1]
    if not manual_times(target, right, channel, fps):
        return False
    if second:
        for want, got in zip(target["keyframe_groups"], second):
            want["id"] = got["id"]
        if not group_times(target, right, fps):
            return False
    if target.get("dashboard"):
        target["dashboard"]["id"] = right.get("dashboard", {}).get("id")
    return timeline.video_verified(adjusted, after, fps)
