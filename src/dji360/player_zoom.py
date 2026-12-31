"""Operate the native player wheel or inspector Zoom field and verify the saved lens."""
from __future__ import annotations

from dataclasses import dataclass
import time

from . import draft, framing, gui, native, player_drag, studio_ui as ui, timeline
from . import tracking_key, tracking_view
from .playback import Player
from .tracking_time import Between, vector_at


@dataclass(frozen=True)
class Target:
    scope: str
    node_id: str
    index: int | Between | None
    active_samples: int = 1


def resolve(doc, summary, clip_id, frame, group_id, fps, *, layers=False):
    clips = timeline.layer_video(summary) if layers else framing.video_layer(summary)
    idx, clip, start, _ = timeline.clip_at({"tracks": [{"clips": clips}]}, frame, fps)
    groups = clip.get("keyframe_groups", [])
    tracked = group_id is not None and groups and all(g["type"] == 2 for g in groups)
    if (not clip_id or framing.video_index(summary, clip_id, layers=layers) != idx or clip["type"] != "PanoramaVideo"
            or clip.get("speed_type") == 3 or (not tracked and clip.get("speed", 1) != 1)):
        raise gui.StudioError("Pause on the requested normal-speed OSV shot")
    view = clip.get("view_mode")
    offset = frame-start
    if group_id is not None:
        if not group_id or not any(g["id"] == group_id for g in groups):
            raise gui.StudioError("Check group_id on the selected OSV")
        if tracked:
            paths = native.originals(doc, groups)
            native.tracking_channels(doc, clip, [group_id])
            clock = tracking_view.TrackingTime(doc, clip, fps)
            _, _, group, index = tracking_view.target(summary, paths, clip_id, group_id, frame, fps, clock=clock, interpolate=True)
            return idx, Target("tracking_group", group_id, index, group["active_samples"])
        if view not in ("free view", "camera view"):
            raise gui.StudioError("Choose Free View for movements or Camera View for a region")
        _, index = player_drag.grouped_key(doc, clip, group_id, offset, fps)
        return idx, Target("region_key" if view == "camera view" else "movement_key", group_id, index)
    if view not in ("free view", "direction lock"):
        raise gui.StudioError("Camera View needs the region group_id at a visible key")
    framing.manual_channels(doc, clip_id, keys=True)
    channel = native.tracking_channel(doc, clip)
    if groups and all(g["type"] == 2 for g in groups):
        tracking_key.gap(clip, frame, fps)
    else:
        player_drag.manual_pose(clip, offset, fps)
    if not groups and clip.get("static_view"):
        if channel.get("keyframes") or channel.get("group_refs"):
            raise gui.StudioError("Unexpected keys on the static view")
        shot = next(n for n in doc["data"]["nodes"] if n["id"] == clip_id)
        ref = shot["freedom_view_id" if view == "free view" else "dir_lock_view_id"]
        return idx, Target("static", ref, None)
    key = tracking_key.at_frame(channel, clip, frame, fps)
    if not key:
        raise gui.StudioError("Pause exactly on one manual key or provide its group_id")
    return idx, Target("manual_key", channel["id"], channel["keyframes"].index(key))


def lens(vector, steps):
    """Studio spans 130 degrees of FOV and one unit of distortion in 24 notches."""
    return (min(150., max(20., vector[3]-steps*130/24)),
            min(1., max(0., vector[4]-steps/24)))


def vectors(node, target):
    if target.scope == "static":
        base, offset = node["view_param"], node.get("view_offset", [0.]*5)
        tracking_view.pose({"v": base})
        tracking_view.pose({"v": offset})
        return [[a+b for a, b in zip(base, offset)]]
    samples = node["keyframes"]
    if target.scope != "tracking_group":
        samples = [samples[target.index]]
    for sample in samples:
        tracking_view.pose(sample)
    return [s["v"] for s in samples]


def snapshot(doc, clip_id, target, *, axes=(3, 4)):
    """Keep all nodes except the requested pose components and the shot's FOV edit flag."""
    def protected(vector):
        return [v for i, v in enumerate(vector) if i not in axes]

    nodes = doc["data"]["nodes"]
    keep = {n["id"]: n for n in nodes}
    if not clip_id or len(keep) != len(nodes) or keep.get(clip_id, {}).get("__type__") != "PanoramaVideo":
        raise gui.StudioError("Cannot verify unique shot and lens nodes")
    node = keep[target.node_id]
    values = vectors(node, target)
    if any(not (19.9999 <= v[3] <= 150.0001 and -.0001 <= v[4] <= 1.0001) for v in values):
        raise gui.StudioError("Unsupported native lens values")
    if target.scope == "static":
        keep[node["id"]] = dict(node, view_offset=protected(node.get("view_offset", [0.]*5)))
    else:
        keys = list(node["keyframes"])
        for i in range(len(keys)) if target.scope == "tracking_group" else (target.index,):
            keys[i] = dict(keys[i], v=protected(keys[i]["v"]))
        keep[node["id"]] = dict(node, keyframes=keys)

    shot = keep[clip_id].copy()
    mid = shot.get("metadata_id")
    flag = None
    if mid:
        meta = keep.get(mid, {})
        if (meta.get("__type__") != "Metadata" or meta.get("parent_id") != clip_id
                or not isinstance(meta.get("entries"), dict)
                or any(n.get("metadata_id") == mid and n["id"] != clip_id for n in nodes)):
            raise gui.StudioError("Cannot verify the lens metadata")
        entries = meta["entries"].copy()
        flag = entries.pop("clip.fovChanged", None)
        if flag not in (None, "0", "1"):
            raise gui.StudioError("Unknown FOV flag")
        if flag and not entries and set(meta) == {"id", "__type__", "parent_id", "entries"}:
            del keep[mid], shot["metadata_id"]
        else:
            keep[mid] = dict(meta, entries=entries)
    keep[clip_id] = shot
    return values, keep, mid, flag


def settings(nodes):
    matches = [n for n in nodes.values() if n["__type__"] == "DraftSettings"]
    mode = matches[0].get("panorama_gesture_mode", 0) if len(matches) == 1 else None
    if type(mode) is not int or mode not in (0, 1):
        raise gui.StudioError("Unknown player gesture mode")
    return matches[0]


def matches_lens(previous, actual, steps):
    fov, distortion = lens(previous, steps)
    return (previous[:3] == actual[:3] and abs(actual[3]-fov) < .00004
            and abs(actual[4]-distortion) < .000002)


def verify(before, after, steps, globe):
    old, keep, mid, flag = before
    new, current, saved_mid, saved_flag = after
    # Studio can first persist a previously selected globe state with this edit.
    gesture = settings(keep)
    expected = dict(keep)
    if settings(current) != gesture:
        expected[gesture["id"]] = dict(gesture, panorama_gesture_mode=int(globe))
    if (expected != current or len(old) != len(new) or (mid and saved_mid != mid)
            or (saved_flag != flag and saved_flag != "1") or (not mid and saved_mid and saved_flag != "1")):
        return False
    return (any(a[3:] != b[3:] for a, b in zip(old, new))
            and all(matches_lens(a, b, steps) for a, b in zip(old, new)))


def wheel(st, overlay, box, render, steps, guard):
    """Send exactly one wheel message to the selected Studio player window."""
    hwnd = overlay.NativeWindowHandle
    if not hwnd or overlay.ProcessId != st.root().ProcessId or overlay.AutomationId != "playerOverlay":
        raise gui.StudioError("Cannot identify the Studio player overlay")
    (x, y), _ = player_drag.points(box, render, 0, 0)
    left, top, _, _ = st.rect()
    a, b = left+box[0]+x, top+box[1]+y
    if not (-32768 <= a <= 32767 and -32768 <= b <= 32767):
        raise gui.StudioError("Player center outside Windows wheel coordinates")

    def send(message, delta, pos):
        if (st.overlay() or not gui._user32.IsWindowVisible(hwnd)
                or gui.uia.ControlFromHandle(hwnd).ProcessId != overlay.ProcessId
                or not gui._user32.PostMessageW(hwnd, message, delta, pos)):
            raise gui.StudioError("Studio wheel target changed")

    send(0x200, 0, (y << 16) | x)
    time.sleep(.15)
    guard()
    send(0x20A, ((120*steps) & 65535) << 16, ((b & 65535) << 16) | (a & 65535))


def inspector_drag(st, pid, pixels, guard):
    """Use the numeric Zoom scrubber between the magnifiers, in Studio pixels."""
    ui.inspector(st, pid, "video")
    controls = framing.switches(st)
    x, y = controls["rocksteady"]["box"][:2]
    size = st.shot().size
    start = ui.check_point((x+210, y+201), size)
    end = ui.check_point((start[0]+pixels, start[1]), size)
    label = st.ocr((x, y+183, x+95, y+216), 3)
    number = st.ocr((x+189, y+186, x+232, y+215), 4)
    if (not any(t.lower() == "zoom" for t, _ in label)
            or not any(sum(c.isdigit() for c in t) >= 2 for t, _ in number)):
        raise gui.StudioError("Scroll Video to the top and show the numeric Zoom control")
    guard()
    if st.overlay() or st.dialogs() or framing.switches(st) != controls or st.shot().size != size:
        raise gui.StudioError(ui.STALE)
    ui._drag(st, st.hwnd, start, end)


def change(st, pid, clip_id, frame, steps=0, group_id=None, *, inspector_pixels=0):
    if type(steps) is not int or abs(steps) > 24:
        raise ValueError("Use a whole number of wheel notches from -24 to 24")
    if (type(inspector_pixels) is not int
            or inspector_pixels and (steps or not 3 <= abs(inspector_pixels) <= 60)):
        raise ValueError("Use either notches or a Zoom drag of 3 to 60 whole pixels in either direction")
    player = Player(st, pid)
    if inspector_pixels and player.scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for the inspector Zoom field")
    # Positive drag widens the lens. One pixel covers 1/200 of the range.
    units = -inspector_pixels*24/200 if inspector_pixels else steps
    original = draft.load(pid)[1]
    summary = draft.summarize(original)
    layered = tracking_view.layered_path(summary, clip_id, group_id) is not None
    clips = timeline.layer_video(summary) if layered else framing.video_layer(summary)
    clip = clips[framing.video_index(summary, clip_id, layers=layered)]
    if steps and tracking_view.visible_title(summary, frame, player.fps):
        raise gui.StudioError("Use inspector_pixels while a title is visible")
    window = None
    if group_id and clip.get("speed_type") == 3:
        from . import tracking_curve

        idx, clip = native.tracking_target(summary, frame, player.fps, clip_id, frame, False, direction_lock=True)
        window = tracking_curve.locate(st, player, original, clip, group_id, frame)
        target = Target("tracking_group", group_id, None, window.group["active_samples"])
    else:
        idx, target = resolve(original, summary, clip_id, frame, group_id, player.fps, layers=layered)
    before = snapshot(original, clip_id, target)
    settings(before[1])
    overlay = st.by_id("playerOverlay")
    if not overlay:
        raise gui.StudioError("Return to the single timeline player")
    box, render = st.rel(overlay), st.player()[0]
    player_drag.points(box, render, 0, 0)
    point = box[2]-round(132*player.scale), box[3]+round(32*player.scale)
    globe = timeline.switch_state(st.shot(), point, player.scale)

    def guard(before_input=True, *, selected=True):
        player.check()
        if (player.running() or player.frame() != frame or st.rel(overlay) != box
                or st.player()[0] != render
                # Studio hides the globe switch when the clip is deselected.
                or (selected and timeline.switch_state(st.shot(), point, player.scale) != globe)
                or framing.layer_selection(st, player, summary)[1] != ([idx] if selected else [])
                or before_input and draft.load(pid)[1] != original):
            raise gui.StudioError("Pause at the expected frame and keep only the target shot selected")

    guard()
    # Every sample of a variable-speed path must have the same lens.
    index = target.index if target.scope == "tracking_group" and not window else 0
    values = before[0]
    previous = vector_at(values, index)
    fov, distortion = lens(previous, units)
    result = dict(clip_id=clip_id, frame=frame, notches=steps, scope=target.scope,
                  group_id=group_id, samples=len(values), active_samples=target.active_samples,
                  hidden_samples=len(values)-target.active_samples,
                  previous=dict(fov=previous[3], distortion=previous[4]),
                  requested=dict(fov=fov, distortion=distortion))
    if window:
        result.update(window.details())
    if inspector_pixels:
        result["inspector_pixels"] = inspector_pixels
    if not units:
        return dict(result, status="read")
    if all(matches_lens(a, a, units) for a in values):
        return dict(result, status="unchanged", saved=result["previous"])
    if inspector_pixels and (target.scope == "tracking_group" or layered):
        # After Undo the inspector can retain the previous path's pose. Scrubbing
        # Zoom then writes stale yaw and pitch along with the intended lens.
        timeline.select_layer(st, player, summary, [])
        guard(selected=False)
        timeline.select_layer(st, player, summary, [clip_id])
        guard()
    backup = str(draft.backup(pid))
    if inspector_pixels:
        inspector_drag(st, pid, inspector_pixels, guard)
    else:
        wheel(st, overlay, box, render, steps, guard)
    deadline = time.monotonic()+25
    while time.monotonic() < deadline:
        time.sleep(.45)
        try:
            saved = draft.load(pid)[1]
        except (ValueError, OSError):
            continue
        if saved == original or timeline.gesture_history(original, saved):
            continue
        try:
            after = snapshot(saved, clip_id, target)
            if not verify(before, after, units, globe):
                break
            guard(False)
            if draft.load(pid)[1] != saved:
                break
            value = vector_at(after[0], index)
            return dict(result, status="verified", saved=dict(fov=value[3], distortion=value[4]), backup=backup)
        except (KeyError, IndexError, TypeError, ValueError, gui.StudioError):
            break
    raise gui.StudioError(f"Unconfirmed player zoom. Inspect Studio before retrying. Backup: {backup}")
