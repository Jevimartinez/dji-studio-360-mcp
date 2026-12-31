"""DJI Studio's project-wide watermark in Adjust > Basic."""
from __future__ import annotations

import time
from typing import Literal

from . import curves, draft, export_controls, framing, gui, image_controls, studio_ui as ui, watermark_design as designs

Action = Literal["status", "enable", "disable", "position", "design"]
Position = export_controls.Position
POSITIONS = export_controls.POSITIONS


def validate(action, position, design=None):
    if action == "design" and position is None:
        designs.family(design)
        return
    if design is not None:
        raise ValueError("Only design accepts a watermark design")
    if action == "position":
        if position not in POSITIONS:
            raise ValueError("Choose one of the six watermark positions")
    elif action not in ("status", "enable", "disable") or position is not None:
        raise ValueError("Only position accepts a watermark position")


def panel(st):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [i for i, _ in ui.controls(st) if i["box"][0] > right
             and top+42 < i["box"][1] and i["box"][3] < bottom+24]
    switches = [i for i in items if i["role"] == "CheckBox" and gui.matches("watermark", i.get("name", ""))]
    if len(switches) != 1 or not switches[0]["enabled"] or "checked" not in switches[0]:
        raise gui.StudioError("Cannot identify the Watermark switch")
    switch = switches[0]
    x, y, _, end = switch["box"]
    combos = [i for i in items if i["role"] == "ComboBox" and i["box"][1] > end]
    if len(combos) != 1 or abs(x-right-21) > 3 or abs(end-y-19) > 3:
        raise gui.StudioError("Unexpected Watermark controls")
    combo = combos[0]
    expected = x+70, y+67, x+256, y+91
    if (any(abs(a-b) > 3 for a, b in zip(combo["box"], expected))
            or combo["enabled"] != switch["checked"]):
        raise gui.StudioError("Cannot verify Watermark position selector")
    value = export_controls._identify(POSITIONS, combo.get("name", ""))
    return (x, y), switch["checked"], value


def menu_area(st, player, box):
    dialogs = st.dialogs()
    if (len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
            or ui.identity(st) != (*player.state[:-1], (box,))):
        raise gui.StudioError("Unexpected Watermark popup")


def position_rows(lines, box):
    x, y, right, bottom = box
    if tuple(export_controls._identify(POSITIONS, t) for t, _ in lines) != POSITIONS:
        raise gui.StudioError("Cannot identify all six watermark positions")
    points = [ui.center(rect) for _, rect in lines]
    if any(not x+25 < a < right or abs(b-y-19-32*i) > 4 for i, (a, b) in enumerate(points)):
        raise gui.StudioError("Unexpected watermark position rows")
    return dict(zip(POSITIONS, points))


def choose_position(st, box, position, check):
    x, y, right, bottom = box
    for _ in range(3):
        check()
        point = position_rows(st.ocr((x+30, y, right, bottom), 3), box)[position]
        check()
        st._send(st.hwnd, *point, hover=.06)
        time.sleep(.65)
        if not st.dialogs():
            return
    raise gui.StudioError("Studio kept the position menu open")


def dropdown(st, player, anchor, position, design, guard):
    x, y = anchor
    if design:
        template = designs.icon(st, design)
        point = x+242, y+42
        box = x, y+59, x+268, y+335
    else:
        point = x+242, y+79
        box = x+70, y+95, x+256, y+291
    for _ in range(3):
        guard()
        st._send(st.hwnd, *point, hover=.06)
        time.sleep(.65)
        if st.dialogs() or st.overlay():
            break
    menu_area(st, player, box)

    def check(*, navigation=False):
        if not navigation:
            guard(popup=True)
        menu_area(st, player, box)

    try:
        if design:
            designs.choose(st, box, design, check, template)
        else:
            choose_position(st, box, position, check)
    finally:
        if ui.identity(st) == (*player.state[:-1], (box,)):
            st._send(st.hwnd, *point, hover=.06)
            time.sleep(.5)


def target(before, action, position, design=None):
    if before is None:
        if action in ("enable", "status", "disable"):
            return {"enabled": action == "enable"}
        raise ValueError("Enable the project watermark first")
    if not before["linked"] or not before["design"] or not before["position"]:
        raise gui.StudioError("Expected a linked built-in project watermark")
    expected = {key: before[key] for key in ("design", "position", "enabled")}
    if action in ("enable", "disable"):
        expected["enabled"] = action == "enable"
    elif action in ("position", "design"):
        if not before["enabled"]:
            raise ValueError("Enable the project watermark first")
        expected[action] = position if action == "position" else design
    return expected


def matches(saved, expected):
    if saved is None:
        return expected == {"enabled": False}
    return bool(saved["linked"] and saved["position"] and saved["design"]
                and all(saved[k] == v for k, v in expected.items()))


def watermark_nodes(doc):
    """Identify a single project and check its active watermark before an edit."""
    rows = doc["data"]["nodes"]
    by = {n["id"]: n for n in rows}
    roots = [n for n in rows if n["__type__"] == "Draft"]
    if len(by) != len(rows) or len(roots) != 1:
        raise gui.StudioError("Ambiguous project nodes")
    root = roots[0].copy()
    by[root["id"]] = root
    mid = root.get("watermark")
    if not mid:
        return by, root, None
    mark = draft.watermark_summary(doc)
    if not mark["linked"] or not mark["design"]:
        raise gui.StudioError("Cannot verify project watermark links")
    aid = by[mid]["resource_asset"]
    if root["assets"].count(aid) != 1 or by[aid].get("ref_nodes") != [mid]:
        raise gui.StudioError("Cannot verify exclusive watermark ownership")
    return by, root, aid


def preserved(before, after, action=None):
    """Studio can keep the earlier design as an unused asset after a switch."""
    old, new = watermark_nodes(before), watermark_nodes(after)
    if old[2] and action in ("enable", "disable", "position"):
        # A position or switch edit must keep the original linked design and scale.
        fields = ("translate_x", "translate_y") if action == "position" else ("disable",)
        for by, root, aid in (old, new):
            if not aid:
                return False
            mid = root["watermark"]
            by[mid] = {k: v for k, v in by[mid].items() if k not in fields}
        return old[0] == new[0]

    for by, root, active in (old, new):
        mid = root.pop("watermark", None)
        if mid:
            del by[mid]
        assets = list(root.get("assets", []))
        for aid in {old[2], new[2]} - {None}:
            if aid not in by:
                continue
            node = by[aid]
            if (aid != active and (node.get("ref_nodes") or node.get("__type__") != "Asset"
                                  or node.get("scheme") != 5 or node.get("type") != 16
                                  or assets.count(aid) != 1)):
                return False
            assets.remove(aid)
            del by[aid]
        if assets:
            root["assets"] = assets
        else:
            root.pop("assets", None)
    return old[0] == new[0]


def change(st, pid, clip_id, action, position, confirm, design=None):
    validate(action, position, design)
    player, old, _, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    if player.scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for watermark edits")
    curves.tab(st, pid, "basic")
    image_controls.scroll_image(st, player, bottom=True)
    initial = panel(st)
    anchor, enabled, current = initial
    document = draft.load(pid)[1]
    if draft.summarize(document) != old:
        raise gui.StudioError(ui.STALE)
    before = draft.watermark_summary(document)
    expected = target(before, action, position, design)
    if (before is None and enabled) or (before and (enabled, current) != (before["enabled"], before["position"])):
        raise gui.StudioError("Watermark panel and saved project disagree")
    frame = player.frame()

    def guard(*, popup=False):
        if not popup:
            player.check()
        if (player.running() or player.frame() != frame or framing.layer_selection(st, player, old)[1] != [idx]
                or draft.load(pid)[1]["data"] != document["data"] or (not popup and panel(st) != initial)):
            raise gui.StudioError(ui.STALE)

    guard()
    result = {"scope": "project", "watermark": before}
    if action == "status":
        return {**result, "status": "verified"}
    if matches(before, expected):
        return {**result, "status": "unchanged"}
    if not confirm:
        return {**result, "status": "preview", "target": expected}
    watermark_nodes(document)
    backup = str(draft.backup(pid))
    try:
        if action in ("position", "design"):
            dropdown(st, player, anchor, position, design, guard)
        else:
            guard()
            st._send(st.hwnd, anchor[0]+7, anchor[1]+9, hover=.06)
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            time.sleep(.45)
            player.check()
            saved = draft.load(pid)[1]
            mark = draft.watermark_summary(saved)
            if (player.running() or player.frame() != frame or draft.summarize(saved) != old
                    or draft.dashboard_controls(saved, include_source=True)
                    != draft.dashboard_controls(document, include_source=True)):
                raise gui.StudioError(ui.STALE)
            if (mark and matches(mark, expected) and preserved(document, saved, action)
                    and panel(st) == (anchor, mark["enabled"], mark["position"])
                    and framing.layer_selection(st, player, old)[1] == [idx]):
                return {"scope": "project", "status": "verified", "watermark": mark, "backup": backup}
        raise gui.StudioError("Unconfirmed project watermark")
    except Exception as exc:
        raise gui.StudioError(f"{exc}. Inspect the project before retrying. Backup: {backup}") from exc
