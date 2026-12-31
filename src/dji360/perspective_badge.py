"""Operate the perspective dropdown beside a selected OSV's timeline label."""
from __future__ import annotations

import time

from . import draft, framing, gui, move_key, studio_ui as ui


# The timeline puts Free View first. The inspector puts Camera View first.
ORDER = ("free view", "camera view", "direction lock")


def arrow(image, box):
    left, top, right, bottom = box
    if bottom-top != 14 or right-left < 35:
        return False
    tip = image.crop((right-12, top+4, right-3, top+11)).convert("L")
    widths = [sum(tip.getpixel((x, y)) > 145 for x in range(9)) for y in range(7)]
    return (3 <= widths[2] <= 5 and 1 <= widths[3] <= widths[2]
            and not any(widths[:2]+widths[4:]))


def badge(st, boxes, clips, idx, mode):
    x, top = framing.osv_header(boxes[idx], clips)[:2]
    image = st.shot()
    limit = boxes[idx+1][0]-22 if idx+1 < len(boxes) else image.width
    hits = [i["box"] for i, c in ui.controls(st) if i["role"] == "Button" and i["enabled"]
            and c.ClassName.startswith("IconTextButton_") and i["box"][:2] == (x, top)
            and i["box"][2] <= limit and i["box"][3] == top+14]
    if len(hits) != 1:
        raise gui.StudioError("Show the full perspective label on the selected OSV")
    box = hits[0]
    expanded = arrow(image, box)
    label = (x, top, box[2]-12, box[3]) if expanded else box
    framing.mode_label(st.ocr(label, 3, image=image), mode)
    return box, expanded


def choices(st, popup, box, current):
    left, top, right, bottom = popup
    # Studio anchors this compact three-row menu to the right of the badge.
    if (not 110 <= right-left <= 325 or bottom-top != 100
            or abs(left-box[2]-4) > 2 or abs((top+bottom)//2-ui.center(box)[1]) > 2):
        raise gui.StudioError("Unexpected timeline perspective menu position")
    image = st.shot()
    lines = st.ocr((left+25, top, right-2, bottom), 3, image=image)
    if len(lines) != 3:
        raise gui.StudioError("Cannot verify all three timeline perspectives")
    result = {}
    for i, mode in enumerate(ORDER):
        row = framing.mode_label(lines, mode)
        y = top+18+i*32
        if abs(ui.center(row)[1]-y) > 4 or abs(row[0]-left-31) > 4:
            raise gui.StudioError("Unexpected timeline perspective order")
        mark = image.crop((left+7, y-8, left+26, y+8)).convert("L")
        lights = sum(v > 140 for v in mark.tobytes())
        if not (14 <= lights <= 30 if mode == current else lights == 0):
            raise gui.StudioError("The timeline check mark disagrees with the saved perspective")
        result[mode] = ui.center(row)
    return result


def change(st, player, before, idx, target):
    pid = player.pid
    clips = framing.video_layer(before, layers=True)
    clip = clips[idx]
    current, cid = clip["view_mode"], clip["clip_id"]
    frame = player.frame()
    if player.scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for the timeline perspective menu")
    original = draft.load(pid)[1]
    if draft.summarize(original) != before:
        raise gui.StudioError(ui.STALE)
    channels = move_key.nodes(original)

    def guard():
        player.check()
        boxes, selected = framing.video_selection(st, before, 1)
        doc = draft.load(pid)[1]
        if (selected != [idx] or player.running() or player.frame() != frame
                or draft.summarize(doc) != before or move_key.nodes(doc) != channels):
            raise gui.StudioError(ui.STALE)
        return badge(st, boxes, clips, idx, current)

    box, expanded = guard()
    if not expanded:
        if guard() != (box, False):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *ui.center(box), hover=.15)
        time.sleep(1)
        new, expanded = guard()
        if not expanded or new != (*box[:2], box[2]+12, box[3]):
            raise gui.StudioError("Cannot verify the expanded perspective label")
        box = new
    backup = str(draft.backup(pid))
    if guard() != (box, True):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, box[2]-8, box[1]+7, hover=.15)
    time.sleep(.65)

    def option():
        state = ui.identity(st)
        dialogs = st.dialogs()
        if (state[:-1] != player.state[:-1] or len(state[-1]) != 1 or len(dialogs) != 1
                or dialogs[0].ClassName != "QQuickPopupItem" or player.running() or player.frame() != frame):
            raise gui.StudioError("Cannot verify Studio's timeline perspective dropdown")
        point = choices(st, state[-1][0], box, current)[target]
        doc = draft.load(pid)[1]
        if ui.identity(st) != state or draft.summarize(doc) != before or move_key.nodes(doc) != channels:
            raise gui.StudioError(ui.STALE)
        return point

    point = option()
    if option() != point:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *point, hover=.1)
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        time.sleep(.4)
        if st.dialogs() or st.overlay():
            continue
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        player.check()
        updated = move_key.nodes(saved)
        if (not framing.perspective_changed(before, after, [cid], target) or player.running()
                or player.frame() != frame or any(updated.get(k) != v for k, v in channels.items())):
            break
        boxes, selected = framing.video_selection(st, after, 1)
        if selected == [idx] and badge(st, boxes, framing.video_layer(after, layers=True), idx, target)[1]:
            return {"status": "verified", "via": "timeline", "mode": target, "clip_ids": [cid],
                    "frame": frame, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed perspective. Check the timeline label and saved mode. Backup: {backup}")
