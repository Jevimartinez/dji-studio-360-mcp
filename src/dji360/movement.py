"""Browse, preview and place Studio camera movements on Free View shots."""
from __future__ import annotations

import json
import time
from copy import deepcopy
from typing import Literal, get_args

from . import clip_menu, draft, effects, framing, gui, labels, native, studio_ui as ui, timeline
from .playback import Player

Category = Literal["recommended", "classic", "creative", "asteroid", "forward", "rotation", "flight"]
LibraryCategory = Literal[Category, "favorites"]
CATEGORIES = get_args(Category)
# Use the Studio identifiers, not translated or truncated display names.
ORDER = ("50 03 17 19 54 22 18", "05 03 07 06 04 08", "20 25 02 09 57 01 19 22 24 27 31 33 34 42 51",
         "26 52 38 53 10 23 29 32 39 41 50", "54 49 16 40", "17 18 28 11 12", "36 37 34 35 39 40 38 41 42")


def catalog(category):
    if category == "favorites":
        from . import favorites
        return favorites.items("motion")
    if category not in CATEGORIES:
        raise ValueError("Choose a Studio camera movement category")
    index = CATEGORIES.index(category)
    path = draft.DJI_ROOT / "camera_movement" / "davinci_resource_zh_en.json"
    if not path.is_file() or path.stat().st_size > 4_000_000:
        raise gui.StudioError("Open the camera movement library in DJI Studio first")
    items = json.loads(path.read_text(encoding="utf-8-sig"))["resources"][index]
    resources = items["resources"]
    prefix = "WACamera_360_" if category == "flight" else "Camera_360_"
    if (items["name"].casefold() != category
            or [a["slug"] for a in resources] != [prefix+n for n in ORDER[index].split()]):
        raise gui.StudioError("The installed movement collection differs from the tested layout")
    result = []
    for item in resources:
        meta = json.loads(item["meta"])
        duration = meta["length"]/30000
        # Roll and flip resources include a hidden mirror tail outside the saved interval.
        times = [round(r["in"]/30000, 3) for r in meta["recordData"] if not r.get("isMirrorTailHide")]
        if (not 1 <= duration <= 30 or not item["name"] or len(times) < 2 or times[0] != 0
                or any(a >= b for a, b in zip(times, times[1:])) or abs(times[-1]-duration) > .001):
            raise gui.StudioError("Invalid movement metadata")
        result.append({"preset": item["slug"], "name": item["name"], "seconds": duration,
                       "samples": len(times), "key_times": times})
    return result


def normalized(value):
    return labels.key(value.replace("°", "0")).replace("l", "i")


def caption(title, observed):
    name = normalized(title)
    parts = [normalized(s) for s in observed.replace("…", "...").split("...")]
    if len(parts) == 1:
        return name == parts[0]
    return (len(parts) == 2 and min(map(len, parts)) >= 3
            and name.startswith(parts[0]) and name.endswith(parts[1]))


def guard(st, player, old):
    player.check()
    if (player.scale != 1 or player.running() or draft.summarize(draft.load(player.pid)[1]) != old
            or not any(i.get("panel") == "motion" and i.get("selected") and i["box"] == (236, 38, 258, 79)
                       for i, _ in ui.controls(st))):
        raise gui.StudioError("Pause on the unchanged timeline at 100% Windows scaling with Motion open")


def heading(st, category, image):
    # At the end of the list the last headings cannot scroll flush with the top.
    box = (133, 87, 231, 650) if category in ("rotation", "flight") else (133, 91, 285, 123)
    for scale in (3, 2, 4):
        lines = st.ocr(box, scale, image=image)
        hits = [ui.center(r)[1] for t, r in lines if labels.key(t) == category and abs(r[0]-141) <= 3]
        if len(hits) == 1:
            return 104 if abs(hits[0]-104) <= 5 else hits[0]
        if hits:
            break
    raise gui.StudioError("Cannot verify the camera movement heading")


def show(st, player, old, category):
    if category == "favorites":
        from . import favorites
        favorites.list_page(st, player.pid, "motion")
        guard(st, player, old)
        return st.shot()
    ui.panel(st, player.pid, "motion")
    guard(st, player, old)
    y = 190+36*CATEGORIES.index(category)
    image = st.shot()
    if effects.favorites_selected(image):
        effects.sidebar_button(st, image, "effect favorites", 110)
        point = effects.sidebar_button(st, image, "collapsed transitions", 154)
        guard(st, player, old)
        if not effects.favorites_selected(st.shot()):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(1)
        guard(st, player, old)
        image = st.shot()
    names = {category, "recomm"} if category == "recommended" else {category}
    for scale in (4, 3, 2):
        lines = st.ocr((24, 87, 129, 524), scale, image=image)
        hits = [r for t, r in lines if abs(ui.center(r)[1]-y) <= 5 and labels.key(t) in names]
        if len(hits) == 1:
            break
    if len(hits) != 1:
        raise gui.StudioError("Open the expanded list of movement categories")
    player.check()
    st._send(st.hwnd, *ui.center(hits[0]), hover=.15)
    time.sleep(1.05)
    image = st.shot()
    heading(st, category, image)
    return image


def tile(st, category, item, index, image):
    if category == "favorites":
        from . import favorites
        return favorites.tile(st, "motion", item, index, image)
    y = heading(st, category, image) + 116 + 112*(index//3)
    x = 141+92*(index%3)
    if y+14 > st.rel(st.by_id("playerOverlay"))[3]+48:
        raise gui.StudioError("Enlarge the movement panel to see the entire preset")
    for scale in (3, 4, 2):
        lines = st.ocr((x-3, y-12, x+85, y+14), scale, image=image)
        if caption(item["name"], "".join(t for t, _ in lines)):
            return x+40, y-52
    raise gui.StudioError("The visible movement caption does not match Studio's preset")


def start_offset(clip, fps, frame):
    left = round(clip["timeline"][0]*fps)
    requested = 0 if frame is None else frame-left
    if requested < 0:
        raise ValueError("Pause on the target shot")
    return max(requested, 1 if clip["keyframes"] else 0)/fps


def group_ranges(clip, fps):
    """Treat both endpoints as occupied. Add on the final key replaces the whole template."""
    left, right = timeline.ranges([clip], fps)[0]
    groups = clip.get("keyframe_groups", [])
    ids = [g.get("id") for g in groups]
    if not all(ids) or len(set(ids)) != len(ids):
        raise gui.StudioError("Cannot identify unique camera movements")
    spans = []
    for group in groups:
        points = group.get("keyframes", [])
        if (group.get("type") != 1 or not group.get("movement", {}).get("preset")
                or len(points) < 2 or len(points) != group.get("samples")
                or not group.get("first") or not group.get("last")):
            raise gui.StudioError("Use only complete camera movements on this Free View shot")
        start, end = [left+round((group[k]-clip["source_in"])*fps) for k in ("source_in", "source_out")]
        times = [left+round(k["t"]*fps) for k in points]
        if (not left <= start < end <= right or times[0] != start or times[-1] != end
                or any(a >= b for a, b in zip(times, times[1:]))):
            raise gui.StudioError("Cannot verify the saved movement interval")
        spans.append((start, end, group))
    spans.sort(key=lambda row: row[0])
    if any(a[1] >= b[0] for a, b in zip(spans, spans[1:])):
        raise gui.StudioError("Cannot edit overlapping camera movements")
    return spans


def joins(clip, fps, added_id):
    """Report the saved poses around the new movement, including any gap between them."""
    ranges = group_ranges(clip, fps)
    result = []
    for (_, end, left), (start, _, right) in zip(ranges, ranges[1:]):
        if added_id not in (left["id"], right["id"]):
            continue
        delta = {}
        for field in ("yaw", "pitch", "roll", "fov", "distortion"):
            change = right["first"][field]-left["last"][field]
            if field in ("yaw", "roll"):
                change = (change+180) % 360 - 180
            delta[field] = round(change, 3)
        result.append({"previous_group": left["id"], "next_group": right["id"],
                       "last_frame": end, "first_frame": start, "gap_frames": start-end-1, "delta": delta})
    return result


def check_intervals(clip, fps, frame, item, expected_groups, replace_group_id):
    groups = clip.get("keyframe_groups", [])
    if not groups and expected_groups is None and replace_group_id is None:
        return
    if (frame is None or expected_groups != [g.get("id") for g in groups]
            or replace_group_id is not None and replace_group_id not in expected_groups):
        raise gui.StudioError("Confirm the playhead and every saved movement ID in order")
    stop = frame+round(item["seconds"]*fps)
    for start, end, group in group_ranges(clip, fps):
        if group["id"] == replace_group_id:
            if not start <= frame <= end:
                raise ValueError("To replace a movement, pause within its saved interval")
        elif start <= stop and frame <= end:
            raise ValueError("This would overlap a movement. Start at least one frame past its last key")


def saved_groups(doc, clip_id, groups):
    """Keep the original group data and source ranges, including fields omitted from the summary."""
    if not groups:
        return {}
    nodes = native.originals(doc, groups)
    references = native.free_channel(doc, clip_id).get("group_refs", [])
    result = {}
    for key in nodes:
        matches = [r for r in references if r.get("g") == key]
        if len(matches) != 1:
            raise gui.StudioError("Cannot identify a unique source range for each movement")
        result[key] = (nodes[key], matches[0])
    return result


def picture_target(summary, clip_id):
    clips = timeline.layer_video(summary)
    idx = clip_menu.index_of({"tracks": [{"clips": clips}]}, clip_id, allow_flat=True)
    if clips[idx]["type"] != "PanoramaVideo":
        raise gui.StudioError("Choose a 360 video clip for a camera movement")
    return idx, clips


def target(summary, clip_id, item, fps, frame=None, expected_groups=None, replace_group_id=None):
    idx, clips = picture_target(summary, clip_id)
    clip = clips[idx]
    keys = clip["keyframes"]
    if (clip.get("view_mode") != "free view" or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1
            or len(keys) > 1 or (keys and keys[0]["t"] != 0)
            or clip.get("transition_out") or (idx and clips[idx-1].get("transition_out"))):
        raise gui.StudioError("Use a normal-speed Free View shot without transitions or manual keys after zero")
    if frame is not None and (type(frame) is not int or timeline.clip_at({"tracks": [{"clips": clips}]}, frame, fps)[0] != idx):
        raise ValueError("Pause on the target shot")
    if frame is not None and keys and frame == round(clip["timeline"][0]*fps):
        raise ValueError("Move past the existing first-frame key before pressing Add")
    check_intervals(clip, fps, frame, item, expected_groups, replace_group_id)
    offset = start_offset(clip, fps, frame)
    if clip["timeline"][1]-clip["timeline"][0] < item["seconds"] + offset - .001:
        raise ValueError("Leave enough time for the full preset and any first-frame key")
    return idx


def confirmed(old, new, idx, item, fps, frame=None, replace_group_id=None):
    a, b = deepcopy(old), deepcopy(new)
    before = timeline.tracks(a)[0][idx]
    rows = timeline.tracks(b)
    if len(rows) != len(timeline.tracks(a)) or len(rows[0]) <= idx:
        return False
    after = rows[0][idx]
    groups = after.pop("keyframe_groups", [])
    before.pop("static_view", None)
    existing = before.pop("keyframe_groups", [])
    ids = {g["id"] for g in existing}
    keep = [g for g in existing if g["id"] != replace_group_id]
    retained = [g for g in groups if g.get("id") in ids]
    added = [g for g in groups if g.get("id") not in ids]
    if (a != b or retained != keep or len(added) != 1
            or replace_group_id is not None and replace_group_id not in ids):
        return False
    group = added[0]
    offset = group["source_in"] - before["source_in"]
    points = group.get("keyframes", [])
    if len(points) != len(item["key_times"]) or any(
            abs(point["t"] - offset - t) > .002 for point, t in zip(points, item["key_times"])):
        return False
    return (group["type"] == 1 and group.get("movement", {}).get("preset") == item["preset"]
            and group["samples"] == item["samples"] and group.get("first") and group.get("last")
            and abs(offset - start_offset(before, fps, frame)) < .002
            and abs(group["source_out"] - group["source_in"] - item["seconds"]) < .002)


def plus_badge(image, x, y):
    """Recognize the white cross inside the red Add button on a selected movement."""
    if not (9 <= x < image.width-9 and 11 <= y < image.height-11):
        return False

    def red(a, b):
        r, g, blue = image.getpixel((x+a, row+b))[:3]
        return abs(r-242) < 20 and g < 65 and blue < 110

    for row in (y, y-1, y+1, y-2, y+2, y-3, y+3):
        if (all(red(a, b) for a in (-5, 4) for b in (-5, 4))
                and all(red(a, b) for a, b in ((-8, 0), (7, 0), (0, -8), (0, 7)))
                and all(min(image.getpixel((x+a, row+b))[:3]) > 155
                        for i in range(-4, 4) for a, b in ((i, 0), (0, i)))):
            return True
    return False


def add_at_player(st, player, before, category, item, index, point, frame, *, original=None):
    """Press Add only on the confirmed sample while the timeline handle stays at frame."""
    from . import playback

    pid = player.pid
    guard(st, player, before)
    if player.indicator is None or player.frame() != frame:
        raise gui.StudioError(ui.STALE)
    handle = st.rel(player.indicator)
    image = st.shot()
    playback.ruler_position(handle, image.size)
    if (tile(st, category, item, index, image) != point or effects.selected_sample(image, *point)
            or player.frame() != frame or st.overlay()):
        raise gui.StudioError(ui.STALE)
    guard(st, player, before)
    if player.frame() != frame or st.rel(player.indicator) != handle:
        raise gui.StudioError(ui.STALE)
    x, y = point
    pressed = False
    st._send(st.hwnd, x, y, hover=.15)
    try:
        row = effects.wait_sample(st, pid, player, before, point, item["name"], handle)
        if row != y or tile(st, category, item, index, st.shot()) != point:
            raise gui.StudioError(ui.STALE)
        image = st.shot()
        saved = draft.load(pid)[1]
        if original is not None and saved != original:
            raise gui.StudioError(ui.STALE)
        if (not plus_badge(image, x+26, y+26) or not effects.selected_sample(image, x, y)
                or ui.editor(st, pid) != player.state or player.indicator.IsEnabled
                or st.rel(player.indicator) != handle or draft.summarize(saved) != before):
            raise gui.StudioError("Cannot verify the Add button on the selected movement")
        pressed = True
        st._send(st.hwnd, x+26, y+26, hover=.15)
    finally:
        if (not pressed and ui.editor(st, pid) == player.state and not player.indicator.IsEnabled
                and st.rel(player.indicator) == handle and draft.summarize(draft.load(pid)[1]) == before):
            playback.return_to_timeline(st, pid)
            effects.restore_frame(st, pid, player.state, before, frame, handle)
    return handle


def preview(st, pid, category, preset):
    """Play one native movement sample and return to the original paused frame."""
    from . import playback

    items = catalog(category)
    index = next((i for i, item in enumerate(items) if item["preset"] == preset), None)
    if index is None:
        raise ValueError("Choose a movement preset from this category")
    item = items[index]
    player = Player(st, pid)
    if player.scale != 1 or player.running() or player.indicator is None:
        raise gui.StudioError("Pause and show the timeline playhead at 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    origin = player.frame()
    image = show(st, player, before, category)
    point = tile(st, category, item, index, image)
    handle = st.rel(player.indicator)
    playback.ruler_position(handle, image.size)
    guard(st, player, before)
    current = st.shot()
    if (tile(st, category, item, index, current) != point or effects.selected_sample(current, *point)
            or player.frame() != origin or not player.indicator.IsEnabled):
        raise gui.StudioError(ui.STALE)
    guard(st, player, before)
    sample_frame, sample = effects.play_sample(st, pid, player, before, origin, point, item["name"], handle)
    return {"status": "verified", "category": category, "preset": preset, "sample_frame": sample_frame,
            "timeline_frame": origin, "seconds": item["seconds"]}, sample


def movement(st, pid, category, preset=None, clip_id=None, expected_frame=None,
             expected_groups=None, replace_group_id=None):
    if (expected_groups is not None or replace_group_id is not None) and expected_frame is None:
        raise ValueError("Confirm the timeline frame to edit a shot with existing movements")
    if expected_frame is not None and (not preset or not clip_id):
        raise ValueError("Provide the movement preset and target clip with expected_frame")
    if (preset is None) != (clip_id is None) or preset == "" or clip_id == "":
        raise ValueError("Supply both a movement preset and target clip ID, or neither to browse")
    original = draft.load(pid)[1]
    before = draft.summarize(original)
    player = Player(st, pid)
    items = catalog(category)
    if preset is None:
        image = show(st, player, before, category)
        guard(st, player, before)
        return {"category": category, "presets": items}, image.crop((8, 80, 434, 818))
    index = next((i for i, a in enumerate(items) if a["preset"] == preset), None)
    if index is None:
        raise ValueError("Check the movement preset ID in this category")
    item = items[index]
    idx = target(before, clip_id, item, player.fps, expected_frame, expected_groups, replace_group_id)
    existing = timeline.tracks(before)[0][idx].get("keyframe_groups", [])
    snapshot = saved_groups(original, clip_id, existing)
    keep = [g for g in existing if g["id"] != replace_group_id]
    preserved = {g["id"]: snapshot[g["id"]] for g in keep}
    layers = native.tracking_layers(original, before, movements=True)
    removed = [replace_group_id] if replace_group_id else []
    protected = native.tracking_channels(original, timeline.tracks(before)[0][idx], removed, movements=True)
    if expected_frame is not None and (player.frame() != expected_frame or player.running()):
        raise gui.StudioError("Pause on the expected frame before adding a movement")
    show(st, player, before, category)
    timeline.select_layer(st, player, before, [clip_id])
    clips = timeline.layer_video(before)
    boxes, selected = framing.layer_selection(st, player, before)
    if selected != [idx] or framing.osv_header(boxes[0], clips)[0] != 106 or clips[0]["timeline"][0] != 0:
        raise gui.StudioError("Scroll to zero and fit the video track")
    x, y = framing.osv_header(boxes[idx], clips)[:2]
    backup = str(draft.backup(pid))
    start = tile(st, category, item, index, st.shot())
    guard(st, player, before)
    if (framing.layer_selection(st, player, before) != (boxes, selected)
            or draft.load(pid)[1] != original or st.overlay()):
        raise gui.StudioError(ui.STALE)
    if expected_frame is None:
        ui._drag(st, st.hwnd, start, (x-21, y+34))
    else:
        handle = add_at_player(st, player, before, category, item, index, start, expected_frame,
                               original=original)
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        new = draft.summarize(saved)
        if new == before:
            continue
        if confirmed(before, new, idx, item, player.fps, expected_frame, replace_group_id):
            if expected_frame is not None and not player.indicator.IsEnabled:
                continue
            if saved_groups(saved, clip_id, keep) != preserved:
                break
            player.check()
            shot = timeline.tracks(new)[0][idx]
            group, = [g for g in shot["keyframe_groups"] if g["id"] not in snapshot]
            if (native.tracking_layers(saved, new, movements=True) != layers
                    or native.tracking_channels(saved, shot, [group["id"]], movements=True) != protected):
                break
            if expected_frame is not None:
                effects.restore_frame(st, pid, player.state, new, expected_frame, handle)
            result = {"status": "verified", "clip_id": clip_id, "group": group, "backup": backup}
            if existing:
                result["preserved_groups"] = [g["id"] for g in keep]
                result["replaced_group"] = replace_group_id
                result["joins"] = joins(shot, player.fps, group["id"])
            return result, None
        break
    raise gui.StudioError(f"Unconfirmed movement. Inspect the shot before retrying. Backup: {backup}")
