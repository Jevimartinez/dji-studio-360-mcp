"""Select, slide and trim Studio's native text strip above a video track."""
from __future__ import annotations

from copy import deepcopy
import time
from typing import Literal

from . import audio_range, draft, framing, gui, studio_ui as ui, timeline, titles

Action = Literal["move", "start", "end"]


def plan(before, cid, action, start, end, frame, fps):
    item = titles.title(before)
    video = before["tracks"][0]["clips"]
    if (not cid or item.get("clip_id") != cid or not video or before["markers"]
            or not all(c["type"] in ("VideoClip", "PanoramaVideo") for c in video)):
        raise ValueError("Confirm the single title ID on a video timeline without markers")
    if (any(type(i) is not int for i in (start, end, frame)) or not 0 <= start < end
            or timeline.ranges([item], fps) != [(start, end)] or action not in ("move", "start", "end")):
        raise ValueError("Confirm the title start and exclusive end in timeline frames")
    left = start if action == "end" else frame
    right = {"move": frame+end-start, "start": end, "end": frame}[action]
    if not 0 <= left < right <= round(video[-1]["timeline"][1]*fps):
        raise ValueError("Keep the full title inside the video")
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
    if track.get("type") != 3 or len(track.get("clips", [])) != 1:
        return False
    link = track["clips"][0]
    interval = [link.get("s", 0), link.get("e")]
    if (link.get("id") != cid or new[cid].get("time_range") != interval
            or any(type(t) is not int or abs(t-round(f*1e6/fps)) > 2 for t, f in zip(interval, limits))):
        return False
    expected = deepcopy(old)
    expected[cid]["time_range"] = interval
    ref = expected[tid]["clips"][0]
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


def locate(st, player, before):
    titles.items(before)
    clips = before["tracks"][0]["clips"]
    if player.scale != 1 or not clips or clips[0]["timeline"][0] != 0:
        raise gui.StudioError("Use 100% scaling with the video track starting at zero")
    boxes, active = framing.selection(st, clips, 1, allow_flat=True)
    first = 92 if any(c["type"] == "VideoClip" for c in clips) else 106
    inds = [i["box"] for i, c in ui.controls(st) if c.ClassName.startswith("FrameIndicator_")
            and i["role"] == "Button" and i["enabled"]]
    if abs(boxes[0][0]-first) > 2 or len(inds) != 1:
        raise gui.StudioError("Show the complete title and video track from the start")
    x, y, r, b = inds[0]
    top = boxes[0][1]
    rows = [[(c["clip_id"], a, z) for c, (a, z) in zip(t["clips"], timeline.ranges(t["clips"], player.fps))]
            for t in before["tracks"][1:]]
    if r-x != 9 or not y < top-40-32*(len(rows)-1) < top < b:
        raise gui.StudioError("Cannot verify the playhead above the titles")
    im = st.shot()
    cursor = (x+r)//2
    bounds, selected = strips(im, top, rows, player.frame(), cursor)
    ids = [clips[i]["clip_id"] for i in active]
    return bounds, cursor, im.width, ids+selected, boxes


def select(st, player, before, ids):
    names = {c["clip_id"] for c in titles.items(before)}
    clips = before["tracks"][0]["clips"]
    frame = player.frame()
    titles.check(player, before)
    state = locate(st, player, before)
    bounds, cursor, _, active, boxes = state
    if ids is not None and ids != active:
        if len(ids) == 1 and ids[0] in names:
            point = bounds[ids[0]][2]
        elif len(ids) == 1:
            idx, = framing.selection_indices(clips, ids)
            x, _, right, bottom = boxes[idx]
            point = (x+right)//2, bottom+21
        elif not ids:
            upper = min(bounds.values(), key=lambda b: b[2][1])
            x, y = upper[2]
            if abs(x-cursor) < 14:
                x = upper[0]+10 if x >= cursor else upper[1]-10
            start, end = (x, y-18), (x+4, y-39)
            low, high = st.shot().crop((x-3, y-42, x+8, y-15)).convert("L").getextrema()
            if low < 15 or high > 49 or high-low > 3:
                raise gui.StudioError("Show empty space above the text strip before clearing")
        else:
            raise ValueError("Select one title or video clip on a timeline with text")
        if locate(st, player, before) != state or player.frame() != frame:
            raise gui.StudioError(ui.STALE)
        titles.check(player, before)
        if ids:
            st.click(*point)
        else:
            ui._drag(st, st.hwnd, start, end)
        time.sleep(.8)
        active = locate(st, player, before)[3]
        if active != ids:
            raise gui.StudioError("Check the selected title and video outlines")
    if len(active) == 1 and active[0] in names:
        titles.top_field(st, player, before, active[0])
    titles.check(player, before)
    if player.frame() != frame:
        raise gui.StudioError("The playhead moved while selecting the title")
    return {"clip_ids": active, "frame": frame, "status": "verified"}


def edit(st, pid, clip_id, action, expected_start, expected_end, frame, preview=False):
    player = titles.Player(st, pid)
    original = draft.load(pid)[1]
    before = draft.summarize(original)
    titles.check(player, before)
    limits = plan(before, clip_id, action, expected_start, expected_end, frame, player.fps)
    result = dict(clip_id=clip_id, action=action, start=limits[0], end=limits[1])
    if preview or limits == (expected_start, expected_end):
        return dict(result, status="preview" if preview else "unchanged")
    backup = str(draft.backup(pid))
    select(st, player, before, [clip_id])
    player.move(frame)
    switches = timeline.switches(st, 1)[1]
    state = locate(st, player, before)
    if state[3] != [clip_id]:
        raise gui.StudioError(ui.STALE)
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
        bounds, cursor, _, active, _ = locate(st, player, after)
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
