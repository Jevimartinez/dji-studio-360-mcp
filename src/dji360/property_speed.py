"""Predict and verify speed changes from Studio's Paste Properties dialog."""
from __future__ import annotations

from copy import deepcopy
from fractions import Fraction
from math import ceil

from .studio_ui import PRESETS
from .timeline import tracks


def filter_for(nodes, shot, kind):
    refs = [row["v"] for row in shot["filters"] if row["k"] == kind]
    if len(refs) != 1:
        raise ValueError(f"Expected one {kind} on the selected shot")
    node = nodes.get(refs[0], {})
    if node.get("parent_id") != shot["id"] or node.get("__type__") != kind:
        raise ValueError(f"Cannot verify ownership of {kind}")
    return node


def scaled_curve(src, speed):
    """Studio scales source timestamps to the destination interval in microseconds."""
    left, right = src["source_range"]
    start, end = speed["source_range"]
    points = src.get("curve_speeds", [])
    if (left < 0 or start < 0 or left >= right or start >= end or len(points) < 2
            or points[0].get("position", 0) != left or points[-1].get("position") != right):
        raise ValueError("Choose a curve covering the complete source interval")
    scaled = []
    previous = start-1
    for point in points:
        pos = point.get("position", 0)
        if (type(pos) is not int or set(point)-{"position", "speed"}
                or not isinstance(point.get("speed"), (int, float)) or not .1 <= point["speed"] <= 10):
            raise ValueError("Cannot verify a speed curve point")
        when = start + (pos-left)*(end-start)//(right-left)
        if not previous < when <= end:
            raise ValueError("Curve points would overlap or fall outside the destination")
        scaled.append({"position": when, "speed": point["speed"]} if when else {"speed": point["speed"]})
        previous = when
    return scaled


def curve_filter(src, speed, target):
    code = src.get("curve_type")
    if type(code) is not int or not 1 <= code < len(PRESETS):
        raise ValueError("Choose a known Studio speed curve")
    points = scaled_curve(src, speed)
    start = speed["source_range"][0]
    target.pop("speed", None)
    target.update(speed_type=3, curve_type=code,
                  curve_speeds=[{"t": (p.get("position", 0)-start)/1_000_000, "rate": p["speed"]} for p in points])
    return dict(speed, speed_type=3, curve_type=code, curve_speeds=points)


def estimate(source_shot, src, speed, fps):
    # The saved source length is already frame-quantized. A longer destination
    # magnifies that uncertainty. Bind the actual frame count only after Paste.
    left, right = source_shot["time_range"]
    duration = round((right-left)*fps/1_000_000)
    first, last = src["source_range"]
    start, end = speed["source_range"]
    ratio = Fraction(end-start, last-first)
    if duration < 1:
        raise ValueError("Cannot determine the duration of the source curve")
    predicted = round(duration*ratio)
    spread = 1+ceil(ratio)
    return predicted, [max(1, predicted-spread), predicted+spread]


def timing(nodes, track, clips, index, fps, frames):
    items = track["clips"]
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
    return ranges, shifted


def project(doc, summary, clips, source, index):
    """Update an in-memory summary. Keep raw filter and track predictions for readback."""
    target = clips[index]
    rate = source.get("speed")
    variable = source.get("speed_type") == 3
    if not variable:
        if (source.get("speed_type") != 1 or target.get("speed_type", 0) not in (0, 1, 3)
                or not isinstance(rate, (int, float)) or not .1 <= rate <= 64 or round(rate, 2) != rate):
            raise ValueError("Choose a constant speed source and destination")
        if target.get("speed_type") != 3 and rate == target.get("speed", 1):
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
    audio = filter_for(nodes, shot, "AudioBasicFilter")
    if variable:
        if src.get("speed_type") != 3 or speed.get("speed_type", 0) not in (0, 1, 3):
            raise ValueError("Choose a native speed curve and a recognized speed mode")
        updated = curve_filter(src, speed, target)
        if updated == speed:
            return None
        frames, bounds = estimate(nodes[source["clip_id"]], src, speed, fps)
        changes = {"preset": PRESETS[updated["curve_type"]], "points": target["curve_speeds"],
                   "estimated_frames": frames, "frame_range": bounds}
        # Studio keeps the inactive constant multiplier but re-enables the
        # audio filter when a curve replaces constant speed.
        sound = audio.copy()
        if speed.get("speed_type") == 1 and speed.get("speed", 1) != 1:
            sound.pop("disable", None)
    else:
        # The receiving shot retains its own curve when Studio switches back
        # to a constant multiplier. Only the active mode changes in the summary.
        for node in (src, speed):
            if node.get("curve_speeds"):
                scaled_curve(node, node)
        target.pop("curve_type", None)
        target.pop("curve_speeds", None)
        start, end = speed["source_range"]
        frames = int((end-start)*fps / (1_000_000*Fraction(str(rate))))
        target.update(speed_type=1, speed=rate)
        updated = dict(speed, speed_type=1, speed=rate)
        sound = dict(audio, disable=rate != 1)
        changes = {"rate": rate, "frames": frames}
    ranges, shifted = timing(nodes, track, clips, index, fps, frames)
    changes["estimated_timeline" if variable else "timeline"] = shifted
    changes["audio_filter_disabled"] = {"before": bool(audio.get("disable")), "after": bool(sound.get("disable"))}
    return {"track": track, "ranges": ranges, "filters": {speed["id"]: updated, audio["id"]: sound},
            "changes": changes}


def resolve(original, saved, old, expected, index, plan):
    """Use only the observed destination duration to project every affected cut."""
    if not plan or "estimated_frames" not in plan["changes"]:
        return expected, plan
    clips = tracks(old)[0]
    key = clips[index]["clip_id"]
    times = [n.get("time_range") for n in saved["data"]["nodes"] if n.get("id") == key]
    if len(times) != 1 or not isinstance(times[0], list) or len(times[0]) != 2:
        return None, None
    fps = Fraction(*old["fps"])
    duration = times[0][1]-times[0][0]
    frames = round(duration*fps/1_000_000)
    low, high = plan["changes"]["frame_range"]
    if not low <= frames <= high or duration != round(frames*1_000_000/fps):
        return None, None
    nodes = {n["id"]: n for n in original["data"]["nodes"]}
    track = deepcopy(nodes[plan["track"]["id"]])
    actual = deepcopy(expected)
    projected = tracks(actual)[0]
    for before, after in zip(clips, projected, strict=True):
        after["timeline"] = before["timeline"]
    ranges, shifted = timing(nodes, track, projected, index, fps, frames)
    changes = dict(plan["changes"], frames=frames, timeline=shifted)
    return actual, dict(plan, track=track, ranges=ranges, changes=changes)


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
