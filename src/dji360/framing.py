"""Native Free View and Camera View region inspector and selection on a visible OSV track."""
from __future__ import annotations

import math
import time
from _ctypes import COMError
from typing import Literal

from . import draft, gui, studio_ui as ui, timeline
from .playback import Player

Setting = Literal["reset_static", "zoom_plus", "zoom_minus", "yaw", "pitch", "roll", "fov", "distortion", "rocksteady", "horizon",
                  "asteroid", "ultra_wide", "wide", "spherical_correction"]
SWITCHES = {"rocksteady": "stabilize", "horizon": "horizon_correct"}
# Left, top relative to the RockSteady checkbox, minimum, maximum, units per pixel.
FIELDS = {"yaw": (41, 292, -180, 180, 1), "pitch": (171, 292, -90, 90, 1),
          "roll": (41, 347, -180, 180, 1), "fov": (41, 237, 20, 150, 1),
          "distortion": (171, 237, 0, 1, .01)}
PRESETS = {"asteroid": (28, -90, 138, 1), "ultra_wide": (95, 0, 78, .5),
           "wide": (162, 0, 60, .6), "spherical_correction": (229, 0, 80, .2)}


def clip_headers(buttons, count, scale):
    active = [b["box"] for b in buttons if b["enabled"]]
    if len(buttons) == len(active):
        return sorted(active) if len(active) == count else []
    # A speed badge is a second enabled IconTextButton. The disabled source
    # name ends each clip's accessibility group, even when visually truncated.
    boxes, group = [], []
    for button in buttons:
        if button["enabled"]:
            group.append(button["box"])
            continue
        if not group or len(group) > 2:
            return []
        for a, b in zip(group, group[1:]+[button["box"]]):
            if abs(a[1]-b[1]) > 2 or not 0 <= b[0]-a[2] <= 6*scale:
                return []
        boxes.append(group[0])
        group = []
    return [] if group or len(boxes) != count else sorted(boxes)


def video_headers(buttons, clips, scale):
    """Match the first visible header of each flat or 360 shot in timeline order."""
    return [group[0] for group in video_header_groups(buttons, clips, scale)]


def video_header_groups(buttons, clips, scale):
    """Keep each shot's badges and the disabled source name that terminates the group."""
    if scale != 1:
        return []
    headers, current = [], []
    for item in buttons:
        box = item["box"]
        if box[3]-box[1] != 14:
            return []
        if current and (abs(current[-1][1]-box[1]) > 2 or not 0 <= box[0]-current[-1][2] <= 6):
            return []
        current.append(box)
        if not item["enabled"]:
            headers.append(current)
            current = []
    if current or len(headers) != len(clips):
        return []
    headers.sort(key=lambda group: group[0][0])
    for group, clip in zip(headers, clips):
        if clip["type"] not in ("VideoClip", "PanoramaVideo"):
            return []
        expected = 1 + int(clip["type"] == "PanoramaVideo")
        badges = int(clip.get("speed_type") == 3 or clip.get("speed", 1) != 1)
        badges += sum(bool(clip.get(field, {}).get("linked")) for field in ("effect", "filter", "dashboard", "log_recovery"))
        if not expected <= len(group) <= expected+badges:
            return []
    return headers


def video_bands(boxes, clips):
    """Use the leading video icon. Qt exposes the full text width even on a truncated clip."""
    if boxes[0][0] < 104:
        raise gui.StudioError("Scroll left to show the first video clip")
    if len(clips) > 1:
        start = clips[0]["timeline"][0]
        span = clips[-1]["timeline"][0] - start
        if span <= 0:
            raise gui.StudioError("Cannot map overlapping video clips")
        pixels = (boxes[-1][0] - boxes[0][0]) / span
        for box, clip in zip(boxes, clips):
            a, b = clip["timeline"]
            if abs(box[0] - boxes[0][0] - (a-start)*pixels) > 3 or (b-a)*pixels < 22:
                raise gui.StudioError("Zoom in to show each video clip's leading icon")
    return [(x-14, y, x-2, bottom) for x, y, _, bottom in boxes]


def selection(st, clips, scale, *, allow_flat=False, overlay_bottom=None):
    """Match one visible header per shot and measure Studio's selection outline."""
    bottom = st.rel(st.by_id("playerOverlay"))[3] if overlay_bottom is None else overlay_bottom
    buttons = [i for i, c in ui.controls(st) if c.ClassName.startswith("IconTextButton_")
               and i["role"] == "Button" and i["box"][1] > bottom]
    if all(c["type"] == "PanoramaVideo" for c in clips):
        boxes = clip_headers(buttons, len(clips), scale)
        if not boxes:
            # Several linked badges can precede a single disabled source label.
            boxes = video_headers(buttons, clips, scale)
    elif allow_flat:
        boxes = video_headers(buttons, clips, scale)
    else:
        raise gui.StudioError("Use a single OSV track for this command")
    if len(boxes) != len(clips) or not boxes or any(abs(b[1]-boxes[0][1]) > 2 for b in boxes):
        raise gui.StudioError("Fit the entire video track in the visible timeline")
    bands = video_bands(boxes, clips) if any(c["type"] == "VideoClip" for c in clips) else boxes
    im = st.shot().convert("L")
    active = []
    for index, (x, y, r, _) in enumerate(bands):
        width = min(r-x, round(28*scale))
        if width < 10*scale:
            raise gui.StudioError("Zoom in to see the clip headers")
        if any(sum(im.getpixel((u, v)) > 175 for u in range(x, x+width)) > width*.75
               for v in range(y-round(4*scale), y)):
            active.append(index)
    return bands, active


def selection_indices(clips, ids):
    order = [c["clip_id"] for c in clips]
    if len(set(order)) != len(order) or any(not key for key in order):
        raise gui.StudioError("Cannot identify unique clips")
    if not ids:
        return []
    if ids[0] not in order:
        raise ValueError("Use a clip_id from dji_read_project")
    start = order.index(ids[0])
    if order[start:start+len(ids)] != ids:
        raise ValueError("Provide consecutive clip IDs in timeline order")
    return list(range(start, start+len(ids)))


def marquee(image, boxes, indices):
    """Start above the clip, away from the playhead. A plain click there seeks."""
    candidates = [indices[0]] if indices else range(len(boxes))
    for i in candidates:
        x, y, _, _ = boxes[i]
        for offset in (6, 2, 10):
            start = x+offset, y-27
            a, b = start
            if a < 90 or b < 10 or a+36 >= image.width:
                continue
            if indices:
                last, _, _, bottom = boxes[indices[-1]]
                end = last+12, bottom+6
                if end[0] >= image.width-8 or end[1] >= image.height-8:
                    continue
                area = a-3, b-3, a+4, b+4
            else:
                # Keep the clearing gesture mostly vertical in verified empty
                # space. A horizontal drag can scrub the timeline instead.
                end = a+4, b-24
                area = a-3, b-27, a+8, b+4
                if area[1] < 0:
                    continue
            low, high = image.crop(area).convert("L").getextrema()
            if 15 <= low <= high <= 49 and high-low <= 3:
                return start, end
    raise gui.StudioError("Expose blank timeline space above the clips and move the playhead away from the first icon")


def _audio_strip(image, top, *, gaps=False):
    if top < 0 or top+56 >= image.height:
        raise gui.StudioError("Show the full audio track")
    strip = image.crop((84, top, image.width, top+56)).convert("RGB")
    pixels = strip.load()

    def purple(x, y):
        r, g, b = pixels[x, y]
        return b > 80 and b-max(r, g) > 40 and abs(r-g) < 35

    # The fade overlay darkens the waveform from row 21 down. Measure the
    # track below the caption but above that curve, even with both fades on.
    columns = [x for x in range(strip.width) if purple(x, 4) and purple(x, 18)]
    if (len(columns) < 24 or columns[-1] >= strip.width-8
            or not gaps and any(b-a > 5 for a, b in zip(columns, columns[1:]))):
        raise gui.StudioError("Show one visible soundtrack and zoom in on its header")
    return strip, columns


def soundtrack_band(image, top):
    """The single local soundtrack has a violet body and white borders when selected."""
    strip, columns = _audio_strip(image, top)
    pixels = strip.load()
    first, last = columns[0], columns[-1]
    return (84+(first+last)//2, top+28), _outlined(pixels, columns)


def _outlined(pixels, columns):
    edges = [max(sum(min(pixels[x, y]) > 200 for x in columns) for y in pair) / len(columns)
             for pair in ((0, 1), (54, 55))]
    if min(edges) <= .75 and max(edges) >= .15:
        raise gui.StudioError("Cannot verify the audio selection outline")
    return min(edges) > .75


def audio_bands(image, top, clips):
    """Match audio segments, cuts and empty intervals to the visible violet row."""
    if len(clips) == 1:
        return [soundtrack_band(image, top)]
    strip, columns = _audio_strip(image, top, gaps=True)
    pixels = strip.load()
    times = [c["timeline"] for c in clips]
    start, end = times[0][0], times[-1][1]
    if any(a >= b for a, b in times) or any(t[1] > u[0] for t, u in zip(times, times[1:])):
        raise gui.StudioError("Use non-overlapping audio clips in timeline order")
    scale = (columns[-1]+1-columns[0])/(end-start)
    spans = [tuple(columns[0]+round((t-start)*scale) for t in pair) for pair in times]
    cuts = {a[1] for a, b in zip(spans, spans[1:]) if a[1] == b[0]}

    # A selected edge can hide up to three violet columns. Count the
    # vertical border only when its segment has both selection outlines.
    def edge(x, direction):
        if not 5 <= x < strip.width-5:
            return x
        if not all(max(min(pixels[x+direction*5, y]) for y in pair) > 200
                   for pair in ((0, 1), (54, 55))):
            return x
        return next((u for u in (x-direction*2, x-direction)
                     if all(min(pixels[u, y]) > 200 for y in (4, 23, 45))), x)

    gaps = []
    for left, right in zip(columns, columns[1:]):
        if right-left <= 5:
            continue
        # The two white borders plus a playhead can hide five violet columns
        # at a saved cut. Still verify the rounded corners and both outlines below.
        if (right-left == 6 and any(abs(left+3-cut) <= 2 for cut in cuts)
                and all(min(pixels[x, y]) > 200 for x in (left+1, right-2) for y in (4, 23))):
            continue
        gaps.append((edge(left, -1)+1, edge(right, 1)))
    expected = [(a[1], b[0]) for a, b in zip(spans, spans[1:]) if a[1] != b[0]]
    if (len(gaps) != len(expected) or any(b-a < 10 for a, b in expected)
            or any(abs(u-x) > 4 or abs(v-y) > 4 for (u, v), (x, y) in zip(gaps, expected))):
        raise gui.StudioError("Zoom in and show every gap between the audio clips")
    for (_, cut), (following, _) in zip(spans, spans[1:]):
        if cut != following:
            continue
        # Each pair of rounded corners leaves a dark notch even under a one-pixel playhead.
        if not 6 <= cut < strip.width-6 or sum(
                max(pixels[x, 0]) < 70 and max(pixels[x, 55]) < 70 for x in range(cut-5, cut+6)) < 2:
            raise gui.StudioError("Cannot verify the audio cut positions")
    result = []
    for a, b in spans:
        if b-a < 36:
            raise gui.StudioError("Zoom in to show each audio segment")
        inside = range(a+7, b-7)
        if any(max(pixels[x, 0]) < 70 and max(pixels[x, 55]) < 70 for x in inside):
            raise gui.StudioError("Unexpected audio cut")
        result.append(((84+(a+b)//2, top+28), _outlined(pixels, inside)))
    return result


def paired_indices(video, audio, ids):
    """Keep the one-track range validator strict for operations such as removal."""
    selection_indices(video+audio, [])  # also reject IDs shared by the two rows
    audio_ids = {c["clip_id"] for c in audio}
    split = next((i for i, key in enumerate(ids) if key in audio_ids), len(ids))
    shots = selection_indices(video, ids[:split])
    segments = selection_indices(audio, ids[split:])
    return shots + [len(video)+i for i in segments]


def paired_marquee(image, boxes, rows, desired):
    """Find a rectangle that intersects exactly the requested clips on both rows."""
    video, audio = rows
    shots = [i for i in desired if i < len(video)]
    segments = [i-len(video) for i in desired if i >= len(video)]
    top = boxes[0][1]
    _, columns = _audio_strip(image, top+81, gaps=True)
    first, end = 84+columns[0], 85+columns[-1]
    a, b = audio[0]["timeline"][0], audio[-1]["timeline"][1]
    if b <= a:
        raise gui.StudioError("Cannot map audio duration")
    # Anchor both rows on the longest measured interval to limit rounding drift.
    # A selected audio clip loses two violet columns at each white edge.
    offset = 8 if any(c["type"] == "VideoClip" for c in video) else 22
    origin = boxes[0][0]-offset
    start = video[0]["timeline"][0]
    span = video[-1]["timeline"][0]-start
    scale = (end-first)/(b-a)
    if shots:
        if span >= b-start and span > 0:
            scale = (boxes[-1][0]-boxes[0][0])/span
        elif b > start:
            scale = (end-origin)/(b-start)

    def bounds(row, x, t):
        pairs = [(x+round((lo-t)*scale), x+round((hi-t)*scale))
                 for lo, hi in (c["timeline"] for c in row)]
        if (any(r-l < 22 for l, r in pairs)
                or any(r > u for (_, r), (u, _) in zip(pairs, pairs[1:]))):
            raise gui.StudioError("Show distinct clips and zoom in on both rows")
        return pairs

    music = bounds(audio, origin, start) if shots else bounds(audio, first, a)
    targets = [(music, segments)]
    if shots:
        film = bounds(video, origin, start)
        if (abs(first-music[0][0]) > 4 or abs(music[-1][1]-end) > 4
                or any(abs(x+offset-box[0]) > 4 for (x, _), box in zip(film, boxes))):
            raise gui.StudioError("Show both tracks at the same timeline position")
        targets.append((film, shots))

    # Extend from the first to the last target, stopping short of every neighbour.
    left = min(row[group[0]][0] for row, group in targets)
    right = max(row[group[-1]][1] for row, group in targets)
    for row, group in targets:
        if group[0]:
            left = max(left, row[group[0]-1][1])
        if group[-1]+1 < len(row):
            right = min(right, row[group[-1]+1][0])
    left_limit = min(row[group[0]][1] for row, group in targets)-8
    right_limit = max(row[group[-1]][0] for row, group in targets)+8
    right = min(right-8, image.width-10)
    y = top-27 if shots else top+155
    if right >= right_limit and 10 <= y < image.height-8:
        for x in range(max(92, left+8), min(left_limit, right-3, left+34)+1):
            low, high = image.crop((x-3, y-3, x+4, y+4)).convert("L").getextrema()
            if 15 <= low <= high <= 49 and high-low <= 3:
                return (x, y), (right, top+109)
    raise gui.StudioError("Show blank space and choose clips selectable with one rectangle")


def select_ids(st, pid, ids, *, allow_flat=True, soundtrack=False):
    player = Player(st, pid)
    original = draft.summarize(draft.load(pid)[1])
    rows = timeline.tracks(original)
    from . import audio_layers

    paired = (soundtrack and len(rows) >= 2
              and [t["type"] for t in original["tracks"]] == [1]+[2]*(len(rows)-1)
              and all(c["type"] == "AudioClip" for row in rows[1:] for c in row))
    layered = paired and len(rows) > 2
    if player.running() or (len(rows) != 1 and not paired):
        raise gui.StudioError("Pause and use one populated video track")
    clips = rows[0]
    all_clips = [c for row in rows for c in row]
    frame = player.frame()

    def state():
        boxes, active = selection(st, clips, player.scale, allow_flat=allow_flat)
        points = []
        if paired:
            image = st.shot()
            if layered:
                bands, _ = audio_layers.inspect(image, boxes, original["tracks"], player.scale)
            else:
                timeline.check_pair(image, boxes[0][1], player.scale, original["tracks"])
                bands = audio_bands(image, boxes[0][1]+81, rows[1])
            for i, (point, selected) in enumerate(bands):
                points.append(point)
                if selected:
                    active.append(len(clips)+i)
        return boxes, active, points

    boxes, active, points = state()
    desired = active
    if ids is not None:
        if layered:
            desired = audio_layers.indices(rows, ids)
        else:
            desired = paired_indices(clips, rows[1], ids) if paired else selection_indices(clips, ids)
    if active != desired:
        if (state() != (boxes, active, points)
                or draft.summarize(draft.load(pid)[1]) != original):
            raise gui.StudioError(ui.STALE)
        player.check()
        if player.running() or player.frame() != frame:
            raise gui.StudioError(ui.STALE)
        if paired and desired and desired[-1] >= len(clips):
            if len(desired) == 1 and desired[0] not in active:
                st.click(*points[desired[0]-len(clips)])
            else:
                if layered:
                    image = st.shot()
                    _, density = audio_layers.inspect(image, boxes, original["tracks"], player.scale)
                    drag = audio_layers.marquee(image, boxes[0][1], rows, desired, density)
                else:
                    drag = paired_marquee(st.shot(), boxes, rows, desired)
                player.check()
                ui._drag(st, st.hwnd, *drag)
        # Clicking a movement, tracking or region bar also seeks. A marquee
        # selects the shot without changing the frame or choosing a range.
        elif (len(desired) == 1 and desired[0] not in active
              and not clips[desired[0]].get("keyframe_groups")):
            x, _, right, bottom = boxes[desired[0]]
            st.click((x+right)//2, bottom+round(21*player.scale))
        else:
            if player.scale != 1:
                raise gui.StudioError("Use 100% Windows scaling for marquee selection")
            points = marquee(st.shot(), boxes, desired)
            player.check()
            ui._drag(st, st.hwnd, *points)
        time.sleep(.65)
    # Loading a new OSV into the inspector may briefly block Studio. Never repeat the gesture.
    deadline = time.monotonic()+15
    while True:
        try:
            player.check()
            selected = state()[1]
            if draft.summarize(draft.load(pid)[1]) != original or player.running():
                raise gui.StudioError(ui.STALE)
            current = player.frame()
            if current != frame:
                raise gui.StudioError(f"Playhead moved from frame {frame} to {current}. "
                                      "Check the selection and frame before continuing.")
            if selected != desired:
                raise gui.StudioError(f"Cannot verify the requested selection at frame {frame}")
            break
        except gui.StudioNotResponding:
            if active == desired or time.monotonic() >= deadline:
                raise
            time.sleep(.25)
    return {"clip_ids": [all_clips[i]["clip_id"] for i in desired], "frame": frame, "status": "verified"}


def select(st, pid, clip_id, *, allow_flat=False):
    result = select_ids(st, pid, [clip_id], allow_flat=allow_flat)
    return {"clip_id": clip_id, "status": result["status"], "frame": result["frame"]}


def key_at(clip, offset, fps):
    keys = [k for k in clip["keyframes"] if round(k["t"]*fps) == offset]
    if (len(keys) != 1 or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1
            or clip.get("keyframe_groups")):
        raise gui.StudioError("Use a normal-speed, untracked Free View clip at an existing keyframe")
    return keys[0]


def pose_at(clip, offset, fps):
    """Manual controls act on the whole shot only before its first key."""
    if (clip.get("view_mode") in ("free view", "direction lock") and not clip.get("keyframes")
            and not clip.get("keyframe_groups") and clip.get("static_view")
            and clip.get("speed_type") != 3 and clip.get("speed", 1) == 1):
        return clip["static_view"]
    return key_at(clip, offset, fps)


def static_channels(doc, clip_id):
    return manual_channels(doc, clip_id, offset=True)


def manual_channels(doc, clip_id, *, keys=False, offset=False):
    """Snapshot every framing channel except the active fields being edited."""
    nodes = doc["data"]["nodes"]
    by_id = {n["id"]: n for n in nodes}
    shot = by_id.get(clip_id, {})
    mode = shot.get("view_type", 0)
    prefix = {0: "freedom", 1: "dir_lock"}.get(mode)
    active = shot.get(f"{prefix}_view_id")
    channel = shot.get(f"{prefix}_kfs_id")
    for ref, kind in [(active, "PanoramaViewData"), (channel, "PanoramaViewKeyframes")]:
        if kind == "PanoramaViewKeyframes" and not keys and mode == 0:
            continue
        node = by_id.get(ref, {})
        if (not prefix or not ref or node.get("__type__") != kind or node.get("parent_id") != clip_id
                or node.get("view_type", 0) != mode):
            raise gui.StudioError("Cannot verify the selected manual framing channel")
    keep = {}
    for node in nodes:
        kind = node["__type__"]
        if kind == "PanoramaVideo":
            keep[node["id"]] = {k: v for k, v in node.items() if k.endswith(("_kfs_id", "_view_id"))}
        elif kind in ("PanoramaViewKeyframes", "PanoramaKeyframeGroup", "PanoramaViewData", "CustomRenderFilter"):
            current = node.copy()
            if offset and node["id"] == active:
                current.pop("view_offset", None)
            if keys and node["id"] == channel:
                current.pop("keyframes", None)
            keep[node["id"]] = current
    return keep, draft.watermark_summary(doc)


def delta(setting, value, current):
    *_, low, high, unit = FIELDS[setting]
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{setting} must be between {low} and {high}")
    pixels = (value-current)/unit
    if not math.isclose(pixels, round(pixels), abs_tol=.001):
        raise ValueError(f"Use increments of {unit} from the current value {current}")
    return round(pixels)


def verified(clip, offset, fps, setting, value):
    if setting in SWITCHES:
        return clip[SWITCHES[setting]] == value
    key = pose_at(clip, offset, fps)
    if setting in PRESETS:
        return (key["pitch"], key["fov"], key["distortion"]) == PRESETS[setting][1:]
    return math.isclose(key[setting], value, abs_tol=.005)


def switches(st):
    right = st.rel(st.by_id("playerOverlay"))[2]
    items = [(i, c) for i, c in ui.controls(st) if i["role"] == "CheckBox" and i["box"][0] > right]
    rock = [i for i, _ in items if i.get("name") == "RockSteady"]
    horizon = [i for i, c in items if c.ClassName.startswith("LightBaseSwitch_")]
    if len(rock) != 1 or len(horizon) != 1:
        raise gui.StudioError("Open Video > Free View and scroll to the top")
    return {"rocksteady": rock[0], "horizon": horizon[0]}


def region_view(clip, group_id, offset, fps):
    """Expose just the keys of the confirmed Camera View region to the framing controls."""
    if group_id is None:
        return clip
    groups = clip.get("keyframe_groups", [])
    source = clip["source_in"]
    hits = [g for g in groups if round((g["source_in"]-source)*fps) <= offset
            < round((g["source_out"]-source)*fps)]
    if (clip.get("view_mode") != "camera view" or clip["keyframes"] or len(hits) != 1
            or not group_id or hits[0]["id"] != group_id or not hits[0].get("keyframes")
            or any(g["type"] != 3 for g in groups) or len({g["id"] for g in groups}) != len(groups)):
        raise gui.StudioError("Confirm the Camera View region under the playhead")
    return dict(clip, keyframes=hits[0]["keyframes"], keyframe_groups=[])


def pose_view(clip, group_id, offset, fps):
    """Resolve a linked movement diamond for inspector and player edits."""
    if group_id is None or clip.get("view_mode") != "free view":
        return region_view(clip, group_id, offset, fps)
    _, owners = motion_navigation(clip, fps)
    start, stop = timeline.ranges([clip], fps)[0]
    frame = start+offset
    if not group_id or not start <= frame < stop or owners.get(frame) != group_id:
        raise gui.StudioError("Confirm the linked movement ID and pause exactly on one of its keys")
    group = next(g for g in clip["keyframe_groups"] if g["id"] == group_id)
    view = dict(clip, keyframes=group["keyframes"], keyframe_groups=[])
    key_at(view, offset, fps)
    return view


def movement_snapshot(doc, shot, group_id, offset, fps):
    from . import move_key, movement, native

    groups = shot["keyframe_groups"]
    channel = native.free_channel(doc, shot["clip_id"])
    if len(channel.get("group_refs", [])) != len(groups):
        raise gui.StudioError("Cannot verify all movement references")
    group, _ = movement.saved_groups(doc, shot["clip_id"], groups)[group_id]
    keys = group.get("keyframes", [])
    matches = [i for i, key in enumerate(keys) if round((key.get("p", 0)/1e6-shot["source_in"])*fps) == offset]
    if len(matches) != 1 or len(keys[matches[0]].get("v", [])) != 5:
        raise gui.StudioError("Cannot identify one saved movement pose at this frame")
    return move_key.nodes(doc), matches[0]


def movement_pose_changed(snapshot, current, group_id, setting):
    """Compare unrounded poses, timing, easing and references on every channel."""
    from copy import deepcopy

    nodes, index = snapshot
    expected = deepcopy(nodes)
    keys = current.get(group_id, {}).get("keyframes", [])
    if index >= len(keys) or len(keys[index].get("v", [])) != 5:
        return False
    pose = expected[group_id]["keyframes"][index]["v"]
    axes = ("pitch", "yaw", "roll", "fov", "distortion")
    fields = (setting,) if setting in FIELDS else ("fov", "distortion")
    if setting in PRESETS:
        fields = ("pitch", "fov", "distortion")
    for field in fields:
        i = axes.index(field)
        pose[i] = keys[index]["v"][i]
    return expected == current and nodes != current


def sync_endpoints(clip, group_id):
    group = next(g for g in clip["keyframe_groups"] if g["id"] == group_id)
    group.update(first=group["keyframes"][0], last=group["keyframes"][-1])


def region_change(before, after, idx, group_id, offset, fps, view):
    from copy import deepcopy

    expected = deepcopy(before)
    clip = timeline.tracks(expected)[0][idx]
    key = key_at(pose_view(clip, group_id, offset, fps), offset, fps)
    if any(key[k] != view[k] for k in ("t", "ease")):
        return False
    key.update(view)
    sync_endpoints(clip, group_id)
    return expected == after


def view_change(before, after, idx, setting, offset, fps):
    """Allow just the active pose or stabilization switches to change."""
    from copy import deepcopy

    expected = deepcopy(before)
    previous = timeline.tracks(expected)[0][idx]
    current = timeline.tracks(after)[0][idx]
    if setting in SWITCHES:
        for field in SWITCHES.values():
            previous[field] = current[field]
    elif previous.get("static_view"):
        if not current.get("static_view"):
            return False
        key = previous["static_view"]
        pose = current["static_view"]
        if setting in FIELDS:
            fields = {setting}
        elif setting in ("zoom_plus", "zoom_minus"):
            fields = {"fov", "distortion"}
        elif setting in PRESETS:
            fields = {"pitch", "fov", "distortion"}
        else:
            return False
        key.update({name: pose[name] for name in fields})
    else:
        key = key_at(previous, offset, fps)
        pose = key_at(current, offset, fps)
        if key["t"] != pose["t"] or key["ease"] != pose["ease"]:
            return False
        key.update(pose)
    return expected == after


def active(st, pid, expected_frame, group_id=None, *, pose=False):
    player = Player(st, pid)
    if player.running() or player.frame() != expected_frame:
        raise gui.StudioError("Pause at the expected frame first")
    old = draft.summarize(draft.load(pid)[1])
    clips = timeline.layer_video(old)
    idx, clip, start, _ = timeline.clip_at({"tracks": [{"clips": clips}]}, expected_frame, player.fps)
    linked = pose and group_id is not None and clip.get("view_mode") == "free view"
    mode = "free view" if group_id is None or linked else "camera view"
    if group_id is None and clip.get("view_mode") == "direction lock":
        if clip.get("keyframe_groups"):
            raise gui.StudioError("Use Direction Lock without tracking or linked groups")
        mode = "direction lock"
    selected = layer_selection(st, player, old)
    if clip.get("view_mode") != mode or selected[1] != [idx]:
        raise gui.StudioError(f"Select the {mode} shot under the playhead with dji_select_clip")
    offset = expected_frame-start
    (pose_view if pose else region_view)(clip, group_id, offset, player.fps)
    ui.inspector(st, pid, "video")
    controls = switches(st)
    if mode == "direction lock":
        left, _, right, top = ui._header(st)
        mode_label(st.ocr((left, top+round(44*player.scale), right, top+round(80*player.scale)), 3), mode)
    return player, old, clips, idx, offset, controls


def reveal_zoom(st, player, old, idx, controls, frame, original):
    """Refresh a tooltip-covered Zoom row before a single relative click."""
    x, y = controls["rocksteady"]["box"][:2]
    scale = player.scale
    area = x+round(189*scale), y+round(186*scale), x+round(232*scale), y+round(215*scale)

    def verify(selection):
        player.check()
        if (player.running() or player.frame() != frame or st.overlay() or st.dialogs()
                or layer_selection(st, player, old)[1] != selection or draft.load(player.pid)[1] != original):
            raise gui.StudioError(ui.STALE)

    for attempt in range(2):
        if attempt:
            verify([idx])
            timeline.select_layer(st, player, old, [])
            verify([])
            timeline.select_layer(st, player, old, [timeline.layer_video(old)[idx]["clip_id"]])
            ui.inspector(st, player.pid, "video")
            verify([idx])
            if switches(st) != controls:
                raise gui.StudioError(ui.STALE)
        for text, box in st.ocr(area, 4):
            center = ui.center(box)[1]
            if abs(center-y-201*scale) <= 4*scale and sum(c.isdigit() for c in text) >= 2:
                return
    raise gui.StudioError("Cannot verify the Zoom number between the magnifiers")


def lens_changed(old, new, sign):
    return (all(old[k] == new[k] for k in ("t", "yaw", "pitch", "roll", "ease"))
            and sign*(new["fov"] - old["fov"]) > 0)


def change(st, pid, expected_frame, setting, value, group_id=None, *, via="control"):
    from . import native

    if via not in ("control", "input"):
        raise ValueError("Choose control or input")
    typed = via == "input"
    if typed:
        from . import player_zoom, view_input

        text, steps = view_input.plan(setting, value)
    if setting == "reset_static":
        if group_id is not None or value is not None:
            raise ValueError("Omit group_id and value for a static reset")
        return reset_static(st, pid, expected_frame)
    if group_id is not None and setting in SWITCHES:
        raise ValueError("Grouped keys do not control stabilization")
    player, old, clips, idx, offset, controls = active(st, pid, expected_frame, group_id, pose=True)
    clip = pose_view(clips[idx], group_id, offset, player.fps)
    snapshot = None
    details = {}
    if typed:
        if player.scale != 1:
            raise gui.StudioError("Use 100% Windows scaling for direct framing entry")
        details.update(via="input", edits=0)
    if group_id is not None and clip["view_mode"] == "free view":
        from . import move_key, movement

        doc = draft.load(pid)[1]
        if draft.summarize(doc) != old:
            raise gui.StudioError(ui.STALE)
        snapshot = movement_snapshot(doc, clips[idx], group_id, offset, player.fps)
        details.update(movement_id=group_id, frame=expected_frame)
    x, y, _, _ = controls["rocksteady"]["box"]
    scale = player.scale
    magnifier = setting in ("zoom_plus", "zoom_minus")
    static = setting not in SWITCHES and group_id is None and bool(clip.get("static_view"))
    locked = clip.get("view_mode") == "direction lock"
    if locked:
        if setting in SWITCHES:
            raise ValueError("Studio locks RockSteady and horizon leveling in Direction Lock")
        details["view_mode"] = "direction lock"
    if static:
        details["scope"] = "static"
        details["previous"] = clip["static_view"]
    if setting in SWITCHES:
        if type(value) is not bool:
            raise ValueError("Set the switch to true or false")
        control = controls[setting]
        if not control["enabled"] or control.get("checked") != clip[SWITCHES[setting]]:
            raise gui.StudioError("Switch unavailable or still saving. Enable RockSteady before horizon leveling.")
        point = ui.center(control["box"]) if setting == "horizon" else (x+round(7*scale), ui.center(control["box"])[1])
    else:
        key = pose_at(clip, offset, player.fps)
        if magnifier and value is None:
            dx, dy = (244 if setting == "zoom_plus" else 178), 201
        elif setting in PRESETS and value is None:
            dx, dy = PRESETS[setting][0], 135
        elif typed:
            dx, dy = FIELDS[setting][:2]
        elif setting in FIELDS:
            dx, dy = FIELDS[setting][:2]
            current = key[setting]
            if (static or group_id is not None) and value != current:
                # Static and grouped fields scrub relative to their displayed precision.
                current = round(current, 2 if setting == "distortion" else 1)
            steps = delta(setting, value, current)
            if (static or group_id is not None) and not steps and value != key[setting]:
                raise ValueError("The inspector already displays this value. No drag is possible")
        else:
            raise ValueError("Choose a supported setting. Omit value for a preset.")
        # Require the visible Zoom section at the expected height before using the field grid.
        region = (x, y+round(183*scale), x+round(95*scale), y+round(216*scale))
        if not any(label.lower() == "zoom" for label, _ in st.ocr(region, 3)):
            # A lingering preset tooltip can obscure Zoom. Check the FOV caption instead.
            region = (x, y+round(244*scale), x+round(129*scale), y+round(275*scale))
            if not any("fov" in label.lower() for label, _ in st.ocr(region, 3)):
                raise gui.StudioError("Cannot confirm the manual framing layout")
        point = x+round(dx*scale), y+round(dy*scale)

    # The movement snapshot already captured every raw node before reading
    # the inspector. Use the same revision even for a no-op numeric request.
    original = draft.load(pid)[1]
    if draft.summarize(original) != old or snapshot and move_key.nodes(original) != snapshot[0]:
        raise gui.StudioError(ui.STALE)
    layers = native.tracking_layers(original, old)
    if typed:
        _, target = player_zoom.resolve(original, old, clip["clip_id"], expected_frame, group_id,
                                        player.fps, layers=True)
        before_input = view_input.capture(original, clip["clip_id"], target, setting)
        unchanged = abs(before_input[0][setting]-value) < .00004
    else:
        unchanged = not magnifier and verified(clip, offset, player.fps, setting, value)
    if unchanged:
        return {"status": "unchanged", "clip_id": clip["clip_id"], "setting": setting, **details}
    backup = str(draft.backup(pid))
    player.check()
    current_doc = draft.load(pid)[1]
    if (player.running() or player.frame() != expected_frame or switches(st) != controls
            or layer_selection(st, player, old)[1] != [idx] or current_doc != original):
        raise gui.StudioError(ui.STALE)
    if static or locked:
        channels = manual_channels(current_doc, clip["clip_id"], keys=not static, offset=static)
    if typed:
        def guard(expected=original):
            if (player.running() or player.frame() != expected_frame or switches(st) != controls
                    or layer_selection(st, player, old)[1] != [idx] or draft.load(pid)[1] != expected):
                raise gui.StudioError(ui.STALE)

        guard()
        try:
            details["edits"] = view_input.apply(st, player, point, text, steps, guard, original, before_input,
                                                clip["clip_id"], target, setting)
        except (gui.StudioError, COMError, ValueError, KeyError, IndexError, OSError) as exc:
            raise gui.StudioError(f"Unconfirmed {setting} input. Inspect the popup and saved shot before "
                                  f"retrying. {exc}. Backup: {backup}") from exc
    elif setting in FIELDS:
        # Studio's popup can silently parse fractional text as a different number.
        # Scrub the actual field instead and verify the saved keyframe.
        end = point[0] + round(steps*scale), point[1]
        ui.check_point(end, st.shot().size)
        ui._drag(st, st.hwnd, point, end)
    elif setting in PRESETS:
        # Presets are absolute. Retry missed clicks only until the preset icon turns red.
        d = round(14*scale)
        a, b = point
        for _ in range(4):
            player.check()
            if player.frame() != expected_frame or player.running() or layer_selection(st, player, old)[1] != [idx]:
                raise gui.StudioError(ui.STALE)
            if (static or locked or layers) and draft.load(pid)[1] != current_doc:
                break
            if snapshot:
                current_doc = draft.load(pid)[1]
                if draft.summarize(current_doc) != old or move_key.nodes(current_doc) != snapshot[0]:
                    break
            st._send(st.hwnd, *point, hover=.15 if snapshot else .03)
            time.sleep(.65)
            icon = st.shot().crop((a-d, b-d, a+d, b+d))
            colors = icon.convert("RGB").getcolors(maxcolors=icon.width*icon.height)
            if sum(n for n, (r, g, _) in colors if r > 170 and g < 100) > 5:
                break
    elif magnifier:
        reveal_zoom(st, player, old, idx, controls, expected_frame, original)
        player.check()
        if (player.running() or player.frame() != expected_frame or switches(st) != controls
                or layer_selection(st, player, old)[1] != [idx] or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.18)
    else:
        st.click(*point)
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            saved_doc = draft.load(pid)[1]
            if typed and saved_doc == original:
                continue
            saved = draft.summarize(saved_doc)
            rows = timeline.tracks(saved)
        except (ValueError, OSError):
            continue
        if len(rows) != len(timeline.tracks(old)) or len(rows[0]) != len(clips):
            break
        updated = pose_view(rows[0][idx], group_id, offset, player.fps)
        if updated["clip_id"] != clip["clip_id"] or native.tracking_layers(saved_doc, saved) != layers:
            break
        if static and not updated.get("static_view"):
            break
        if (static or locked) and manual_channels(saved_doc, clip["clip_id"], keys=not static, offset=static) != channels:
            break
        if magnifier:
            changed = lens_changed(key, pose_at(updated, offset, player.fps), 1 if setting == "zoom_plus" else -1)
        else:
            changed = verified(updated, offset, player.fps, setting, value)
        if changed:
            if typed:
                actual = view_input.capture(saved_doc, clip["clip_id"], target, setting)
                if not view_input.matches(before_input, actual, setting, value):
                    break
            if group_id is not None and not region_change(old, saved, idx, group_id, offset, player.fps,
                                                         key_at(updated, offset, player.fps)):
                break
            if group_id is None and not view_change(old, saved, idx, setting, offset, player.fps):
                break
            if snapshot:
                if not movement_pose_changed(snapshot, move_key.nodes(saved_doc), group_id, setting):
                    break
                details["joins"] = movement.joins(rows[0][idx], player.fps, group_id)
            # A tooltip or the player may be recreated during a save. Only repeat
            # this read-only check, never the gesture that produced the edit.
            try:
                if ui.editor(st, pid) != player.state:
                    raise gui.StudioError(ui.STALE)
            except COMError:
                continue
            return {"status": "verified", "clip_id": clip["clip_id"], "setting": setting,
                    **details, "rocksteady": updated["stabilize"], "horizon": updated["horizon_correct"],
                    "view": None if setting in SWITCHES else pose_at(updated, offset, player.fps),
                    "backup": backup}
    raise gui.StudioError(f"Unconfirmed {setting}. Inspect the saved clip before retrying. Backup: {backup}")


Animation = Literal["previous", "next", "apply_all", "none", "smooth", "fast_in_slow_out", "slow_in_fast_out",
                    "fast_in_fast_out", "slow_in_slow_out", "linear"]
# Studio grid position and saved outgoing interpolation code.
EASING = {"none": (0, 0), "smooth": (1, 3), "fast_in_slow_out": (2, 8), "slow_in_fast_out": (3, 7),
          "fast_in_fast_out": (4, 37), "slow_in_slow_out": (5, 9), "linear": (6, 1)}


EASING_BY_INDEX = {index: code for index, code in EASING.values()}


def neighbors(clip, frame, fps):
    if (clip.get("speed_type") == 3 or clip.get("speed", 1) != 1 or clip.get("keyframe_groups")):
        raise gui.StudioError("Use an untracked normal-speed shot")
    start, end = [round(t*fps) for t in clip["timeline"]]
    points = [start + round(k["t"]*fps) for k in clip["keyframes"]]
    visible = sorted(p for p in points if start <= p < end)
    if len(set(visible)) != len(visible):
        raise gui.StudioError("More than one keyframe per frame")
    return (max((p for p in visible if p < frame), default=None),
            min((p for p in visible if p > frame), default=None), frame in visible)


def motion_navigation(clip, fps):
    """Include the visible diamonds of linked presets for Previous and Next only."""
    from . import movement

    if clip.get("view_mode") != "free view":
        raise gui.StudioError("Select the Free View shot with camera movements")
    keys = list(clip["keyframes"])
    start = round(clip["timeline"][0]*fps)
    manual = [start+round(k["t"]*fps) for k in keys]
    owners = {}
    for first, last, group in movement.group_ranges(clip, fps):
        if any(first <= frame <= last for frame in manual):
            raise gui.StudioError("Cannot navigate a manual key overlapping a camera movement")
        for key in group["keyframes"]:
            owners[start+round(key["t"]*fps)] = group["id"]
            keys.append(key)
    return dict(clip, keyframes=keys, keyframe_groups=[]), owners


def all_keys(clips):
    modes = {c.get("view_mode") for c in clips}
    if (modes not in ({"free view"}, {"direction lock"})
            or any(c.get("keyframe_groups") or c.get("speed_type") == 3
                   or c.get("speed", 1) != 1 or not c.get("keyframes") for c in clips)):
        raise gui.StudioError("Apply all requires normal-speed manual keys in one shared perspective")
    return [k for c in clips for k in c["keyframes"]]


def animation_channels(doc, ids, *, layered=False, group_id=None):
    """Preserve the other channels and all underlying nodes on layered timelines."""
    from . import move_key

    channels = timeline.history_nodes(doc) if layered else move_key.nodes(doc).copy()
    for cid in ids:
        channel = move_key.channel(doc, cid, group_id)
        node = channels.get(channel, {})
        mode = channels.get(cid, {}).get("view_type", 0) if layered else 1
        if group_id is not None:
            parent = channels.get(channels.get(cid, {}).get("viewing_kfs_id"), {})
            if (mode != 2 or parent.get("parent_id") != cid or parent.get("view_type") != 2
                    or node.get("parent_id") != parent.get("id") or node.get("type") != 3
                    or node.get("__type__") != "PanoramaKeyframeGroup" or not node.get("keyframes")
                    or sum(r.get("g") == group_id for r in parent.get("group_refs", [])) != 1):
                raise gui.StudioError("Cannot verify the Camera View animation keys")
        elif (node.get("parent_id") != cid or mode not in (0, 1) or node.get("view_type", 0) != mode
              or node.get("__type__") != "PanoramaViewKeyframes" or not node.get("keyframes")):
            raise gui.StudioError("Cannot verify the active animation keys")
        frames = [{k: v for k, v in key.items() if k != "e"} for key in node["keyframes"]]
        channels[channel] = dict(node, keyframes=frames)
    if layered:
        return channels
    views = {n["id"]: n for n in doc["data"]["nodes"] if n["__type__"] == "PanoramaViewData"}
    return channels, views


def confirm_animation(st, pid, state, expected, result, backup, protected=None):
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            saved = draft.load(pid)[1]
            if draft.summarize(saved) == expected and not st.overlay() and ui.editor(st, pid) == state:
                ids = result.get("clip_ids", [result["clip_id"]])
                if protected and animation_channels(saved, ids, layered=len(expected["tracks"]) > 1,
                                                    group_id=result.get("group_id")) != protected:
                    break
                return {**result, "status": "verified", "backup": backup}
        except (OSError, ValueError, COMError):
            continue
    raise gui.StudioError(f"Unconfirmed animation. Check the saved interval. Backup: {backup}")


def animation(st, pid, expected_frame, command, group_id=None):
    if group_id is not None and command == "apply_all":
        raise ValueError("Choose a single Camera View region interval")
    player, old, clips, idx, offset, controls = active(st, pid, expected_frame, group_id)
    clip, scale = region_view(clips[idx], group_id, offset, player.fps), player.scale
    owners = {}
    if command in ("previous", "next") and clip.get("keyframe_groups"):
        clip, owners = motion_navigation(clip, player.fps)
    prev, following, on_key = neighbors(clip, expected_frame, player.fps)
    x, y, _, _ = controls["rocksteady"]["box"]

    def point(dx, dy):
        return x+round(dx*scale), y+round(dy*scale)

    layered = len(old["tracks"]) > 1
    original = draft.load(pid)[1]
    if draft.summarize(original) != old:
        raise gui.StudioError(ui.STALE)

    def guard():
        player.check()
        if (player.running() or player.frame() != expected_frame or switches(st) != controls
                or layer_selection(st, player, old)[1] != [idx] or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)

    if command in ("previous", "next"):
        goal = prev if command == "previous" else following
        if goal is None:
            raise ValueError(f"No {command} keyframe inside this clip")
        area = (*point(0, 74), *point(150, 113))
        if not any("manual" in label.lower() for label, _ in st.ocr(area, 3)):
            raise gui.StudioError("Cannot confirm the manual framing controls")
        guard()
        st._send(st.hwnd, *point(182 if command == "previous" else 222, 93), hover=.03)
        time.sleep(.5)
        player.check()
        if player.frame() == expected_frame:
            # A second relative click risks skipping a key. Use an absolute seek.
            guard()
            player.move(goal)
        player.check()
        if (player.frame() != goal or player.running() or draft.load(pid)[1] != original
                or layer_selection(st, player, old)[1] != [idx]):
            raise gui.StudioError("Keyframe navigation did not preserve the selected shot and expected position")
        result = {"status": "verified", "frame": goal, "clip_id": clip["clip_id"]}
        if owners:
            result["movement_id"] = owners.get(goal)
        return result

    if prev is None or following is None or on_key:
        raise ValueError("Position the playhead strictly between two keyframes")
    key_offset = prev - (expected_frame-offset)
    current = key_at(clip, key_offset, player.fps)["ease"]
    result = {"clip_id": clip["clip_id"], "from_frame": prev, "to_frame": following}
    from . import animation_grid

    apply_all = command == "apply_all"
    if apply_all:
        keys = all_keys(clips)
        result.update(ease=current, affected_keys=len(keys), clip_ids=[c["clip_id"] for c in clips])
        if all(k["ease"] == current for k in keys):
            return {**result, "status": "unchanged"}
    else:
        index, code = EASING[command]
        result.update(ease=code)
        if current == code:
            return {**result, "status": "unchanged"}

    protected = None
    if layered or clip.get("view_mode") == "direction lock":
        ids = result.get("clip_ids", [clip["clip_id"]])
        if group_id is not None:
            result["group_id"] = group_id
        protected = animation_channels(original, ids, layered=layered, group_id=group_id)

    def verify():
        player.check()
        if (player.running() or player.frame() != expected_frame or draft.load(pid)[1] != original
                or layer_selection(st, player, old)[1] != [idx]):
            raise gui.StudioError(ui.STALE)

    with animation_grid.reveal(st, player, (x, y), guard) as read:
        origin, selected = read()
        if EASING_BY_INDEX[selected] != current:
            raise gui.StudioError("Studio's active curve differs from the saved outgoing key")
        if apply_all:
            target = animation_grid.apply_all_point(st, origin, scale)
        else:
            target = animation_grid.point(origin, scale, index)
        ui.check_point(target, st.shot().size)
        backup = str(draft.backup(pid))
        for _ in range(4):
            if read() != (origin, selected):
                raise gui.StudioError(ui.STALE)
            if apply_all and animation_grid.apply_all_point(st, origin, scale) != target:
                raise gui.StudioError(ui.STALE)
            verify()
            st._send(st.hwnd, *target, hover=.06)
            time.sleep(.8)
            if st.overlay() or st.dialogs() or draft.load(pid)[1] != original:
                break
            if not apply_all and animation_grid.highlighted(st.shot(), origin, scale, index):
                break
        if apply_all:
            for key in keys:
                key["ease"] = current
        else:
            key_at(clip, key_offset, player.fps)["ease"] = code
            if group_id is not None:
                sync_endpoints(clips[idx], group_id)
        return confirm_animation(st, pid, player.state, old, result, backup, protected)


def reset_arrow(st, player, old, idx, controls, expected_frame, original):
    """Press the native reset only while the same complete draft is still saved."""
    pid = player.pid
    x, y, _, _ = controls["rocksteady"]["box"]
    scale = player.scale
    area = (x, y+round(74*scale), x+round(150*scale), y+round(113*scale))
    if not any("manual" in label.lower() for label, _ in st.ocr(area, 3)):
        raise gui.StudioError("Cannot confirm manual framing")
    point = x+round(245*scale), y+round(93*scale)
    backup = str(draft.backup(pid))
    for _ in range(4):
        player.check()
        if (player.running() or player.frame() != expected_frame or switches(st) != controls
                or layer_selection(st, player, old)[1] != [idx]):
            raise gui.StudioError(ui.STALE)
        if draft.load(pid)[1] != original:
            break
        a, b = point
        d = round(9*scale)
        if st.shot().crop((a-d, b-d, a+d, b+d)).convert("L").getextrema()[1] < 105:
            break
        st._send(st.hwnd, *point, hover=.03)
        time.sleep(.75)
    return backup


def reset_static(st, pid, expected_frame):
    from . import native

    player, old, clips, idx, offset, controls = active(st, pid, expected_frame)
    clip = clips[idx]
    if clip.get("keyframes") or clip.get("keyframe_groups") or not clip.get("static_view"):
        raise gui.StudioError("Static reset requires Free View or Direction Lock without any keys or groups")
    previous = pose_at(clip, offset, player.fps)
    original = draft.load(pid)[1]
    if draft.summarize(original) != old:
        raise gui.StudioError(ui.STALE)
    cid = clip["clip_id"]
    layers = native.tracking_layers(original, old)
    channels = static_channels(original, cid)
    nodes, _ = channels
    ref = "dir_lock_view_id" if clip["view_mode"] == "direction lock" else "freedom_view_id"
    view = nodes[nodes[cid][ref]]
    result = {"clip_id": cid, "setting": "reset_static", "scope": "static", "previous": previous}
    neutral = draft._kf_out({}, 0)
    if previous == neutral:
        return {**result, "status": "unchanged", "view": previous}
    if view.get("view_param") != [0, 0, 0, 60, 1]:
        raise gui.StudioError("Cannot verify a reset from a nonstandard base view")
    backup = reset_arrow(st, player, old, idx, controls, expected_frame, original)
    clip["static_view"] = neutral
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.35)
        saved = draft.load(pid)[1]
        if saved == original:
            continue
        if (draft.summarize(saved) == old and static_channels(saved, cid) == channels
                and native.tracking_layers(saved, old) == layers
                and ui.editor(st, pid) == player.state and player.frame() == expected_frame):
            return {**result, "status": "verified", "view": neutral, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed static reset. Check the shot before retrying. Backup: {backup}")


def clear_keys(st, pid, expected_frame, clip_id, expected_keys):
    """The circular arrow in Manual Framing deletes every key on the selected clip."""
    from . import native

    player, old, clips, idx, _, controls = active(st, pid, expected_frame)
    clip = clips[idx]
    if (clip["clip_id"] != clip_id or expected_keys < 1 or len(clip["keyframes"]) != expected_keys
            or clip.get("keyframe_groups")):
        raise gui.StudioError("Confirm the selected, untracked clip ID and current number of keys")
    original = draft.load(pid)[1]
    if draft.summarize(original) != old:
        raise gui.StudioError(ui.STALE)
    layers = native.tracking_layers(original, old)
    protect = bool(layers) or clip["view_mode"] == "direction lock"
    if protect:
        channels = manual_channels(original, clip_id, keys=True, offset=True)
    backup = reset_arrow(st, player, old, idx, controls, expected_frame, original)
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            saved = draft.load(pid)[1]
            new = draft.summarize(saved)
        except (ValueError, OSError):
            continue
        if new == old:
            continue
        if (native.tracking_layers(saved, new) != layers
                or protect and manual_channels(saved, clip_id, keys=True, offset=True) != channels):
            break
        rows = timeline.tracks(new)
        if len(rows) != len(timeline.tracks(old)) or len(rows[0]) != len(clips):
            break
        view = rows[0][idx].get("static_view")
        clip["keyframes"] = []
        if view:
            clip["static_view"] = view
        if new == old and ui.editor(st, pid) == player.state:
            return {"status": "verified", "clip_id": clip_id, "removed": expected_keys,
                    "static_view": view, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed key removal. Check the saved clip. Backup: {backup}")


Perspective = Literal["free_view", "camera_view", "direction_lock"]
MODES = ("camera view", "free view", "direction lock")


def mode_label(lines, name):
    hits = [box for text, box in lines if gui.matches(name, text)]
    if len(hits) != 1:
        raise gui.StudioError(f"Cannot identify a unique {name} option")
    return hits[0]


def perspective_choices(st, box, scale):
    """Match all three labels in one snapshot, excluding the lens icons and check mark."""
    left, top, right, bottom = box
    image = st.shot()
    for inset in (43, 51):
        # The Spanish menu can start six pixels to the left of the original layout.
        lines = st.ocr((left+round(inset*scale), top, right-round(45*scale), bottom), 3, image=image)
        hits = {name: [r for t, r in lines if gui.matches(name, t)] for name in MODES}
        if any(len(rows) > 1 for rows in hits.values()):
            raise gui.StudioError("Ambiguous perspective menu")
        if not all(hits.values()):
            continue
        choices = {name: rows[0] for name, rows in hits.items()}
        centers = [ui.center(r)[1] for r in choices.values()]
        if any(not 45*scale <= b-a <= 65*scale for a, b in zip(centers, centers[1:])):
            raise gui.StudioError("Unexpected perspective option order or spacing")
        return choices
    raise gui.StudioError("Cannot verify all three Studio perspectives")


def video_layer(summary, *, layers=False):
    """Resolve the picture row without treating a soundtrack as a second video layer."""
    rows = timeline.tracks(summary)
    tracks = summary["tracks"]
    if layers and len(rows) != len(tracks):
        raise gui.StudioError("Use populated tracks so each visible row can be verified")
    if len(rows) == 1 and rows[0] and all(c["type"] in ("VideoClip", "PanoramaVideo") for c in rows[0]):
        return rows[0]
    if len(tracks) == 2 or layers and len(tracks) > 2:
        video = timeline.audio_track(summary, tracks[0]["id"], layers=layers)
        if all(c.get("audio") and not c["audio"]["extracted"] for t in tracks[1:] for c in t["clips"]):
            return video["clips"]
    if layers:
        raise gui.StudioError("Use one video track with independent audio clips only")
    raise gui.StudioError("Use one video track with at most one independent soundtrack")


def video_index(summary, clip_id, *, layers=False):
    """Match one named video target without selecting or editing the soundtrack."""
    clips = timeline.layer_video(summary) if layers else video_layer(summary)
    index, = selection_indices(clips, [clip_id])
    return index


def video_drop(summary, position, *, layers=False):
    """Use the leading icon on mixed tracks, even on a 22-pixel band."""
    left, top = position
    clips = timeline.layer_video(summary) if layers else video_layer(summary)
    mixed = any(c["type"] == "VideoClip" for c in clips)
    return left+(10 if mixed else 30), top+35


def layer_selection(st, player, summary):
    """Report video headers only when no title or audio strip is selected."""
    if not any(t["type"] == 3 for t in summary["tracks"]):
        return video_selection(st, summary, player.scale)
    from . import title_range

    clips = timeline.layer_video(summary)
    _, _, _, ids, boxes, _ = title_range.locate(st, player, summary)
    if set(ids).difference(c["clip_id"] for c in clips):
        raise gui.StudioError("Select only the video clip and deselect all titles and audio")
    return boxes, selection_indices(clips, ids)


def video_selection(st, summary, scale, *, overlay_bottom=None):
    clips = video_layer(summary, layers=True)
    boxes, selected = selection(st, clips, scale, allow_flat=True, overlay_bottom=overlay_bottom)
    tracks = summary["tracks"]
    if len(tracks) > 1:
        image = st.shot()
        if len(tracks) > 2:
            from . import audio_layers
            bands, _ = audio_layers.inspect(image, boxes, tracks, scale)
        else:
            timeline.check_pair(image, boxes[0][1], scale, tracks)
            bands = audio_bands(image, boxes[0][1]+81, tracks[1]["clips"])
        if any(active for _, active in bands):
            raise gui.StudioError("Deselect the independent audio track and select only the video clip")
    return boxes, selected


def osv_header(box, clips):
    """Mixed-track selection uses the leading icon, 14 px before the OSV mode label."""
    if any(c["type"] == "VideoClip" for c in clips):
        return box[0]+14, box[1], box[2]+14, box[3]
    return box


def perspective_changed(before, after, ids, target):
    """A mode switch can expose a different key channel. Keep all other saved fields."""
    from copy import deepcopy

    actual = deepcopy(after)
    rows, old = timeline.tracks(actual), timeline.tracks(before)
    if not rows or len(rows[0]) != len(old[0]):
        return False
    seen = []
    for a, b in zip(old[0], rows[0]):
        if a["clip_id"] not in ids:
            continue
        if a["type"] != "PanoramaVideo" or b.get("view_mode") != target:
            return False
        seen.append(a["clip_id"])
        if a["view_mode"] != target:
            for field in ("view_mode", "static_view", "keyframes", "keyframe_groups"):
                if field in a:
                    b[field] = a[field]
                else:
                    b.pop(field, None)
    return seen == ids and actual == before


def perspective(st, pid, clip_id, mode, apply_all, via="inspector"):
    """Select a native perspective. A separate button propagates the active mode across clips."""
    if via not in ("inspector", "timeline") or via == "timeline" and apply_all:
        raise ValueError("Choose inspector or timeline. Apply all requires the inspector")
    player = Player(st, pid)
    from . import move_key, native

    target = mode.replace("_", " ")
    original = draft.load(pid)[1]
    old = draft.summarize(original)
    clips = timeline.layer_video(old)
    if target not in MODES or player.running():
        raise gui.StudioError("Pause and select a visible OSV shot on one track")
    if apply_all and any(c["type"] != "PanoramaVideo" for c in clips):
        raise ValueError("Apply all requires an OSV-only video track")
    boxes, selected = layer_selection(st, player, old)
    if (len(selected) != 1 or clips[selected[0]]["clip_id"] != clip_id
            or clips[selected[0]]["type"] != "PanoramaVideo"):
        raise gui.StudioError("Select the specified clip with dji_select_clip")
    idx = selected[0]
    current = clips[idx]["view_mode"]
    if current not in MODES or (apply_all and current != target):
        raise gui.StudioError("Apply all requires the selected shot to already have the requested mode")
    ids = [c["clip_id"] for c in clips]
    desired = [target if apply_all or j == idx else c.get("view_mode") for j, c in enumerate(clips)]
    result = {"mode": target, "clip_ids": ids if apply_all else [clip_id]}
    if desired == [c.get("view_mode") for c in clips]:
        return {**result, "status": "unchanged"}

    # Selecting a shot does not move the playhead. Studio can show the title
    # while leaving both the badge arrow and the inspector dropdown disabled.
    start, end = (round(t*player.fps) for t in clips[idx]["timeline"])
    frame = player.frame()
    if not start <= frame < end:
        raise gui.StudioError(f"Seek with dji_player to a frame from {start} through {end-1} "
                              "inside the selected shot before changing perspective")
    if via == "timeline":
        from . import perspective_badge

        return perspective_badge.change(st, player, old, idx, target)
    layers = native.tracking_layers(original, old)
    channels = move_key.nodes(original)
    ui.inspector(st, pid, "video")
    scale = player.scale
    # Opening Video can add a dropdown arrow to the timeline badge. Recheck
    # the selected shot and its anchor before recording the new width.
    refreshed, active_ids = layer_selection(st, player, old)
    if active_ids != selected or [b[:2] for b in boxes] != [b[:2] for b in refreshed]:
        raise gui.StudioError(ui.STALE)
    boxes = refreshed
    left, _, right, top = ui._header(st)
    def region(start, end):
        return left, top+round(start*scale), right, top+round(end*scale)

    area = region(44, 80)
    label = mode_label(st.ocr(area, 3), current)
    backup = str(draft.backup(pid))
    player.check()
    if (player.running() or player.frame() != frame or layer_selection(st, player, old) != (boxes, selected)
            or draft.load(pid)[1] != original):
        raise gui.StudioError(ui.STALE)
    if apply_all:
        point = ui.center(mode_label(st.ocr(region(8, 44), 3), "apply all"))
        for _ in range(3):
            player.check()
            if (player.running() or player.frame() != frame or layer_selection(st, player, old)[1] != selected
                    or draft.load(pid)[1] != original):
                raise gui.StudioError(ui.STALE)
            st._send(st.hwnd, *point, hover=.03)
            # A toast appears in the main window on some versions and an overlay on others.
            for _ in range(10):
                time.sleep(.1)
                if st.overlay() or st.dialogs() or draft.summarize(draft.load(pid)[1]) != old:
                    break
            else:
                continue
            break
    else:
        for _ in range(3):
            player.check()
            if player.running() or player.frame() != frame or draft.load(pid)[1] != original:
                raise gui.StudioError(ui.STALE)
            st._send(st.hwnd, *ui.center(label), hover=.03)
            time.sleep(.4)
            if st.dialogs() or st.overlay():
                break
        for _ in range(3):
            dialogs = st.dialogs()
            if (len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem" or st.overlay()
                    or draft.open_project_ids() != [pid] or st.rect() != player.state[4]):
                raise gui.StudioError("Cannot verify the Studio perspective dropdown")
            choices = perspective_choices(st, region(81, 252), scale)
            if (st.overlay() or [c.ClassName for c in st.dialogs()] != ["QQuickPopupItem"]
                    or st.rect() != player.state[4] or draft.open_project_ids() != [pid]
                    or player.running() or player.frame() != frame or draft.load(pid)[1] != original):
                raise gui.StudioError(ui.STALE)
            st._send(st.hwnd, *ui.center(choices[target]), hover=.03)
            time.sleep(.5)
            if not st.dialogs() or st.overlay():
                break
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            saved = draft.load(pid)[1]
            new = draft.summarize(saved)
            # The success notification can briefly remain as a Qt dialog after its overlay disappears.
            if st.dialogs():
                continue
            if (perspective_changed(old, new, result["clip_ids"], target) and not st.overlay()
                    and ui.editor(st, pid) == player.state):
                updated = move_key.nodes(saved)
                if (player.running() or player.frame() != frame or native.tracking_layers(saved, new) != layers
                        or any(updated.get(k) != v for k, v in channels.items())):
                    break
                mode_label(st.ocr(area, 3), target)
                return {**result, "status": "verified", "frame": frame, "via": via, "backup": backup}
        except (ValueError, OSError, COMError, gui.StudioError):
            continue
    raise gui.StudioError(f"Unconfirmed perspective. Check the active mode. Backup: {backup}")
