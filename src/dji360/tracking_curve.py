"""Identify the active Smart Tracking path from Studio's own variable-speed graph."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

from . import draft, framing, gui, native, property_speed, speed_graph, studio_ui as ui, timeline
from . import tracking_range, tracking_view as view


@dataclass(frozen=True)
class Window:
    group: dict
    preset: str
    seconds: float
    radius: float
    first: int
    last: int

    def protected(self, doc, clip_id, channels):
        from . import player_zoom

        target = player_zoom.Target("tracking_group", self.group["id"], None, self.group["active_samples"])
        axes = tuple(view.CHANNELS.index(k) for k in channels)
        return player_zoom.snapshot(doc, clip_id, target, axes=axes)[1:]

    def unchanged(self, before, saved, clip_id, channels):
        keep, mid, flag = before
        current, saved_mid, saved_flag = self.protected(saved, clip_id, channels)
        if current != keep:
            return False
        if "fov" in channels and saved_flag == "1":
            return not mid or mid == saved_mid
        return (mid, flag) == (saved_mid, saved_flag)

    def details(self):
        return dict(speed_preset=self.preset, sample_index=None,
                    source_cursor=dict(seconds=self.seconds, margin_seconds=round(self.radius, 6),
                                       sample_window=[self.first, self.last]),
                    source_range=[self.group["source_in"], self.group["source_out"]])


def identify(clip, group_id, paths, fps, cursor):
    """Cover pixel rounding and up to one timeline frame at the fastest point."""
    preset = speed_graph.preset_for(clip, "status", None)
    if not cursor:
        raise gui.StudioError("Show the speed graph cursor or zoom the graph out before adjusting tracking")
    seconds = cursor["source_seconds"]
    tolerance = cursor["pixel_tolerance_seconds"]
    points = clip["curve_speeds"]
    duration = points[-1]["t"]
    if not 0 <= seconds <= duration or not 0 < tolerance <= duration*.01+.000001:
        raise gui.StudioError("Cannot verify the speed graph position")
    radius = tolerance+max(p["rate"] for p in points)/fps+.001
    low = clip["source_in"]+max(0., seconds-radius)
    high = clip["source_in"]+min(duration, seconds+radius)
    groups = clip.get("keyframe_groups", [])
    if (not groups or any(g["type"] != 2 for g in groups) or len(groups) != len(paths)
            or {g["id"] for g in groups} != paths.keys()):
        raise gui.StudioError("Expected distinct Smart Tracking paths")
    tracking_range.manual_frames(clip, fps, allow_hidden=True)
    hits = [g for g in groups if g["source_in"] <= high and g["source_out"] > low]
    if len(hits) != 1 or hits[0]["id"] != group_id:
        raise gui.StudioError("Choose a frame clearly inside the requested tracking path")
    group, = hits
    path = paths[group_id]
    keys = path.get("keyframes", [])
    if (path.get("id") != group_id or len(keys) != group["samples"] or len(keys) < 2
            or any(type(k.get("p")) is not int for k in keys)):
        raise gui.StudioError("Cannot verify recorded tracking samples")
    for key in keys:
        view.pose(key)
    start, stop = (round(group[k]*1e6) for k in ("source_in", "source_out"))
    sample_stop = draft.tracking_sample_stop(keys, start, stop, fps)
    active = [i for i, k in enumerate(keys) if start <= k["p"] < sample_stop]
    if (len(active) != group["active_samples"] or len(active) != round((stop-start)*fps/1e6)
            or len(active) < 2 or active[-1]-active[0]+1 != len(active)
            or any(abs((keys[j]["p"]-start)*fps/1e6-i) > .001 for i, j in enumerate(active))):
        raise gui.StudioError("Expected continuous tracking samples on the active path")
    if (low*1e6 < start-1 or high*1e6 > keys[active[-1]]["p"]+1
            or any(k["v"][3:] != keys[0]["v"][3:] for k in keys)):
        raise gui.StudioError("Stay within a single recorded path with a fixed lens, away from its edges")
    first = max(active[0], active[0]+math.floor((low-start/1e6)*fps)-1)
    last = min(active[-1], active[0]+math.ceil((high-start/1e6)*fps)+1)
    return Window(group, preset, seconds, radius, first, last)


def curve_origin(doc, clip):
    cid = clip["clip_id"]
    nodes = timeline.history_nodes(doc)
    speed = property_speed.filter_for(nodes, nodes[cid], "SourceRangeFilter")
    start, stop = speed["source_range"]
    if (speed.get("speed_type") != 3 or speed.get("curve_type") != clip["curve_type"]
            or [round(s/1e6, 3) for s in (start, stop)] != [clip["source_in"], clip["source_out"]]
            or speed["curve_speeds"][0].get("position", 0) != start
            or speed["curve_speeds"][-1]["position"] != stop):
        raise gui.StudioError("Show a speed graph covering the full source interval")
    return start


def locate(st, player, doc, clip, group_id, frame):
    if player.scale != 1 or player.running() or player.frame() != frame:
        raise gui.StudioError("Pause on the expected tracking frame at 100% Windows scaling")
    if clip.get("view_mode") not in ("free view", "direction lock"):
        raise gui.StudioError("Use Free View or Direction Lock for Smart Tracking")
    cid = clip["clip_id"]
    curve_origin(doc, clip)
    groups = clip["keyframe_groups"]
    paths = native.originals(doc, groups)
    native.tracking_channels(doc, clip, [group_id])
    # After Undo a seek can leave the old pose visible. Refresh both panels first.
    summary = draft.summarize(doc)
    idx = framing.video_index(summary, cid)

    def guard(selection):
        player.check()
        if (player.running() or player.frame() != frame or draft.load(player.pid)[1] != doc
                or framing.video_selection(st, summary, 1)[1] != selection):
            raise gui.StudioError(ui.STALE)

    guard([idx])
    framing.select_ids(st, player.pid, [], soundtrack=True)
    guard([])
    framing.select_ids(st, player.pid, [cid], soundtrack=True)
    guard([idx])
    status = speed_graph.change(st, player.pid, cid, "status", None, None, None)
    window = identify(clip, group_id, paths, player.fps, status["cursor"])
    ui.inspector(st, player.pid, "video")
    view.panel_point(st, "yaw", 0)
    guard([idx])
    if status["frame"] != frame:
        raise gui.StudioError(ui.STALE)
    return window


def number(text):
    """The degree sign in this small field is often recognized as a trailing zero."""
    match = re.fullmatch(r"([-+]?\d{1,3}[.,]\d)(?:[°º0oO])?", text.strip().replace("−", "-"))
    if match:
        return float(match[1].replace(",", "."))
    return None


def angle(st, image, anchor, key, low, high, *, parse=number):
    dx, dy = framing.FIELDS[key][:2]
    x, y = anchor[0]+dx, anchor[1]+dy
    votes = {}
    for z, left, h in ((4, 18, 12), (5, 18, 12), (7, 18, 12), (6, 18, 12),
                       (5, 16, 11), (4, 17, 10), (6, 16, 11), (3, 18, 12),
                       (3, 17, 10), (5, 17, 10), (5, 20, 13), (6, 20, 13)):
        lines = st.ocr((x-left, y-h, x+62, y+h), z, image=image)
        if len(lines) != 1:
            continue
        value = parse(lines[0][0])
        if value is not None and low <= value <= high:
            votes[value] = votes.get(value, 0)+1
            if len(votes) > 1:
                break
            if votes[value] == 2:
                return value
    # Windows OCR can omit a short negative value such as -4.1 degrees
    # unless the field caption is present. Count only the numeric row.
    if len(votes) <= 1:
        for z in (4, 5, 3, 6):
            words = st.ocr((x-18, y-11, x+53, y+37), z, image=image, words=True)
            row = [text for text, (l, t, r, b) in words
                   if x-18 <= l < r <= x+53 and y-11 <= t < b <= y+11]
            if len(row) != 1:
                continue
            value = parse(row[0])
            if value is not None and low <= value <= high:
                votes[value] = votes.get(value, 0)+1
                if len(votes) > 1:
                    break
                if votes[value] == 2:
                    return value
    raise gui.StudioError(f"Cannot confirm the displayed {key} against the saved path")


def read_pose(st, window, keys):
    """Use exact fixed channels and read moving angles at Studio's display precision."""
    anchor = framing.switches(st)["rocksteady"]["box"][:2]
    image = st.shot()
    values = list(keys[0]["v"])
    nearby = [view.pose(k) for k in keys[window.first:window.last+1]]
    for i, key in enumerate(view.ANGLES):
        if all(k["v"][i] == values[i] for k in keys):
            continue
        samples = [v[key] for v in nearby]
        if any(abs(a-b) >= 180 for a, b in zip(samples, samples[1:])):
            raise gui.StudioError("Cannot verify a wrapped tracking angle on this curve")
        low, high = min(samples), max(samples)
        # Allow smooth overshoot and rounding at the ends of the interval.
        margin = .051+(high-low)/4
        value = angle(st, image, anchor, key, low-margin, high+margin)
        values[i] = math.radians(value)
    return {"v": values}


def check_pose(st, window, path, sample):
    view.panel_point(st, "yaw", 0)
    if view.displayed(read_pose(st, window, path["keyframes"])) != view.displayed(sample):
        raise gui.StudioError("The tracking pose changed after refreshing the inspector")


def consistent(before, after, shifts):
    """Bound the difference between two rounded inspector angles and the raw path offset."""
    a, b = view.pose(before), view.pose(after)
    return all(abs(view.delta(a[k], b[k], k)-shifts[k]) <= (.1002 if k in view.ANGLES else .00004)
               for k in view.CHANNELS)
