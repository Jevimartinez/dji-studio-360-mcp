"""Slide a native group of independent audio or text clips in one Studio drag."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import time

from . import audio_layers, draft, framing, gui, studio_ui as ui, timeline, title_range, titles
from .playback import Player


def plan(before, nodes, ids, frame, fps):
    tracks = before["tracks"]
    if not isinstance(ids, list) or len(ids) < 2 or type(frame) is not int or frame < 0:
        raise ValueError("Provide two or more clip IDs and a nonnegative start frame")
    if before["markers"] or not tracks:
        raise ValueError("Use a video project without markers")
    timeline.layer_video(before)
    audio_layers.indices([t["clips"] for t in tracks], ids)
    selected = set(ids)
    moving = [c for t in tracks for c in t["clips"] if c["clip_id"] in selected]
    if len({c["type"] for c in moving}) != 1 or moving[0]["type"] not in ("AudioClip", "TextClip"):
        raise ValueError("Choose only titles or only independent sound clips")
    current = timeline.ranges(moving, fps)
    start = min(a for a, _ in current)
    offset = frame-start
    end = round(tracks[0]["clips"][-1]["timeline"][1]*fps)
    changes = {}
    anchor = None
    for track in tracks[1:]:
        clips = track["clips"]
        links = nodes.get(track["id"], {}).get("clips", [])
        if [link.get("id") for link in links] != [c["clip_id"] for c in clips]:
            raise gui.StudioError("Track references changed. Read the timeline again")
        previous = 0
        for clip, link in zip(clips, links):
            cid = clip["clip_id"]
            node = nodes.get(cid, {})
            left, right = link.get("s", 0), link.get("e")
            if (node.get("parent_id") != track["id"] or node.get("__type__") != clip["type"]
                    or type(left) is not int or type(right) is not int or right <= left
                    or node.get("time_range") != [left, right]):
                raise gui.StudioError("Cannot verify the original clip ranges")
            a, b = round(left*fps/1e6), round(right*fps/1e6)
            if cid in selected:
                if (a, b) != timeline.ranges([clip], fps)[0] or b+offset > end:
                    raise ValueError("Keep the full group inside the video")
                if a == start and anchor is None:
                    anchor = cid
                a, b = a+offset, b+offset
                changes[cid] = [a, b]
            if a < previous or b <= a:
                raise ValueError("Keep each clip between its unselected neighbors")
            previous = b
    if not anchor or list(changes) != ids:
        raise ValueError("Confirm the clips and their saved order")
    return dict(clip_ids=ids, anchor_id=anchor, frame=frame, offset=offset, ranges=changes)


def verified(original, saved, details, fps):
    """Only track references and matching time ranges may change, all by the same amount."""
    if not original or original.keys() != saved.keys():
        return False
    expected = deepcopy(original)
    delta = round(details["offset"]*1e6/fps)
    for cid, target in details["ranges"].items():
        old = expected[cid]
        interval = saved[cid].get("time_range", [])
        if (len(interval) != 2 or any(type(v) is not int or abs(v-u-delta) > 2
                                      for u, v in zip(old["time_range"], interval))
                or [round(t*fps/1e6) for t in interval] != target):
            return False
        old["time_range"] = interval
        link, = [l for l in expected[old["parent_id"]]["clips"] if l["id"] == cid]
        link["e"] = interval[1]
        if interval[0]:
            link["s"] = interval[0]
        else:
            link.pop("s", None)
    return expected == saved


def geometry(st, player, before, details):
    ids, anchor = details["clip_ids"], details["anchor_id"]
    audio = timeline.layer_rows(before, 2)
    if len(audio) != len(before["tracks"]):
        bounds, cursor, width, active, boxes, _ = title_range.locate(st, player, before)
    else:
        boxes, video = framing.selection(st, audio[0]["clips"], 1, allow_flat=True)
        cursor = title_range.indicator(st, boxes[0][1], 0)
        bounds, active = {}, [audio[0]["clips"][i]["clip_id"] for i in video]
        width = st.shot().width
    if anchor in bounds:
        left, right, point = bounds[anchor]
        a, b = details["ranges"][anchor]
        scale = (right-left)/(b-a)
    else:
        bands, density = audio_layers.inspect(st.shot(), boxes, audio, 1)
        sounds = [c for t in audio[1:] for c in t["clips"]]
        points = {c["clip_id"]: pt for c, (pt, lit) in zip(sounds, bands, strict=True) if lit}
        if len(audio) == len(before["tracks"]):
            active.extend(points)
        if list(points) != ids:
            raise gui.StudioError("Select exactly the requested waveforms")
        point = points[anchor]
        scale = density/player.fps
        for cid, (a, b) in details["ranges"].items():
            mid = 84+((a+b)/2-details["offset"])*scale
            if abs(mid-points[cid][0]) > 5 or (b-a)*scale < 40:
                raise gui.StudioError("Zoom to show every sound at least 40 pixels wide")
        left = round(84+(details["frame"]-details["offset"])*scale)
    shift = cursor-left
    if (active != ids or player.frame() != details["frame"] or scale < 1 or abs(shift) < 8
            or abs(shift-details["offset"]*scale) > 4
            or any(84+b*scale >= width-8 for _, b in details["ranges"].values())):
        raise gui.StudioError("Keep the full selection visible at one pixel per frame and move at least eight pixels")
    x, y = point
    if abs(x-cursor) <= 3:
        x -= 7
    return (x, y), (x+shift, y)


def change(st, pid, clip_ids, frame, confirm=False, expected_revision=None):
    player = Player(st, pid)
    original = draft.load(pid)[1]
    nodes = timeline.history_nodes(original)
    before = draft.summarize(original)
    details = plan(before, nodes, clip_ids, frame, player.fps)
    titles.check(player, before)
    if player.scale != 1 or timeline.select_layer(st, player, before, None)["clip_ids"] != clip_ids:
        raise gui.StudioError("Use dji_select_clip to select exactly this group at 100% scaling")
    switches = timeline.switches(st, 1)[1]
    if switches["hover_preview"]:
        raise gui.StudioError("Turn off timeline hover preview before moving a group")
    if details["offset"] == 0:
        return dict(details, status="unchanged")
    payload = json.dumps([pid, nodes, details, switches, player.frame()], sort_keys=True, allow_nan=False)
    revision = hashlib.sha256(payload.encode()).hexdigest()
    if not confirm:
        return dict(details, status="preview", expected_revision=revision)
    if revision != expected_revision:
        raise gui.StudioError("Preview the group again and pass its expected_revision")
    backup = str(draft.backup(pid))
    player.move(frame)
    try:
        if not switches["snapping"]:
            timeline.options(st, pid, "snapping", True)
        points = geometry(st, player, before, details)
        if (timeline.switches(st, 1)[1] != dict(switches, snapping=True)
                or geometry(st, player, before, details) != points or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)
        titles.check(player, before)
        ui._drag(st, st.hwnd, *points)
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            time.sleep(.4)
            saved = draft.load(pid)[1]
            current = timeline.history_nodes(saved)
            if current == nodes:
                continue
            if (not verified(nodes, current, details, player.fps)
                    or not timeline.saved_editor(st, pid, player.state, saved, deadline)):
                raise gui.StudioError("Unexpected group timing or project changes")
            after = draft.summarize(saved)
            if (timeline.select_layer(st, player, after, None)["clip_ids"] != clip_ids
                    or player.frame() != frame or player.running()):
                raise gui.StudioError("Check the group selection and playhead")
            break
        else:
            raise gui.StudioError("Studio did not save the group move")
    except Exception as exc:
        raise gui.StudioError(f"Check the group before retrying. {exc} Backup: {backup}") from exc
    finally:
        if not switches["snapping"]:
            player.check()
            if timeline.switches(st, 1)[1] == dict(switches, snapping=True):
                timeline.options(st, pid, "snapping", False)
    if timeline.switches(st, 1)[1] != switches:
        raise gui.StudioError("Check the original timeline switches")
    return dict(details, status="verified", backup=backup)
