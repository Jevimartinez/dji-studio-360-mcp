"""Studio's native two-row marker menu. Keep the playhead at its current frame."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player

Action = Literal["remove", "clear"]
COLORS = ((51, 146, 255), (88, 166, 255))


def plan(summary, marker_id, action, expected_ids, confirm):
    markers = summary["markers"]
    ids = [m["id"] for m in markers]
    if not all(ids) or len(set(ids)) != len(ids) or marker_id not in ids:
        raise ValueError("Confirm the unique marker ID from dji_read_project")
    if action not in ("remove", "clear"):
        raise ValueError("Choose remove or clear")
    target = markers[ids.index(marker_id)]
    owner = target.get("clip_id")
    if target["scope"] != ("clip" if owner else "timeline"):
        raise ValueError("Unknown marker owner")
    affected = [target] if action == "remove" else [
        m for m in markers if m["scope"] == target["scope"] and m.get("clip_id") == owner]
    wanted = [m["id"] for m in affected]
    if (confirm or expected_ids is not None) and expected_ids != wanted:
        raise ValueError("Pass the exact expected_ids from a fresh marker menu preview")
    return target, affected, dict(summary, markers=[m for m in markers if m["id"] not in wanted])


def row_markers(summary, target, fps):
    """Match the whole physical row, including flags on neighboring clips."""
    video = framing.video_layer(summary)
    clips = {c["clip_id"]: c for row in timeline.tracks(summary) for c in row}
    if not all(clips) or len(clips) != sum(map(len, timeline.tracks(summary))):
        raise gui.StudioError("Expected distinct clip IDs")

    def lane(m):
        owner = m.get("clip_id")
        if m["scope"] == "timeline" and owner is None:
            return "timeline"
        if m["scope"] != "clip" or owner not in clips:
            raise gui.StudioError("Cannot identify a marker's clip")
        return "audio" if clips[owner]["type"] == "AudioClip" else "video"

    kind = lane(target)
    markers = [m for m in summary["markers"] if lane(m) == kind]
    if any(m["seconds"] is None for m in markers):
        raise gui.StudioError("Cannot locate markers on speed curves")
    markers.sort(key=lambda m: m["seconds"])
    frames = [round(m["seconds"]*fps) for m in markers]
    for m, f in zip(markers, frames):
        if kind != "timeline":
            start, end = timeline.ranges([clips[m["clip_id"]]], fps)[0]
            if not start <= f < end:
                raise gui.StudioError("A marker is outside its visible clip")
    if len(set(frames)) != len(frames) or frames[0] < 0 or video[0]["timeline"][0] != 0:
        raise gui.StudioError("Show the timeline from zero with non-overlapping markers")
    return kind, frames, markers.index(target)


def flags(image, y):
    """Find the blue flag bodies and tapered points, including the lighter hover state."""
    if not 6 <= y < image.height-6:
        raise gui.StudioError("Show the complete marker row")
    pixels = image.load()

    def blue(x, dy):
        r, g, b = pixels[x, y+dy][:3]
        return b >= 245 and any(abs(r-a) <= 6 and abs(g-b0) <= 6 for a, b0, _ in COLORS)

    spans = []
    for x in range(78, image.width):
        if not (blue(x, 0) and blue(x, -2) and blue(x, 1)):
            continue
        if not spans or spans[-1][1] != x:
            spans.append([x, x+1])
        else:
            spans[-1][1] += 1
    centers = []
    for a, b in spans:
        x = (a+b)//2
        if (6 <= b-a <= 10 and blue(x, 3) and not blue(a, 4) and not blue(b-1, 4)
                and not blue(x, -6)):
            centers.append(x)
    return centers


def locate(image, boxes, indicator, video, fps, frame, kind, frames, index):
    left, top, right, bottom = indicator
    cursor = (left+right)//2
    offset = 8 if any(c["type"] == "VideoClip" for c in video) else 22
    first = boxes[0][1]
    if (right-left != 9 or not 82 <= cursor < image.width-8 or not top+22 < first < bottom-60
            or len(video) != len(boxes) or abs(boxes[0][0]-offset-84) > 2):
        raise gui.StudioError("Show the timeline origin, playhead and every clip header")
    y = {"timeline": top+17, "video": first-6, "audio": first+76}[kind]
    xs = flags(image, y)
    if len(xs) != len(frames) or any(b-a < 14 for a, b in zip(xs, xs[1:])):
        raise gui.StudioError("Zoom to separate the flags and show every marker on the requested row")
    anchors = [(frame, cursor)] + [(round(c["timeline"][0]*fps), box[0]-offset)
                                  for c, box in zip(video, boxes)]
    anchors.extend(zip(frames, xs))
    f, x = max(anchors)
    scale = (x-84)/f if f else 0
    if ((f and scale <= 0) or any(abs(84+pos*scale-u) > 3 for pos, u in anchors)
            or abs(xs[index]-cursor) < 8):
        raise gui.StudioError("Show the full ruler from zero and move the playhead away from the marker")
    return xs[index], y


def menu(lines, area, point, scope, action):
    x, y, right, bottom = area
    if (len(lines) != 2 or not gui.matches("delete marker", lines[0][0])
            or not gui.matches("clear "+scope+" markers", lines[1][0])
            or abs(y-point[1]-7) > 2 or abs(x-point[0]-7) > 2 or abs(bottom-y-68) > 2):
        raise gui.StudioError("Cannot verify the marker menu and its scope")
    for i, (_, (a, b, c, d)) in enumerate(lines):
        if not (x < a < c < right and y+i*32+4 < b < d < y+i*32+32):
            raise gui.StudioError("Unexpected marker menu layout")
    return ui.center(lines[int(action == "clear")][1])


def change(st, pid, marker_id, action, expected_ids=None, confirm=False):
    player = Player(st, pid)
    frame = player.frame()
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    target, affected, expected = plan(before, marker_id, action, expected_ids, confirm)
    kind, frames, index = row_markers(before, target, player.fps)
    video = framing.video_layer(before)
    info = {"action": action, "row": kind, "clip_id": target.get("clip_id"), "frame": frame,
            "affected": affected, "expected_ids": [m["id"] for m in affected]}

    def guard():
        player.check()
        boxes, _ = framing.selection(st, video, 1, allow_flat=True)
        cursors = [i["box"] for i, c in ui.controls(st) if c.ClassName.startswith("FrameIndicator_")
                   and i["role"] == "Button" and i["enabled"]]
        if (len(cursors) != 1 or player.frame() != frame or player.running()
                or draft.summarize(draft.load(pid)[1]) != before):
            raise gui.StudioError(ui.STALE)
        image = st.shot()
        if kind == "audio":
            timeline.check_pair(image, boxes[0][1], 1, before["tracks"])
        return locate(image, boxes, cursors[0], video, player.fps, frame, kind, frames, index)

    point = guard()
    if not confirm:
        return {**info, "status": "preview"}
    backup = str(draft.backup(pid))
    if guard() != point:
        raise gui.StudioError(ui.STALE)
    st.right_click(*point)
    time.sleep(.65)
    state = ui.identity(st)
    dialogs = st.dialogs()
    if state[:-1] != player.state[:-1] or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem":
        raise gui.StudioError("Expected a single marker popup")
    area = st.rel(dialogs[0])
    image = st.shot()
    hit = menu(st.ocr(area, 3, image=image), area, point, target["scope"], action)
    if (ui.identity(st) != state or player.frame() != frame or player.running()
            or draft.summarize(draft.load(pid)[1]) != before
            or st.shot().crop(area).tobytes() != image.crop(area).tobytes()):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *hit, hover=.06)
    deadline = time.monotonic()+12
    while time.monotonic() < deadline:
        time.sleep(.4)
        after = draft.summarize(draft.load(pid)[1])
        if after == before or st.dialogs():
            continue
        if after == expected and ui.editor(st, pid) == player.state and player.frame() == frame and not player.running():
            return {**info, "status": "verified", "backup": backup, "markers": after["markers"]}
        break
    raise gui.StudioError(f"Unconfirmed marker removal. Inspect the saved markers. Backup: {backup}")
