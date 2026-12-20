"""Smart Tracking through DJI Studio's own player. No desktop-wide mouse input."""
from __future__ import annotations

import time
from pathlib import Path

from . import draft, gui
from .labels import key, matches


def single_clip(pid):
    tracks = draft.summarize(draft.load(pid)[1])["tracks"]
    clips = [c for t in tracks for c in t["clips"]]
    if len(clips) != 1 or clips[0]["type"] != "PanoramaVideo" or clips[0]["view_mode"] != "free view":
        raise gui.StudioError("Use a separate project with one Free View panoramic clip")
    return clips[0]


def rectangle(box, frame):
    if len(box) != 4:
        raise ValueError("Provide four normalized coordinates [left, top, right, bottom]")
    left, top, right, bottom = box
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("The selection must be inside the player")
    x, y, end_x, end_y = frame
    a, b = round(left * (end_x - x - 1)), round(top * (end_y - y - 1))
    c, d = round(right * (end_x - x - 1)), round(bottom * (end_y - y - 1))
    if min(c - a, d - b) < 12:
        raise ValueError("Mark a subject at least 12 pixels wide and tall")
    return x + a, y + b, x + c, y + d


def _find(st, area, label, contrast=False):
    for zoom in (2, 1.6, 3):
        hits = [r for t, r in st.ocr(area, zoom, contrast) if matches(label, t)]
        if len(hits) == 1:
            a, b, c, d = hits[0]
            return (a + c) // 2, (b + d) // 2
    return None


def _guard(st, pid):
    if draft.open_project_ids() != [pid] or len(st.tabs()) != 1 or st.by_id("appBar_exportRectangle") is None:
        raise gui.StudioError("Open only the requested project in Studio's editor")


def _drag(st, overlay, coords):
    # The playerOverlay child pans the camera. Only AppOverlay draws a tracking box.
    a, b, c, d = coords

    def send(msg, key, x, y):
        if st.overlay() != overlay or not gui._user32.PostMessageW(overlay, msg, key, (y << 16) | x):
            raise gui.StudioError("The tracking overlay changed")
        time.sleep(0.03)

    send(0x0200, 0, a, b)
    send(0x0201, 1, a, b)
    try:
        for i in range(1, 21):
            send(0x0200, 1, a + (c - a) * i // 20, b + (d - b) * i // 20)
    finally:
        send(0x0202, 0, c, d)


def _clip_label(text, file):
    # Short clips truncate the extension. Match a substantial source-name prefix.
    stem = key(Path(file).stem)
    return text.upper().endswith(".OSV") or (len(stem) >= 10 and stem[:10] in key(text))


def smart_track(st, pid, box=None):
    """Preview, or select the target in that same visible player and verify the saved group."""
    _guard(st, pid)
    clip = single_clip(pid)
    frame, image = st.player()
    if box is None:
        return {"project_id": pid, "clip": clip, "player_size": image.size}, image
    if clip.get("keyframe_groups") or len(clip["keyframes"]) > 1:
        raise gui.StudioError("Start with a fresh clip with at most one framing keyframe")
    coords = rectangle(box, frame)
    gui._no_dialog(st)
    player = st.by_id("playerOverlay")
    if player is None:
        raise gui.StudioError("Missing video player")
    x, y, right, bottom = st.rel(player)
    l, t, r, b = st.rect()
    panel = (right + 1, y, r - l, bottom)
    bar = (x, bottom, right, min(b - t, bottom + round(150 * st.s)))
    button = _find(st, panel, "smart")
    if not button:
        # There is only one clip. Select near the start of its visible timeline label.
        for zoom in (2, 3, 1.6):
            labels = [rect for text, rect in st.ocr((0, bar[3], r - l, b - t), zoom)
                      if _clip_label(text, clip["file"]) or matches("free view", text)]
            if labels:
                break
        if len(labels) != 1:
            raise gui.StudioError("Select the panoramic clip and show the Smart Tracking button")
        a, _, _, b1 = labels[0]
        _guard(st, pid)
        st.click(a - round(50 * st.s), b1 + round(50 * st.s))
        time.sleep(0.8)
        button = _find(st, panel, "smart")
    if not button:
        raise gui.StudioError("Smart Tracking is not visible on the Video panel")
    _guard(st, pid)
    if st.player()[0] != frame or st.overlay() or single_clip(pid)["clip_id"] != clip["clip_id"]:
        raise gui.StudioError("The player changed. Preview the clip again.")
    backup = str(draft.backup(pid))
    st.until(lambda: st.click(*button), lambda: bool(st.overlay()), "open Smart Tracking", tries=2, wait=3)
    end = time.monotonic() + 55
    while not _find(st, bar, "select"):
        if time.monotonic() > end or not st.overlay():
            raise gui.StudioError("Studio did not enter target selection")
        time.sleep(0.5)
    _guard(st, pid)
    overlay = st.overlay()
    if not overlay or st.player()[0] != frame:
        raise gui.StudioError("Cannot verify the target selection window")
    # Qt sometimes leaves AppOverlay click-through after export or rename. Re-engage the
    # already visible Smart Tracking control behind it, then check the selection mode again.
    if gui._user32.GetWindowLongW(overlay, -20) & 0x20:
        if _find(st, panel, "smart") != button or not _find(st, bar, "select"):
            raise gui.StudioError("Cannot verify the Smart Tracking panel")
        st._send(st.hwnd, *button)
        time.sleep(0.8)
        _guard(st, pid)
        if (st.overlay() != overlay or gui._user32.GetWindowLongW(overlay, -20) & 0x20
                or st.player()[0] != frame or not _find(st, bar, "select")):
            raise gui.StudioError("Cannot activate the target selection overlay")
    _drag(st, overlay, coords)
    time.sleep(0.6)
    start = _find(st, bar, "start", contrast=True)
    if not start or st.overlay() != overlay:
        raise gui.StudioError("Cannot verify Start Tracking. Check the box in Studio.")
    _guard(st, pid)
    st.click(*start)
    end = time.monotonic() + max(45, 4 * (clip['source_out'] - clip['source_in']))
    while time.monotonic() < end:
        time.sleep(0.7)
        if st.overlay():
            continue
        groups = single_clip(pid).get("keyframe_groups", [])
        if any(g["type"] == 2 and g["samples"] > 1 for g in groups):
            return {"status": "saved", "backup": backup, "groups": groups}, st.player()[1]
    return {"status": "unconfirmed", "backup": backup, "next": "Check dji_read_project before retrying"}, image
