"""Camera View region keys in the native timeline toolbar."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import draft, framing, gui, native, studio_ui as ui, timeline
from .playback import Player
from .tracking_range import bounds

Action = Literal["add", "remove"]


def channel(doc, clip):
    """Identify Camera View and check that all saved regions belong to this shot."""
    nodes = doc["data"]["nodes"]
    shots = [n for n in nodes if n["id"] == clip["clip_id"] and n["__type__"] == "PanoramaVideo"]
    if len(shots) != 1 or shots[0].get("view_type") != 2 or clip.get("view_mode") != "camera view":
        raise gui.StudioError("Cannot verify the Camera View shot")
    keys = [n for n in nodes if n["id"] == shots[0].get("viewing_kfs_id")]
    if (len(keys) != 1 or keys[0]["__type__"] != "PanoramaViewKeyframes" or keys[0].get("view_type") != 2
            or keys[0].get("parent_id") != clip["clip_id"] or keys[0].get("keyframes")):
        raise gui.StudioError("Cannot verify the Camera View channel")
    channel = keys[0]
    groups = clip.get("keyframe_groups", [])
    refs = channel.get("group_refs", [])
    ids = [g["id"] for g in groups]
    if len(set(ids)) != len(groups) or [r.get("g") for r in refs] != ids:
        raise gui.StudioError("Cannot identify unique Camera View regions")
    saved = native.originals(doc, groups)
    for ref, group in zip(refs, groups):
        node = saved[group["id"]]
        start, stop = ref.get("ss", 0), ref.get("se", 0)
        times = [k.get("p", 0) for k in node.get("keyframes", [])]
        if (group.get("type") != 3 or node.get("type") != 3 or node.get("parent_id") != channel["id"]
                or (start, stop) != (node.get("source_start", 0), node.get("source_end", 0))
                or not times or len(times) != group["samples"] or len(times) != len(group.get("keyframes", []))
                or any(type(t) is not int for t in times) or times != sorted(set(times))
                or not start <= times[0] <= times[-1] < stop):
            raise gui.StudioError("Cannot verify Camera View region ownership, bounds and key times")
    return channel


def portion(clip, group, fps):
    """Report the intersection with the shot, without losing off-screen interpolation keys."""
    first, end = timeline.ranges([clip], fps)[0]
    a, b = bounds(clip, group, fps)
    start, stop = max(first, a), min(end, b)
    frames = [first+round(k["t"]*fps) for k in group["keyframes"]]
    if frames != sorted(set(frames)) or not a <= frames[0] <= frames[-1] < b:
        raise gui.StudioError("Check Camera View key positions against the region bounds")
    visible = [f for f in frames if start <= f < stop]
    return {"visible_range": (start, stop) if start < stop else None, "visible_frames": visible,
            "hidden_count": len(frames)-len(visible)}


def target(summary, clip_id, fps, frame, action, group_id):
    clips = timeline.layer_video(summary)
    idx, clip, left, _ = timeline.clip_at({"tracks": [{"clips": clips}]}, frame, fps)
    if (clip["clip_id"] != clip_id or clip.get("view_mode") != "camera view"
            or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1 or clip["keyframes"]):
        raise gui.StudioError("Use a normal-speed Camera View shot without separate keys")
    groups = clip.get("keyframe_groups", [])
    if (any(g.get("type") != 3 or not g.get("keyframes") or not g.get("id") for g in groups)
            or len({g["id"] for g in groups}) != len(groups)):
        raise gui.StudioError("Expected Camera View regions only")
    hits = [g for g in groups if bounds(clip, g, fps)[0] <= frame < bounds(clip, g, fps)[1]]
    if len(hits) > 1 or (hits[0]["id"] if hits else None) != group_id:
        raise gui.StudioError("Confirm the region ID under the playhead, or omit it outside existing regions")
    keys = hits[0]["keyframes"] if hits else []
    count = sum(left+round(k["t"]*fps) == frame for k in keys)
    if action not in ("add", "remove") or count != int(action == "remove"):
        raise ValueError("Check the existing region key at the requested frame")
    return idx, clip, "remove" if count else "add" if hits else "create"


def icon(image, point):
    """Distinguish the region symbol from the plus and minus inside a region."""
    x, y = point
    crop = image.crop((x-10, y-10, x+10, y+10)).convert("L")
    for p in ((10, 4), (10, 15), (7, 7), (12, 12)):
        if crop.getpixel(p) < 180:
            raise gui.StudioError("Inactive or unrecognized region key button")
    for p in ((9, 9), (10, 10)):
        if crop.getpixel(p) > 135:
            raise gui.StudioError("Cannot verify the region key icon")
    if all(crop.getpixel(p) < 120 for p in ((6, 9), (13, 9), (5, 10), (14, 10))):
        return "create"
    if all(crop.getpixel(p) < 140 for p in ((9, 7), (10, 12))):
        return "add"
    if all(crop.getpixel(p) > 180 for p in ((9, 7), (10, 12), (5, 10), (14, 10))):
        return "remove"
    raise gui.StudioError("Cannot distinguish the region key buttons")


def verified(before, after, idx, old, new, group_id, mode, frame, fps):
    expected = deepcopy(before)
    rows = timeline.tracks(after)
    if not rows or len(rows) != len(timeline.tracks(before)) or idx >= len(rows[0]):
        return False
    clip = timeline.tracks(expected)[0][idx]
    groups = rows[0][idx].get("keyframe_groups", [])
    if mode == "create":
        added = new.keys()-old.keys()
        if len(added) != 1:
            return False
        group_id, = added
    if {k: v for k, v in old.items() if k != group_id} != {k: v for k, v in new.items() if k != group_id}:
        return False
    if [g for g in clip.get("keyframe_groups", []) if g["id"] != group_id] != [
            g for g in groups if g["id"] != group_id]:
        return False
    if groups:
        clip["keyframe_groups"] = groups
    else:
        clip.pop("keyframe_groups", None)
    if after != expected:
        return False
    # Compare full-precision samples. Studio removes the group with its final key.
    smaller, larger = (new, old) if mode == "remove" else (old, new)
    node = larger.get(group_id)
    if not node or node.get("type") != 3:
        return False
    left = round(clip["timeline"][0]*fps)
    frames = node["keyframes"]
    kept = [k for k in frames if left+round((k.get("p", 0)/1e6-clip["source_in"])*fps) != frame]
    if len(kept)+1 != len(frames):
        return False
    if kept:
        return smaller.get(group_id) == dict(node, keyframes=kept)
    return group_id not in smaller and (mode != "add") and (
        mode == "remove" or any(g["id"] == group_id and bounds(clip, g, fps)[0] <= frame < bounds(clip, g, fps)[1]
                                for g in groups))


def camera_state(doc, clip, *, cleared=False, removing=False):
    """Keep inactive perspectives, neighboring regions and dashboard layouts exact."""
    from .tracking_cut import framing_nodes

    current = dict(clip, keyframe_groups=[]) if cleared else clip
    active = channel(doc, current)
    keep = framing_nodes(doc)
    ids = {group["id"] for group in clip.get("keyframe_groups", [])}
    if any(n.get("__type__") == "PanoramaViewKeyframes" and n.get("id") != active["id"]
           and any(r.get("g") in ids for r in n.get("group_refs", [])) for n in keep.values()):
        raise gui.StudioError("Cannot edit a region shared with another view")
    if not (cleared or removing):
        return keep
    if removing:
        for gid in ids:
            keep.pop(gid)
    keep[active["id"]] = {k: v for k, v in active.items() if k != "group_refs"}
    return keep


def key_state(doc, clip, retained):
    """Only creating or removing a complete region can change its channel reference."""
    state = camera_state(doc, clip, removing=True)
    links = channel(doc, clip).get("group_refs", [])
    return state, [r for r in links if r["g"] in retained]


def change(st, pid, clip_id, action, frame, group_id=None):
    player = Player(st, pid)
    if player.scale != 1 or player.running() or player.frame() != frame:
        raise gui.StudioError("Pause on expected_frame at 100% Windows scaling")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, clip, mode = target(before, clip_id, player.fps, frame, action, group_id)
    groups = clip.get("keyframe_groups", [])
    old = native.originals(doc, groups)
    layers = native.tracking_layers(doc, before)
    retained = set(old)
    if mode == "remove" and len(old[group_id]["keyframes"]) == 1:
        retained.remove(group_id)
    state = key_state(doc, clip, retained) if layers else None

    def guard():
        player.check()
        point = timeline.button(ui.controls(st), "add_keyframe")
        saved = draft.load(pid)[1]
        if (player.running() or player.frame() != frame or saved != doc
                or framing.layer_selection(st, player, before)[1] != [idx]
                or icon(st.shot(), point) != mode):
            raise gui.StudioError("Check the selected Camera View clip, playhead and region button")
        return point

    point = guard()
    backup = str(draft.backup(pid))
    if guard() != point:
        raise gui.StudioError(ui.STALE)
    st.click(*point)
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        rows = timeline.tracks(after)
        if not rows or len(rows) != len(timeline.tracks(before)) or idx >= len(rows[0]):
            break
        current = rows[0][idx].get("keyframe_groups", [])
        new = native.originals(saved, current)
        if (verified(before, after, idx, old, new, group_id, mode, frame, player.fps)
                and native.tracking_layers(saved, after) == layers
                and (state is None or key_state(saved, rows[0][idx], retained) == state)):
            player.check()
            return {"status": "verified", "frame": frame, "clip_id": clip_id, "action": action,
                    "regions": current, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed region change. Inspect Studio before retrying. Backup: {backup}")
