"""Reset all Smart Tracking paths with the Manual Framing circular arrow."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import time

from . import draft, framing, gui, native, studio_ui as ui, timeline, tracking_range
from .playback import Player


def plan(pid, summary, nodes, clip_id, frame, fps):
    idx, clip = native.tracking_target(summary, frame, fps, clip_id, frame, False)
    groups = clip.get("keyframe_groups", [])
    ids = [g.get("id") for g in groups]
    if (not clip_id or not ids or not all(ids) or len(set(ids)) != len(ids)
            or set(ids) != nodes.keys() or clip["keyframes"] or clip.get("speed_type") == 3
            or clip.get("speed") != 1 or any(g.get("type") != 2 for g in groups)):
        raise gui.StudioError("Use a normal-speed Free View OSV shot with only Smart Tracking groups")
    if any(clip.get("beauty", {}).get(k) for k in draft.BEAUTY):
        raise gui.StudioError("Check existing Beauty levels before clearing tracking")
    paths = []
    for group in groups:
        node = nodes[group["id"]]
        count = len(node.get("keyframes", []))
        if (node.get("type") != 2 or count != group.get("samples")
                or not 1 <= group.get("active_samples", 0) <= count):
            raise gui.StudioError("Cannot verify every saved tracking group")
        start, stop = tracking_range.bounds(clip, group, fps)
        paths.append({"group_id": group["id"], "start_frame": start, "end_frame": stop,
                      "samples": count, "active_samples": group["active_samples"]})
    # Group IDs survive edits. Bind the preview to the actual recorded motion,
    # including inactive samples and changes between the visible endpoints.
    payload = json.dumps([pid, clip_id, frame, summary, nodes], sort_keys=True, allow_nan=False)
    return idx, {"clip_id": clip_id, "frame": frame, "scope": "all_tracking_on_clip",
                 "groups": paths, "recorded_samples": sum(item["samples"] for item in paths),
                 "expected_revision": hashlib.sha256(payload.encode()).hexdigest()}


def verified(before, after, idx, doc):
    expected = deepcopy(before)
    target = timeline.tracks(expected)[0][idx]
    ids = {g["id"] for g in target.pop("keyframe_groups")}
    if any(n.get("id") in ids for n in doc["data"]["nodes"]):
        return False
    target["static_view"] = {"t": 0, "yaw": 0, "pitch": 0, "roll": 0,
                             "fov": 60, "distortion": 1, "ease": 0}
    if expected == after:
        return True
    if target.get("beauty") == draft.beauty_values({"disable": True}):
        target["beauty"] = draft.beauty_values({})
    return expected == after


def arrow(icon):
    # The 19 px square contains a light arc and upper-left arrowhead.
    light = icon.convert("L")
    if light.size != (19, 19):
        return False
    return (all(light.crop(box).getextrema()[1] >= 105 for box in
                [(3, 3, 7, 7), (8, 1, 12, 4), (13, 7, 17, 11), (7, 13, 12, 17), (3, 10, 7, 14)])
            and light.crop((8, 7, 12, 11)).getextrema()[1] < 100)


def reset_point(st, tracked):
    x, y, _, _ = framing.switches(st)["rocksteady"]["box"]
    a, b = x+245, y+93
    label = "remove smart" if tracked else "smart"
    left = 42 if tracked else 66
    if (not any("manual" in label.lower() for label, _ in st.ocr((x, y+74, x+150, y+113), 3))
            or not native._find(st, (x+left, y+392, x+269, y+429), label)
            or not arrow(st.shot().crop((a-9, b-9, a+10, b+10)))):
        raise gui.StudioError("Cannot identify the Manual Framing reset arrow for this shot")
    return a, b


def change(st, pid, clip_id, expected_frame, expected_revision=None, confirm=False):
    player = Player(st, pid)
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    _, clip = native.tracking_target(before, expected_frame, player.fps, clip_id, expected_frame, False)
    groups = clip.get("keyframe_groups", [])
    nodes = native.originals(doc, groups)
    idx, info = plan(pid, before, nodes, clip_id, expected_frame, player.fps)
    if (confirm or expected_revision is not None) and expected_revision != info["expected_revision"]:
        raise ValueError("Confirm the exact expected_revision from a fresh reset preview")

    def guard():
        player.check()
        if (player.scale != 1 or player.running() or player.frame() != expected_frame
                or framing.video_selection(st, before, 1)[1] != [idx]):
            raise gui.StudioError("Select the shot and pause on the expected frame at 100% Windows scaling")
        saved = draft.load(pid)[1]
        if draft.summarize(saved) != before or native.originals(saved, groups) != nodes:
            raise gui.StudioError(ui.STALE)

    guard()
    if not confirm:
        return {**info, "status": "preview"}
    ui.inspector(st, pid, "video")
    tracked = any(g["start_frame"] <= expected_frame < g["end_frame"] for g in info["groups"])
    point = reset_point(st, tracked)
    backup = str(draft.backup(pid))
    for _ in range(2):
        if reset_point(st, tracked) != point:
            raise gui.StudioError(ui.STALE)
        guard()
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(1.5)
        if st.overlay() or st.dialogs() or draft.summarize(draft.load(pid)[1]) != before:
            break
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        if st.overlay() or st.dialogs():
            break
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        player.check()
        if player.running() or player.frame() != expected_frame or not verified(before, after, idx, saved):
            break
        return {**info, "status": "verified", "backup": backup, "removed_groups": len(groups),
                "static_view": timeline.tracks(after)[0][idx]["static_view"],
                "beauty_changes": native.beauty_changes(before, after)}
    raise gui.StudioError(f"Unconfirmed reset. Check all tracking groups before retrying. Backup: {backup}")
