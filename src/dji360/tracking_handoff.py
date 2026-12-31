"""Prepare a subject change on a continuous Studio shot, preserving the original path."""
from __future__ import annotations

from copy import deepcopy

from . import draft, framing, gui, native, snapshot, studio_ui as ui, timeline
from . import tracking_range as ranges, tracking_reset
from .playback import Player


def plan(summary, clip_id, group_id, frame, fps):
    future = deepcopy(summary)
    idx, clip = native.tracking_target(future, frame, fps, clip_id, frame, False, direction_lock=True, titles=True)
    groups = clip.get("keyframe_groups", [])
    matches = [g for g in groups if g["id"] == group_id]
    if not clip_id or not group_id or len(matches) != 1 or clip["keyframes"]:
        raise ValueError("Confirm one tracking group on a shot without separate framing keys")
    group = matches[0]
    start, stop = ranges.bounds(clip, group, fps)
    if type(frame) is not int or not start+2 <= frame <= stop-2:
        raise ValueError("Leave at least two active frames on each side of the change")
    ranges.plan(clip, group_id, "end", stop, frame, fps)
    left = round(clip["timeline"][0]*fps)
    group["source_out"] = clip["source_in"] + (frame-left)/fps
    ids = [g["id"] for g in groups]
    native.tracking_target(future, frame, fps, clip_id, frame, True, ids, direction_lock=True, titles=True)
    # The native tracker runs to the next active group or the shot end.
    # A previous trim may have left an extra gap that we must not fill.
    available = native.available_range(clip, frame, fps)
    native.confirm_range(available, stop)
    return idx, (start, stop), available, ids


def verify_saved(doc, saved, group_id, clip_id, frame, fps, available, ids):
    expected = deepcopy(doc["data"]["nodes"])
    changed = saved["data"]["nodes"]
    target, = [n for n in expected if n["id"] == group_id]
    actual, = [n for n in changed if n["id"] == group_id]
    # Studio mirrors the edge on the owning channel, in microseconds.
    owner, = [n for n in expected if n["id"] == target["parent_id"]]
    link, = [r for r in owner["group_refs"] if r["g"] == group_id]
    if owner.get("__type__") != "PanoramaViewKeyframes" or link["se"] != target["source_end"]:
        raise gui.StudioError("Cannot verify the original tracking reference")
    link["se"] = target["source_end"] = actual["source_end"]
    _, clip = native.tracking_target(draft.summarize(saved), frame, fps, clip_id, frame, True, ids,
                                     direction_lock=True, titles=True)
    if (sorted(expected, key=lambda n: n["id"]) != sorted(changed, key=lambda n: n["id"])
            or native.available_range(clip, frame, fps) != available):
        raise gui.StudioError("Unexpected change to the saved shot or tracking interval")


def prepare(st, pid, clip_id, group_id, expected_frame, expected_revision=None, confirm=False,
            snapshot_output=None):
    if snapshot_output is not None:
        if not confirm:
            raise ValueError("Use snapshot_output only when confirming the handoff")
        snapshot.destination(snapshot_output)
    player = Player(st, pid)
    frame, fps = player.frame(), player.fps
    if (player.scale != 1 or player.running() or type(expected_frame) is not int
            or frame != expected_frame):
        raise gui.StudioError("Pause on expected_frame at 100% Windows scaling")
    doc = draft.load(pid)[1]
    summary = draft.summarize(doc)
    idx, limits, available, ids = plan(summary, clip_id, group_id, frame, fps)
    clips = timeline.layer_video(summary)
    clip = clips[idx]
    native.originals(doc, native.paths_on_track(summary))
    native.tracking_channels(doc, clip, [group_id])
    boxes, selected = framing.layer_selection(st, player, summary)
    if selected != [idx]:
        raise gui.StudioError("Select the tracked shot with dji_select_clip")
    header = framing.osv_header(boxes[idx], clips)
    shape = ranges.geometry(st.shot(), header, clip, limits, fps)
    first, last = (round(t*fps) for t in clip["timeline"])
    start, stop = limits
    ranges.drag_points(*shape[:4], first, last, "end", stop, frame, (start, frame))
    revision = tracking_reset.revision(pid, clip_id, frame, doc, [group_id, fps, st.player()[0]])
    result = dict(project_id=pid, clip_id=clip_id, group_id=group_id, retained_start_frame=start,
                  retained_end_frame=frame, new_range=available)
    if not confirm:
        return dict(result, status="preview", expected_revision=revision), None
    player.check()
    if revision != expected_revision or player.running() or player.frame() != frame:
        raise gui.StudioError(ui.STALE)
    edit = ranges.change(st, pid, clip_id, group_id, "end", stop, frame, expected_doc=doc)
    result.update(backup=edit["backup"], status="unconfirmed")
    try:
        saved = draft.load(pid)[1]
        verify_saved(doc, saved, group_id, clip_id, frame, fps, available, ids)
        result.update(status="prepared", restore_range=dict(project_id=pid, clip_id=clip_id,
                      group_id=group_id, edge="end", expected_frame=frame, frame=stop))
        player.check()
        if player.running():
            raise gui.StudioError("Pause playback")
        player.move(frame)
        if draft.load(pid)[1] != saved:
            raise gui.StudioError(ui.STALE)
        args = dict(clip_id=clip_id, expected_frame=frame, expected_groups=ids, expected_end_frame=stop)
        preview, image = native.smart_track(st, pid, **args, snapshot_output=snapshot_output)
        if draft.load(pid)[1] != saved or preview["available_range"] != available:
            raise gui.StudioError(ui.STALE)
        for key in ("preview_source", "preview_size", "preview_warning", "snapshot"):
            if key in preview:
                result[key] = preview[key]
        if "expected_preview" in preview:
            result["smart_track"] = dict(project_id=pid, **args, expected_preview=preview["expected_preview"])
        else:
            result["retry_preview"] = dict(project_id=pid, **args)
        return result, image
    except Exception as exc:
        result["warning"] = f"The edge was moved. Inspect the shot before continuing. Do not trim again. {exc}"
        return result, None
