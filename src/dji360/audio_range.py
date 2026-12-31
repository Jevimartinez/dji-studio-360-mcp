"""Slide and trim an independent soundtrack with Studio's native timeline handles."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Literal

from . import clip_audio, draft, framing, gui, local_audio, playback, studio_ui as ui, timeline

Action = Literal["move", "start", "end", "split"]


def row_of(summary, clip_id):
    hits = [i for i, t in enumerate(summary["tracks"]) for c in t["clips"] if c.get("clip_id") == clip_id]
    if len(hits) != 1 or hits[0] == 0:
        raise ValueError("Confirm one independent audio clip ID")
    return hits[0]


def plan(before, clip_id, action, expected_start, expected_end, frame, fps, duration):
    sound = clip_audio.target(before, clip_id, segments=True, layers=True)
    if (sound["type"] != "AudioClip" or sound["audio"]["extracted"] or before["markers"]
            or not duration or duration <= 0):
        raise ValueError("Use one independent local soundtrack without markers")
    if (action not in ("move", "start", "end")
            or any(type(f) is not int for f in (expected_start, expected_end, frame))):
        raise ValueError("Use move, start or end and integer timeline frames")
    start, end = [round(t*fps) for t in sound["timeline"]]
    if (start, end) != (expected_start, expected_end):
        raise ValueError("Confirm the current start and exclusive end frames from dji_read_project")
    offset = frame - (end if action == "end" else start)
    left = start if action == "end" else start+offset
    right = end if action == "start" else end+offset
    videos = before["tracks"][0]["clips"]
    if not 0 <= left < right <= round(videos[-1]["timeline"][1]*fps):
        raise ValueError("Keep the full audio interval inside the video")
    source_in = sound["source_in"] + (offset/fps if action == "start" else 0)
    source_out = sound["source_out"] + (offset/fps if action == "end" else 0)
    if not -.001 <= source_in < source_out <= duration+.001:
        raise ValueError("Cannot extend a trim beyond the original audio")
    row = row_of(before, clip_id)
    sounds = before["tracks"][row]["clips"]
    index = sounds.index(sound)
    for i, (a, b) in enumerate(timeline.ranges(sounds, fps)):
        if i != index and left < b and right > a:
            raise ValueError("Keep the requested interval clear of other audio segments")
    expected = deepcopy(before)
    items = expected["tracks"][row]["clips"]
    clip = items[index]
    clip.update(timeline=[round(left/fps, 3), round(right/fps, 3)],
                source_in=round(max(0, source_in), 3), source_out=round(min(duration, source_out), 3))
    items.sort(key=lambda c: c["timeline"][0])
    return expected, (left, right)


def same_frame(a, b, fps):
    return abs(a-b) <= .00101 and round(a*fps) == round(b*fps)


def verified(expected, after, fps, index=0, row=1):
    """Allow a millisecond of readback rounding but never an adjacent frame."""
    actual = deepcopy(after)
    sounds = expected["tracks"][row]["clips"]
    if (len(actual["tracks"]) != len(expected["tracks"]) or len(actual["tracks"][row]["clips"]) != len(sounds)
            or not 0 <= index < len(sounds)):
        return False
    want = sounds[index]
    clip = actual["tracks"][row]["clips"][index]
    for key in ("timeline", "source_in", "source_out"):
        if key not in clip:
            return False
        a, b = (clip[key], want[key]) if key == "timeline" else ([clip[key]], [want[key]])
        if len(a) != len(b) or any(not same_frame(x, y, fps) for x, y in zip(a, b)):
            return False
        clip[key] = want[key]
    return actual == expected


def geometry(image, top, start, end, frame, cursor, selected_band=None):
    """Match the selected violet audio body and both full-height white edges to the ruler."""
    point, selected = selected_band or framing.soundtrack_band(image, top)
    if not selected or end <= start:
        raise gui.StudioError("Select the complete audio clip")
    pixels = image.load()
    edges = [x for x in range(84, image.width-3)
             # The playhead crosses the whole row, even outside the selected clip.
             if not (x == cursor and top >= 3 and min(pixels[x, top-3][:3]) > 150)
             and all(min(pixels[x, top+dy][:3]) > 200 for dy in (9, 21, 28, 38, 43))]
    if not edges:
        raise gui.StudioError("Cannot verify the audio handles")
    left, right = edges[0], edges[-1]+2
    if (right-left < 40 or right >= image.width-8 or abs((left+right)//2-point[0]) > 3
            or any(left+3 < x < right-4 for x in edges)):
        raise gui.StudioError("Zoom to show the entire soundtrack and both handles")
    # Anchor to the start of the ruler. Use the farthest time to minimize pixel rounding.
    anchors = ((start, left), (end, right), (frame, cursor))
    f, x = max(anchors)
    scale = (x-84)/f
    if scale < 1 or any(abs(84+f*scale-x) > 3 for f, x in anchors):
        raise gui.StudioError("Scroll to zero and zoom to at least one pixel per frame")
    return left, right, point


def drag_points(bounds, action, cursor, width):
    left, right, (mid, y) = bounds
    shift = cursor-(right if action == "end" else left)
    start = {"move": mid, "start": left+3, "end": right-3}[action]
    a = left if action == "end" else left+shift
    b = right if action == "start" else right+shift
    if abs(shift) < 8 or b-a < 40 or a < 83 or b >= width-8:
        raise gui.StudioError("Zoom to separate the handles and keep the destination visible")
    return (start, y), (start+shift, y)


def locate(st, player, before, limits, frame, clip_id):
    videos = before["tracks"][0]["clips"]
    boxes, active = framing.selection(st, videos, player.scale, allow_flat=True)
    first = 92 if any(c["type"] == "VideoClip" for c in videos) else 106
    indicators = [i["box"] for i, c in ui.controls(st) if c.ClassName.startswith("FrameIndicator_")
                  and i["role"] == "Button" and i["enabled"]]
    if (active or abs(boxes[0][0]-first) > 3 or videos[0]["timeline"][0] != 0
            or len(indicators) != 1 or player.frame() != frame):
        raise gui.StudioError("Show the timeline from zero with only the soundtrack selected")
    x, y, r, bottom = indicators[0]
    top = boxes[0][1]
    tracks = timeline.layer_rows(before, 2)
    row = tracks.index(before["tracks"][row_of(before, clip_id)])
    audio_top = top+81+68*(row-1)
    if r-x != 9 or not y < top < audio_top+56 < bottom:
        raise gui.StudioError("Cannot locate Studio's timeline playhead")
    image = st.shot()
    cursor = (x+r)//2
    if len(tracks) > 2:
        from . import audio_layers
        bands, _ = audio_layers.inspect(image, boxes, tracks, 1)
    else:
        timeline.check_pair(image, top, 1, tracks)
        bands = framing.audio_bands(image, audio_top, tracks[1]["clips"])
    sounds = [c for t in tracks[1:] for c in t["clips"]]
    selected = [i for i, (_, active) in enumerate(bands) if active]
    if (len(bands) != len(sounds) or len(selected) != 1 or sounds[selected[0]]["clip_id"] != clip_id
            or timeline.ranges(sounds, player.fps)[selected[0]] != limits):
        raise gui.StudioError("Select just the requested audio segment")
    bounds = geometry(image, audio_top, *limits, frame, cursor, bands[selected[0]])
    return bounds, cursor, image.width


def split_plan(before, clip_id, start, end, frame, fps):
    item = clip_audio.target(before, clip_id, segments=True, layers=True)
    if item["type"] != "AudioClip" or item["audio"]["extracted"] or before["markers"]:
        raise ValueError("Use independent local audio without markers")
    if (any(type(x) is not int for x in (start, end, frame)) or not start < frame < end
            or timeline.ranges([item], fps) != [(start, end)]):
        raise ValueError("Confirm the current start and exclusive end and split strictly inside the clip")
    cut = round(frame/fps, 3)
    source = round(item["source_in"] + (frame-start)/fps, 3)
    if not item["source_in"] < source < item["source_out"]:
        raise ValueError("Split inside the audio source")
    expected = deepcopy(before)
    clips = expected["tracks"][row_of(before, clip_id)]["clips"]
    index = clips.index(item)
    first = clips[index]
    second = deepcopy(first)
    first["timeline"][1] = second["timeline"][0] = cut
    first["source_out"] = second["source_in"] = source
    second["clip_id"] = None
    clips.insert(index+1, second)
    return expected, index


def split_verified(expected, after, index, fps, row=1):
    if (len(after["tracks"]) != len(expected["tracks"])
            or len(after["tracks"][row]["clips"]) != len(expected["tracks"][row]["clips"])):
        return False
    actual = deepcopy(after)
    clips = actual["tracks"][row]["clips"]
    new_id = clips[index+1].get("clip_id")
    if not new_id or any(c["clip_id"] == new_id for t in expected["tracks"] for c in t["clips"]):
        return False
    clips[index+1]["clip_id"] = None
    for i, key in ((index, "source_out"), (index+1, "source_in")):
        want = expected["tracks"][row]["clips"][i]
        if not same_frame(clips[i][key], want[key], fps):
            return False
        clips[i][key] = want[key]
    return actual == expected


def split_fades(doc, clip_ids, audio):
    """Check the separate FadeFilter owned by each half, including stored microseconds."""
    nodes = timeline.history_nodes(doc)
    seen = set()
    for cid in clip_ids:
        refs = [r["v"] for r in nodes.get(cid, {}).get("filters", []) if r["k"] == "FadeFilter"]
        if len(refs) != 1 or refs[0] in seen:
            return False
        seen.add(refs[0])
        node = nodes.get(refs[0], {})
        if (node.get("__type__") != "FadeFilter" or node.get("parent_id") != cid or node.get("disable")
                or any(node.get(k, 0) != round(audio[k]*1e6) for k in ("fade_in", "fade_out"))):
            return False
    return True


def split(st, player, before, clip_id, start, end, frame, preview):
    pid, fps = player.pid, player.fps
    expected, index = split_plan(before, clip_id, start, end, frame, fps)
    row = row_of(before, clip_id)
    result = {"clip_id": clip_id, "action": "split", "frame": frame, "ranges": [[start, frame], [frame, end]]}
    halves = expected["tracks"][row]["clips"][index:index+2]
    audio = halves[0]["audio"]
    if audio["fade_in"] or audio["fade_out"]:
        if not split_fades(draft.load(pid)[1], [clip_id], audio):
            raise gui.StudioError("Cannot verify the original audio fades")
        result["segment_fades"] = [clip_audio.fade_window(c) for c in halves]
    if preview:
        return {**result, "status": "preview"}
    backup = str(draft.backup(pid))
    timeline.select_layer(st, player, before, [clip_id])
    clip_audio.check(player, before)
    player.move(frame)
    boxes, _ = framing.selection(st, before["tracks"][0]["clips"], player.scale, allow_flat=True)
    # Check that both resulting segments will be wide enough to identify individually.
    physical = timeline.layer_rows(before, 2).index(before["tracks"][row])
    _, columns = framing._audio_strip(st.shot(), boxes[0][1]+81+68*(physical-1), gaps=True)
    ranges = timeline.ranges(expected["tracks"][row]["clips"], fps)
    density = (columns[-1]+1-columns[0])/(ranges[-1][1]-ranges[0][0])
    if any((b-a)*density < 40 for a, b in ranges):
        raise gui.StudioError("Zoom in to leave at least 40 pixels per audio segment")
    point = timeline.button(ui.controls(st), "split")
    if (timeline.select_layer(st, player, before, None)["clip_ids"] != [clip_id]
            or timeline.button(ui.controls(st), "split") != point or player.frame() != frame):
        raise gui.StudioError(ui.STALE)
    clip_audio.check(player, before)
    st.click(*point)
    after = clip_audio.wait(player, before, lambda data: split_verified(expected, data, index, fps, row), backup)
    ids = [c["clip_id"] for c in after["tracks"][row]["clips"][index:index+2]]
    selection = timeline.select_layer(st, player, after, None)
    if ("segment_fades" in result and not split_fades(draft.load(pid)[1], ids, audio)
            or selection["clip_ids"] != ids[1:] or selection["frame"] != frame or clip_audio.read(pid) != after):
        raise gui.StudioError(f"Check the saved audio split and selected segment. Backup: {backup}")
    return {**result, "status": "verified", "clip_ids": ids, "backup": backup}


def edit(st, pid, clip_id, action, expected_start, expected_end, frame, preview=False):
    player = playback.Player(st, pid)
    before = clip_audio.read(pid)
    clip_audio.check(player, before)
    item = clip_audio.target(before, clip_id, segments=True, layers=True)
    matches = [a for a in local_audio.catalog() if item.get("file") and Path(a.path) == Path(item["file"])]
    if len(matches) != 1:
        raise gui.StudioError("Confirm a unique audio asset in Studio's local library")
    if action == "split":
        return split(st, player, before, clip_id, expected_start, expected_end, frame, preview)
    row = row_of(before, clip_id)
    expected, limits = plan(before, clip_id, action, expected_start, expected_end, frame,
                            player.fps, matches[0].ticks/30000)
    sounds = expected["tracks"][row]["clips"]
    index = next(i for i, c in enumerate(sounds) if c["clip_id"] == clip_id)
    planned = sounds[index]
    result = {"clip_id": clip_id, "action": action, "start": limits[0], "end": limits[1],
              "timeline": planned["timeline"], "source_in": planned["source_in"], "source_out": planned["source_out"]}
    previous = expected_start, expected_end
    if planned["audio"].get("fade_in") or planned["audio"].get("fade_out"):
        result["fades"] = clip_audio.fade_window(planned)
    if preview or previous == limits:
        return {**result, "status": "preview" if preview else "unchanged"}
    backup = str(draft.backup(pid))
    timeline.select_layer(st, player, before, [clip_id])
    clip_audio.check(player, before)
    player.move(frame)
    switches = timeline.switches(st, 1)[1]
    state = locate(st, player, before, previous, frame, clip_id)
    points = drag_points(state[0], action, state[1], state[2])
    if len(sounds) > 1:
        scale = (state[0][1]-state[0][0])/(expected_end-expected_start)
        ranges = timeline.ranges(sounds, player.fps)
        if any(0 < (b[0]-a[1])*scale < 14 for a, b in zip(ranges, ranges[1:])):
            raise gui.StudioError("Zoom in to leave clearly visible gaps between audio segments")
    try:
        if not switches["snapping"]:
            timeline.options(st, pid, "snapping", True)
        if (timeline.switches(st, 1)[1] != dict(switches, snapping=True)
                or locate(st, player, before, previous, frame, clip_id) != state):
            raise gui.StudioError(ui.STALE)
        clip_audio.check(player, before)
        ui._drag(st, st.hwnd, *points)
        # Some Studio saves lag behind the visible waveform. Never repeat the gesture.
        after = clip_audio.wait(player, before, lambda data: verified(expected, data, player.fps, index, row), backup)
        bounds, cursor, _ = locate(st, player, after, limits, frame, clip_id)
        if abs(bounds[int(action == "end")]-cursor) > 3 or clip_audio.read(pid) != after:
            raise gui.StudioError(f"Audio edge does not match the playhead. Inspect the track. Backup: {backup}")
        actual = after["tracks"][row]["clips"][index]
    finally:
        if not switches["snapping"]:
            player.check()
            if timeline.switches(st, 1)[1] == dict(switches, snapping=True):
                timeline.options(st, pid, "snapping", False)
    if timeline.switches(st, 1)[1] != switches:
        raise gui.StudioError("Check Studio's snapping and timeline options")
    return {**result, "status": "verified", "timeline": actual["timeline"], "frame": player.frame(),
            "source_in": actual["source_in"], "source_out": actual["source_out"], "backup": backup}
