"""Reset movements, Smart Tracking paths or Camera View regions with the Manual Framing circular arrow."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import time

from . import draft, framing, gui, movement, native, regions, studio_ui as ui, timeline, tracking_range
from .playback import Player


def revision(pid, clip_id, frame, summary, nodes):
    # IDs survive changes to the poses, including inactive samples.
    payload = json.dumps([pid, clip_id, frame, summary, nodes], sort_keys=True, allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def camera_target(summary, frame, fps):
    clips = framing.video_layer(summary)
    idx, clip, _, _ = timeline.clip_at({"tracks": [{"clips": clips}]}, frame, fps)
    if (clip.get("view_mode") != "camera view" or clip["type"] != "PanoramaVideo"
            or clip.get("speed_type") == 3 or clip.get("speed") != 1 or clip["keyframes"]):
        raise gui.StudioError("Use a normal-speed Camera View shot without separate keys")
    return idx, clip


def region_plan(pid, summary, nodes, clip_id, frame, fps, *, protected=None):
    idx, clip = camera_target(summary, frame, fps)
    groups = clip.get("keyframe_groups", [])
    ids = [g.get("id") for g in groups]
    if (not clip_id or clip["clip_id"] != clip_id or not ids or not all(ids)
            or len(set(ids)) != len(ids) or set(ids) != nodes.keys()):
        raise gui.StudioError("Check the selected shot ID and all Camera View regions")
    left = round(clip["timeline"][0]*fps)
    previous = None
    ranges = []
    for group in sorted(groups, key=lambda g: g["source_in"]):
        node = nodes[group["id"]]
        start, stop = tracking_range.bounds(clip, group, fps)
        frames = [left+round(k["t"]*fps) for k in group.get("keyframes", [])]
        saved = [left+round((k.get("p", 0)/1e6-clip["source_in"])*fps) for k in node.get("keyframes", [])]
        if (group.get("type") != 3 or node.get("type") != 3 or node.get("id") != group["id"]
                or (previous is not None and previous > start) or start >= stop
                or not frames or group.get("samples") != len(frames)
                or frames != saved or frames != sorted(set(frames)) or not start <= frames[0] <= frames[-1] < stop):
            raise gui.StudioError("Cannot verify every saved region and key on the selected shot")
        ranges.append({"group_id": group["id"], "start_frame": start, "end_frame": stop, "key_frames": frames,
                       **regions.portion(clip, group, fps)})
        previous = stop
    info = {"clip_id": clip_id, "frame": frame, "scope": "all_regions_on_clip", "groups": ranges,
            "region_keys": sum(len(g["key_frames"]) for g in ranges),
            "can_reset": any(g["visible_range"] for g in ranges)}
    if info["can_reset"]:
        info["expected_revision"] = revision(pid, clip_id, frame, summary, [nodes, protected])
    else:
        info["reason"] = "All regions are hidden by the cut. Studio disables the reset arrow on this shot."
    return idx, info


def camera_state(doc, clip, *, cleared=False, removing=False):
    """Keep inactive perspectives, neighboring regions and dashboard layouts exact."""
    from .tracking_cut import framing_nodes

    current = dict(clip, keyframe_groups=[]) if cleared else clip
    channel = regions.channel(doc, current)
    keep = framing_nodes(doc)
    ids = {group["id"] for group in clip.get("keyframe_groups", [])}
    if any(n.get("__type__") == "PanoramaViewKeyframes" and n.get("id") != channel["id"]
           and any(r.get("g") in ids for r in n.get("group_refs", [])) for n in keep.values()):
        raise gui.StudioError("Cannot clear a region shared with another view")
    if not (cleared or removing):
        return keep
    if removing:
        for gid in ids:
            keep.pop(gid)
    keep[channel["id"]] = {k: v for k, v in channel.items() if k != "group_refs"}
    return keep


def plan(pid, summary, nodes, clip_id, frame, fps, *, channel=None):
    idx, clip = native.tracking_target(summary, frame, fps, clip_id, frame, False, direction_lock=True, titles=True)
    groups = clip.get("keyframe_groups", [])
    ids = [g.get("id") for g in groups]
    if (not clip_id or not ids or not all(ids) or len(set(ids)) != len(ids)
            or set(ids) != nodes.keys() or clip.get("speed_type") == 3
            or (clip["keyframes"] and channel is None)
            or clip.get("speed") != 1 or any(g.get("type") != 2 for g in groups)):
        raise gui.StudioError("Use a normal-speed Free View or Direction Lock OSV shot with Smart Tracking")
    if any(clip.get("beauty", {}).get(k) for k in draft.BEAUTY):
        raise gui.StudioError("Check existing Beauty levels before clearing tracking")
    manual = []
    if channel is not None:
        manual = tracking_range.manual_frames(clip, fps)
        left = round(clip["timeline"][0]*fps)
        actual = [left+round((k.get("p", 0)/1e6-clip["source_in"])*fps) for k in channel.get("keyframes", [])]
        if (manual != actual or [r.get("g") for r in channel.get("group_refs", [])] != ids
                or any(n.get("parent_id") != channel.get("id") for n in nodes.values())):
            raise gui.StudioError("Cannot verify every manual key and tracking path on the selected channel")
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
    scope = "all_tracking_and_manual_keys_on_clip" if manual else "all_tracking_on_clip"
    return idx, {"clip_id": clip_id, "frame": frame, "scope": scope, "manual_frames": manual,
                 "groups": paths, "recorded_samples": sum(item["samples"] for item in paths),
                 "expected_revision": revision(pid, clip_id, frame, summary, [nodes, channel])}


def movement_plan(pid, summary, nodes, channel, clip_id, frame, fps):
    idx, clip = native.tracking_target(summary, frame, fps, clip_id, frame, False)
    spans = movement.group_ranges(clip, fps)
    refs = channel.get("group_refs", [])
    if (not clip_id or not spans or clip.get("speed_type") == 3 or clip.get("speed") != 1
            or any(clip.get("beauty", {}).get(k) for k in draft.BEAUTY)
            or len(refs) != len(spans) or set(nodes) != {g["id"] for _, _, g in spans}
            or set(nodes) != {ref.get("g") for ref in refs}):
        raise gui.StudioError("Use a normal-speed Free View shot with complete movements and no Beauty levels")
    left, right = timeline.ranges([clip], fps)[0]

    def frames(keys):
        return [left+round(k["t"]*fps) for k in keys]

    def saved(keys):
        return [left+round((k.get("p", 0)/1e6-clip["source_in"])*fps) for k in keys]

    manual = frames(clip["keyframes"])
    if (manual != saved(channel.get("keyframes", [])) or manual != sorted(set(manual))
            or any(not left <= t < right or any(a <= t <= b for a, b, _ in spans) for t in manual)):
        raise gui.StudioError("Cannot verify all manual keys outside the movements")
    groups = []
    for start, end, group in spans:
        node = nodes[group["id"]]
        keys = frames(group["keyframes"])
        if node.get("type") != 1 or node.get("id") != group["id"] or saved(node.get("keyframes", [])) != keys:
            raise gui.StudioError("Cannot verify the original movement keys")
        groups.append({"group_id": group["id"], "preset": group["movement"]["preset"],
                       "start_frame": start, "end_frame": end, "key_frames": keys})
    return idx, {"clip_id": clip_id, "frame": frame, "scope": "all_movements_and_manual_keys_on_clip",
                 "groups": groups, "manual_frames": manual,
                 "expected_revision": revision(pid, clip_id, frame, summary, [nodes, channel])}


def verified(before, after, idx, doc, *, movements=False):
    expected = deepcopy(before)
    target = timeline.tracks(expected)[0][idx]
    ids = {g["id"] for g in target.pop("keyframe_groups")}
    if any(n.get("id") in ids for n in doc["data"]["nodes"]):
        return False
    if movements:
        channel = native.free_channel(doc, target["clip_id"])
        if (channel.get("keyframes") or channel.get("group_refs")
                or any(ids.intersection(n.get("ref_nodes", [])) for n in doc["data"]["nodes"])):
            return False
        target["keyframes"] = []
    if target.get("view_mode") == "camera view":
        return expected == after
    if target["keyframes"]:
        channel = native.tracking_channel(doc, target)
        if channel.get("keyframes") or channel.get("group_refs"):
            return False
        target["keyframes"] = []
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


def region_point(st, mode="camera view"):
    x, y, _, _ = framing.switches(st)["rocksteady"]["box"]
    a, b = x+245, y+93
    framing.mode_label(st.ocr((x, y-65, x+250, y-24), 3), mode)
    if (not any("manual" in word.lower() for word, _ in st.ocr((x, y+74, x+150, y+113), 3))
            or not arrow(st.shot().crop((a-9, b-9, a+10, b+10)))):
        raise gui.StudioError("Cannot confirm the Manual Framing reset arrow")
    return a, b


def change(st, pid, clip_id, expected_frame, expected_revision=None, confirm=False, *,
           camera=False, movements=False):
    if camera and movements:
        raise ValueError("Choose only one type of reset")
    player = Player(st, pid)
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    if camera:
        _, clip = camera_target(before, expected_frame, player.fps)
    else:
        _, clip = native.tracking_target(before, expected_frame, player.fps, clip_id, expected_frame, False,
                                         direction_lock=not movements, titles=not movements)
    groups = clip.get("keyframe_groups", [])
    nodes = native.originals(doc, groups)
    if movements:
        channel = native.free_channel(doc, clip_id)
        idx, info = movement_plan(pid, before, nodes, channel, clip_id, expected_frame, player.fps)
    elif camera:
        protected = camera_state(doc, clip)
        retained = camera_state(doc, clip, removing=True)
        idx, info = region_plan(pid, before, nodes, clip_id, expected_frame, player.fps, protected=protected)
    else:
        channel = native.tracking_channel(doc, clip)
        idx, info = plan(pid, before, nodes, clip_id, expected_frame, player.fps, channel=channel)
        protected = native.tracking_channels(doc, clip)
        retained = native.tracking_channels(doc, clip, nodes, keys=True, offset=True)
    tracking = not camera and not movements
    layers = native.tracking_layers(doc, before) if tracking and any(t["type"] == 3 for t in before["tracks"]) else {}
    if layers:
        info["expected_revision"] = revision(pid, clip_id, expected_frame, doc, info["expected_revision"])
    if camera and not info["can_reset"] and (confirm or expected_revision is not None):
        raise gui.StudioError(info["reason"])
    if (confirm or expected_revision is not None) and expected_revision != info["expected_revision"]:
        raise ValueError("Confirm the exact expected_revision from a fresh reset preview")

    def guard():
        player.check()
        if (player.scale != 1 or player.running() or player.frame() != expected_frame
                or framing.layer_selection(st, player, before)[1] != [idx]):
            raise gui.StudioError("Select the shot and pause on the expected frame at 100% Windows scaling")
        saved = draft.load(pid)[1]
        if ((layers and saved != doc) or draft.summarize(saved) != before or native.originals(saved, groups) != nodes
                or camera and camera_state(saved, clip) != protected
                or tracking and native.tracking_channels(saved, clip) != protected
                or movements and native.free_channel(saved, clip_id) != channel):
            raise gui.StudioError(ui.STALE)

    guard()
    if not confirm:
        return {**info, "status": "preview"}
    ui.inspector(st, pid, "video")
    tracked = any(g["start_frame"] <= expected_frame < g["end_frame"] for g in info["groups"])

    def locate():
        if movements:
            return region_point(st, "free view")
        return region_point(st) if camera else reset_point(st, tracked)

    point = locate()
    backup = str(draft.backup(pid))
    for _ in range(2):
        if locate() != point:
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
        if (player.running() or player.frame() != expected_frame
                or not verified(before, after, idx, saved, movements=movements)
                or (layers and native.tracking_layers(saved, after) != layers)
                or camera and camera_state(saved, clip, cleared=True) != retained
                or tracking and native.tracking_channels(saved, clip, offset=True) != retained):
            break
        if camera:
            return {**info, "status": "verified", "backup": backup, "removed_groups": len(groups)}
        return {**info, "status": "verified", "backup": backup, "removed_groups": len(groups),
                "static_view": timeline.tracks(after)[0][idx]["static_view"],
                "beauty_changes": native.beauty_changes(before, after)}
    raise gui.StudioError(f"Unconfirmed reset. Check all framing groups before retrying. Backup: {backup}")
