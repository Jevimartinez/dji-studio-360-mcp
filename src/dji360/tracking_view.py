"""Reframe a native Smart Tracking path without replacing its recorded motion."""
from __future__ import annotations

from copy import deepcopy
import math
import time
from typing import Literal

from . import draft, framing, gui, native, player_drag, studio_ui as ui, timeline, tracking_range
from .playback import Player
from .tracking_time import Between, TrackingTime, sample_at

Setting = Literal["yaw", "pitch", "roll", "fov", "distortion", "zoom_plus", "zoom_minus",
                  "asteroid", "ultra_wide", "wide", "spherical_correction"]
CHANNELS = ("pitch", "yaw", "roll", "fov", "distortion")
ANGLES = CHANNELS[:3]


def pose(sample):
    values = sample.get("v", [])
    if (not isinstance(values, list) or len(values) != 5
            or not all(type(v) in (float, int) and math.isfinite(v) for v in values)):
        raise gui.StudioError("Expected five finite tracking channels per sample")
    return {name: math.degrees(v) if name in ANGLES else v for name, v in zip(CHANNELS, values)}


def displayed(sample):
    return {name: round(v, 2 if name == "distortion" else 1) for name, v in pose(sample).items()}


def visible_title(summary, frame, fps):
    # A title can intercept a gesture in the center of the viewer.
    return any(round(c["timeline"][0]*fps) <= frame < round(c["timeline"][1]*fps)
               for t in summary["tracks"] if t["type"] == 3 for c in t["clips"])


def layer_snapshot(doc, clip_id, group_id, channels):
    """Preserve all other nodes, including style, placement and audio metadata."""
    from . import player_zoom

    target = player_zoom.Target("tracking_group", group_id, 0)
    axes = tuple(CHANNELS.index(k) for k in channels)
    return player_zoom.snapshot(doc, clip_id, target, axes=axes)[1:]


def layers_match(before, after, channels):
    keep, mid, flag = before
    current, saved_mid, saved_flag = after
    if keep != current:
        return False
    if "fov" not in channels:
        return (mid, flag) == (saved_mid, saved_flag)
    # Studio can create clip.fovChanged on the first lens adjustment.
    return ((not mid or mid == saved_mid) and (saved_flag == flag or saved_flag == "1")
            and (mid == saved_mid or saved_flag == "1"))


def layered_path(summary, clip_id, group_id) -> Literal["tracking", "framing"] | None:
    """Classify a video target when title or additional sound rows are present."""
    if len(summary["tracks"]) <= 2 and not any(t["type"] == 3 for t in summary["tracks"]):
        return None
    clips = timeline.layer_video(summary)
    idx, = framing.selection_indices(clips, [clip_id])
    shot = clips[idx]
    groups = shot.get("keyframe_groups", [])
    if not any(g["type"] == 2 for g in groups):
        # The regular player tools verify the selected channel and any linked diamond.
        return "framing"
    if (group_id is None and shot.get("keyframes") and shot.get("speed") == 1
            and shot.get("speed_type") != 3 and all(g["type"] == 2 for g in groups)):
        # The caller still has to verify the gap and the key at the exact playhead frame.
        return "tracking"
    if (not group_id or shot.get("speed_type") == 3 or not all(g["type"] == 2 for g in groups)
            or sum(g["id"] == group_id for g in groups) != 1):
        raise gui.StudioError("Use a constant-speed Smart Tracking group with these layers")
    return "tracking"


def target(before, nodes, clip_id, group_id, frame, fps, *, clock=None, interpolate=False):
    idx, clip = native.tracking_target(before, frame, fps, clip_id, frame, False, direction_lock=True, titles=True)
    groups = clip.get("keyframe_groups", [])

    def bounds(group):
        return clock.bounds(group) if clock else tracking_range.bounds(clip, group, fps)

    hits = [g for g in groups if bounds(g)[0] <= frame < bounds(g)[1]]
    if (not clip_id or not group_id or clip.get("speed_type") == 3
            or (clock is None and clip.get("speed") != 1) or any(g["type"] != 2 for g in groups)
            or len(groups) != len(nodes) or {g["id"] for g in groups} != nodes.keys()
            or len(hits) != 1 or hits[0]["id"] != group_id):
        raise gui.StudioError("Confirm the exact group at this frame on a supported tracked shot")
    # Split and Trim keep off-screen keys. The edit guard compares all of them at full precision.
    tracking_range.manual_frames(clip, fps, allow_hidden=True)
    group, = hits
    node = nodes[group_id]
    samples = node.get("keyframes", [])
    if (node.get("id") != group_id or len(samples) != group["samples"]
            or any(type(k.get("p")) is not int for k in samples)):
        raise gui.StudioError("Cannot verify recorded tracking samples")
    for key in samples:
        pose(key)
    start, stop = tracking_range.bounds(clip, group, fps)
    left = round(clip["timeline"][0]*fps)
    low, high = (round(group[name]*1e6) for name in ("source_in", "source_out"))
    high = draft.tracking_sample_stop(samples, low, high, fps)
    positions = [left+round((k["p"]/1e6-clip["source_in"])*fps)
                 for k in samples if low <= k["p"] < high]
    if (len(positions) < 2 or len(positions) != stop-start or len(positions) != group["active_samples"]
            or any(t != start+i for i, t in enumerate(positions))):
        raise gui.StudioError("Expected one saved sample per active tracking frame")
    if clock and interpolate:
        between = clock.between(frame, group, samples)
        if between is not None:
            return idx, clip, group, between
    source_frame = clock.source_frame(frame, group) if clock else frame
    matches = [i for i, k in enumerate(samples)
               if low <= k["p"] < high and left+round((k["p"]/1e6-clip["source_in"])*fps) == source_frame]
    if len(matches) != 1:
        raise gui.StudioError("Cannot identify the exact sample under the playhead")
    if clock:
        clock.verify_sample(frame, samples[matches[0]])
    return idx, clip, group, matches[0]


def delta(a, b, channel):
    change = b-a
    if channel in ("yaw", "roll"):
        change = (change+180) % 360-180
    return change


def uniform(old, new, channels):
    """Reject altered sample times, edits outside the requested axes and nonuniform shifts."""
    before, after = old["keyframes"], new["keyframes"]
    if not before or len(before) != len(after) or dict(new, keyframes=before) != old:
        return None
    shifts = None
    for a, b in zip(before, after):
        if dict(b, v=a["v"]) != a:
            return None
        first, last = pose(a), pose(b)
        changes = {name: delta(first[name], last[name], name) for name in CHANNELS}
        if shifts is None:
            shifts = changes
        for name, change in changes.items():
            tolerance = .0002 if name in ANGLES else .00001
            if abs(change-(shifts[name] if name in channels else 0)) > tolerance:
                return None
    return shifts if any(abs(shifts[k]) > .0002 for k in channels) else None


def verified(before, after, idx, group_id, old, new, channels):
    if old.keys() != new.keys() or any(old[k] != new[k] for k in old if k != group_id):
        return None
    expected = deepcopy(before)
    tracked = timeline.tracks(expected)[0][idx]
    rows = timeline.tracks(after)
    if not rows or idx >= len(rows[0]):
        return None
    actual = rows[0][idx].get("keyframe_groups", [])
    groups = tracked["keyframe_groups"]
    if len(actual) != len(groups):
        return None
    for group, current in zip(groups, actual):
        if group["id"] == group_id:
            for endpoint in ("first", "last", "active_first", "active_last"):
                if endpoint in group and endpoint in current:
                    old_pose, new_pose = group[endpoint], current[endpoint]
                    if not old_pose or not new_pose:
                        if old_pose != new_pose:
                            return None
                        continue
                    for channel in CHANNELS:
                        if channel in new_pose:
                            old_pose[channel] = new_pose[channel]
    if expected != after:
        return None
    return uniform(old[group_id], new[group_id], channels)


def direction(changes, dx, dy):
    # The player can consume the first couple of pixels as a click.
    return all(distance*changes[key] > 0 for key, distance in (("yaw", dx), ("pitch", dy))
               if abs(distance) >= 4)


def field_plan(sample, setting, value):
    view = displayed(sample)
    if setting is None:
        if value is not None:
            raise ValueError("Provide a setting with value")
        return None, ()
    if setting in ("zoom_plus", "zoom_minus"):
        if value is not None:
            raise ValueError("Omit value for a zoom button")
        return None, ("fov", "distortion")
    if setting in framing.PRESETS:
        if value is not None:
            raise ValueError("Omit value for a lens preset")
        return None, ("pitch", "fov", "distortion")
    if setting not in CHANNELS:
        raise ValueError("Choose a supported tracking field")
    return framing.delta(setting, value, view[setting]), (setting,)


def panel_point(st, setting, steps, *, tracked=True):
    x, y, _, _ = framing.switches(st)["rocksteady"]["box"]
    left, label = (42, "remove smart") if tracked else (66, "smart")
    if not native._find(st, (x+left, y+392, x+269, y+429), label):
        raise gui.StudioError("Cannot verify Smart Tracking in the Video inspector")
    if not any(t.lower() == "zoom" for t, _ in st.ocr((x, y+183, x+95, y+216), 3)):
        raise gui.StudioError("Cannot identify the zoom and framing controls")
    if setting in ("zoom_plus", "zoom_minus"):
        return (x+(244 if setting == "zoom_plus" else 178), y+201), None
    if setting in framing.PRESETS:
        return (x+framing.PRESETS[setting][0], y+135), None
    dx, dy = framing.FIELDS[setting][:2]
    point = x+dx, y+dy
    end = ui.check_point((point[0]+steps, point[1]), st.shot().size)
    return point, end


def pose_matches(sample, goal):
    current = pose(sample)
    return (isinstance(goal, dict) and current.keys() == goal.keys()
            and all(abs(delta(current[k], value, k)) < .0002 for k, value in goal.items()))


def preset_matches(sample, setting):
    values = pose(sample)
    return all(math.isclose(values[name], goal, abs_tol=.0001)
               for name, goal in zip(("pitch", "fov", "distortion"), framing.PRESETS[setting][1:]))


def select_preset(st, point, guard, saved_change):
    # A click can be missed while the inspector refreshes. Stop as soon as the
    # target icon turns red, even when the draft write has yet to complete.
    x, y = point
    for attempt in range(4):
        if attempt:
            guard()
        st._send(st.hwnd, *point, hover=.04)
        time.sleep(.8)
        icon = st.shot().crop((x-14, y-14, x+14, y+14)).convert("RGB")
        if saved_change() or sum(n for n, (r, g, _) in icon.getcolors(784) if r > 170 and g < 100) > 5:
            break


def scrub(st, point, end, setting, current):
    # A two-pixel move can be treated as a click. Engage the scrubber first,
    # then finish at the intended value within the same mouse gesture.
    if abs(end[0]-point[0]) >= 8:
        ui._drag(st, st.hwnd, point, end)
        return
    _, _, low, high, unit = framing.FIELDS[setting]
    step = 8 if end[0] > point[0] else -8
    if not low <= current+step*unit <= high:
        step = -step
    far = ui.check_point((point[0]+step, point[1]), st.shot().size)

    def settle(_):
        time.sleep(.15)
        yield end[0]
        time.sleep(.3)

    ui._drag(st, st.hwnd, point, far, refine_x=settle)


def change(st, pid, clip_id, group_id, expected_frame, setting=None, value=None, preview=False, drag=None,
           *, expected_state=None, expected_doc=None, via="control"):
    if via not in ("control", "input") or via == "input" and (drag is not None or setting not in CHANNELS):
        raise ValueError("Use input only for a numeric tracking field")
    player = Player(st, pid)
    fps = player.fps
    if player.running() or player.frame() != expected_frame or player.scale != 1:
        raise gui.StudioError("Pause on the expected tracking frame at 100% Windows scaling")
    doc = draft.load(pid)[1]
    if expected_doc is not None and doc != expected_doc:
        raise gui.StudioError(ui.STALE)
    before = draft.summarize(doc)
    _, shot = native.tracking_target(before, expected_frame, fps, clip_id, expected_frame, False, direction_lock=True, titles=True)
    groups = shot.get("keyframe_groups", [])
    from . import tracking_cut

    protected = native.paths_on_track(before)
    old = native.originals(doc, protected)
    if expected_state is not None and (before, old, st.player()[0]) != expected_state:
        raise gui.StudioError(ui.STALE)
    local = native.originals(doc, groups)
    window = None
    if shot.get("speed_type") == 3:
        from . import tracking_curve

        if expected_state is not None:
            raise gui.StudioError("Join corrections need two exact source samples")
        if any(t["type"] == 3 for t in before["tracks"]):
            raise gui.StudioError("Use a constant-speed shot for tracking with title layers")
        window = tracking_curve.locate(st, player, doc, shot, group_id, expected_frame)
        idx, clip, group = framing.video_index(before, clip_id), shot, window.group
        sample = tracking_curve.read_pose(st, window, old[group_id]["keyframes"])
        if draft.load(pid)[1] != doc or player.frame() != expected_frame or player.running():
            raise gui.StudioError(ui.STALE)
    else:
        clock = TrackingTime(doc, shot, fps)
        idx, clip, group, index = target(before, local, clip_id, group_id, expected_frame, fps, clock=clock, interpolate=True)
        start, stop = clock.bounds(group)
        span = max(clock.left, start), min(clock.end, stop)
        sample = sample_at(old[group_id]["keyframes"], index)

    def joins(current, paths):
        if window:
            return []
        return native.tracking_joins(current, fps) if clock.rate == 1 else clock.joins(paths)

    locked = native.locked_channels(doc, clip)
    retained = native.locked_channels(doc, clip, group_id)
    manual = tracking_range.manual_keys(doc, clip)
    entry = None
    if via == "input":
        from .tracking_input import CurveEntry, Entry

        if window:
            entry = CurveEntry(doc, before, clip_id, expected_frame, window, sample, setting, value)
        else:
            entry = Entry(doc, before, clip_id, group_id, expected_frame, fps, setting, value)
        steps, channels = entry.steps, (setting,)
    else:
        steps, channels = field_plan(sample, setting, value)
    result = {"clip_id": clip_id, "group_id": group_id, "frame": expected_frame,
              "setting": setting, "view": displayed(sample), "joins": joins(clip, old),
              "cut_joins": tracking_cut.joins(before, idx, old, fps),
              "recorded_samples": group["samples"], "active_samples": group["active_samples"]}
    if window:
        result.update(window.details())
    else:
        result.update(range=(start, stop), visible_range=span, visible_samples=span[1]-span[0])
    if not window and clock.rate != 1:
        if isinstance(index, Between):
            result.update(sample_index=None, sample_indices=[index.left, index.left+1],
                          fraction=index.fraction, interpolation="smooth" if index.ease == 3 else "linear")
        else:
            result["sample_index"] = index
        keys = old[group_id]["keyframes"]
        low, high = (round(group[k]*1e6) for k in ("source_in", "source_out"))
        stop_us = draft.tracking_sample_stop(keys, low, high, fps)
        result.update(speed=float(clock.rate), source_time_us=sample["p"],
                      visible_frames=span[1]-span[0],
                      visible_samples=sum(max(clock.origin, low) <= k["p"] < min(clock.stop, stop_us)
                                          for k in keys))
    if entry:
        result.update(entry.details())
        if not preview and not entry.goals:
            return {**result, "status": "unchanged"}
    if drag is None:
        if setting is None or preview:
            return {**result, "status": "preview" if preview else "verified", "value": value}
        if not entry and (steps == 0 or setting in framing.PRESETS and preset_matches(sample, setting)):
            return {**result, "status": "unchanged"}
    else:
        if visible_title(before, expected_frame, fps):
            raise gui.StudioError("Use the inspector while a title is visible")
        dx, dy = drag
        channels = ("yaw", "pitch")
        result.update(mode="reframe", dx=dx, dy=dy)
        if max(abs(dx), abs(dy)) < 4:
            raise ValueError("Move at least four pixels to engage the Studio player drag")
        player_drag.points(st.rel(st.by_id("playerOverlay")), st.player()[0], dx, dy)

    if window:
        keep = window.protected(doc, clip_id, channels)

    layered = any(t["type"] == 3 for t in before["tracks"])
    originals = layer_snapshot(doc, clip_id, group_id, channels) if layered else None

    def guard(selected=True):
        player.check()
        saved = draft.load(pid)[1]
        if (player.running() or player.frame() != expected_frame or draft.summarize(saved) != before
                or ((window or layered or expected_doc is not None) and saved != doc)
                or native.originals(saved, protected) != old or tracking_range.manual_keys(saved, clip) != manual
                or native.locked_channels(saved, clip) != locked
                or selected and expected_state is not None and st.player()[0] != expected_state[2]
                or selected and framing.layer_selection(st, player, before)[1] != [idx]):
            raise gui.StudioError(ui.STALE)

    # After Undo, Studio can display the previous pose even after a seek.
    # Clearing and reselecting the shot refreshes the inspector at the requested frame.
    guard()
    timeline.select_layer(st, player, before, [])
    guard(False)
    timeline.select_layer(st, player, before, [clip_id])
    ui.inspector(st, pid, "video")
    guard()
    if window:
        tracking_curve.check_pose(st, window, old[group_id], sample)
        guard()
    backup = str(draft.backup(pid))
    if drag is None:
        point, end = panel_point(st, setting, steps)
        guard()
        if panel_point(st, setting, steps) != (point, end):
            raise gui.StudioError(ui.STALE)
        if entry:
            entry.apply(st, player, point, backup, expected_box=expected_state[2] if expected_state else None)
        elif setting in framing.PRESETS:
            select_preset(st, point, guard, lambda: native.originals(draft.load(pid)[1], protected) != old)
        elif end is None:
            st._send(st.hwnd, *point, hover=.03)
        else:
            scrub(st, point, end, setting, result["view"][setting])
    else:
        player_drag.reframe(st, player, guard, dx, dy)

    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.45)
        try:
            saved = draft.load(pid)[1]
            after = draft.summarize(saved)
            new = native.originals(saved, protected)
        except (OSError, ValueError):
            continue
        # The final field drag can reach the inspector while the draft still
        # contains the verified intermediate entry. Wait for the second save.
        if window and entry and saved == entry.intermediate:
            continue
        if before == after and new == old:
            continue
        if layered and not layers_match(originals, layer_snapshot(saved, clip_id, group_id, channels), channels):
            break
        changes = verified(before, after, idx, group_id, old, new, channels)
        if (not changes or tracking_range.manual_keys(saved, clip) != manual
                or native.locked_channels(saved, clip, group_id) != retained
                or (drag is not None and not direction(changes, *drag))):
            break
        if window:
            try:
                if not window.unchanged(keep, saved, clip_id, channels):
                    break
                key = tracking_curve.read_pose(st, window, new[group_id]["keyframes"])
            except gui.StudioError:
                break
            if (not tracking_curve.consistent(sample, key, changes)
                    or draft.load(pid)[1] != saved):
                break
        else:
            key = sample_at(new[group_id]["keyframes"], index)
        view = displayed(key)
        if entry:
            if len(entry.goals) == 2 and abs(pose(key)[setting]-entry.goals[0]) < .00004:
                continue
            if not entry.check_saved(saved, sample=key):
                break
        if setting in framing.PRESETS and not preset_matches(key, setting):
            break
        if setting in CHANNELS and not math.isclose(view[setting], value, abs_tol=.0001):
            break
        if setting in ("zoom_plus", "zoom_minus") and changes["fov"]*(1 if setting == "zoom_plus" else -1) <= 0:
            break
        player.check()
        if player.running() or player.frame() != expected_frame:
            break
        updated = timeline.tracks(after)[0][idx]
        if expected_state is not None:
            result["sample_delta"] = {k: delta(pose(sample)[k], pose(key)[k], k) for k in channels}
        return {**result, "status": "verified", "previous_view": result["view"], "view": view,
                "delta": {k: round(changes[k], 5) for k in channels},
                "joins": joins(updated, new), "cut_joins": tracking_cut.joins(after, idx, new, fps),
                "backup": backup}
    raise gui.StudioError(f"Unconfirmed tracking adjustment. Read the saved path before retrying. Backup: {backup}")
