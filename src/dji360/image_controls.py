"""Native OSV image inspector. Verify the selected shot and the saved PanoramaFilter."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player


def image_panel(st, pid, clip_id):
    player = Player(st, pid)
    old = draft.summarize(draft.load(pid)[1])
    rows = timeline.tracks(old)
    if len(rows) != 1 or player.running():
        raise gui.StudioError("Pause on a fully visible OSV track")
    clips = rows[0]
    _, active = framing.selection(st, clips, player.scale)
    if len(active) != 1 or clips[active[0]]["clip_id"] != clip_id:
        raise gui.StudioError("First select the specified clip with dji_select_clip")
    ui.inspector(st, pid, "image")
    return player, old, clips, active[0]


def group(st, scale):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = [(i, c) for i, c in ui.controls(st) if i["box"][0] > right and top <= i["box"][1] < bottom]
    boxes = [i for i, c in items if i["role"] == "ComboBox"]
    toggles = [i for i, c in items if i["role"] == "CheckBox" and c.ClassName.startswith("LightBaseSwitch_")]
    if len(boxes) != 1:
        raise gui.StudioError("Scroll to the stitching controls in the Image inspector")
    combo = boxes[0]
    x, y = ui.center(combo["box"])
    found = {}
    for key, offset in (("chromatic_correction", -35), ("optical_flow", 85), ("high_precision", 118),
                        ("composition_correction", 151), ("spherical_correction", 230)):
        matches = [i for i in toggles if abs(ui.center(i["box"])[1]-y-round(offset*scale)) < 3*scale
                   and ui.center(i["box"])[0] > x]
        if len(matches) != 1 or "checked" not in matches[0]:
            raise gui.StudioError("Cannot verify the stitching control layout")
        found[key] = matches[0]
    if found["optical_flow"]["checked"] == found["high_precision"]["checked"]:
        raise gui.StudioError("Ambiguous stitching method")
    return combo, found


Setting = Literal["chromatic_correction", "deflicker", "stitching", "composition_correction",
                  "spherical_correction"]
Value = bool | Literal["off", "default", "high", "optical_flow", "high_precision"]
LEVELS = ("off", "default", "high")
METHODS = ("optical_flow", "high_precision")


def validate(setting, value):
    if setting == "deflicker" and value in LEVELS:
        return
    if setting == "stitching" and value in METHODS:
        return
    if setting in ("chromatic_correction", "composition_correction", "spherical_correction") and type(value) is bool:
        return
    raise ValueError("Check the value type and allowed options for this image setting")


def choose_level(st, pid, combo, value, scale):
    st.click(*ui.center(combo["box"]))
    time.sleep(.45)
    dialogs = st.dialogs()
    if (st.overlay() or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
            or draft.open_project_ids() != [pid]):
        raise gui.StudioError("Cannot verify the deflicker menu")
    a, b, r, d = st.rel(dialogs[0])
    x, _, right, _ = combo["box"]
    if abs(a-x) > 3*scale or abs(r-right) > 3*scale:
        raise gui.StudioError("Unexpected deflicker menu layout")
    lines = st.ocr((a+round(32*scale), b, r, d), 3)
    options = {k: framing.mode_label(lines, "reduction "+k) for k in LEVELS}
    if (not options["off"][1] < options["default"][1] < options["high"][1]
            or st.rel(dialogs[0]) != (a, b, r, d) or not st.dialogs()):
        raise gui.StudioError(ui.STALE)
    for _ in range(3):
        live = st.dialogs()
        if (len(live) != 1 or live[0].ClassName != "QQuickPopupItem" or st.rel(live[0]) != (a, b, r, d)
                or st.overlay() or draft.open_project_ids() != [pid]):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *ui.center(options[value]), hover=.03)
        time.sleep(.45)
        if st.overlay() or not st.dialogs():
            break


def matches(combo, toggles, setting, value):
    if setting == "deflicker":
        return gui.matches("reduction "+value, combo.get("name", ""))
    if setting == "stitching":
        return toggles[value]["checked"]
    return toggles[setting]["checked"] == value


def change(st, pid, clip_id, setting, value):
    validate(setting, value)
    player, old, clips, idx = image_panel(st, pid, clip_id)
    combo, toggles = group(st, player.scale)
    saved = clips[idx]["image"]
    before = saved[setting]
    if not matches(combo, toggles, setting, before):
        raise gui.StudioError("Image inspector and saved clip disagree. Wait for Studio to save.")
    if before == value:
        return {"clip_id": clip_id, "status": "unchanged", "image": saved}
    target = combo if setting == "deflicker" else toggles[value if setting == "stitching" else setting]
    if not target["enabled"]:
        raise gui.StudioError("This image setting is disabled")
    backup = str(draft.backup(pid))
    player.check()
    if (player.running() or framing.selection(st, clips, player.scale)[1] != [idx]
            or group(st, player.scale) != (combo, toggles) or draft.summarize(draft.load(pid)[1]) != old):
        raise gui.StudioError(ui.STALE)
    if setting == "deflicker":
        choose_level(st, pid, combo, value, player.scale)
    else:
        st.click(*ui.center(target["box"]))
    saved[setting] = value
    deadline = time.monotonic()+25
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            if st.overlay() or st.dialogs() or draft.summarize(draft.load(pid)[1]) != old:
                continue
        except (ValueError, OSError):
            continue
        player.check()
        if matches(*group(st, player.scale), setting, value):
            return {"clip_id": clip_id, "status": "verified", "image": saved, "backup": backup}
    raise gui.StudioError(f"Unconfirmed image setting. Check Studio before retrying. Backup: {backup}")
