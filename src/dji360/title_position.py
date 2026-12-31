"""Native title Position and Size controls, separate from paragraph alignment."""
from __future__ import annotations

import time

from . import draft, gui, image_controls, studio_ui as ui, titles

POINTS = {"x": (116, 753), "y": (211, 753), "rotate": (116, 789), "reset_transform": (244, 688)}
POINTS.update({k: (83+32*i, 825) for i, k in enumerate(draft.TITLE_ALIGNMENT)})


def fields(setting):
    if setting in draft.TITLE_ALIGNMENT:
        return ("translate_x" if draft.TITLE_ALIGNMENT.index(setting) < 3 else "translate_y",)
    if setting == "reset_transform":
        return "translate_x", "translate_y", "rotation", "scale_x", "scale_y"
    return ({"x": "translate_x", "y": "translate_y", "rotate": "rotation"}[setting],)


def protected(doc, cid, setting):
    """Allow only the requested axes and Studio's last canvas alignment record."""
    nodes = doc["data"]["nodes"]
    by = {n["id"]: n for n in nodes}
    item = by.get(cid, {})
    refs = [row["v"] for row in item.get("filters", []) if row["k"] == "TransformFilter"]
    if len(by) != len(nodes) or item.get("__type__") != "TextClip" or len(refs) != 1:
        raise gui.StudioError("Cannot identify a unique title transform")
    transform = by.get(refs[0], {})
    if transform.get("__type__") != "TransformFilter" or transform.get("parent_id") != cid:
        raise gui.StudioError("Cannot verify ownership of the title transform")
    by[refs[0]] = {k: v for k, v in transform.items() if k not in fields(setting)}
    mid = item.get("metadata_id")
    if mid:
        meta = by.get(mid, {})
        code = meta.get("entries", {}).get("clip.lastAlign")
        if (type(code) is not int or not 0 <= code < len(draft.TITLE_ALIGNMENT)
                or meta != dict(id=mid, parent_id=cid, __type__="Metadata", entries={"clip.lastAlign": code})):
            raise gui.StudioError("Unexpected title alignment metadata")
        del by[mid]
        by[cid] = {k: v for k, v in item.items() if k != "metadata_id"}
    return by


def matches(item, setting, target):
    actual = item["transform"]
    if setting in draft.TITLE_ALIGNMENT:
        return item.get("last_canvas_alignment") == setting
    return (not (setting == "reset_transform" and "last_canvas_alignment" in item)
            and image_controls.same_transform(target, actual))


def layout(st, item, setting):
    x, y = titles.lower_origin(st, item)
    dx, dy = POINTS[setting]
    titles.visible_row(st, y+dy)
    area = x-6, y+661, x+132, y+805
    lines = st.ocr(area, 3)
    for label, offset in (("title position", 686), ("title rotation", 789)):
        if not any(gui.matches(label, text) and abs(ui.center(box)[1]-y-offset) <= 5 for text, box in lines):
            raise gui.StudioError("Cannot verify the title Position and Size controls")
    return x+dx, y+dy


def change(st, player, before, setting, value, clip_id):
    item = titles.title(before, clip_id)
    cid, old = item["clip_id"], item["transform"]
    if not old["proportional"]:
        raise gui.StudioError("Use a proportional title transform")
    target = None
    if setting not in draft.TITLE_ALIGNMENT:
        action = "reset" if setting == "reset_transform" else setting
        target = image_controls.transform_target(old, before["ratio"], action, value)
    original = draft.load(player.pid)[1]
    if draft.summarize(original) != before:
        raise gui.StudioError(ui.STALE)
    keep = protected(original, cid, setting)
    frame = player.frame()
    image_controls.scroll_image(st, player, bottom=True)
    point = layout(st, item, setting)
    titles.check(player, before)
    if player.frame() != frame or draft.load(player.pid)[1] != original:
        raise gui.StudioError(ui.STALE)
    if matches(item, setting, target):
        return {"status": "unchanged", "title": item}
    backup = str(draft.backup(player.pid))
    if layout(st, item, setting) != point:
        raise gui.StudioError(ui.STALE)
    titles.check(player, before)
    if player.frame() != frame or draft.load(player.pid)[1] != original:
        raise gui.StudioError(ui.STALE)
    if value is not None:
        image_controls.enter_number(st, player.pid, point, value, 1)
    else:
        st._send(st.hwnd, *point, hover=.15)
    for _ in range(32):
        time.sleep(.4)
        saved = draft.load(player.pid)[1]
        if saved == original:
            continue
        after = draft.summarize(saved)
        updated = titles.title(after, cid)
        player.check()
        if (updated["clip_id"] == cid and matches(updated, setting, target)
                and protected(saved, cid, setting) == keep and player.frame() == frame and not player.running()):
            return {"status": "verified", "title": updated, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed title transform. Check the inspector and saved title. Backup: {backup}")
