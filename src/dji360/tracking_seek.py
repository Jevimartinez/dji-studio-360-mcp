"""Navigate Studio's timeline or Speed graph using a recorded Smart Tracking sample."""
from __future__ import annotations

from . import draft, framing, gui, native, speed_graph, studio_ui as ui, timeline, tracking_curve, tracking_view
from .playback import Player
from .tracking_time import TrackingTime


def sample_time(clip, paths, gid, index, fps=None):
    matches = [g for g in clip.get("keyframe_groups", ()) if g["id"] == gid and g["type"] == 2]
    if len(matches) != 1 or gid not in paths:
        raise gui.StudioError("Choose a Smart Tracking group on the selected OSV")
    group, = matches
    keys = paths[gid]["keyframes"]
    if type(index) is not int or not 0 <= index < len(keys):
        raise ValueError("Choose a zero-based sample_index within the full recorded path")
    t = keys[index].get("p")
    low, high = (round(group[k]*1e6) for k in ("source_in", "source_out"))
    if type(t) is not int or not low <= t < draft.tracking_sample_stop(keys, low, high, fps):
        raise gui.StudioError("Choose an active tracking sample inside the path handles")
    return t


def constant_frame(doc, summary, clip, paths, gid, index, fps):
    """Invert the rate and check the forward mapping before moving the playhead."""
    clock = TrackingTime(doc, clip, fps)
    t = sample_time(clip, paths, gid, index, fps)
    start = round(clip["source_in"]*1e6) if clock.rate == 1 else clock.origin
    offset = round((t-start)*fps/1e6)
    if offset % clock.rate.numerator:
        raise gui.StudioError("This sample falls between timeline frames at the current speed")
    frame = clock.left+int(offset/clock.rate)
    if not clock.left <= frame < clock.end:
        raise gui.StudioError("The sample is outside the visible clip")
    found = tracking_view.target(summary, paths, clip["clip_id"], gid, frame, fps, clock=clock)[3]
    if found != index:
        raise gui.StudioError("Cannot confirm this sample at the requested speed")
    return frame


def check_cursor(seconds, index, info):
    cursor = info.get("source_cursor")
    if cursor:
        first, last = cursor["sample_window"]
        if first <= index <= last and abs(cursor["seconds"]-seconds) <= cursor["margin_seconds"]+.000001:
            return
    raise gui.StudioError("The refreshed Speed cursor missed the requested tracking sample. Check the playhead.")


def seek(st, pid, clip_id, group_id, sample_index, expected_frame):
    player = Player(st, pid)
    fps = player.fps
    doc = draft.load(pid)[1]
    summary = draft.summarize(doc)
    clips = timeline.layer_video(summary)
    idx, = framing.selection_indices(clips, [clip_id])
    clip = clips[idx]
    if (player.scale != 1 or type(expected_frame) is not int or clip.get("type") != "PanoramaVideo"
            or clip.get("view_mode") not in ("free view", "direction lock")):
        raise gui.StudioError("Select a Free View or Direction Lock OSV at 100% Windows scaling")
    paths = native.originals(doc, clip.get("keyframe_groups", []))
    t = sample_time(clip, paths, group_id, sample_index, fps)
    native.tracking_channels(doc, clip, [group_id])

    def guard(frame):
        player.check()
        if (player.running() or player.frame() != frame or draft.load(pid)[1] != doc
                or framing.layer_selection(st, player, summary)[1] != [idx]):
            raise gui.StudioError(ui.STALE)

    guard(expected_frame)
    curve = clip.get("speed_type") == 3
    if curve:
        if any(t["type"] == 3 for t in summary["tracks"]):
            raise gui.StudioError("Use a constant-speed shot for tracking with title layers")
        seconds = (t-tracking_curve.curve_origin(doc, clip))/1e6
        # Reject samples near a join before clicking. Re-identify the actual
        # cursor after navigation and again after refreshing the inspector.
        duration = clip["curve_speeds"][-1]["t"]
        planned = dict(source_seconds=seconds, pixel_tolerance_seconds=duration/256)
        tracking_curve.identify(clip, group_id, paths, fps, planned)
        guard(expected_frame)
        actual = speed_graph.change(st, pid, clip_id, "seek", None, seconds, None,
                                    before_seek=lambda: guard(expected_frame))
        frame = actual["frame"]
        if actual["previous_frame"] != expected_frame or actual["at_clip_end"]:
            raise gui.StudioError("The playhead changed or reached the clip end during the graph seek")
        window = tracking_curve.identify(clip, group_id, paths, fps, actual["cursor"])
        check_cursor(seconds, sample_index, window.details())
    else:
        frame = constant_frame(doc, summary, clip, paths, group_id, sample_index, fps)
        guard(expected_frame)
        player.move(frame)
    guard(frame)
    result = tracking_view.change(st, pid, clip_id, group_id, frame)
    guard(frame)
    if curve:
        check_cursor(seconds, sample_index, result)
    else:
        if (result.get("sample_index", sample_index) != sample_index
                or result.get("source_time_us", t) != t):
            raise gui.StudioError("The tracking pose does not match the requested sample")
        result.update(sample_index=sample_index, source_time_us=t)
    return dict(result, previous_frame=expected_frame, requested_sample_index=sample_index,
                requested_source_time_us=t, exact_sample=not curve)
