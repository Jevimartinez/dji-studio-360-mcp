"""Reorder a selection of adjacent video shots by dragging it to a cut in Studio."""
from __future__ import annotations

import hashlib
import json
import time

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player


def plan(summary, nodes, clip_id, before_clip_id, clip_ids=None):
    """Predict the exact track references and clip ranges without rounding to frames."""
    tracks = timeline.layer_rows(summary, 2)
    if [t["type"] for t in tracks] != [1]+[2]*(len(tracks)-1) or summary["markers"]:
        raise ValueError("Use one video track without markers and independent audio tracks")
    for track in tracks[1:]:
        audio = track.get("clips")
        if not audio or any(c["type"] != "AudioClip" or not c.get("audio")
                            or c["audio"].get("extracted") is not False for c in audio):
            raise ValueError("Use an independent audio track with visible audio segments")
    clips = tracks[0]["clips"]
    order = [c["clip_id"] for c in clips]
    if clip_ids is None:
        moving = [clip_id]
    elif clip_id is not None or not isinstance(clip_ids, list) or not clip_ids:
        raise ValueError("Specify clip_id or a nonempty clip_ids list")
    else:
        moving = clip_ids
    if (len(order) < 2 or not all(order) or len(set(order)) != len(order)
            or before_clip_id in moving or before_clip_id is not None and before_clip_id not in order):
        raise ValueError("Choose shots and a destination outside the selection from dji_read_project")
    indices = framing.selection_indices(clips, moving)
    if any(c.get("transition_out") for c in clips):
        raise ValueError("Remove transitions before moving shots")
    track_id = tracks[0]["id"]
    track = nodes.get(track_id, {})
    links = track.get("clips", [])
    if (track.get("__type__") != "Track" or track.get("type") != 1
            or [link.get("id") for link in links] != order):
        raise gui.StudioError("Cannot verify the saved video track")
    cursor = 0
    durations = {}
    for link, shot in zip(links, clips):
        key = link["id"]
        node = nodes.get(key, {})
        start, end = link.get("s", 0), link.get("e")
        if (type(start) is not int or type(end) is not int or start != cursor or end <= start
                or set(link)-{"id", "s", "e"} or node.get("parent_id") != track_id
                or node.get("__type__") != shot["type"] or shot["type"] not in ("VideoClip", "PanoramaVideo")
                or node.get("time_range") != [start, end]):
            raise gui.StudioError("Use adjacent video clips starting at zero with matching saved ranges")
        durations[key] = end-start
        cursor = end

    result = order[:indices[0]] + order[indices[-1]+1:]
    destination = result.index(before_clip_id) if before_clip_id else len(result)
    result[destination:destination] = moving
    expected = nodes.copy()
    updated = []
    cursor = 0
    for key in result:
        end = cursor+durations[key]
        updated.append({"id": key, "e": end, **({"s": cursor} if cursor else {})})
        expected[key] = dict(nodes[key], time_range=[cursor, end])
        cursor = end
    expected[track_id] = dict(track, clips=updated)
    return expected, dict(previous_order=order, moving_ids=moving, clip_ids=result,
                          ranges_us=[expected[key]["time_range"] for key in result])


def geometry(image, boxes, clips, source, target, ranges, count=1):
    """Confirm both ends and each cut against the blue strip under the thumbnails."""
    offset = 8 if any(c["type"] == "VideoClip" for c in clips) else 22
    lefts = [box[0]-offset for box in boxes]
    top = boxes[0][1]
    if (abs(lefts[0]-84) > 1 or top < 4 or top+70 >= image.height
            or any(abs(b[1]-top) > 1 or b[3]-b[1] != 14 for b in boxes)):
        raise gui.StudioError("Scroll to the beginning and show the full height of the video row")
    pixels = image.convert("RGB").load()

    def blue(x):
        r, g, b = pixels[x, top+59]
        return b > 80 and b-g > 32 and g-r > 18

    last = next((x for x in range(image.width-1, lefts[-1], -1) if blue(x)), None)
    if last is None or last+32 >= image.width:
        raise gui.StudioError("Fit the track with blank space after the last shot")
    end = last+1+(2 if source+count == len(clips) else 0)
    edges = lefts+[end]
    scale = (end-lefts[0])/ranges[-1][1]
    for (start, stop), left, right in zip(ranges, edges, edges[1:]):
        if (right-left < 36 or abs(left-lefts[0]-start*scale) > 3 or abs(right-lefts[0]-stop*scale) > 3
                or any(sum(blue(x) for x in range(a, a+10)) < 7 for a in (left+6, right-16))):
            raise gui.StudioError("Show each full shot at least 36 pixels wide and verify the cuts")
    x = lefts[source]+18
    if not all(blue(u) for u in range(x-3, x+4)):
        raise gui.StudioError("Move the playhead away from the start of the selected shot")
    # Align the dragged shot's leading edge with its final start. Moving
    # right shortens the preceding sequence by the width of the moving shot.
    dest = edges[target]+18
    if target > source:
        dest -= edges[source+count]-edges[source]
    # Drag below the key diamonds and range handles on animated shots.
    shot = clips[source]
    y = top + (59 if shot.get("keyframes") or shot.get("keyframe_groups") else 35)
    return (x, y), (dest, y)


def change(st, pid, clip_id, before_clip_id, confirm, expected_revision, clip_ids=None):
    player = Player(st, pid)
    doc = draft.load(pid)[1]
    nodes = timeline.history_nodes(doc)
    summary = draft.summarize(doc)
    expected, details = plan(summary, nodes, clip_id, before_clip_id, clip_ids)
    frame = player.frame()
    clips = summary["tracks"][0]["clips"]
    order = details["previous_order"]
    moving = details["moving_ids"]
    source = order.index(moving[0])
    count = len(moving)
    target = order.index(before_clip_id) if before_clip_id else len(order)
    ranges = [nodes[key]["time_range"] for key in order]

    def inspect():
        player.check()
        if player.scale != 1 or player.running() or player.frame() != frame:
            raise gui.StudioError("Pause at 100% Windows scaling and keep the playhead still")
        switches = timeline.switches(st, player.scale)[1]
        if not switches["magnet"] or switches["hover_preview"]:
            raise gui.StudioError("Enable the main track magnet and turn off hover preview")
        boxes, active = framing.selection(st, clips, player.scale, allow_flat=True)
        if active != list(range(source, source+count)):
            raise gui.StudioError("Select exactly the shots to move with dji_select_clip")
        tracks = summary["tracks"]
        if any(t["type"] == 3 for t in tracks):
            from . import title_range

            _, _, _, selected, current_boxes, _ = title_range.locate(st, player, summary)
            if selected != moving or current_boxes != boxes:
                raise gui.StudioError("Deselect all titles and sound segments before moving video")
        elif len(tracks) >= 2:
            image = st.shot()
            if len(tracks) > 2:
                from . import audio_layers
                bands, _ = audio_layers.inspect(image, boxes, tracks, player.scale)
            else:
                top = boxes[0][1]
                timeline.check_pair(image, top, player.scale, tracks)
                bands = framing.audio_bands(image, top+81, tracks[1]["clips"])
            if len(bands) != sum(len(t["clips"]) for t in tracks[1:]) or any(selected for _, selected in bands):
                raise gui.StudioError("Deselect every audio segment before moving video")
        if timeline.history_nodes(draft.load(pid)[1]) != nodes:
            raise gui.StudioError(ui.STALE)
        return switches, boxes

    switches, boxes = inspect()
    if order == details["clip_ids"]:
        return dict(details, status="unchanged", frame=frame)
    points = geometry(st.shot(), boxes, clips, source, target, ranges, count)
    payload = json.dumps([pid, nodes, frame, switches, boxes, moving, before_clip_id],
                         sort_keys=True, allow_nan=False)
    revision = hashlib.sha256(payload.encode()).hexdigest()
    if not confirm:
        return dict(details, status="preview", frame=frame, expected_revision=revision)
    if revision != expected_revision:
        raise gui.StudioError("Preview the move again and supply its expected_revision")
    backup = str(draft.backup(pid))
    if (inspect() != (switches, boxes)
            or geometry(st.shot(), boxes, clips, source, target, ranges, count) != points):
        raise gui.StudioError(ui.STALE)
    player.check()
    if player.running() or player.frame() != frame:
        raise gui.StudioError(ui.STALE)
    try:
        ui._drag(st, st.hwnd, *points)
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            time.sleep(.4)
            saved = draft.load(pid)[1]
            current = timeline.history_nodes(saved)
            if current == nodes:
                continue
            if (current != expected or not timeline.saved_editor(st, pid, player.state, saved, deadline)):
                break
            player.check()
            if player.running() or player.frame() != frame:
                break
            return dict(details, status="verified", frame=frame, backup=backup)
        raise gui.StudioError("Cannot verify the saved clip order, timing and player state")
    except Exception as exc:
        raise gui.StudioError(f"Check the timeline before retrying. {exc} Backup: {backup}") from exc
