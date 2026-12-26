"""Camera View flight switches in the native Image inspector."""
from __future__ import annotations

import time

from . import draft, framing, gui, studio_ui as ui
from .playback import Player


def switches(st, scale):
    left, _, right, top = ui._header(st)
    bottom = st.rel(st.by_id("playerOverlay"))[3]
    if top+116*scale > bottom or right-left < 225*scale:
        raise gui.StudioError("Show the Flight mode section in Image")
    area = left, top, right-round(42*scale), top+round(116*scale)
    labels = st.ocr(area, 3)
    items = [i for i, c in ui.controls(st) if i["role"] == "CheckBox"
             and c.ClassName.startswith("LightBaseSwitch_") and left < i["box"][0] < right
             and top < i["box"][1] < top+110*scale]
    if len(items) != 2 or not all(i["enabled"] and type(i.get("checked")) is bool for i in items):
        raise gui.StudioError("Expected two available Camera View flight switches")
    found = {}
    for name, dy in (("flight mode", 30), ("fpv", 63), ("follow", 96)):
        y = top+round(dy*scale)
        hits = [box for text, box in labels if gui.matches(name, text) and abs(ui.center(box)[1]-y) < 9*scale]
        if len(hits) != 1:
            raise gui.StudioError(f"Cannot identify the {name} label in Image")
        if name == "flight mode":
            continue
        rows = [i for i in items if abs(ui.center(i["box"])[1]-y) <= 3
                and abs(ui.center(i["box"])[0]-right+31*scale) <= 3]
        if len(rows) != 1:
            raise gui.StudioError("Cannot match a flight switch to its label")
        found[name] = rows[0]
    active = [name for name, item in found.items() if item["checked"]]
    if len(active) != 1:
        raise gui.StudioError("Expected exactly one active flight mode")
    return active[0], found


def projected_nodes(original, clip_id, mode):
    nodes = {n["id"]: n for n in original["data"]["nodes"]}
    shot = nodes.get(clip_id, {})
    refs = [row["v"] for row in shot.get("filters", []) if row["k"] == "PanoramaFilter"]
    if len(nodes) != len(original["data"]["nodes"]) or len(refs) != 1:
        raise gui.StudioError("Cannot identify one panorama filter")
    node = nodes.get(refs[0], {})
    if (shot.get("__type__") != "PanoramaVideo" or node.get("__type__") != "PanoramaFilter"
            or node.get("parent_id") != clip_id or node.get("base_mode") not in draft.FLIGHT_MODES):
        raise gui.StudioError("Cannot verify the flight mode on the selected OSV")
    codes = {label: code for code, label in draft.FLIGHT_MODES.items()}
    nodes[refs[0]] = dict(node, base_mode=codes[mode])
    return nodes


def read_source(st, pid, old, source_id):
    """Paste writes the active switch even when the source has an automatic mode."""
    clips = framing.video_layer(old)
    idx = framing.video_index(old, source_id)
    try:
        # Keep preview read-only. The caller must expose these switches first.
        return change(st, Player(st, pid), old, clips, idx, "status")["active_flight_mode"]
    except (ValueError, gui.StudioError) as exc:
        raise gui.StudioError(
            "Automatic flight mode. Pause on the source, select it and call dji_image "
            "with setting=flight_mode and value=status before previewing or pasting"
        ) from exc


def change(st, player, old, clips, idx, value):
    shot = clips[idx]
    if shot.get("view_mode") != "camera view":
        raise ValueError("Select an OSV in Camera View before using Flight mode")
    frame = player.frame()
    start, end = [round(t*player.fps) for t in shot["timeline"]]
    if not start <= frame < end:
        raise ValueError("Pause on the selected Camera View shot")
    clip_id = shot["clip_id"]
    original = draft.load(player.pid)[1]
    if draft.summarize(original) != old:
        raise gui.StudioError(ui.STALE)
    active, items = switches(st, player.scale)
    stored = shot["image"].get("flight_mode")
    if stored not in ("auto", active):
        raise gui.StudioError("Saved flight mode and Image switches disagree")

    def guard():
        player.check()
        if (player.running() or player.frame() != frame
                or framing.video_selection(st, old, player.scale)[1] != [idx]):
            raise gui.StudioError(ui.STALE)

    guard()
    if draft.load(player.pid)[1] != original:
        raise gui.StudioError(ui.STALE)
    if value in ("status", active):
        return {"clip_id": clip_id, "status": "verified" if value == "status" else "unchanged",
                "active_flight_mode": active, "image": shot["image"]}
    expected = projected_nodes(original, clip_id, value)
    backup = str(draft.backup(player.pid))
    if switches(st, player.scale) != (active, items) or draft.load(player.pid)[1] != original:
        raise gui.StudioError(ui.STALE)
    guard()
    st.click(*ui.center(items[value]["box"]))
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        if st.dialogs() or st.overlay():
            break
        saved = draft.load(player.pid)[1]
        nodes = saved["data"]["nodes"]
        if len(nodes) != len(expected) or {n["id"]: n for n in nodes} != expected:
            continue
        guard()
        if switches(st, player.scale)[0] == value:
            return {"clip_id": clip_id, "status": "verified", "active_flight_mode": value,
                    "image": dict(shot["image"], flight_mode=value), "backup": backup}
    raise gui.StudioError(f"Unconfirmed flight mode. Inspect the shot before retrying. Backup: {backup}")
