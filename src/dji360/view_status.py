"""Read the current Manual Framing values without adjusting the shot."""
from __future__ import annotations

import re

from . import draft, framing, gui, studio_ui as ui, tracking_curve, tracking_view


def distortion(text):
    value = text.strip().replace(",", ".")
    if re.fullmatch(r"[01]\.\d{2}", value) and float(value) <= 1:
        return float(value)
    return None


def describe(clip, frame, fps, group_id=None):
    """Distinguish a saved pose from the current display between keys."""
    start = round(clip["timeline"][0]*fps)
    view = framing.region_view(clip, group_id, frame-start, fps)
    if view.get("keyframe_groups"):
        raise gui.StudioError("Use an untracked shot or supply a Camera View region ID")
    prev, following, on_key = framing.neighbors(view, frame, fps)
    pose = None
    if on_key:
        pose = framing.key_at(view, frame-start, fps)
        scope = "region_key" if group_id else "manual_key"
    elif view.get("static_view"):
        pose = framing.pose_at(view, frame-start, fps)
        scope = "static"
    else:
        scope = "between_keys" if prev is not None and following is not None else "outside_keys"
    return dict(scope=scope, previous_frame=prev, next_frame=following, saved_view=pose)


def displayed(st, image, anchor, saved):
    """Require two matching OCR readings and reject disagreement with a saved pose."""
    values = {}
    for key, (_, _, low, high, _) in framing.FIELDS.items():
        if key == "yaw":
            # Camera View can show a yaw beyond 180 degrees.
            low, high = -360, 360
        if saved:
            tolerance = .006 if key == "distortion" else .056
            low, high = saved[key]-tolerance, saved[key]+tolerance
        parse = distortion if key == "distortion" else tracking_curve.number
        try:
            values[key] = tracking_curve.angle(st, image, anchor, key, low, high, parse=parse)
        except gui.StudioError:
            values[key] = None
    return values


def read(st, pid, frame, group_id):
    original = draft.load(pid)[1]
    player, before, clips, idx, _, controls = framing.active(st, pid, frame, group_id)
    if player.scale != 1 or draft.summarize(original) != before:
        raise gui.StudioError("Verify the selected shot and use 100% Windows scaling")
    clip = clips[idx]
    details = describe(clip, frame, player.fps, group_id)
    anchor = controls["rocksteady"]["box"][:2]

    def guard():
        player.check()
        if (player.running() or player.frame() != frame or framing.switches(st) != controls
                or framing.layer_selection(st, player, before)[1] != [idx] or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)

    guard()
    image = st.shot()
    x, y = anchor
    if not any(t.lower() == "zoom" for t, _ in st.ocr((x, y+183, x+95, y+216), 3, image=image)):
        raise gui.StudioError("Cannot verify the Manual Framing layout")
    values = displayed(st, image, anchor, details["saved_view"])
    guard()
    switches = {name: {"checked": controls[name].get("checked"), "enabled": controls[name]["enabled"]}
                for name in framing.SWITCHES}
    return dict(status="read", clip_id=clip["clip_id"], frame=frame, group_id=group_id,
                view_mode=clip["view_mode"], switches=switches, displayed=values,
                unreadable=[k for k, v in values.items() if v is None],
                title_visible=tracking_view.visible_title(before, frame, player.fps), **details)
