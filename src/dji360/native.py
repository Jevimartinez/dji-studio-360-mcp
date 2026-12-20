"""Smart Tracking through DJI Studio's own player. No desktop-wide mouse input."""
from __future__ import annotations

import time
from copy import deepcopy
from pathlib import Path

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player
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


def tracking_target(summary, position, fps, clip_id, expected_frame, editing):
    index, clip, _, _ = timeline.clip_at(summary, position, fps)
    if clip.get("view_mode") != "free view" or clip["type"] != "PanoramaVideo":
        raise gui.StudioError("Place the playhead on a Free View OSV shot")
    if editing and len(timeline.tracks(summary)[0]) > 1 and (clip_id is None or expected_frame is None):
        raise ValueError("Confirm the clip_id and expected_frame from the tracking preview")
    if ((clip_id is not None and clip_id != clip["clip_id"])
            or (expected_frame is not None and expected_frame != position)):
        raise gui.StudioError("The clip or frame changed. Preview the target again.")
    if editing and (clip.get("keyframe_groups") or len(clip["keyframes"]) > 1
                    or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1):
        raise gui.StudioError("Use an untracked normal-speed shot with at most one framing keyframe")
    beauty = clip.get("beauty", {})
    if editing and beauty.get("enabled") and any(beauty.get(k) for k in draft.BEAUTY):
        raise gui.StudioError("Studio may disable Beauty during tracking. Disable it explicitly first.")
    return index, clip


def beauty_changes(old, new):
    return [{"clip_id": a["clip_id"], "enabled": b["beauty"]["enabled"]}
            for a, b in zip(timeline.tracks(old)[0], timeline.tracks(new)[0])
            if a.get("beauty") != b.get("beauty")]


def tracked(old, new, idx):
    new = deepcopy(new)
    rows = timeline.tracks(new)
    before = timeline.tracks(old)[0][idx]
    if len(rows) != 1 or len(rows[0]) <= idx:
        return None
    clip = rows[0][idx]
    groups = clip.get("keyframe_groups", [])
    if len(groups) != 1 or groups[0]["type"] != 2 or groups[0]["samples"] < 2:
        return None
    # Studio replaces the initial framing key when a group starts there.
    fields = {"keyframes", "static_view", "keyframe_groups"}
    # The next save can also re-enable the previous tracked shot's empty Beauty filter.
    on, off = draft.beauty_values({}), draft.beauty_values({"disable": True})
    for i, (a, b) in enumerate(zip(timeline.tracks(old)[0], rows[0])):
        empty_switch = (a.get("beauty"), b.get("beauty"))
        if ((i == idx and empty_switch == (on, off))
                or (i != idx and a.get("keyframe_groups") and empty_switch == (off, on))):
            b["beauty"] = a["beauty"]

    def other(c):
        return {k: v for k, v in c.items() if k not in fields}

    if other(clip) != other(before):
        return None
    rows[0][idx] = before
    return groups if new == old else None


def smart_track(st, pid, box=None, clip_id=None, expected_frame=None):
    """Preview or track the selected shot, guarding the playhead and neighboring clips."""
    player_state = Player(st, pid)
    position = player_state.frame()
    if player_state.running():
        raise gui.StudioError("Pause on the tracking start frame")
    old = draft.summarize(draft.load(pid)[1])
    idx, clip = tracking_target(old, position, player_state.fps, clip_id, expected_frame, box is not None)
    clips = timeline.tracks(old)[0]
    frame, image = st.player()
    if box is None:
        return {"project_id": pid, "clip": clip, "frame": position, "player_size": image.size}, image
    if len(clips) > 1:
        if framing.selection(st, clips, player_state.scale)[1] != [idx]:
            raise gui.StudioError("Select the target shot with dji_select_clip")
        ui.inspector(st, pid, "video")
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
    if not button and len(clips) == 1:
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
    player_state.check()
    if (st.player()[0] != frame or player_state.running() or player_state.frame() != position
            or draft.summarize(draft.load(pid)[1]) != old
            or (len(clips) > 1 and framing.selection(st, clips, player_state.scale)[1] != [idx])
            or _find(st, panel, "smart") != button):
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
    if (not overlay or st.player()[0] != frame or player_state.frame() != position
            or ui.identity(st)[1:3] != (player_state.state[1], overlay)):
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
    if (st.overlay() != overlay or st.player()[0] != frame or player_state.frame() != position
            or draft.summarize(draft.load(pid)[1]) != old):
        raise gui.StudioError(ui.STALE)
    st.click(*start)
    end = time.monotonic() + max(45, 4 * (clip['source_out'] - clip['source_in']))
    while time.monotonic() < end:
        time.sleep(0.7)
        if st.overlay():
            continue
        _guard(st, pid)
        new = draft.summarize(draft.load(pid)[1])
        groups = tracked(old, new, idx)
        if groups:
            after = timeline.tracks(new)[0][idx]
            return {"status": "saved", "clip_id": clip["clip_id"], "frame": position,
                    "backup": backup, "groups": groups, "beauty_changes": beauty_changes(old, new),
                    "keys_before": len(clip["keyframes"]), "keys_after": len(after["keyframes"])}, st.player()[1]
    return {"status": "unconfirmed", "backup": backup, "next": "Check dji_read_project before retrying"}, image


def removal_target(summary, frame, fps, clip_id, group_id):
    idx, clip = tracking_target(summary, frame, fps, clip_id, frame, False)
    groups = clip.get("keyframe_groups", [])
    beauty = clip.get("beauty", {})
    if any(beauty.get(k) for k in draft.BEAUTY):
        raise gui.StudioError("Studio may re-enable Beauty. Check the existing Beauty levels first.")
    if (len(groups) != 1 or groups[0]["id"] != group_id or groups[0]["type"] != 2
            or clip["keyframes"] or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1):
        raise gui.StudioError("Confirm the only Smart Tracking group on a normal-speed shot without other keys")
    return idx, clip


def removed(old, new, idx):
    before = timeline.tracks(old)[0][idx]
    expected = deepcopy(old)
    after = timeline.tracks(expected)[0][idx]
    after.pop("keyframe_groups")
    rows = timeline.tracks(new)
    if len(rows) != 1 or len(rows[0]) <= idx:
        return False
    actual = rows[0][idx]
    if not actual.get("static_view"):
        return False
    after["static_view"] = actual["static_view"]
    if (before.get("beauty") == draft.beauty_values({"disable": True})
            and actual.get("beauty") == draft.beauty_values({})):
        after["beauty"] = actual["beauty"]
    return expected == new


def remove_tracking(st, pid, clip_id, group_id, expected_frame):
    player = Player(st, pid)
    old = draft.summarize(draft.load(pid)[1])
    idx, clip = removal_target(old, expected_frame, player.fps, clip_id, group_id)
    clips = timeline.tracks(old)[0]
    scale = player.scale

    def guard():
        player.check()
        if (player.running() or player.frame() != expected_frame or draft.summarize(draft.load(pid)[1]) != old
                or framing.selection(st, clips, scale)[1] != [idx]):
            raise gui.StudioError("Pause on the selected shot and verify the tracking group")

    guard()
    ui.inspector(st, pid, "video")
    x, y, _, _ = framing.switches(st)["rocksteady"]["box"]
    # Crop off the bin icon, which OCR can turn into an extra letter.
    region = x+round(42*scale), y+round(392*scale), x+round(269*scale), y+round(429*scale)
    button = _find(st, region, "remove smart")
    if not button:
        raise gui.StudioError("Cannot identify the Delete Smart Tracking button")
    backup = str(draft.backup(pid))
    for _ in range(3):
        guard()
        if _find(st, region, "remove smart") != button:
            break
        st._send(st.hwnd, *button, hover=.06)
        time.sleep(.8)
        if st.overlay() or st.dialogs() or draft.summarize(draft.load(pid)[1]) != old:
            break
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        new = draft.summarize(draft.load(pid)[1])
        if new == old:
            continue
        if ui.editor(st, pid) == player.state and removed(old, new, idx):
            actual = timeline.tracks(new)[0][idx]
            return {"status": "verified", "clip_id": clip_id, "removed_group": group_id,
                    "static_view": actual["static_view"], "beauty_changed": actual.get("beauty") != clip.get("beauty"),
                    "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed tracking removal. Inspect the shot before retrying. Backup: {backup}")
