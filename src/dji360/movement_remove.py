"""Remove a selected Studio camera movement without invoking the clip context menu."""
from __future__ import annotations

import time
from copy import deepcopy

from . import draft, framing, gui, movement, native, studio_ui as ui, timeline, tracking_range, tracking_reset
from .playback import Player


def plan(pid, summary, nodes, clip_id, group_id, frame, fps):
    idx, clips = movement.picture_target(summary, clip_id)
    shot = clips[idx]
    groups = shot.get("keyframe_groups", [])
    if (shot.get("view_mode") != "free view" or shot.get("speed_type") == 3 or shot.get("speed") != 1
            or not group_id or type(frame) is not int or set(nodes) != {g["id"] for g in groups}
            or any(shot.get("beauty", {}).get(k) for k in draft.BEAUTY)):
        raise gui.StudioError("Use a normal-speed Free View OSV shot with no active Beauty levels")
    ranges = movement.group_ranges(shot, fps)
    hits = [(a, b, g) for a, b, g in ranges if a < frame < b and g["id"] == group_id]
    if len(hits) != 1:
        raise gui.StudioError("Pause strictly inside the movement identified by group_id")
    start, end, group = hits[0]
    offset = round(shot["timeline"][0]*fps)
    manual = [offset+round(k["t"]*fps) for k in shot["keyframes"]]
    if any(a <= key <= b for a, b, _ in ranges for key in manual):
        raise gui.StudioError("Cannot verify a manual key overlapping a movement")
    return idx, {"clip_id": clip_id, "group_id": group_id, "preset": group["movement"]["preset"],
                 "frame": frame, "start_frame": start, "end_frame": end,
                 "key_frames": [offset+round(k["t"]*fps) for k in group["keyframes"]],
                 "preserved_groups": [g["id"] for g in groups if g["id"] != group_id],
                 "manual_frames": manual,
                 "expected_revision": tracking_reset.revision(pid, clip_id, frame, summary, nodes)}


def geometry(image, header, shot, info, fps):
    """Distinguish a compact orange strip from the full-height selected range with diamonds."""
    left, right, a, b = tracking_range.shot_geometry(
        image, header, shot, (info["start_frame"], info["end_frame"]), fps)
    y = header[1]
    pixels = image.load()

    def band(row, color):
        xs = range(a+7, b-6, 2)
        return sum(all(abs(c-d) <= 9 for c, d in zip(pixels[x, y+row][:3], color)) for x in xs) >= .9*len(xs)

    def diamond(x):
        # A pink connector between adjacent movements crosses the white
        # diamond. Require its exact color and a white sample on both sides.
        for u in (x-5, x+5):
            if min(pixels[u, y+33][:3]) <= 200:
                return False
            middle = pixels[u, y+35][:3]
            if min(middle) <= 200 and (
                    min(pixels[u, y+37][:3]) <= 200
                    or any(abs(c-d) > 9 for c, d in zip(middle, (248, 145, 161)))):
                return False
        return True

    selected = band(59, (161, 110, 73))
    orange = (255, 147, 51)
    if selected:
        if not (diamond(a) and diamond(b)):
            raise gui.StudioError("Cannot verify both endpoint diamonds of the selected movement")
        outside = (x for x in range(left+4, right-3) if x < a-4 or x > b+4)
        if any(all(abs(c-d) < 10 for c, d in zip(pixels[x, y+59][:3], (161, 110, 73))) for x in outside):
            raise gui.StudioError("Selected movement extends past its saved limits")
    elif not any(band(25+dy, orange) and band(43+dy, orange) for dy in (0, 1)):
        raise gui.StudioError("Cannot verify the orange movement strip")
    start, end = timeline.ranges([shot], fps)[0]
    step = (right-left)/(end-start)
    avoid = [left+round((k-start)*step) for k in info["key_frames"]+[info["frame"]]]
    # Avoid the playhead, diamonds and resize handles even on multi-key templates.
    distance, x = max((min(abs(u-v) for v in avoid), u) for u in range(a+4, b-3))
    if distance < 14:
        raise gui.StudioError("Zoom in to expose a clear area between movement keys")
    return (left, right, a, b, x, y+35), selected


def removed(before, after, idx, group_id, doc, preserved):
    expected = deepcopy(before)
    target = timeline.tracks(expected)[0][idx]
    groups = target.pop("keyframe_groups")
    keep = [g for g in groups if g["id"] != group_id]
    if len(keep) != len(groups)-1:
        return False
    rows = timeline.tracks(after)
    if len(rows) != len(timeline.tracks(before)) or len(rows[0]) <= idx:
        return False
    shot = rows[0][idx]
    if keep:
        target["keyframe_groups"] = keep
    elif not target["keyframes"]:
        if not shot.get("static_view"):
            return False
        target["static_view"] = shot["static_view"]
    if expected != after:
        return False
    if (any(n.get("id") == group_id for n in doc["data"]["nodes"])
            or any(r.get("g") == group_id for r in native.free_channel(doc, shot["clip_id"]).get("group_refs", []))):
        return False
    return movement.saved_groups(doc, shot["clip_id"], shot.get("keyframe_groups", [])) == preserved


def change(st, pid, clip_id, group_id, expected_frame, expected_revision=None, confirm=False):
    player = Player(st, pid)
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, clips = movement.picture_target(before, clip_id)
    shot = clips[idx]
    groups = shot.get("keyframe_groups", [])
    snapshot = movement.saved_groups(doc, clip_id, groups)
    _, info = plan(pid, before, snapshot, clip_id, group_id, expected_frame, player.fps)
    layers = native.tracking_layers(doc, before, movements=True)
    if layers:
        protected = native.tracking_channels(doc, shot, [group_id], movements=True)
        info["expected_revision"] = tracking_reset.revision(pid, clip_id, expected_frame, doc, info["expected_revision"])
    if (confirm or expected_revision is not None) and expected_revision != info["expected_revision"]:
        raise ValueError("Confirm the expected_revision from a fresh movement removal preview")

    def selection():
        player.check()
        boxes, selected = framing.layer_selection(st, player, before)
        current = draft.load(pid)[1]
        if (selected != [idx] or player.scale != 1 or player.running() or player.frame() != expected_frame
                or current != doc or draft.summarize(current) != before):
            raise gui.StudioError("Select the target shot and pause on the expected frame at 100% scaling")
        return geometry(st.shot(), framing.osv_header(boxes[idx], clips), shot, info, player.fps)

    shape, _ = selection()
    if not confirm:
        return dict(info, status="preview")
    backup = str(draft.backup(pid))
    if selection()[0] != shape or st.overlay():
        raise gui.StudioError(ui.STALE)
    # Address only Studio's own message loop, as for a selected title.
    if not gui._user32.PostMessageW(st.hwnd, 7, 0, 0):
        raise gui.StudioError("Cannot focus the Studio timeline")
    time.sleep(.45)
    if selection()[0] != shape:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *shape[-2:], hover=.15)
    time.sleep(.75)
    if selection() != (shape, True):
        raise gui.StudioError("Studio did not select the intended movement")
    if any(c.HasKeyboardFocus and i["role"] in ("Edit", "Document", "ComboBox")
           for i, c in ui.controls(st)):
        raise gui.StudioError("An editable control has focus")
    if selection() != (shape, True) or st.overlay():
        raise gui.StudioError(ui.STALE)
    # The clip menu's Delete removes the entire shot. Use only a verified orange selection.
    for msg, param in ((256, 0x1530001), (257, 0xC1530001)):
        if not gui._user32.PostMessageW(st.hwnd, msg, 46, param):
            raise gui.StudioError(f"Unconfirmed movement deletion. Inspect Studio. Backup: {backup}")
        time.sleep(.12)

    keep = {k: v for k, v in snapshot.items() if k != group_id}
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        player.check()
        if (player.running() or player.frame() != expected_frame
                or not removed(before, after, idx, group_id, saved, keep)
                or layers and (native.tracking_layers(saved, after, movements=True) != layers
                               or native.tracking_channels(saved, shot) != protected)):
            break
        return dict(info, status="verified", backup=backup, removed_group=group_id,
                    static_view=timeline.tracks(after)[0][idx].get("static_view"))
    raise gui.StudioError(f"Unconfirmed movement deletion. Inspect the shot before retrying. Backup: {backup}")
