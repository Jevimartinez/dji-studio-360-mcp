"""Smart Tracking through DJI Studio's own player. No desktop-wide mouse input."""
from __future__ import annotations

import time
from copy import deepcopy

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player
from .labels import matches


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


def _same_smart_button(st, panel, point):
    """The dimmed overlay can add the leading target icon to the OCR box."""
    x, y = point
    for zoom in (2, 1.6, 3):
        hits = [box for text, box in st.ocr(panel, zoom, False) if matches("smart", text)]
        if len(hits) > 1:
            return False
        if hits:
            left, top, right, bottom = hits[0]
            return (left < x < right and top < y < bottom
                    and abs(x-(left+right)//2) <= min((right-left)/4, bottom-top)
                    and abs(y-(top+bottom)//2) <= 2)
    return False


def _clear_of_queue(box, queue):
    x, y, r, b = box
    left, top, right, bottom = queue
    return r+4 < left or b+4 < top or x-4 > right or y-4 > bottom


def _activate_selection(st, overlay, panel, bar, button, coords, guard):
    """Use Studio's task panel to enable an otherwise click-through target window."""
    tasks = st.by_id("exportListButton")
    if (not tasks or not tasks.IsEnabled or tasks.ProcessId != st.root().ProcessId
            or st.rel(tasks)[3] > panel[1] or len(st.dialogs()) != 1
            or not _same_smart_button(st, panel, button) or not _find(st, bar, "select")):
        raise gui.StudioError("Cannot verify the tracking dialog and task button")
    guard()
    st._send(st.hwnd, *ui.center(st.rel(tasks)))
    time.sleep(.8)
    for attempt in range(3):
        guard()
        dialogs = st.dialogs()
        queues = [d for d in dialogs if gui._is_queue(d)]
        if len(queues) != 1 or gui._user32.GetWindowLongW(overlay, -20) & 0x20:
            break
        queue = st.rel(queues[0])
        st._export_queue = overlay
        if not (_clear_of_queue(coords, queue) and _clear_of_queue(bar, queue)
                and _clear_of_queue((*button, *button), queue)):
            if len(dialogs) == 1:
                gui._dismiss_queue(st)
            raise gui.StudioError("Studio's task panel overlaps the target. Widen Studio or reframe the shot.")
        if len(dialogs) == 2 and _find(st, bar, "select"):
            return queue
        if (attempt == 2 or len(dialogs) != 1 or _find(st, bar, "select")
                or not _same_smart_button(st, panel, button)):
            break
        # The first click can be consumed by the outgoing popup. Only re-open
        # while the task list is the sole dialog and no target has been drawn.
        guard()
        st._send(st.hwnd, *button)
        time.sleep(.85)
    raise gui.StudioError("Cannot verify Studio's target selection above the task panel")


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


def tracking_button(st, player, panel, guard):
    """Reveal Smart Tracking when a taller timeline shortens the Video inspector."""
    button = _find(st, panel, "smart")
    if button:
        return button
    from . import image_controls

    guard()
    image_controls.scroll_image(st, player, bottom=True)
    guard()
    button = _find(st, panel, "smart")
    if not button:
        raise gui.StudioError("Smart Tracking is not visible on the Video panel")
    return button


def tracking_layers(doc, summary, *, movements=False):
    """Keep title and audio subtrees and their assets, including fields omitted by the reader."""
    rows = summary["tracks"][1:]
    if not rows:
        return {}
    nodes = timeline.history_nodes(doc)
    roots = {t["id"] for t in rows}
    if not roots <= nodes.keys() or len(roots) != len(rows):
        raise gui.StudioError("Cannot verify the original title and audio tracks")
    # Adding/removing a movement changes type-15 template assets and their references.
    roots.update(k for k, n in nodes.items() if n["__type__"] == "Asset"
                 and not (movements and n.get("type") == 15))
    ids = draft._descendants(list(nodes.values()), roots)
    if any(c["clip_id"] not in ids for t in rows for c in t["clips"]):
        raise gui.StudioError("Cannot verify all title and audio clips")
    return {k: nodes[k] for k in ids}


def tracking_panel(st, player, summary, idx):
    clips = timeline.layer_video(summary)
    if len(clips) == 1 and not any(t["type"] == 3 for t in summary["tracks"]):
        timeline.select_layer(st, player, summary, [clips[idx]["clip_id"]])
    _, selected = framing.layer_selection(st, player, summary)
    if selected != [idx]:
        raise gui.StudioError("Select the target shot with dji_select_clip")
    ui.inspector(st, player.pid, "video")


def open_range(clip, position, fps, expected_groups):
    """Confirm existing Smart Tracking IDs and find the next occupied frame."""
    existing = clip.get("keyframe_groups", [])
    ids = [g.get("id") for g in existing]
    if not existing or not expected_groups or not all(ids) or ids != expected_groups or len(ids) != len(set(ids)):
        raise gui.StudioError("Confirm all existing tracking group IDs in saved order")
    left = round(clip["timeline"][0]*fps)
    stop = right = round(clip["timeline"][1]*fps)
    previous = left
    for group in sorted(existing, key=lambda g: g["source_in"]):
        start = left + round((group["source_in"]-clip["source_in"])*fps)
        end = left + round((group["source_out"]-clip["source_in"])*fps)
        if (group.get("type") != 2 or group.get("samples", 0) < 2 or not previous <= start < end <= right
                or start <= position < end):
            raise gui.StudioError("Use an untracked interval between complete Smart Tracking groups")
        previous = end
        if start > position:
            stop = min(stop, start)
    if stop-position < 2:
        raise gui.StudioError("Need at least two untracked frames")
    return stop


def available_range(clip, position, fps):
    """The playhead can start a forward pass up to the next active group or the shot end."""
    left, right = (round(t*fps) for t in clip["timeline"])
    if (not left <= position < right or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1
            or len(clip["keyframes"]) > 1):
        return None
    existing = clip.get("keyframe_groups", [])
    if existing:
        if clip["keyframes"]:
            return None
        try:
            right = open_range(clip, position, fps, [g.get("id") for g in existing])
        except gui.StudioError:
            return None
    if right-position < 2:
        return None
    return {"start_frame": position, "end_frame": right, "frames": right-position}


def confirm_range(available, expected_end_frame):
    if not available or (expected_end_frame is not None and
                         (type(expected_end_frame) is not int or expected_end_frame != available["end_frame"])):
        raise gui.StudioError("No matching forward tracking interval. Preview the clip and check expected_end_frame.")


def coverage(doc, clip, group, available, fps):
    """Count distinct timeline frames, excluding inactive samples outside the saved edges."""
    start, stop = available["start_frame"], available["end_frame"]
    offset = round(clip["timeline"][0]*fps)
    source = clip["source_in"]
    node = originals(doc, [group])[group["id"]]
    low, high = (round(group[key]*1e6) for key in ("source_in", "source_out"))
    first, end = (offset+round((t/1e6-source)*fps) for t in (low, high))
    sample_stop = draft.tracking_sample_stop(node["keyframes"], low, high, fps)
    frames = {offset+round((k["p"]/1e6-source)*fps) for k in node["keyframes"] if low <= k["p"] < sample_stop}
    active = {frame for frame in frames if start <= frame < stop}
    missing = stop-start-len(active)
    report = {"requested": available, "saved_start_frame": first, "saved_end_frame": end,
              "sampled_frames": len(active), "missing_frames": missing,
              "complete": (first, end) == (start, stop) and not missing and active == frames}
    if sample_stop != high:
        report["terminal_sample_us"] = sample_stop
    # A shorter saved group can leave an open tail. Never suggest drawing over
    # a hole inside a path, a one-frame gap or an existing manual key.
    if (first == start and start+2 <= end <= stop-2 and active == frames
            and len(active) == end-start and max(active) < end
            and group.get("active_samples") == len(active) and not clip["keyframes"]
            and group in clip.get("keyframe_groups", [])):
        gap = available_range(clip, end, fps)
        if gap and gap["end_frame"] == stop:
            report["remaining_range"] = gap
    return report


def free_channel(doc, clip_id):
    nodes = doc["data"]["nodes"]
    shots = [n for n in nodes if n.get("id") == clip_id and n.get("__type__") == "PanoramaVideo"]
    if len(shots) == 1 and shots[0].get("freedom_kfs_id"):
        channels = [n for n in nodes if n.get("id") == shots[0]["freedom_kfs_id"]
                    and n.get("__type__") == "PanoramaViewKeyframes"]
        if len(channels) == 1:
            return channels[0]
    raise gui.StudioError("Cannot identify the selected shot's Free View keys")


def originals(doc, groups):
    ids = {g["id"] for g in groups}
    nodes = [n for n in doc["data"]["nodes"] if n.get("id") in ids]
    if len(nodes) != len(ids) or any(n.get("__type__") != "PanoramaKeyframeGroup" for n in nodes):
        raise gui.StudioError("Cannot verify every saved tracking group")
    return {n["id"]: n for n in nodes}


def paths_on_track(summary):
    groups = [g for clip in timeline.tracks(summary)[0] for g in clip.get("keyframe_groups", [])
              if g.get("type") == 2]
    if len({g["id"] for g in groups}) != len(groups):
        raise gui.StudioError("Tracking groups must belong to independent shots")
    return groups


def added_group(clip, groups, start, stop, fps):
    existing = clip["keyframe_groups"]
    saved = [g for g in groups if g.get("id") in {old["id"] for old in existing}]
    added = [g for g in groups if g not in saved]
    if len(added) != 1 or len(saved) != len(existing) or any(g not in saved for g in existing):
        return None
    new = added[0]
    if not new.get("id") or new.get("type") != 2 or new.get("samples", 0) < 2:
        return None
    left = round(clip["timeline"][0]*fps)
    a = left + round((new["source_in"]-clip["source_in"])*fps)
    b = left + round((new["source_out"]-clip["source_in"])*fps)
    return added if a == start and a < b <= stop else None


def tracking_joins(clip, fps):
    """Report the pose change at adjacent tracked ranges, including yaw wraparound."""
    groups = sorted(clip.get("keyframe_groups", []), key=lambda g: g["source_in"])
    result = []
    for left, right in zip(groups, groups[1:]):
        if left["type"] != 2 or right["type"] != 2:
            continue
        a = left.get("active_last", left.get("last"))
        b = right.get("active_first", right.get("first"))
        if not a or not b or abs(right["source_in"]-left["source_out"])*fps > .5:
            continue
        frame = round((clip["timeline"][0]+b["t"])*fps)
        first, end = timeline.ranges([clip], fps)[0]
        if not first < frame < end:
            continue
        delta = {}
        for key in ("yaw", "pitch", "roll", "fov", "distortion"):
            difference = b[key]-a[key]
            if key in ("yaw", "roll"):
                difference = (difference + 180) % 360 - 180
            delta[key] = round(difference, 3)
        result.append({"previous_group": left["id"], "next_group": right["id"],
                       "timeline_frame": frame, "delta": delta})
    return result


def tracking_target(summary, position, fps, clip_id, expected_frame, editing, expected_groups=None, *,
                    direction_lock=False, titles=False):
    clips = timeline.layer_video(summary) if titles else framing.video_layer(summary, layers=True)
    index, clip, _, _ = timeline.clip_at({"tracks": [{"clips": clips}]}, position, fps)
    modes = ("free view", "direction lock") if direction_lock else ("free view",)
    if clip.get("view_mode") not in modes or clip["type"] != "PanoramaVideo":
        allowed = "Free View or Direction Lock" if direction_lock else "Free View"
        raise gui.StudioError(f"Place the playhead on a {allowed} OSV shot")
    if editing and (len(clips) > 1 or len(timeline.tracks(summary)) > 1) and (clip_id is None or expected_frame is None):
        raise ValueError("Confirm the clip_id and expected_frame from the tracking preview")
    if ((clip_id is not None and clip_id != clip["clip_id"])
            or (expected_frame is not None and expected_frame != position)):
        raise gui.StudioError("The clip or frame changed. Preview the target again.")
    if editing and (clip.get("keyframe_groups") or expected_groups):
        if clip_id is None or expected_frame is None or clip["keyframes"]:
            raise gui.StudioError("Confirm the clip and frame and use a shot without additional framing keys")
        open_range(clip, position, fps, expected_groups)
    if editing and (len(clip["keyframes"]) > 1
                    or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1):
        raise gui.StudioError("Use a normal-speed shot with at most one framing keyframe")
    beauty = clip.get("beauty", {})
    if editing and beauty.get("enabled") and any(beauty.get(k) for k in draft.BEAUTY):
        raise gui.StudioError("Studio may disable Beauty during tracking. Disable it explicitly first.")
    return index, clip


def beauty_changes(old, new):
    return [{"clip_id": a["clip_id"], "enabled": b["beauty"]["enabled"]}
            for a, b in zip(timeline.tracks(old)[0], timeline.tracks(new)[0])
            if a.get("beauty") != b.get("beauty")]


def tracked(old, new, idx, interval=None):
    new = deepcopy(new)
    rows = timeline.tracks(new)
    before = timeline.tracks(old)[0][idx]
    if not rows or len(rows) != len(timeline.tracks(old)) or len(rows[0]) <= idx:
        return None
    clip = rows[0][idx]
    groups = clip.get("keyframe_groups", [])
    if before.get("keyframe_groups"):
        if not interval or clip["keyframes"] != before["keyframes"]:
            return None
        groups = added_group(before, groups, *interval)
        if not groups:
            return None
    elif len(groups) != 1 or groups[0]["type"] != 2 or groups[0]["samples"] < 2:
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


def locked_channels(doc, clip, group_id=None, *, keys=False, offset=False):
    """Protect other perspectives and bind a changed group to the Direction Lock channel."""
    if clip.get("view_mode") != "direction lock":
        return None
    groups = () if group_id is None else (group_id,)
    return tracking_channels(doc, clip, groups, keys=keys, offset=offset)


def tracking_channels(doc, clip, groups=(), *, keys=False, offset=False, movements=False):
    """Snapshot all perspectives except confirmed edits on the active tracking channel."""
    cid = clip["clip_id"]
    keep, mark = framing.manual_channels(doc, cid, keys=keys, offset=offset)
    mode = {"free view": 0, "direction lock": 1}.get(clip.get("view_mode"))
    ref = keep[cid].get("dir_lock_kfs_id" if mode == 1 else "freedom_kfs_id")
    channel = keep.get(ref, {})
    if (mode is None or channel.get("__type__") != "PanoramaViewKeyframes"
            or channel.get("view_type", 0) != mode or channel.get("parent_id") != cid):
        raise gui.StudioError("Cannot verify the active tracking channel")
    for group_id in groups:
        owners = [node.get("id") for node in keep.values()
                  if node.get("__type__") == "PanoramaViewKeyframes"
                  for link in node.get("group_refs", []) if link.get("g") == group_id]
        group = keep.pop(group_id, {})
        if (owners != [ref] or group.get("__type__") != "PanoramaKeyframeGroup"
                or group.get("type") != (1 if movements else 2) or group.get("parent_id") != ref):
            raise gui.StudioError("Cannot verify the selected tracking group")
        other = [link for link in channel.pop("group_refs") if link.get("g") != group_id]
        if other:
            channel["group_refs"] = other
    return keep, mark


def tracking_channel(doc, clip):
    """Return the editable keyframe node of the current perspective, including on a planning copy."""
    if clip.get("view_mode") == "free view":
        return free_channel(doc, clip["clip_id"])
    if clip.get("view_mode") != "direction lock":
        raise gui.StudioError("Use Free View or Direction Lock for tracking")
    keep, _ = locked_channels(doc, clip)
    ref = keep[clip["clip_id"]]["dir_lock_kfs_id"]
    hits = [n for n in doc["data"]["nodes"] if n.get("id") == ref]
    if len(hits) != 1:
        raise gui.StudioError("Cannot identify a unique Direction Lock keyframe channel")
    return hits[0]


def preview_warning(image):
    if image.getbbox() is None:
        return {"preview_warning": "The captured player is entirely black. Check the same paused frame "
                                   "using snapshot_output or dji_snapshot with a new JPEG before choosing a box."}
    return {}


def tracking_preview(st, player, original, clip_id, position, frame, image, output):
    """Match normalized target coordinates to the same paused native view."""
    from . import snapshot, tracking_reset

    def guard():
        player.check()
        if (player.running() or player.frame() != position or st.player()[0] != frame
                or draft.load(player.pid)[1] != original):
            raise gui.StudioError("The tracking frame changed. Check any saved JPEG before previewing again.")

    info = {"preview_source": "player", "player_size": image.size}
    if output is not None:
        guard()
        receipt, image = snapshot.capture(st, player.pid, position, False, "1080P", output, include_image=True)
        width, height = info["player_size"]
        w, h = image.size
        if (receipt["panorama"] or receipt["frame"] != position or receipt["status"] != "saved"
                or abs(w*height-h*width) > max(w, h)):
            raise gui.StudioError("The saved JPEG does not match the tracking player. Check the output.")
        info.update(preview_source="snapshot", snapshot=receipt)
    guard()
    info["preview_size"] = image.size
    if image.getbbox() is None:
        if output is None:
            info.update(preview_warning(image))
        else:
            info["preview_warning"] = "The native JPEG is entirely black. Check the frame before tracking."
    else:
        info["expected_preview"] = tracking_reset.revision(player.pid, clip_id, position, original, frame)
    return info, image


def smart_track(st, pid, box=None, clip_id=None, expected_frame=None, expected_groups=None,
                expected_end_frame=None, speed_multiplier=None, preview_box=False,
                snapshot_output=None, expected_preview=None):
    """Preview or track the selected shot, guarding the playhead and neighboring clips."""
    from . import tracking_cut, tracking_prompt, tracking_reset

    tracking_prompt.validate(box, speed_multiplier, preview_box)
    if snapshot_output is not None and (box is not None or not clip_id or expected_frame is None):
        raise ValueError("Use snapshot_output only without a box and with clip_id and expected_frame")
    if expected_preview is not None and (box is None or not clip_id or expected_frame is None):
        raise ValueError("Confirm the preview with a box, clip_id and expected_frame")
    player_state = Player(st, pid)
    position = player_state.frame()
    if player_state.running():
        raise gui.StudioError("Pause on the tracking start frame")
    original = draft.load(pid)[1]
    old = draft.summarize(original)
    idx, clip = tracking_target(old, position, player_state.fps, clip_id, expected_frame,
                                box is not None, expected_groups, direction_lock=True, titles=True)
    available = available_range(clip, position, player_state.fps)
    if box is not None or expected_end_frame is not None:
        confirm_range(available, expected_end_frame)
    frame, image = st.player()
    if expected_preview is not None and expected_preview != tracking_reset.revision(
            pid, clip["clip_id"], position, original, frame):
        raise gui.StudioError("Tracking preview expired. Preview the current frame before drawing the box.")

    protected = paths_on_track(old)
    preserved = originals(original, protected)
    locked = locked_channels(original, clip)
    if box is None:
        info, image = tracking_preview(st, player_state, original, clip["clip_id"], position, frame, image,
                                       snapshot_output)
        return {"project_id": pid, "clip": clip, "frame": position, **info,
                "available_range": available, "joins": tracking_joins(clip, player_state.fps),
                "cut_joins": tracking_cut.joins(old, idx, preserved, player_state.fps)}, image
    existing = clip.get("keyframe_groups", [])
    interval = (position, available["end_frame"], player_state.fps) if existing else None
    layers = tracking_layers(original, old)
    coords = rectangle(box, frame)
    tracking_panel(st, player_state, old, idx)
    gui._no_dialog(st)
    player = st.by_id("playerOverlay")
    if player is None:
        raise gui.StudioError("Missing video player")
    x, y, right, bottom = st.rel(player)
    l, t, r, b = st.rect()
    bar = (x, bottom, right, min(b - t, bottom + round(150 * st.s)))
    # In a short window the button sits beside the player toolbar.
    panel = (right + 1, y, r - l, bar[3])

    def check_scroll():
        player_state.check()
        if (st.player()[0] != frame or player_state.running() or player_state.frame() != position
                or framing.layer_selection(st, player_state, old)[1] != [idx]
                or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)

    button = tracking_button(st, player_state, panel, check_scroll)
    _guard(st, pid)
    player_state.check()
    current = draft.load(pid)[1]
    if (st.player()[0] != frame or player_state.running() or player_state.frame() != position
            or ((layers or expected_preview is not None) and current != original)
            or draft.summarize(current) != old
            or locked_channels(current, clip) != locked
            or framing.layer_selection(st, player_state, old)[1] != [idx]
            or _find(st, panel, "smart") != button):
        raise gui.StudioError("The player changed. Preview the clip again.")
    backup = str(draft.backup(pid))
    st.until(lambda: st.click(*button), lambda: bool(st.overlay()), "open Smart Tracking", tries=2, wait=3)
    end = time.monotonic() + 90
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
        if (not _same_smart_button(st, panel, button) or not _find(st, bar, "select")
                or st.overlay() != overlay or player_state.frame() != position
                or draft.summarize(draft.load(pid)[1]) != old):
            raise gui.StudioError("Cannot verify the Smart Tracking panel")
        st._send(st.hwnd, *button)
        time.sleep(0.8)
        _guard(st, pid)

    def guard():
        _guard(st, pid)
        current = draft.load(pid)[1]
        if (st.overlay() != overlay or st.player()[0] != frame or player_state.frame() != position
                or ((layers or expected_preview is not None) and current != original)
                or draft.summarize(current) != old or originals(current, protected) != preserved
                or locked_channels(current, clip) != locked):
            raise gui.StudioError(ui.STALE)

    guard()
    queue = None
    if gui._user32.GetWindowLongW(overlay, -20) & 0x20:
        queue = _activate_selection(st, overlay, panel, bar, button, coords, guard)
    guard()
    if not _find(st, bar, "select") or gui._user32.GetWindowLongW(overlay, -20) & 0x20:
        raise gui.StudioError("Cannot activate the target selection overlay")
    _drag(st, overlay, coords)
    time.sleep(0.6)
    start = _find(st, bar, "start", contrast=True)
    if not start or st.overlay() != overlay:
        raise gui.StudioError("Cannot verify Start Tracking. Check the box in Studio.")

    def prompt_guard():
        guard()
        if queue and [st.rel(d) for d in st.dialogs() if gui._is_queue(d)] != [queue]:
            raise gui.StudioError(ui.STALE)

    settings = tracking_prompt.configure(st, bar, overlay, start, speed_multiplier, preview_box, prompt_guard)
    if preview_box:
        tracking_prompt.cancel(st, bar, overlay, start, prompt_guard)
        player_state.check()
        saved = draft.load(pid)[1]
        if ((layers and saved != original) or draft.summarize(saved) != old or originals(saved, protected) != preserved
                or locked_channels(saved, clip) != locked or player_state.frame() != position or player_state.running()):
            raise gui.StudioError(f"Check the project after the tracking preview. Backup: {backup}")
        return {**settings, "status": "preview", "clip_id": clip["clip_id"], "frame": position,
                "available_range": available, "box": box, "cancelled": True}, image
    prompt_guard()
    if settings["speed_multiplier"] is not None:
        checked = tracking_prompt.option(st, bar, overlay)
        if checked is None or checked[1] != settings["speed_multiplier"]:
            raise gui.StudioError("The speed multiplier changed before Start Tracking")
    if _find(st, bar, "start", contrast=True) != start or st.overlay() != overlay:
        raise gui.StudioError(ui.STALE)
    st._send(overlay, *start)
    end = time.monotonic() + max(45, 4 * (clip['source_out'] - clip['source_in']))
    while time.monotonic() < end:
        time.sleep(0.7)
        if queue and st.overlay() == overlay:
            dialogs = st.dialogs()
            if len(dialogs) == 1 and gui._is_queue(dialogs[0]) and st.rel(dialogs[0]) == queue:
                gui._dismiss_queue(st)
                queue = None
        if st.overlay():
            continue
        _guard(st, pid)
        saved = draft.load(pid)[1]
        new = draft.summarize(saved)
        if protected and new != old and originals(saved, protected) != preserved:
            raise gui.StudioError(f"Existing tracking data changed. Inspect the shot. Backup: {backup}")
        groups = tracked(old, new, idx, interval)
        if groups:
            if tracking_layers(saved, new) != layers:
                raise gui.StudioError(f"Other layers changed during Smart Tracking. Inspect the draft. Backup: {backup}")
            after = timeline.tracks(new)[0][idx]
            if locked_channels(saved, clip, groups[0]["id"], keys=True) != locked_channels(original, clip, keys=True):
                raise gui.StudioError(f"Unexpected framing change during Smart Tracking. Backup: {backup}")
            report = coverage(saved, after, groups[0], available, player_state.fps)
            return {**settings, "status": "saved" if report["complete"] else "partial", "coverage": report,
                    "clip_id": clip["clip_id"], "frame": position,
                    "backup": backup, "groups": groups, "joins": tracking_joins(after, player_state.fps),
                    "cut_joins": tracking_cut.joins(new, idx, originals(saved, paths_on_track(new)), player_state.fps),
                    "beauty_changes": beauty_changes(old, new),
                    "keys_before": len(clip["keyframes"]), "keys_after": len(after["keyframes"])}, st.player()[1]
    return {**settings, "status": "unconfirmed", "backup": backup, "next": "Check dji_read_project before retrying"}, image


def removal_target(summary, frame, fps, clip_id, group_id):
    idx, clip = tracking_target(summary, frame, fps, clip_id, frame, False, direction_lock=True, titles=True)
    groups = clip.get("keyframe_groups", [])
    beauty = clip.get("beauty", {})
    if any(beauty.get(k) for k in draft.BEAUTY):
        raise gui.StudioError("Studio may re-enable Beauty. Check the existing Beauty levels first.")
    if (not groups or not group_id or len({g["id"] for g in groups}) != len(groups)
            or any(g["type"] != 2 or g["samples"] < 2 for g in groups)
            or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1):
        raise gui.StudioError("Use a normal-speed shot with only Smart Tracking groups")
    if clip["keyframes"]:
        from . import tracking_range

        tracking_range.manual_frames(clip, fps, allow_hidden=True)
    offset = frame-round(clip["timeline"][0]*fps)
    source = clip["source_in"]
    hits = [g["id"] for g in groups if round((g["source_in"]-source)*fps) <= offset
            < round((g["source_out"]-source)*fps)]
    if hits != [group_id]:
        raise gui.StudioError("Confirm the exact group under the playhead")
    return idx, clip


def removed(old, new, idx, group_id=None):
    before = timeline.tracks(old)[0][idx]
    expected = deepcopy(old)
    after = timeline.tracks(expected)[0][idx]
    groups = after.pop("keyframe_groups")
    if group_id is None and len(groups) == 1:
        group_id = groups[0]["id"]
    remaining = [g for g in groups if g["id"] != group_id]
    if len(remaining) != len(groups)-1:
        return False
    rows = timeline.tracks(new)
    if not rows or len(rows) != len(timeline.tracks(old)) or len(rows[0]) <= idx:
        return False
    actual = rows[0][idx]
    if remaining:
        after["keyframe_groups"] = remaining
    elif not before["keyframes"]:
        if not actual.get("static_view"):
            return False
        after["static_view"] = actual["static_view"]
    if (before.get("beauty") == draft.beauty_values({"disable": True})
            and actual.get("beauty") == draft.beauty_values({})):
        after["beauty"] = actual["beauty"]
    return expected == new


def removal_pose(clip, group, frame, fps):
    """Studio holds the playhead pose after removing the last Direction Lock path."""
    if clip.get("keyframes") or clip.get("view_mode") != "direction lock" or len(clip["keyframe_groups"]) != 1:
        return None
    left = round(clip["timeline"][0]*fps)
    samples = [k for k in group["keyframes"]
               if left+round((k["p"]/1e6-clip["source_in"])*fps) == frame]
    if len(samples) != 1 or len(samples[0].get("v", [])) != 5:
        raise gui.StudioError("Cannot verify the last tracking group's playhead pose")
    return draft._kf_out({"v": samples[0]["v"]}, 0)


def confirm_selection(initial, current, limits, frame):
    if (current != (*initial[:5], True) or not limits[0] < frame < limits[1]-1
            or abs(frame-(limits[0]+limits[1])/2) > 2):
        raise gui.StudioError("Cannot verify the highlighted tracking range. Zoom in and inspect the playhead")


def removal_region(st, player, guard):
    """Locate the label beside the bin, even on a short, scrolled Video panel."""
    scale = player.scale
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    if scale == 1 and bottom-top < 500:
        from . import image_controls

        left, _, edge, _ = ui._header(st)
        if left != right or not 285 <= edge-left <= 308 or bottom-top < 220:
            raise gui.StudioError("Expand the Video inspector to verify Delete Smart Tracking")
        guard()
        image_controls.scroll_image(st, player, bottom=True)
        guard()
        # At the bottom the animation grid anchors the action 166 px above
        # the player baseline. Keep OCR clear of the bin and the toolbar.
        return right+63, bottom-186, min(edge, right+290), bottom-149
    x, y, _, _ = framing.switches(st)["rocksteady"]["box"]
    return x+round(42*scale), y+round(392*scale), x+round(269*scale), y+round(429*scale)


def press_removal(st, pid, region, button, original, guard):
    """Studio may consume the first press after scrolling to Delete Smart Tracking."""
    for attempt in range(2):
        if _find(st, region, "remove smart") != button:
            return
        guard()
        if st.overlay() or st.dialogs() or draft.load(pid)[1] != original:
            return
        st._send(st.hwnd, *button, hover=.18)
        time.sleep(1.5)
        if attempt or st.overlay() or st.dialogs() or draft.load(pid)[1] != original:
            return


def remove_tracking(st, pid, clip_id, group_id, expected_frame):
    player = Player(st, pid)
    original = draft.load(pid)[1]
    old = draft.summarize(original)
    idx, clip = removal_target(old, expected_frame, player.fps, clip_id, group_id)
    clips = timeline.tracks(old)[0]
    scale = player.scale
    layers = tracking_layers(original, old)
    all_groups = clip["keyframe_groups"]
    protected = paths_on_track(old)
    saved_groups = originals(original, protected)
    locked = locked_channels(original, clip)
    pose = removal_pose(clip, saved_groups[group_id], expected_frame, player.fps)
    retained = locked_channels(original, clip, group_id, offset=pose is not None)
    if clip["keyframes"]:
        from . import tracking_range

        tracking_range.manual_keys(original, clip)
        retained = tracking_channels(original, clip, [group_id])
    keep = [g for g in all_groups if g["id"] != group_id]
    remaining = [g for g in protected if g["id"] != group_id]
    preserved = originals(original, remaining)

    def guard(frame):
        player.check()
        current = draft.load(pid)[1]
        boxes, selected = framing.layer_selection(st, player, old)
        if (player.running() or player.frame() != frame or draft.summarize(current) != old
                or ((layers or clip["keyframes"]) and current != original)
                or originals(current, protected) != saved_groups or selected != [idx]
                or locked_channels(current, clip) != locked):
            raise gui.StudioError("Pause on the selected shot and verify the tracking group")
        return framing.osv_header(boxes[idx], clips)

    guard(expected_frame)
    ui.inspector(st, pid, "video")
    selected_frame = expected_frame
    if keep:
        from . import tracking_cut, tracking_range as ranges

        if scale != 1:
            raise gui.StudioError("Select multiple tracking ranges at 100% Windows scaling")
        group = next(g for g in all_groups if g["id"] == group_id)
        limits = tracking_cut.visible(clip, group, player.fps)
        if not limits or not limits[0] <= expected_frame < limits[1]:
            raise gui.StudioError("Choose a visible portion of the tracking group")

        def highlight(frame):
            box = guard(frame)
            return ranges.geometry(st.shot(), box, clip, limits, player.fps)

        initial = highlight(expected_frame)
        _, _, a, b, y, _ = initial
        # The Delete button can act on the preceding group at a shared boundary.
        # Select the actual green block and verify both the highlight and playhead.
        st._send(st.hwnd, (a+b)//2, y, hover=.15)
        time.sleep(.8)
        selected_frame = player.frame()
        confirm_selection(initial, highlight(selected_frame), limits, selected_frame)
    region = removal_region(st, player, lambda: guard(selected_frame))
    button = _find(st, region, "remove smart")
    if not button:
        raise gui.StudioError("Cannot identify the Delete Smart Tracking button")
    backup = str(draft.backup(pid))

    def check_target():
        if keep:
            confirm_selection(initial, highlight(selected_frame), limits, selected_frame)
        else:
            guard(expected_frame)

    press_removal(st, pid, region, button, original, check_target)
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        saved = draft.load(pid)[1]
        new = draft.summarize(saved)
        if new == old:
            continue
        if (ui.editor(st, pid) == player.state and removed(old, new, idx, group_id)
                and tracking_layers(saved, new) == layers and originals(saved, remaining) == preserved
                and (tracking_channels(saved, clip) if clip["keyframes"] else
                     locked_channels(saved, clip, offset=pose is not None)) == retained
                and (pose is None or timeline.tracks(new)[0][idx].get("static_view") == pose)):
            actual = timeline.tracks(new)[0][idx]
            return {"status": "verified", "clip_id": clip_id, "removed_group": group_id,
                    "selection_frame": selected_frame, "manual_keys": len(clip["keyframes"]),
                    "static_view": actual.get("static_view"), "remaining_groups": [g["id"] for g in keep],
                    "beauty_changed": actual.get("beauty") != clip.get("beauty"),
                    "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed tracking removal. Inspect the shot before retrying. Backup: {backup}")
