"""Slide and trim an independent soundtrack with Studio's native timeline handles."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Literal

from . import clip_audio, draft, framing, gui, local_audio, playback, studio_ui as ui, timeline

Action = Literal["move", "start", "end"]


def plan(before, clip_id, action, expected_start, expected_end, frame, fps, duration):
    sound = clip_audio.target(before, clip_id)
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
    if sound["audio"]["fade_in"] + sound["audio"]["fade_out"] > (right-left)/fps+.001:
        raise ValueError("Shorten the fades before trimming this interval")
    expected = deepcopy(before)
    clip = expected["tracks"][1]["clips"][0]
    clip.update(timeline=[round(left/fps, 3), round(right/fps, 3)],
                source_in=round(max(0, source_in), 3), source_out=round(min(duration, source_out), 3))
    return expected, (left, right)


def verified(expected, after, fps):
    """Allow a millisecond of readback rounding but never an adjacent frame."""
    actual = deepcopy(after)
    if len(actual["tracks"]) != 2 or len(actual["tracks"][1]["clips"]) != 1:
        return False
    want = expected["tracks"][1]["clips"][0]
    clip = actual["tracks"][1]["clips"][0]
    for key in ("timeline", "source_in", "source_out"):
        if key not in clip:
            return False
        a, b = (clip[key], want[key]) if key == "timeline" else ([clip[key]], [want[key]])
        if len(a) != len(b) or any(abs(x-y) > .00101 or round(x*fps) != round(y*fps) for x, y in zip(a, b)):
            return False
        clip[key] = want[key]
    return actual == expected


def geometry(image, top, start, end, frame, cursor):
    """Match the selected violet audio body and both full-height white edges to the ruler."""
    point, selected = framing.soundtrack_band(image, top)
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


def locate(st, player, before, limits, frame):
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
    if r-x != 9 or not y < top < top+137 < bottom:
        raise gui.StudioError("Cannot locate Studio's timeline playhead")
    image = st.shot()
    timeline.check_pair(image, top, 1, before["tracks"])
    cursor = (x+r)//2
    bounds = geometry(image, top+81, *limits, frame, cursor)
    return bounds, cursor, image.width


def edit(st, pid, clip_id, action, expected_start, expected_end, frame, preview=False):
    player = playback.Player(st, pid)
    before = clip_audio.read(pid)
    clip_audio.check(player, before)
    item = clip_audio.target(before, clip_id)
    matches = [a for a in local_audio.catalog() if item.get("file") and Path(a.path) == Path(item["file"])]
    if len(matches) != 1:
        raise gui.StudioError("Confirm a unique audio asset in Studio's local library")
    expected, limits = plan(before, clip_id, action, expected_start, expected_end, frame,
                            player.fps, matches[0].ticks/30000)
    planned = expected["tracks"][1]["clips"][0]
    result = {"clip_id": clip_id, "action": action, "start": limits[0], "end": limits[1],
              "timeline": planned["timeline"], "source_in": planned["source_in"], "source_out": planned["source_out"]}
    previous = expected_start, expected_end
    if preview or previous == limits:
        return {**result, "status": "preview" if preview else "unchanged"}
    backup = str(draft.backup(pid))
    framing.select_ids(st, pid, [clip_id], soundtrack=True)
    clip_audio.check(player, before)
    player.move(frame)
    switches = timeline.switches(st, 1)[1]
    state = locate(st, player, before, previous, frame)
    points = drag_points(state[0], action, state[1], state[2])
    try:
        if not switches["snapping"]:
            timeline.options(st, pid, "snapping", True)
        if (timeline.switches(st, 1)[1] != dict(switches, snapping=True)
                or locate(st, player, before, previous, frame) != state):
            raise gui.StudioError(ui.STALE)
        clip_audio.check(player, before)
        ui._drag(st, st.hwnd, *points)
        # Some Studio saves lag behind the visible waveform. Never repeat the gesture.
        after = clip_audio.wait(player, before, lambda data: verified(expected, data, player.fps), backup)
        bounds, cursor, _ = locate(st, player, after, limits, frame)
        if abs(bounds[int(action == "end")]-cursor) > 3 or clip_audio.read(pid) != after:
            raise gui.StudioError(f"Audio edge does not match the playhead. Inspect the track. Backup: {backup}")
        actual = after["tracks"][1]["clips"][0]
    finally:
        if not switches["snapping"]:
            player.check()
            if timeline.switches(st, 1)[1] == dict(switches, snapping=True):
                timeline.options(st, pid, "snapping", False)
    if timeline.switches(st, 1)[1] != switches:
        raise gui.StudioError("Check Studio's snapping and timeline options")
    return {**result, "status": "verified", "timeline": actual["timeline"], "frame": player.frame(),
            "source_in": actual["source_in"], "source_out": actual["source_out"], "backup": backup}
