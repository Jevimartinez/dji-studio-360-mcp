"""Identify visible audio layers and plan cross-track marquee selections."""
from __future__ import annotations

from . import gui, timeline


def inspect(image, boxes, tracks, scale):
    """Check all rows against a common time scale and the left edge of the ruler."""
    from . import framing

    top = boxes[0][1]
    speakers = timeline.layer_speakers(image, top, scale, tracks)
    video = tracks[0]["clips"]
    offset = 8 if any(c["type"] == "VideoClip" for c in video) else 22
    if video[0]["timeline"][0] != 0 or abs(boxes[0][0]-offset-84) > 2:
        raise gui.StudioError("Show the timeline from zero with the entire video and audio tracks visible")
    points = []
    anchors = [(c["timeline"][0], box[0]-offset) for c, box in zip(video, boxes)]
    for t, (_, y) in zip(tracks[1:], speakers[1:], strict=True):
        clips = t["clips"]
        _, columns = framing._audio_strip(image, y-28, gaps=True)
        anchors.extend([(clips[0]["timeline"][0], 84+columns[0]),
                        (clips[-1]["timeline"][1], 85+columns[-1])])
        points.extend(framing.audio_bands(image, y-28, clips))
    time, x = max(anchors)
    if time <= 0 or x <= 84:
        raise gui.StudioError("Cannot match the audio layers to the ruler")
    density = (x-84)/time
    if any(abs(x-84-t*density) > 5 for t, x in anchors):
        raise gui.StudioError("Audio layers do not match the saved timeline. Show the complete tracks")
    return points, density


def indices(rows, ids):
    """Map IDs to one flat list in track order while preserving consecutive runs per row."""
    from . import framing

    clips = [c for row in rows for c in row]
    framing.selection_indices(clips, [])
    order = {c["clip_id"]: i for i, c in enumerate(clips)}
    if any(key not in order for key in ids):
        raise ValueError("Confirm the clip IDs from dji_read_project")
    desired = [order[key] for key in ids]
    if desired != sorted(set(desired)):
        raise ValueError("Use unique IDs in track and timeline order")
    start = 0
    for row in rows:
        part = [i for i in desired if start <= i < start+len(row)]
        if part and part[-1]-part[0]+1 != len(part):
            raise ValueError("Choose consecutive clips on each track")
        start += len(row)
    return desired


def marquee(image, top, rows, desired, density):
    """Find an empty starting point and a rectangle touching only requested clips."""
    groups = []
    selected = set(desired)
    index = 0
    for i, row in enumerate(rows):
        for clip in row:
            a, b = [84+round(t*density) for t in clip["timeline"]]
            groups.append((i, a, b, index in selected))
            index += 1
    chosen = [(i, a, b) for i, a, b, active in groups if active]
    first, last = chosen[0][0], chosen[-1][0]
    start_y = top-27 if first == 0 else top+79+68*(first-1)
    end_y = top+109+68*(last-1)
    if (last == 0 or start_y < 5 or end_y >= image.height-5
            or any(b-a < 24 for _, a, b in chosen)):
        raise gui.StudioError("Zoom in and show the requested layers with space above them")
    # Start near the right edge of the leftmost target and finish just inside
    # the rightmost one. A marquee cannot skip an intervening non-target.
    left = min(b for _, _, b in chosen)-10
    right = max(a for _, a, _ in chosen)+10
    overlap = left >= right+12
    first_x = right if overlap else max(94, min(a for _, a, _ in chosen)+10)
    if overlap:
        left -= 12
    for x in range(left, first_x-1, -1):
        stop = max(right, x+12)
        if stop >= image.width-8 or any(x < b+6 and stop > a-6
                for i, a, b, active in groups if first <= i <= last and not active):
            continue
        if not all(x <= b-8 and stop >= a+8 for _, a, b in chosen):
            continue
        # Only four empty pixels separate the row divider and the next waveform.
        pad = 1 if first else 3
        low, high = image.crop((x-3, start_y-pad, x+4, start_y+pad+1)).convert("L").getextrema()
        if 15 <= low <= high <= 49 and high-low <= 3:
            return (x, start_y), (stop, end_y)
    raise gui.StudioError("Choose clips reachable with one rectangle and move the playhead away")
