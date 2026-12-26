"""Predict and verify constant-rate edits from Studio's Paste Properties dialog."""
from __future__ import annotations

from copy import deepcopy
from fractions import Fraction


def filter_for(nodes, shot, kind):
    refs = [row["v"] for row in shot["filters"] if row["k"] == kind]
    if len(refs) != 1:
        raise ValueError(f"Expected one {kind} on the selected shot")
    node = nodes.get(refs[0], {})
    if node.get("parent_id") != shot["id"] or node.get("__type__") != kind:
        raise ValueError(f"Cannot verify ownership of {kind}")
    return node


def project(doc, summary, clips, source, index):
    """Update an in-memory summary. Keep raw filter and track predictions for readback."""
    target = clips[index]
    rate = source.get("speed")
    if (source.get("speed_type") != 1 or target.get("speed_type", 0) not in (0, 1)
            or not isinstance(rate, (int, float)) or not .1 <= rate <= 64 or round(rate, 2) != rate):
        raise ValueError("Choose a constant speed source and destination")
    if rate == target.get("speed", 1):
        return None
    if (summary["markers"] or any(c.get("transition_out") for c in clips)
            or target.get("keyframes") or target.get("keyframe_groups")
            or target.get("audio", {}).get("separated")):
        raise ValueError("Use a track without transitions or markers and a target without keys or separated audio")
    fps = Fraction(*summary["fps"])
    nodes = {n["id"]: n for n in doc["data"]["nodes"]}
    if len(nodes) != len(doc["data"]["nodes"]) or fps <= 0:
        raise ValueError("Check project frame rate and node IDs")
    shot = nodes[target["clip_id"]]
    track = deepcopy(nodes[shot["parent_id"]])
    items = track["clips"]
    if (track["__type__"] != "Track" or [c["id"] for c in items] != [c["clip_id"] for c in clips]
            or any(a["e"] != b.get("s", 0) for a, b in zip(items, items[1:]))):
        raise ValueError("Use contiguous clips on a single video track")
    src = filter_for(nodes, nodes[source["clip_id"]], "SourceRangeFilter")
    speed = filter_for(nodes, shot, "SourceRangeFilter")
    if src.get("curve_speeds") or speed.get("curve_speeds"):
        raise ValueError("Use constant speeds without stored variable-speed points")
    audio = filter_for(nodes, shot, "AudioBasicFilter")
    start, end = speed["source_range"]
    frames = int((end-start)*fps / (1_000_000*Fraction(str(rate))))
    if frames < 1:
        raise ValueError("The new duration would be shorter than one frame")
    duration = round(frames*1_000_000/fps)
    delta = items[index].get("s", 0)+duration-items[index]["e"]
    ranges = {}
    shifted = []
    for i in range(index, len(items)):
        row = items[i]
        key = row["id"]
        left, right = row.get("s", 0), row["e"]
        if nodes[key]["time_range"] != [left, right]:
            raise ValueError("Clip and track timing disagree")
        if i > index:
            row["s"] = left+delta
        row["e"] += delta
        ranges[key] = [row.get("s", 0), row["e"]]
        values = [round(us/1_000_000, 3) for us in ranges[key]]
        if values != clips[i]["timeline"]:
            shifted.append({"clip_id": key, "before": clips[i]["timeline"], "after": values})
        clips[i]["timeline"] = values
    target.update(speed_type=1, speed=rate)
    filters = {speed["id"]: dict(speed, speed_type=1, speed=rate),
               audio["id"]: dict(audio, disable=rate != 1)}
    return {"track": track, "ranges": ranges, "filters": filters,
            "changes": {"rate": rate, "frames": frames, "timeline": shifted,
                        "audio_filter_disabled": {"before": bool(audio.get("disable")), "after": rate != 1}}}


def verified(original, saved, plan, *, only_speed):
    """Check all audio and speed filters, including the independent audio disable flag."""
    nodes = {n["id"]: n for n in saved["data"]["nodes"]}
    if len(nodes) != len(saved["data"]["nodes"]):
        return False
    track, ranges = plan["track"], plan["ranges"]
    if nodes.get(track["id"]) != track or any(nodes.get(k, {}).get("time_range") != v for k, v in ranges.items()):
        return False
    kinds = ("SourceRangeFilter", "AudioBasicFilter")
    before = {n["id"]: n for n in original["data"]["nodes"] if only_speed or n["__type__"] in kinds}
    before.update(plan["filters"])
    if only_speed:
        before[track["id"]] = track
        for key, times in ranges.items():
            before[key] = dict(before[key], time_range=times)
        return before == nodes
    return before == {k: n for k, n in nodes.items() if n["__type__"] in kinds}
