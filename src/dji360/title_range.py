"""Select, slide and trim Studio's native text strip above a video track."""
from __future__ import annotations

from copy import deepcopy
import time
from typing import Literal

from . import audio_range, draft, framing, gui, studio_ui as ui, timeline, titles

Action = Literal["move", "start", "end", "split"]


def plan(before, cid, action, start, end, frame, fps):
    item = titles.title(before, cid)
    video = before["tracks"][0]["clips"]
    if (not cid or item.get("clip_id") != cid or not video or before["markers"]
            or not all(c["type"] in ("VideoClip", "PanoramaVideo") for c in video)):
        raise ValueError("Confirm the title ID on a video timeline without markers")
    if (any(type(i) is not int for i in (start, end, frame)) or not 0 <= start < end
            or timeline.ranges([item], fps) != [(start, end)] or action not in ("move", "start", "end", "split")):
        raise ValueError("Confirm the title start and exclusive end in timeline frames")
    if action == "split":
        if not start < frame < end:
            raise ValueError("Choose a frame inside the title")
        return (start, frame), (frame, end)
    left = start if action == "end" else frame
    right = {"move": frame+end-start, "start": end, "end": frame}[action]
    if not 0 <= left < right <= round(video[-1]["timeline"][1]*fps):
        raise ValueError("Keep the full title inside the video")
    row, = [t for t in before["tracks"][1:] if item in t["clips"]]
    intervals = timeline.ranges(row["clips"], fps)
    i = row["clips"].index(item)
    if (i and intervals[i-1][1] > left) or (i+1 < len(intervals) and intervals[i+1][0] < right):
        raise ValueError("Keep the title between its neighbors on this track")
    return left, right


def verified(original, saved, cid, limits, fps):
    """Match both raw microsecond intervals, preserving title styling and every other node."""
    old = {i["id"]: i for i in original["data"]["nodes"]}
    new = {i["id"]: i for i in saved["data"]["nodes"]}
    if (len(old) != len(original["data"]["nodes"]) or len(new) != len(saved["data"]["nodes"])
            or old.keys() != new.keys() or old[cid]["__type__"] != "TextClip"):
        return False
    tid = old[cid]["parent_id"]
    track = new[tid]
    indices = [i for i, link in enumerate(old[tid]["clips"]) if link["id"] == cid]
    if track.get("type") != 3 or len(indices) != 1 or len(track.get("clips", [])) <= indices[0]:
        return False
    link = track["clips"][indices[0]]
    interval = [link.get("s", 0), link.get("e")]
    if (link.get("id") != cid or new[cid].get("time_range") != interval
            or any(type(t) is not int or abs(t-round(f*1e6/fps)) > 2 for t, f in zip(interval, limits))):
        return False
    expected = deepcopy(old)
    expected[cid]["time_range"] = interval
    ref = expected[tid]["clips"][indices[0]]
    ref["e"] = interval[1]
    if interval[0]:
        ref["s"] = interval[0]
    else:
        ref.pop("s", None)
    return expected == new


def strips(image, top, rows, frame, cursor):
    """Match the visible title rows bottom-up against one common ruler."""
    if not rows or top < 45+32*(len(rows)-1) or top >= image.height:
        raise gui.StudioError("Show every text track above the video")
    pixels = image.load()

    def teal(x, y):
        r, g, b = pixels[x, y][:3]
        return r < 65 and g > 100 and b > 90 and g > b

    layers = []
    anchors = [(frame, cursor)]
    for index, row in enumerate(rows):
        y = top-32*index
        cols = {x for x in range(84, image.width) if teal(x, y-31) and teal(x, y-32)}
        if not row or not cols or max(cols) >= image.width-8:
            raise gui.StudioError("Zoom to show every complete native title")
        edge = max(cols)
        lit = sum(min(pixels[x, y-17][:3]) > 200 for x in range(edge-12, edge))
        anchors.append((row[-1][2], edge+(3 if lit >= 10 else 1)))
        layers.append((y, cols, row))
    f, x = max(anchors)
    scale = (x-84)/f if f > 0 else 0
    if scale < 1 or any(abs(84+f*scale-x) > 3 for f, x in anchors):
        raise gui.StudioError("Show the timeline from zero at one pixel per frame or more")

    bounds, selected = {}, []
    for y, cols, row in layers:
        remaining = cols.copy()
        previous = 0
        for cid, start, end in row:
            left, right = (round(84+f*scale) for f in (start, end))
            if (not cid or cid in bounds or start < previous or right-left < 38
                    or right >= image.width-6):
                raise gui.StudioError("Zoom to separate the titles and show both handles")
            core = range(left+6, right-6)
            if any(x not in cols and abs(x-cursor) > 1 for x in core):
                raise gui.StudioError("Text strip and saved title disagree")
            outlines = [sum(min(pixels[x, y+dy][:3]) > 200 for x in core)/len(core) for dy in (-35, -17)]
            if min(outlines) > .85:
                selected.append(cid)
            elif max(outlines) > .1:
                raise gui.StudioError("Ambiguous title selection outline")
            if start == previous and start and not any(
                    max(pixels[x, y-35][:3]) < 100 for x in range(left-4, left+5)):
                raise gui.StudioError("Cannot verify the cut between adjacent titles")
            remaining.difference_update(range(left-3, right+3))
            bounds[cid] = left, right, ((left+right)//2, y-25)
            previous = end
        if remaining:
            raise gui.StudioError("Unexpected text outside the saved title ranges")
    return bounds, selected


def band(image, top, start, end, frame, cursor):
    bounds, selected = strips(image, top, [[("title", start, end)]], frame, cursor)
    return bounds["title"], bool(selected)


def indicator(st, top, layers):
    inds = [i["box"] for i, c in ui.controls(st) if c.ClassName.startswith("FrameIndicator_")
            and i["role"] == "Button" and i["enabled"]]
    if len(inds) != 1:
        raise gui.StudioError("Show a single visible playhead")
    x, y, r, b = inds[0]
    if r-x != 9 or not y < top-40-32*(layers-1) < top < b:
        raise gui.StudioError("Cannot verify the playhead above the titles")
    return (x+r)//2


def locate(st, player, before):
    titles.items(before)
    clips = before["tracks"][0]["clips"]
    if player.scale != 1 or not clips or clips[0]["timeline"][0] != 0:
        raise gui.StudioError("Use 100% scaling with the video track starting at zero")
    boxes, active = framing.selection(st, clips, 1, allow_flat=True)
    first = 92 if any(c["type"] == "VideoClip" for c in clips) else 106
    top = boxes[0][1]
    if abs(boxes[0][0]-first) > 2:
        raise gui.StudioError("Show the complete title and video track from the start")
    rows = [[(c["clip_id"], a, z) for c, (a, z) in zip(t["clips"], timeline.ranges(t["clips"], player.fps))]
            for t in timeline.layer_rows(before, 3)[1:]]
    cursor = indicator(st, top, len(rows))
    im = st.shot()
    bounds, selected = strips(im, top, rows, player.frame(), cursor)
    ids = [clips[i]["clip_id"] for i in active]
    audio = timeline.layer_rows(before, 2)
    points = {}
    if len(audio) > 1:
        from . import audio_layers

        bands, _ = audio_layers.inspect(im, boxes, audio, player.scale)
        sounds = [c for t in audio[1:] for c in t["clips"]]
        for clip, (point, lit) in zip(sounds, bands, strict=True):
            points[clip["clip_id"]] = point
            if lit:
                ids.append(clip["clip_id"])
    selected_ids = set(ids+selected)
    ordered = [c["clip_id"] for t in before["tracks"] for c in t["clips"] if c["clip_id"] in selected_ids]
    return bounds, cursor, im.width, ordered, boxes, points


def marquee(image, before, state, ids, fps):
    """Match the saved order to physical lanes and find a rectangle touching exactly these clips."""
    from . import audio_layers

    rows = [t["clips"] for t in before["tracks"]]
    if not ids:
        raise ValueError("Choose clips for a selection rectangle")
    audio_layers.indices(rows, ids)
    bounds, cursor, _, _, boxes, sounds = state
    top = boxes[0][1]
    # Use the farthest title end as a ruler anchor to minimize rounding.
    text = titles.items(before)
    end, edge = max((round(c["timeline"][1]*fps), bounds[c["clip_id"]][1]) for c in text)
    scale = (edge-84)/end
    selected = set(ids)
    spans = []
    video_offset = 8 if any(c["type"] == "VideoClip" for c in rows[0]) else 22
    for row in rows:
        for i, clip in enumerate(row):
            cid = clip["clip_id"]
            a, b = [84+round(round(t*fps)*scale) for t in clip["timeline"]]
            if cid in bounds:
                a, b, (_, y) = bounds[cid]
                gap = y-12
            elif cid in sounds:
                mid, y = sounds[cid]
                if abs((a+b)/2-mid) > 5:
                    raise gui.StudioError("Audio and text disagree on the timeline scale")
                gap = y-30
            else:
                x = boxes[i][0]-video_offset
                if abs(x-a) > 4:
                    raise gui.StudioError("Video headers and title tracks disagree on the timeline scale")
                a, y, gap = x, top+18, top-6
            spans.append((cid in selected, a, b, y, gap))
    targets = [s for s in spans if s[0]]
    first = min(s[3] for s in targets)
    last = max(s[3] for s in targets)
    start_y = min(s[4] for s in targets)
    if (start_y < 6 or last >= image.height-8 or any(b-a < 26 for _, a, b, _, _ in targets)):
        raise gui.StudioError("Zoom in and show each selected clip with space above it")
    # A rectangle inside the common overlap can be narrow. For separated
    # clips it must cover the intervening space without touching neighbors.
    left_limit = min(s[2] for s in targets)-10
    right_limit = max(s[1] for s in targets)+10
    for left in range(min(left_limit, image.width-22), 90, -1):
        right = max(left+13, right_limit)
        if right >= image.width-8 or abs(left-cursor) <= 5:
            continue
        if any(left < b+6 and right > a-6 for chosen, a, b, y, _ in spans
               if not chosen and first <= y <= last):
            continue
        low, high = image.crop((left-3, start_y-1, left+4, start_y+2)).convert("L").getextrema()
        if 15 <= low <= high <= 49 and high-low <= 3:
            return (left, start_y), (right, last)
    raise gui.StudioError("Select clips reachable with one rectangle and move the playhead away")


def select(st, player, before, ids):
    names = {c["clip_id"] for c in titles.items(before)}
    clips = before["tracks"][0]["clips"]
    frame = player.frame()
    titles.check(player, before)
    state = locate(st, player, before)
    bounds, cursor, _, active, boxes, sounds = state
    if ids is not None and ids != active:
        drag = len(ids) != 1
        if len(ids) > 1:
            start, end = marquee(st.shot(), before, state, ids, player.fps)
        elif len(ids) == 1 and ids[0] in names:
            point = bounds[ids[0]][2]
        elif len(ids) == 1 and ids[0] in sounds:
            point = sounds[ids[0]]
        elif len(ids) == 1:
            idx, = framing.selection_indices(clips, ids)
            if clips[idx].get("keyframe_groups"):
                drag = True
                start, end = marquee(st.shot(), before, state, ids, player.fps)
            else:
                x, _, right, bottom = boxes[idx]
                point = (x+right)//2, bottom+21
        else:
            upper = min(bounds.values(), key=lambda b: b[2][1])
            x, y = upper[2]
            if abs(x-cursor) < 14:
                x = upper[0]+10 if x >= cursor else upper[1]-10
            start, end = (x, y-18), (x+4, y-39)
            low, high = st.shot().crop((x-3, y-42, x+8, y-15)).convert("L").getextrema()
            if low < 15 or high > 49 or high-low > 3:
                raise gui.StudioError("Show empty space above the text strip before clearing")
        if locate(st, player, before) != state or player.frame() != frame:
            raise gui.StudioError(ui.STALE)
        titles.check(player, before)
        if drag:
            if ids and marquee(st.shot(), before, state, ids, player.fps) != (start, end):
                raise gui.StudioError(ui.STALE)
            ui._drag(st, st.hwnd, start, end)
        else:
            st.click(*point)
        time.sleep(.8)
        active = locate(st, player, before)[3]
        if active != ids:
            raise gui.StudioError("Check the selected text, sound and video outlines")
    if len(active) == 1 and active[0] in names:
        titles.top_field(st, player, before, active[0])
    titles.check(player, before)
    if player.frame() != frame:
        raise gui.StudioError("The playhead moved while selecting the title")
    return {"clip_ids": active, "frame": frame, "status": "verified"}


def split_id(original, saved, cid, frame, fps):
    """Match both ranges and the new clip's complete copy of the title and its children."""
    old = {n["id"]: n for n in original["data"]["nodes"]}
    new = {n["id"]: n for n in saved["data"]["nodes"]}
    if (len(old) != len(original["data"]["nodes"]) or len(new) != len(saved["data"]["nodes"])
            or not old.keys() <= new.keys() or old[cid]["__type__"] != "TextClip"):
        return None
    ids = [k for k in new.keys()-old.keys() if new[k]["__type__"] == "TextClip"]
    if len(ids) != 1:
        return None
    right = ids[0]
    expected = deepcopy(old)
    left = expected[cid]
    tid = left["parent_id"]
    start, end = left["time_range"]
    cut = new[cid].get("time_range", [None, None])[-1]
    if type(cut) is not int or not start < cut < end or abs(cut-round(frame*1e6/fps)) > 2:
        return None
    links = expected[tid]["clips"]
    indices = [i for i, link in enumerate(links) if link["id"] == cid]
    if len(indices) != 1:
        return None
    index = indices[0]
    links[index]["e"] = cut
    links.insert(index+1, dict(id=right, s=cut, e=end))
    left["time_range"] = [start, cut]
    expected[left["resource_asset"]]["ref_nodes"].append(right)
    copy = deepcopy(left)
    copy.update(id=right, time_range=[cut, end])
    expected[right] = copy
    for child in copy["filters"]:
        refs = [row["v"] for row in new[right].get("filters", []) if row["k"] == child["k"]]
        if len(refs) != 1 or refs[0] in expected:
            return None
        expected[refs[0]] = dict(old[child["v"]], id=refs[0], parent_id=right)
        child["v"] = refs[0]
    if "metadata_id" in copy:
        mid = new[right].get("metadata_id")
        if not mid or mid in expected:
            return None
        expected[mid] = dict(old[copy["metadata_id"]], id=mid, parent_id=right)
        copy["metadata_id"] = mid
    return right if expected == new else None


def split(st, player, original, before, state, cid, frame, backup):
    left, right, _ = state[0][cid]
    if min(state[1]-left, right-state[1]) < 40:
        raise gui.StudioError("Zoom in to leave at least 40 pixels per title segment")
    point = timeline.button(ui.controls(st), "split")
    if (locate(st, player, before) != state or player.frame() != frame
            or timeline.button(ui.controls(st), "split") != point or draft.load(player.pid)[1] != original):
        raise gui.StudioError(ui.STALE)
    titles.check(player, before)
    st.click(*point)
    for _ in range(32):
        time.sleep(.4)
        saved = draft.load(player.pid)[1]
        if saved != original:
            break
    right_id = split_id(original, saved, cid, frame, player.fps)
    if not right_id:
        raise gui.StudioError(f"Unconfirmed title split. Check the segments. Backup: {backup}")
    after = draft.summarize(saved)
    if select(st, player, after, None)["clip_ids"] != [right_id] or player.frame() != frame:
        raise gui.StudioError(f"Check the selected title segment and playhead. Backup: {backup}")
    return right_id


def edit(st, pid, clip_id, action, expected_start, expected_end, frame, preview=False):
    player = titles.Player(st, pid)
    original = draft.load(pid)[1]
    before = draft.summarize(original)
    titles.check(player, before)
    limits = plan(before, clip_id, action, expected_start, expected_end, frame, player.fps)
    result = dict(clip_id=clip_id, action=action)
    if action == "split":
        result.update(frame=frame, ranges=limits)
    else:
        result.update(start=limits[0], end=limits[1])
    if preview or limits == (expected_start, expected_end):
        return dict(result, status="preview" if preview else "unchanged")
    backup = str(draft.backup(pid))
    select(st, player, before, [clip_id])
    player.move(frame)
    switches = timeline.switches(st, 1)[1]
    state = locate(st, player, before)
    if state[3] != [clip_id]:
        raise gui.StudioError(ui.STALE)
    if action == "split":
        right = split(st, player, original, before, state, clip_id, frame, backup)
        return dict(result, status="verified", clip_ids=[clip_id, right], backup=backup)
    points = audio_range.drag_points(state[0][clip_id], action, state[1], state[2])
    try:
        if not switches["snapping"]:
            timeline.options(st, pid, "snapping", True)
        if (timeline.switches(st, 1)[1] != dict(switches, snapping=True)
                or locate(st, player, before) != state or player.frame() != frame
                or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)
        titles.check(player, before)
        ui._drag(st, st.hwnd, *points)
        for _ in range(32):
            time.sleep(.4)
            saved = draft.load(pid)[1]
            if saved != original:
                break
        if not verified(original, saved, clip_id, limits, player.fps):
            raise gui.StudioError(f"Unconfirmed title timing. Check both edges. Backup: {backup}")
        after = draft.summarize(saved)
        bounds, cursor, _, active, _, _ = locate(st, player, after)
        if active != [clip_id] or abs(bounds[clip_id][int(action == "end")]-cursor) > 3 or player.frame() != frame:
            raise gui.StudioError(f"Check the title outline and playhead. Backup: {backup}")
        titles.check(player, after)
    finally:
        if not switches["snapping"]:
            player.check()
            if timeline.switches(st, 1)[1] == dict(switches, snapping=True):
                timeline.options(st, pid, "snapping", False)
    if timeline.switches(st, 1)[1] != switches:
        raise gui.StudioError("Check Studio's snapping and timeline options")
    return dict(result, status="verified", frame=frame, backup=backup)
