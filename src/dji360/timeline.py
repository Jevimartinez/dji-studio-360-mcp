"""Native Studio timeline toolbar with saved-draft verification."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import draft, filter_cut, gui, studio_ui as ui
from .playback import Player

MarkerScope = Literal["timeline", "clip"]
Edit = Literal["undo", "redo", "split", "trim_left", "trim_right", "add_marker", "remove_marker",
               "add_keyframe", "remove_keyframe"]
BUTTONS = {"undo": 0, "redo": 1, "split": 2, "trim_left": 3, "trim_right": 4,
           "add_marker": 5, "remove_marker": 5, "add_keyframe": 6, "remove_keyframe": 6}


def button(items, command):
    row = sorted((i for i, c in items if i["role"] == "Button" and c.ClassName.startswith("TrackToolsButton_")),
                 key=lambda i: i["box"][0])
    if (len(row) != 6 or row[4].get("id") != "trackToolsBar.trackDockCutToRight"
            or row[5].get("id") != "trackToolsBar.markPointButton"):
        raise gui.StudioError("Unexpected Studio toolbar layout")
    points = [ui.center(i["box"]) for i in row]
    x, y = points[0]
    gap = points[1][0] - x
    if gap < 28 or any(abs(a-x-idx*gap) > 2 or abs(b-y) > 1 for idx, (a, b) in enumerate(points)):
        raise gui.StudioError("Unexpected Studio toolbar spacing")
    idx = BUTTONS[command]
    if idx < len(row):
        if not row[idx]["enabled"]:
            raise gui.StudioError("Toolbar command disabled")
        return points[idx]
    # The diamond immediately after the marker is absent from Qt accessibility.
    return points[-1][0] + gap, y


def layer_rows(summary, kind):
    """Project saved tracks onto one side of the video without changing their identities.

    Studio appends tracks in creation order. Text stacks upwards, sound downwards.
    Keep the complete summary for all comparisons and persisted edits.
    """
    rows = summary["tracks"]
    if kind not in (2, 3):
        raise ValueError("Choose audio or text rows")
    opposite = 3 if kind == 2 else 2
    if not any(t["type"] == opposite for t in rows):
        return rows
    if (not rows or rows[0]["type"] != 1 or not rows[0]["clips"]
            or any(t["type"] not in (2, 3) or not t["clips"] for t in rows[1:])):
        raise gui.StudioError("Use one video track with independent audio and native title layers")
    ids = [c.get("clip_id") for t in rows for c in t["clips"]]
    if not all(ids) or len(set(ids)) != len(ids):
        raise gui.StudioError("Cannot identify unique clips across the timeline")
    for t in rows[1:]:
        for c in t["clips"]:
            if (t["type"] == 3 and c.get("type") != "TextClip"
                    or t["type"] == 2 and (c.get("type") != "AudioClip" or not c.get("audio")
                                            or c["audio"].get("extracted") is not False)):
                raise gui.StudioError("Expected native titles and independent local audio")
    return [rows[0], *(t for t in rows[1:] if t["type"] == kind)]


def tracks(summary):
    return [t["clips"] for t in summary["tracks"] if t["clips"]]


def clip_at(summary, frame, fps):
    rows = tracks(summary)
    if len(rows) == 1:
        for i, clip in enumerate(rows[0]):
            left, right = (round(t*fps) for t in clip["timeline"])
            if left <= frame < right and clip["type"] in ("PanoramaVideo", "VideoClip"):
                return i, clip, left, right
    raise gui.StudioError("Use one populated video track with the playhead inside the target clip")


def marks(summary, fps):
    if any(m["seconds"] is None for m in summary["markers"]):
        raise gui.StudioError("Cannot map markers attached to a speed curve")
    return {round(m["seconds"]*fps) for m in summary["markers"]}


def marker_video(summary):
    from . import framing

    return framing.video_layer(dict(summary, tracks=layer_rows(summary, 2)), layers=True)


def select_layer(st, player, before, ids):
    if any(t["type"] == 3 for t in before["tracks"]):
        from . import title_range

        return title_range.select(st, player, before, ids)
    from . import framing

    return framing.select_ids(st, player.pid, ids, soundtrack=True)


def marker_plan(summary, command, scope, clip_id, frame, fps):
    """Choose one owner for Studio's selection-sensitive marker button."""

    if scope not in ("clip", "timeline") or (scope == "clip") != (clip_id is not None):
        raise ValueError("Provide clip_id for a clip marker and omit it for a timeline marker")
    clips = marker_video(summary)
    if clip_id is not None:
        candidates = [c for row in tracks(summary) for c in row if c["clip_id"] == clip_id]
        if not clip_id or len(candidates) != 1:
            raise ValueError("Confirm a unique clip ID")
        clip, = candidates
        if clip["type"] == "TextClip":
            raise ValueError("Studio adds a timeline marker for text. Use marker_scope='timeline' without clip_id")
        start, stop = (round(t*fps) for t in clip["timeline"])
        if (not start <= frame < stop or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1):
            raise ValueError("Place the playhead inside the named normal-speed clip")
    elif not 0 <= frame < max(round(c["timeline"][1]*fps) for c in clips):
        raise ValueError("Place the playhead within the video timeline")
    validate(command, summary, frame, fps)
    if command == "remove_marker":
        hit, = [m for m in summary["markers"] if round(m["seconds"]*fps) == frame]
        if hit["scope"] != scope or hit.get("clip_id") != clip_id:
            raise ValueError("The marker at this frame belongs to a different target")
    return [clip_id] if clip_id else []


def marker_verified(cmd, old, new, frame, fps, scope=None, clip_id=None):
    """Require a single marker delta and preserve every other marker and track."""
    small, large = (old, new) if cmd == "add_marker" else (new, old)
    if frame in marks(small, fps) or frame not in marks(large, fps):
        return False
    hits = [m for m in large["markers"] if round(m["seconds"]*fps) == frame]
    if len(hits) != 1:
        return False
    if scope and (hits[0].get("scope") != scope or hits[0].get("clip_id") != clip_id):
        return False
    return small == dict(large, markers=[m for m in large["markers"] if m is not hits[0]])


def key_positions(clip, fps):
    return sorted(round(k["t"]*fps) for k in clip["keyframes"])


def validate(cmd, summary, frame, fps):
    if cmd not in BUTTONS:
        raise ValueError("Unknown timeline command")
    if cmd in ("undo", "redo"):
        return
    if cmd.endswith("_marker"):
        present = frame in marks(summary, fps)
        if present and sum(round(m["seconds"]*fps) == frame for m in summary["markers"]) > 1:
            raise ValueError("Overlapping markers at this frame")
        if present != (cmd == "remove_marker"):
            raise ValueError("Marker state does not match the requested change")
        return
    _, clip, left, _ = clip_at(summary, frame, fps)
    if cmd.endswith("_keyframe"):
        if (clip.get("view_mode") not in ("free view", "direction lock") or clip.get("keyframe_groups")
                or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1):
            raise gui.StudioError("Select an untracked normal-speed Free View or Direction Lock clip")
        if (frame-left in key_positions(clip, fps)) != (cmd == "remove_keyframe"):
            raise ValueError("Keyframe state does not match the requested change")
    elif frame == left:
        raise ValueError("Move the playhead away from the clip boundary")


def ranges(clips, fps):
    return [tuple(round(t*fps) for t in clip["timeline"]) for clip in clips]


def confirmed(cmd, old, new, frame, fps):
    if cmd in ("undo", "redo"):
        return old != new
    if cmd.endswith("_marker"):
        return marker_verified(cmd, old, new, frame, fps)
    idx, clip, left, right = clip_at(old, frame, fps)
    rows = tracks(new)
    if len(rows) != 1:
        return False
    expected = ranges(tracks(old)[0], fps)
    actual = ranges(rows[0], fps)
    if cmd.endswith("_keyframe"):
        if actual != expected or clip["clip_id"] != rows[0][idx]["clip_id"]:
            return False
        keys = key_positions(clip, fps)
        if cmd == "add_keyframe":
            keys.append(frame-left)
        else:
            keys.remove(frame-left)
        return sorted(keys) == key_positions(rows[0][idx], fps)
    if cmd == "split":
        expected[idx:idx+1] = [(left, frame), (frame, right)]
        return expected == actual
    # Studio can trim in place or ripple the following clips with the main track magnet.
    delta = frame-left if cmd == "trim_left" else right-frame
    for ripple in (True, False):
        result = expected.copy()
        result[idx] = (left, right-delta) if ripple or cmd == "trim_right" else (frame, right)
        if ripple:
            result[idx+1:] = [(a-delta, b-delta) for a, b in result[idx+1:]]
        if result == actual:
            return True
    return False


def video_plan(before, command, clip_id, frame, fps, magnet):
    """Predict the native edit of one named video clip, including any main-track ripple."""
    if not clip_id or command not in ("split", "trim_left", "trim_right") or type(frame) is not int:
        raise ValueError("Provide a video clip ID and an integer split or trim frame")
    rows = before["tracks"]
    if not rows or before["markers"]:
        raise ValueError("Use a video track without markers")
    video = audio_track(before, rows[0]["id"], layers=True)
    if any(c.get("audio", {}).get("extracted", True) for t in rows[1:] for c in t["clips"]):
        raise ValueError("Use an independent soundtrack, not extracted audio")
    clips = video["clips"]
    ids = [c["clip_id"] for t in rows for c in t["clips"]]
    if len(set(ids)) != len(ids) or not all(ids):
        raise gui.StudioError("Expected unique clip IDs")
    i, clip, start, end = clip_at({"tracks": [video]}, frame, fps)
    if clip["clip_id"] != clip_id or frame == start:
        raise ValueError("Place the playhead strictly inside the requested video clip")
    groups = clip.get("keyframe_groups")
    camera = clip["type"] == "PanoramaVideo" and clip.get("view_mode") == "camera view"
    panoramic = clip["type"] == "PanoramaVideo" and clip.get("view_mode") in ("free view", "direction lock")
    if clip.get("keyframes"):
        frames = [round(k["t"]*fps) for k in clip["keyframes"]]
        if (not panoramic or frames != sorted(set(frames))
                or any(not {"t", "yaw", "pitch", "roll", "fov", "distortion", "ease"} <= k.keys()
                       for k in clip["keyframes"])):
            raise ValueError("Check manual key poses and frame times on the selected OSV")
    if (clip.get("speed") != 1 or clip.get("speed_type") not in (0, 1)
            or (groups and (not (panoramic or camera) or any(g.get("type") != (3 if camera else 2) for g in groups)))
            or (clip.get("dashboard") and not ((panoramic or camera) and clip["dashboard"].get("linked")))
            or clip.get("transition_out")
            or i and clips[i-1].get("transition_out")
            or any(clip.get("audio", {}).get(k) for k in ("separated", "fade_in", "fade_out"))):
        raise ValueError("Use a normal-speed shot without fades, transitions or camera templates.")
    filter_cut.linked(clip)
    if not clip.get("file") or not clip["source_in"] < clip["source_out"]:
        raise ValueError("Cannot verify the video source interval")
    expected = deepcopy(before)
    result = expected["tracks"][0]["clips"]
    shot = result[i]
    cut = round(frame/fps, 3)
    source = round(shot["source_in"]+(frame-start)/fps, 3)
    if not shot["source_in"] < source < shot["source_out"]:
        raise ValueError("Cut inside the source interval")
    if command == "split":
        right = deepcopy(shot)
        right.update(clip_id=None, source_in=source)
        right["timeline"][0] = cut
        shot["source_out"] = source
        shot["timeline"][1] = cut
        result.insert(i+1, right)
    else:
        if command == "trim_left":
            shot["source_in"] = source
            shot["timeline"][0] = cut
        else:
            shot["source_out"] = source
            shot["timeline"][1] = cut
        if magnet:
            delta = frame-start if command == "trim_left" else end-frame
            first_shifted = i if command == "trim_left" else i+1
            for later in result[first_shifted:]:
                later["timeline"] = [round((round(t*fps)-delta)/fps, 3) for t in later["timeline"]]
    if command in ("split", "trim_left"):
        # Studio keeps source timestamps, including keys now hidden before the new in-point.
        changed = result[i+1] if command == "split" else shot
        shift = (frame-start)/fps
        for key in changed.get("keyframes", []):
            key["t"] = round(key["t"]-shift, 3)
        for group in changed.get("keyframe_groups", []):
            for key in group.get("keyframes", []):
                key["t"] = round(key["t"]-shift, 3)
            for name in ("first", "last", "active_first", "active_last"):
                if group.get(name):
                    group[name]["t"] = round(group[name]["t"]-shift, 3)
    return expected, i


def video_verified(expected, after, fps):
    """Only permit Studio's new split ID and millisecond rounding on the video row."""
    if (not after["tracks"] or len(after["tracks"][0]["clips"]) != len(expected["tracks"][0]["clips"])):
        return False
    actual = deepcopy(after)
    ids = [c.get("clip_id") for track in actual["tracks"] for c in track["clips"]]
    if not all(ids) or len(set(ids)) != len(ids):
        return False
    for want, got in zip(expected["tracks"][0]["clips"], actual["tracks"][0]["clips"]):
        if want["clip_id"] is None:
            got["clip_id"] = None
        for key in ("timeline", "source_in", "source_out"):
            if key not in got:
                return False
            a, b = (got[key], want[key]) if key == "timeline" else ([got[key]], [want[key]])
            if len(a) != len(b) or any(abs(x-y) > .00101 or round(x*fps) != round(y*fps) for x, y in zip(a, b)):
                return False
            got[key] = want[key]
    return actual == expected


def key_plan(before, command, clip_id, frame, fps):
    """Plan a manual framing diamond on one selected OSV, even above an audio track."""
    from . import framing

    clips = framing.video_layer(before)
    picture = {"tracks": [{"clips": clips}]}
    if command not in ("add_keyframe", "remove_keyframe") or type(frame) is not int:
        raise ValueError("Choose a keyframe command and an integer frame")
    validate(command, picture, frame, fps)
    i, clip, start, _ = clip_at(picture, frame, fps)
    if (clip["type"] != "PanoramaVideo" or not clip_id or clip["clip_id"] != clip_id
            or sum(c["clip_id"] == clip_id for c in clips) != 1):
        raise ValueError("Confirm the Free View or Direction Lock OSV clip under the playhead")
    positions = [start+f for f in key_positions(clip, fps)]
    if len(set(positions)) != len(positions):
        raise gui.StudioError("Ambiguous framing keys at the same frame")
    if command == "add_keyframe":
        positions.append(frame)
    else:
        positions.remove(frame)
    return i, sorted(positions)


def keys_verified(before, after, index, positions, fps):
    """Preserve existing poses, the soundtrack and all neighboring clips."""
    rows = tracks(after)
    if not rows or len(rows[0]) <= index:
        return False
    expected = deepcopy(before)
    clip = tracks(expected)[0][index]
    actual = rows[0][index]
    start = round(clip["timeline"][0]*fps)
    if "keyframes" not in actual or [start+f for f in key_positions(actual, fps)] != positions:
        return False
    keep = [k for k in clip["keyframes"] if start+round(k["t"]*fps) in positions]
    if any(k not in actual["keyframes"] for k in keep):
        return False
    clip["keyframes"] = actual["keyframes"]
    if positions:
        clip.pop("static_view", None)
    elif actual.get("static_view"):
        clip["static_view"] = actual["static_view"]
    return expected == after


def movement_history(before, after):
    """Recognize Studio's separate history entry for an unlinked movement asset and metadata."""
    return asset_history(before, after, movement_only=True)


def history_nodes(doc):
    rows = doc.get("data", {}).get("nodes", [])
    result = {n.get("id"): n for n in rows}
    return result if len(result) == len(rows) and all(result) else {}


def gesture_history(before, after):
    """Recognize a separate globe-mode Undo or Redo without accepting other edits."""
    a, b = history_nodes(before), history_nodes(after)
    if not a or a.keys() != b.keys():
        return None
    settings = [k for k in a if a[k].get("__type__") == "DraftSettings"]
    if len(settings) != 1 or any(a[k] != b[k] for k in a if k != settings[0]):
        return None
    old, new = (dict(nodes[settings[0]]) for nodes in (a, b))
    first, last = (item.pop("panorama_gesture_mode", 0) for item in (old, new))
    if old != new or type(first) is not int or type(last) is not int or {first, last} != {0, 1}:
        return None
    modes = ("reframe", "translate")
    return {"history_change": "player_drag_mode", "track_changed": False,
            "previous_mode": modes[first], "mode": modes[last]}


def asset_history(before, after, *, movement_only=False):
    """An intermediate Undo may only restore an unreferenced asset in the project's asset list."""
    from .movement import ORDER

    a, b = history_nodes(before), history_nodes(after)
    if not a or not b or abs(len(a)-len(b)) not in (1, 2):
        return None
    small, large = (a, b) if len(a) < len(b) else (b, a)
    if not small.keys() < large.keys():
        return None
    extra = [large[k] for k in large.keys()-small.keys()]
    if len(extra) == 1 and not movement_only:
        asset = extra[0]
        name = asset.get("locator")
        if (asset.get("__type__") != "Asset" or asset.get("type") != 16 or asset.get("scheme") != 5
                or not isinstance(name, str) or not name.isascii() or not name.isidentifier()
                or len(name) > 64 or asset.get("ref_nodes")):
            return None
        details = {"history_change": "watermark_asset", "design": name}
    else:
        if {n.get("__type__") for n in extra} != {"Asset", "Metadata"}:
            return None
        asset, metadata = sorted(extra, key=lambda n: n["__type__"])
        presets = {("WA" if i == len(ORDER)-1 else "")+"Camera_360_"+number
                   for i, row in enumerate(ORDER) for number in row.split()}
        if (asset.get("type") != 15 or asset.get("locator") not in presets or asset.get("ref_nodes")
                or asset.get("metadata_id") != metadata["id"] or metadata.get("parent_id") != asset["id"]):
            return None
        details = {"history_change": "movement_asset", "preset": asset["locator"]}
    changed = [key for key, node in small.items() if node != large[key]]
    if len(changed) != 1 or small[changed[0]].get("__type__") != "Draft":
        return None
    old, new = small[changed[0]], large[changed[0]]
    ids = new.get("assets", [])
    if (ids.count(asset["id"]) != 1 or asset["id"] in old.get("assets", [])
            or dict(new, assets=[key for key in ids if key != asset["id"]]) != old):
        return None
    return {**details, "asset_action": "restored" if small is a else "removed", "track_changed": False}


def saved_editor(st, pid, state, saved, deadline):
    """Wait for a busy editor after a save. Never resend the edit or accept another save."""
    while True:
        try:
            if ui.editor(st, pid) != state:
                return False
            return draft.load(pid)[1] == saved
        except gui.StudioNotResponding:
            if time.monotonic() >= deadline:
                return False
            time.sleep(.35)


def edit(st, pid, command, expected_frame, clip_id=None, preview=False, expected_magnet=None,
         marker_scope=None):
    player = Player(st, pid)
    frame, fps = player.frame(), player.fps
    if player.running() or frame != expected_frame:
        raise gui.StudioError("Pause and check the current frame with dji_player before editing")
    doc = draft.load(pid)[1]
    old = draft.summarize(doc)
    history = command in ("undo", "redo")
    framing_before = None
    filters_before = None
    protected = None
    details = {}
    cut = command in ("split", "trim_left", "trim_right")
    if (command.endswith("_keyframe") or cut) and clip_id is None and len(tracks(old)) == 1:
        _, target, _, _ = clip_at(old, frame, fps)
        if ((command.endswith("_keyframe") and target.get("view_mode") == "direction lock")
                or (cut and any(key in target for key in filter_cut.KINDS))
                or (cut and target.get("view_mode") in ("free view", "direction lock", "camera view")
                    and any(target.get(key) for key in ("keyframes", "dashboard", "keyframe_groups")))):
            clip_id = target["clip_id"]
    if expected_magnet is not None and (clip_id is None or command not in ("trim_left", "trim_right")):
        raise ValueError("Use expected_magnet with a targeted trim")
    if marker_scope is not None and command not in ("add_marker", "remove_marker"):
        raise ValueError("Use marker_scope only for marker edits")
    if command in ("add_marker", "remove_marker") and (clip_id is not None or marker_scope is not None):
        if marker_scope is None:
            marker_scope = "clip"
        target_ids = marker_plan(old, command, marker_scope, clip_id, frame, fps)
        details = {"marker_scope": marker_scope, "clip_id": clip_id}
        if preview:
            return {**details, "command": command, "status": "preview", "at_frame": frame,
                    "markers": old["markers"], "tracks": [ranges(row, fps) for row in tracks(old)]}
        select_layer(st, player, old, target_ids)
    elif clip_id is None:
        if preview:
            raise ValueError("Provide clip_id to preview a video edit")
        validate(command, old, frame, fps)
    else:
        from . import framing

        options_before = switches(st, player.scale)[1]
        magnet = options_before["magnet"]
        if expected_magnet is not None and magnet != expected_magnet:
            raise gui.StudioError("The main track magnet changed. Check dji_timeline_options before trimming")
        details = {"clip_id": clip_id, "magnet": magnet}
        if command in ("add_keyframe", "remove_keyframe"):
            index, positions = key_plan(old, command, clip_id, frame, fps)
            details["key_frames"] = positions
            if framing.video_layer(old)[index]["view_mode"] == "direction lock":
                protected = framing.manual_channels(doc, clip_id, keys=True, offset=True)
                details["view_mode"] = "direction lock"
            expected = old
        else:
            expected, index = video_plan(old, command, clip_id, frame, fps, magnet)
            shot = tracks(old)[0][index]
            if links := filter_cut.linked(shot):
                filters_before = filter_cut.snapshot(doc, old)
                details.update(links)
            if any(shot.get(key) for key in ("keyframes", "dashboard", "keyframe_groups")):
                from . import tracking_cut

                framing_before = tracking_cut.snapshot(doc, old, index)
                details["view_mode"] = shot["view_mode"]
                if shot.get("keyframe_groups"):
                    if shot["view_mode"] == "camera view":
                        details["regions"] = tracking_cut.region_portions(expected, index, command, fps)
                    elif command == "split":
                        details["tracking"] = tracking_cut.portions(shot, frame, fps)
                    else:
                        details["tracking"] = tracking_cut.retained(tracks(expected)[0][index], fps)
                if shot.get("keyframes"):
                    details["manual_keys"] = tracking_cut.manual_portions(expected, index, command, fps)
        if preview:
            return {**details, "command": command, "status": "preview", "at_frame": frame,
                    "tracks": [ranges(row, fps) for row in tracks(expected)]}
        framing.select_ids(st, pid, [clip_id], soundtrack=True)
    layout = draft.dashboard_controls(doc, include_source=True) if history else None
    point = button(ui.controls(st), command)
    x, y = point
    d = round(10*player.scale)
    icon = st.shot().crop((x-d, y-d, x+d, y+d)).convert("L")
    if icon.getextrema()[1] < 160:
        raise gui.StudioError("Inactive timeline button. Check the selection and playhead.")
    if command.endswith("_marker"):
        # A small minus in the top right indicates removal for the current selection.
        plus_area = icon.crop((d+round(2*player.scale), d-round(6*player.scale),
                               d+round(4*player.scale), d-round(4*player.scale)))
        if (plus_area.getextrema()[1] < 160) != (command == "remove_marker"):
            raise gui.StudioError("Check selection. Studio distinguishes clip markers from timeline markers.")
    backup = str(draft.backup(pid))
    if marker_scope is not None:
        if select_layer(st, player, old, None)["clip_ids"] != target_ids:
            raise gui.StudioError(ui.STALE)
    elif clip_id is not None:
        selection = framing.select_ids(st, pid, None, soundtrack=True)
        if selection["clip_ids"] != [clip_id] or switches(st, player.scale)[1] != options_before:
            raise gui.StudioError(ui.STALE)
    player.check()
    current = draft.load(pid)[1]
    if (player.running() or player.frame() != frame or button(ui.controls(st), command) != point
            or draft.summarize(current) != old
            or history and (draft.dashboard_controls(current, include_source=True) != layout
                            or current.get("data", {}).get("nodes") != doc.get("data", {}).get("nodes"))
            or (protected or filters_before) and current != doc
            or framing_before and tracking_cut.snapshot(current, old, index) != framing_before):
        raise gui.StudioError(ui.STALE)
    st.click(*point)
    deadline = time.monotonic() + 16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            saved = draft.load(pid)[1]
            new = draft.summarize(saved)
        except (OSError, ValueError):
            continue
        layout_changed = history and new == old and draft.dashboard_controls(saved, include_source=True) != layout
        if history and old == new:
            prior_mark, mark = draft.watermark_summary(doc), draft.watermark_summary(saved)
            if prior_mark != mark:
                details.update(history_change="watermark", track_changed=False,
                               previous_watermark=prior_mark, watermark=mark)
                layout_changed = True
        entry = None
        if history and old == new and not layout_changed:
            entry = asset_history(doc, saved) or gesture_history(doc, saved)
        if new == old and not layout_changed and not entry:
            continue
        if not saved_editor(st, pid, player.state, saved, deadline):
            raise gui.StudioError(f"The draft changed after {command}, but Studio could not confirm the edit. "
                                  f"Inspect the saved project before any further input. Backup: {backup}")
        if marker_scope is not None:
            if not marker_verified(command, old, new, frame, fps, marker_scope, clip_id):
                break
        elif clip_id is not None:
            if filters_before:
                old_ids = {node["id"] for node in current["data"]["nodes"]}
                result = filter_cut.resolve(expected, new, index, command, filters_before, saved, old_ids)
                if result is None:
                    break
                expected, copied = result
                details.update(copied)
            if "key_frames" in details:
                if protected and framing.manual_channels(saved, clip_id, keys=True, offset=True) != protected:
                    break
                if not keys_verified(old, new, index, details["key_frames"], fps):
                    break
            elif framing_before:
                if command == "split":
                    ids = {node["id"] for node in current["data"]["nodes"]}
                    if not tracking_cut.verified(expected, new, index, fps, framing_before, saved, ids):
                        break
                    right = tracks(new)[0][index+1].get("keyframe_groups", [])
                    for item, group in zip(details.get("regions", details.get("tracking", [])), right):
                        item["right_group_id"] = group["id"]
                elif not tracking_cut.trim_verified(expected, new, index, fps, framing_before, saved):
                    break
            elif not video_verified(expected, new, fps):
                break
            if command == "split":
                details["clip_ids"] = [c["clip_id"] for c in new["tracks"][0]["clips"][index:index+2]]
        elif entry:
            details.update(entry)
        elif not layout_changed and not confirmed(command, old, new, frame, fps):
            break
        return {**details, "command": command, "status": "verified", "at_frame": frame, "backup": backup,
                "markers": new["markers"], "tracks": [ranges(row, fps) for row in tracks(new)]}
    raise gui.StudioError(f"Unconfirmed {command}. Inspect Studio before retrying. Backup: {backup}")


def zoom_target(command, level, before):
    if command == "set":
        if type(level) is not int or not 0 <= level <= 100:
            raise ValueError("Set requires an integer zoom level from 0 to 100")
        return level
    if level is not None or command not in ("status", "in", "out"):
        raise ValueError("Specify a level only for set")
    if command == "status":
        return before
    return min(100, max(0, round(before) + (10 if command == "in" else -10)))


def zoom_path(span, goal):
    """The slider has fewer physical pixels than levels. Its buttons step by ten."""
    for steps in (0, 1, -1, 2, -2):
        start = goal - steps*10
        pixel = round(span*start/100)
        if 0 <= start <= 100 and round(100*pixel/span) == start:
            return pixel, start, steps
    raise gui.StudioError("Cannot reach the requested zoom on this slider")


def zoom(st, pid, command, level, *, expected=None):
    if command == "fit":
        from . import timeline_scroll

        return timeline_scroll.fit(st, pid, level)
    state = ui.editor(st, pid)
    items = ui.controls(st)
    _, row = button(items, "split")
    sliders = [(i["box"], c) for i, c in items if i["role"] == "Slider" and i["enabled"]
               and c.ClassName.startswith("LightSlider_") and abs(ui.center(i["box"])[1]-row) <= 2]
    if len(sliders) != 1:
        raise gui.StudioError("Cannot locate the timeline zoom slider")
    box, slider = sliders[0]
    a, b, r, bottom = box
    height = bottom-b
    pattern = slider.GetRangeValuePattern()

    def current():
        # Qt can report 1 as 0.9999999999999999 after two minus clicks.
        return round(pattern.Value, 10)

    before = current()
    if expected is not None and before != expected:
        raise gui.StudioError(ui.STALE)
    if height <= 0 or r-a < 2*height or not 0 <= before <= 100:
        raise gui.StudioError("Unsupported zoom slider geometry")
    goal = zoom_target(command, level, before)

    def check():
        if (ui.editor(st, pid) != state or st.rel(slider) != box or not slider.IsEnabled or slider.IsOffscreen):
            raise gui.StudioError(ui.STALE)

    def step(direction, expected):
        x = r+round(height*.625) if direction > 0 else a-round(height*.625)
        for _ in range(3):
            check()
            if current() != expected:
                raise gui.StudioError(ui.STALE)
            st.click(*ui.check_point((x, row), st.shot().size))
            time.sleep(.35)
            if current() != expected:
                return
            # A magnifier can ignore the first background click after using the slider.
            time.sleep(.4)
            if current() != expected:
                return

    method = "unchanged"
    if command in ("in", "out") and goal != before:
        step(1 if command == "in" else -1, before)
        method = "button"
    if command != "status" and current() != goal:
        # Even with slider focus, Studio can route arrow keys to the playhead.
        offset, start, steps = zoom_path(r-a-height, goal)
        if current() != start:
            check()
            st.click(*ui.check_point((a+round(height/2)+offset, row), st.shot().size))
            time.sleep(.25)
            method = "slider"
        direction = 1 if steps > 0 else -1
        for n in range(abs(steps)):
            expected = start + 10*n*direction
            if current() != expected:
                break
            step(direction, expected)
            method = "slider+button" if method.startswith("slider") else "button"
    check()
    after = current()
    if after != goal:
        raise gui.StudioError(f"Zoom {goal} not confirmed. Studio reports {after}")
    return {"level": after, "previous_level": before, "method": method}


def audio_track(summary, track_id, *, layers=False):
    rows = layer_rows(summary, 2) if layers else summary["tracks"]
    if (not rows or (not layers and len(rows) > 2) or rows[0]["type"] != 1 or not rows[0]["clips"]
            or any(c["type"] not in ("VideoClip", "PanoramaVideo") for c in rows[0]["clips"])
            or any(t["type"] != 2 or not t["clips"] or any(c["type"] != "AudioClip" for c in t["clips"])
                   for t in rows[1:])):
        raise gui.StudioError("Use one video track with supported populated audio rows")
    matches = [t for t in rows if t["id"] == track_id]
    if not track_id or len(matches) != 1:
        raise gui.StudioError("Confirm the track ID from dji_read_project")
    return matches[0]


def paired_speakers(image, top, scale):
    """Match both speaker cones and the note below the video track at 100% scaling."""
    y = top+33
    if scale != 1 or y < 16 or y+84 >= image.height:
        raise gui.StudioError("Show both tracks at 100% Windows scaling")
    strip = image.crop((0, y-8, 70, y+84)).convert("L")
    for center in (8, 84):
        if (sum(strip.getpixel((56, center+i)) > 110 for i in range(-4, 4)) < 7
                or sum(strip.getpixel((50, center+i)) > 110 for i in range(-3, 2)) < 4):
            raise gui.StudioError("Cannot verify both Studio speaker icons")
    # Two stems and a pair of note heads distinguish this row from the video icon.
    if (any(strip.getpixel(pt) < 44 for pt in ((26, 82), (33, 82), (23, 86), (29, 86)))
            or strip.getpixel((28, 83)) > 40):
        raise gui.StudioError("Cannot identify the audio track header")
    return {1: (56, y), 2: (56, y+76)}


def speaker_muted(image, point):
    """Distinguish the cross from sound waves independently of hover brightness."""
    x, y = point
    gray = image.crop((x, y-3, x+6, y+3)).convert("L")
    base = gray.getpixel((1, 3))
    strength = gray.getpixel((0, 3))-base
    if strength > 80:
        outer = [(gray.getpixel((4, v))-base)/strength for v in (0, 5)]
        cross = (gray.getpixel((4, 2))-base)/strength
        if min(outer) > .6 and cross < .6:
            return False
        if max(outer) < .25 and cross > .75:
            return True
    raise gui.StudioError("Cannot distinguish the mute icon from the speaker waves")


def check_pair(image, top, scale, rows):
    points = paired_speakers(image, top, scale)
    if any(speaker_muted(image, points[t["type"]]) != t["muted"] for t in rows):
        raise gui.StudioError("Studio's speaker icons differ from the saved tracks")
    return points


def layer_speakers(image, top, scale, rows):
    """Match extra audio rows by position, note, speaker cone and individual mute state."""
    first = check_pair(image, top, scale, rows[:2])
    points = [first[1], first[2]]
    for i, track in enumerate(rows[2:], 1):
        y = first[2][1]+68*i
        if track["type"] != 2 or y+28 >= image.height-16:
            raise gui.StudioError("Increase the timeline height to show all audio tracks")
        gray = image.crop((0, y-8, 70, y+8)).convert("L")
        if (sum(gray.getpixel((56, j)) > 110 for j in range(4, 12)) < 7
                or sum(gray.getpixel((50, j)) > 110 for j in range(5, 10)) < 4
                or any(gray.getpixel(pt) < 44 for pt in ((26, 6), (33, 6), (23, 10), (29, 10)))
                or gray.getpixel((28, 7)) > 40 or speaker_muted(image, (56, y)) != track["muted"]):
            raise gui.StudioError("Cannot verify every audio row and speaker. Show all tracks")
        points.append((56, y))
    return points


def mute(st, pid, track_id, muted):
    from . import framing

    player = Player(st, pid)
    old = draft.summarize(draft.load(pid)[1])
    track = audio_track(old, track_id, layers=True)
    result = {"track_id": track_id, "muted": track["muted"] if muted is None else muted, "volume": track["volume"]}
    rows = layer_rows(old, 2)
    paired = len(rows) >= 2
    index = rows.index(track)
    if not paired and muted == track["muted"]:
        return {**result, "status": "unchanged"}
    video = old["tracks"][0]["clips"]
    headers, _ = framing.selection(st, video, player.scale, allow_flat=True)
    box = headers[0]
    scale = player.scale
    first = 92 if any(c["type"] == "VideoClip" for c in video) else 106
    if abs(box[0]-first*scale) > 5*scale:
        raise gui.StudioError("Scroll to the first clip in the timeline")
    image = st.shot()
    if paired:
        x, y = layer_speakers(image, box[1], scale, rows)[index]
    else:
        x, y = round(56*scale), box[1]+round(32*scale)
    d = round(8*scale)
    area = x-d, y-d, x+d, y+d
    icon = image.crop(area).convert("L")
    if icon.getextrema()[1] < 110:
        raise gui.StudioError("Cannot verify a visible track speaker")
    if muted is None or muted == track["muted"]:
        player.check()
        if draft.summarize(draft.load(pid)[1]) != old:
            raise gui.StudioError(ui.STALE)
        return {**result, "status": "verified" if muted is None else "unchanged"}
    backup = str(draft.backup(pid))
    player.check()
    if (player.running() or draft.summarize(draft.load(pid)[1]) != old
            or framing.selection(st, video, scale, allow_flat=True)[0] != headers
            or paired and layer_speakers(st.shot(), box[1], scale, rows)[index] != (x, y)):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, x, y, hover=.04)
    track["muted"] = muted
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        if st.dialogs() or st.overlay():
            continue
        try:
            if draft.summarize(draft.load(pid)[1]) != old:
                continue
        except (ValueError, OSError):
            continue
        player.check()
        after = st.shot()
        if paired:
            layer_speakers(after, box[1], scale, rows)
        if after.crop(area).convert("L").tobytes() != icon.tobytes():
            return {**result, "status": "verified", "backup": backup}
    raise gui.StudioError(f"Unconfirmed mute switch. Read the track before retrying. Backup: {backup}")


SWITCHES = ("audio_highlight", "magnet", "snapping", "hover_preview")
Switch = Literal["audio_highlight", "magnet", "snapping", "hover_preview"]


def switch_state(image, point, scale):
    x, y = point
    d = round(10*scale)
    region = image.crop((x-d, y-d, x+d, y+d)).convert("RGB")
    pixels = region.load()
    lit = red = 0
    for a in range(2*d):
        for b in range(2*d):
            r, g, blue = pixels[a, b]
            lit += min(r, g, blue) > 160
            red += r > 165 and g < 95 and blue < 125
    if red >= 15*scale*scale and not lit:
        return True
    if lit >= 15*scale*scale and not red:
        return False
    raise gui.StudioError("Cannot verify a timeline toolbar switch")


def switches(st, scale):
    items = ui.controls(st)
    _, y = button(items, "split")
    sliders = [i["box"] for i, c in items if i["role"] == "Slider" and i["enabled"]
               and c.ClassName.startswith("LightSlider_") and abs(ui.center(i["box"])[1]-y) <= 2]
    if len(sliders) != 1 or abs(sliders[0][2]-sliders[0][0]-76*scale) > 3*scale:
        raise gui.StudioError("Cannot identify the timeline toolbar next to zoom")
    points = {k: (sliders[0][0]-round((214-48*i)*scale), y) for i, k in enumerate(SWITCHES)}
    if points[SWITCHES[0]][0] < 440*scale:
        raise gui.StudioError("Expand the Studio window to show the full timeline toolbar")
    im = st.shot()
    return points, {k: switch_state(im, point, scale) for k, point in points.items()}


def options(st, pid, setting, enabled):
    if (setting is None) != (enabled is None):
        raise ValueError("Provide both a switch and its desired state, or neither to read the toolbar")
    player = Player(st, pid)
    points, current = switches(st, player.scale)
    if setting is None or current[setting] == enabled:
        return {"status": "verified" if setting is None else "unchanged", "switches": current}
    before = draft.summarize(draft.load(pid)[1])
    backup = str(draft.backup(pid))
    player.check()
    if player.running() or switches(st, player.scale) != (points, current):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *points[setting], hover=.04)
    expected = {**current, setting: enabled}
    for _ in range(5):
        time.sleep(.6)
        player.check()
        if switches(st, player.scale) == (points, expected):
            if draft.summarize(draft.load(pid)[1]) == before:
                return {"status": "verified", "previous": current[setting], "switches": expected, "backup": backup}
            break
    raise gui.StudioError(f"Unconfirmed toolbar change. Inspect the timeline before retrying. Backup: {backup}")
