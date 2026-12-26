"""Operate Adjust > Basic > Color Recovery and verify the shot's native recovery filter."""
from __future__ import annotations

import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Literal

import psutil

from . import curves, draft, framing, gui, image_controls, labels, studio_ui as ui, timeline

Action = Literal["status", "enable", "disable", "reset", "apply"]
Profile = Literal["avata_360", "avata_2", "avata", "osmo_360", "osmo_360_ii",
                  "osmo_nano", "air_3s", "air_3", "air_2s", "mini_5_pro", "mini_4_pro", "mini_3_pro",
                  "lito_x1", "flip"]
# Series, model caption, Log mode and Studio's built-in resource identifier.
PROFILES = {
    "avata_360": ("avata", "DJI AVATA 360", "D-LOG M", "LOG_Avata360_DLogM"),
    "avata_2": ("avata", "DJI AVATA 2", "D-LOG M", "LOG_Avata2_DLogM"),
    "avata": ("avata", "DJI AVATA", "D-Cinelike", "LOG_Avata_DCinelike"),
    "osmo_360": ("360", "OSMO 360", "D-LOG M", "LOG_Osmo360_DLogM"),
    "osmo_360_ii": ("360", "OSMO 360 II", "D-LOG M", "LOG_Osmo3602_DLogM"),
    "osmo_nano": ("nano", "OSMO NANO", "D-LOG M", "LOG_Nano_DLogM"),
    "air_3s": ("air", "DJI AIR 3S", "D-LOG M", "LOG_Air3S_DLogM"),
    "air_3": ("air", "DJI AIR 3", "D-LOG M", "LOG_Air3_DLogM"),
    "air_2s": ("air", "DJI AIR 2S", "D-LOG M", "LOG_Air2S_DLogM"),
    "mini_5_pro": ("mini", "DJI MINI 5 PRO", "D-LOG M", "LOG_Mini5Pro_DLogM"),
    "mini_4_pro": ("mini", "DJI MINI 4 PRO", "D-LOG M", "LOG_Mini4Pro_DLogM"),
    "mini_3_pro": ("mini", "DJI MINI 3 PRO", "D-Cinelike", "LOG_Mini3Pro_DCinelike"),
    "lito_x1": ("lito", "DJI LITO X1", "D-LOG M", "LOG_LitoX1_DLogM"),
    "flip": ("flip", "DJI FLIP", "D-LOG M", "LOG_Flip_DLogM"),
}


def installed_table(directory):
    """Read only fixed local files. Never follow a filename from the manifest."""
    def read(path, limit):
        if path.resolve() != path or not path.is_file() or not 0 < path.stat().st_size <= limit:
            raise ValueError("Unexpected Log recovery resource")
        with path.open("rb") as stream:
            data = stream.read(limit+1)
        if not 0 < len(data) <= limit:
            raise ValueError("Unexpected Log recovery resource size")
        return data

    if directory.resolve() != directory:
        raise ValueError("Unexpected Log recovery directory")
    table, = directory.glob("*.cube")
    config = json.loads(read(directory / "config.json", 65536))
    filters = json.loads(read(directory / "filter.json", 65536))
    style = config["filter"]
    layer, = filters["filter"]
    if (style.pop("slug") != directory.name or style["service"] != "mika.style_json"
            or style["input"] != "filter.json" or layer["service"] != "mika.lut2"
            or layer["input"] != table.name):
        raise ValueError("Unexpected Log recovery manifest")
    return config, filters, read(table, 16*1024*1024)


def identical_osmo_luts(folder):
    """Check both active filter definitions and the actual tables used by the two rows."""
    try:
        first, second = (installed_table(folder / PROFILES[name][3])
                         for name in ("osmo_360", "osmo_360_ii"))
        return first == second
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return False


def equivalent_osmo(st, profile, saved):
    if (profile != "osmo_360_ii" or not saved
            or saved.get("profile") != PROFILES["osmo_360"][3]):
        return False
    try:
        exe = Path(psutil.Process(st.root().ProcessId).exe())
    except (OSError, psutil.Error):
        return False
    return (exe.is_absolute() and exe.name.lower() == "dji studio.exe"
            and identical_osmo_luts(exe.parent / "filter" / "LUT"))


def validate(action, profile):
    if action == "apply":
        if profile not in PROFILES:
            raise ValueError("Choose a supported camera profile")
    elif action not in ("status", "enable", "disable", "reset") or profile is not None:
        raise ValueError("Only apply accepts a camera profile")


def verified(old, new, idx, action, profile, enabled, mode):
    """Automatic detection may leave the switch on without attaching a LUT."""
    expected = deepcopy(old)
    clip = timeline.tracks(expected)[0][idx]
    tracks = timeline.tracks(new)
    if len(tracks) != 1 or idx >= len(tracks[0]):
        return False
    updated = tracks[0][idx]
    saved = updated.get("log_recovery")
    if saved and (not saved["linked"] or not saved["enabled"] or saved["factor"] != 1):
        return False
    if bool(saved) != updated.get("dlogm_lut"):
        return False
    if action == "disable":
        if enabled or saved:
            return False
    elif not enabled:
        return False
    elif action == "apply":
        _, _, caption, resource = PROFILES[profile]
        if not saved or not saved["manual"] or saved["profile"] != resource or mode != labels.key(caption):
            return False
    elif action == "reset":
        if mode != "auto" or (saved and saved["manual"]):
            return False
    elif action == "enable":
        if mode != "auto" and not any(saved and saved["profile"] == code and labels.key(title) == mode
                                      for _, _, title, code in PROFILES.values()):
            return False
    clip.pop("log_recovery", None)
    if saved:
        clip["log_recovery"] = saved
    clip["dlogm_lut"] = bool(saved)
    return expected == new


def panel(st):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    checks = [i for i, _ in ui.controls(st) if i["role"] == "CheckBox" and i["box"][0] > right
              and top+44 <= i["box"][1] and i["box"][3] < bottom]
    switches = [i for i in checks if gui.matches("color recovery", i.get("name", ""))]
    basic = [i for i in checks if gui.matches("basic correction", i.get("name", ""))]
    if len(switches) != 1 or len(basic) != 1:
        raise gui.StudioError("Cannot identify the Color Recovery and Basic correction rows")
    switch = switches[0]
    x, y, _, end = switch["box"]
    if (not switch["enabled"] or "checked" not in switch or abs(x-right-21) > 3 or abs(y-top-52) > 3
            or abs(end-y-19) > 2 or abs(basic[0]["box"][1]-y-83) > 3):
        raise gui.StudioError("Unexpected Color Recovery layout")
    if not switch["checked"]:
        return (x, y), False, "off"
    lines = st.ocr((x-2, y+28, x+220, y+58), 3)
    title = [t for t, box in lines if box[0] < x+60 and gui.matches("log mode", t)]
    values = [labels.key(t) for t, box in lines if x+60 <= box[0] < x+180]
    if len(title) != 1 or len(values) != 1:
        raise gui.StudioError("Cannot read the Log mode selector")
    value = values[0]
    return (x, y), True, "auto" if value.startswith(("deteccionaut", "autodetect")) else value


def model_row(st, area, profile):
    """Recognize the dim camera name independently from repeated D-Log M captions."""
    left, top, right, _ = area
    series, model, title, _ = PROFILES[profile]
    image = st.shot()
    enhanced = image.convert("L").point(lambda x: min(255, max(0, (x-23)*8))).convert("RGB")
    rows = [value for value in PROFILES.values() if value[0] == series]
    target = None
    for i, (_, expected, caption, _) in enumerate(rows):
        y = top+50+64*i
        region = left+118, y-14, right-5, y+14
        accepted = {labels.key(expected)}
        if series == "lito" and expected == "DJI LITO X1":
            # Spanish Windows OCR consistently reads the final digit as a capital I.
            accepted.add("djilitoxi")
        if not any(len(lines := st.ocr(region, zoom, image=enhanced)) == 1
                   and labels.key(lines[0][0]) in accepted for zoom in (3, 4, 5)):
            raise gui.StudioError("Unrecognized camera model in the Log menu")
        options = st.ocr((left+140, y+18, right-4, y+46), 3, image=image)
        if len(options) != 1 or labels.key(options[0][0]) != labels.key(caption):
            raise gui.StudioError("Cannot verify recovery profile captions")
        if expected == model and caption == title:
            target = ui.center(options[0][1])
    if not target:
        raise gui.StudioError("Missing recovery profile")
    return target


def choose(st, player, anchor, profile, guard):
    x, y = anchor
    area = x, y+59, x+256, y+335
    expected = (*player.state[:-1], (area,))

    def menu():
        dialogs = st.dialogs()
        if (len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
                or ui.identity(st) != expected):
            raise gui.StudioError("Unexpected Log mode menu")

    for _ in range(3):
        guard()
        st._send(st.hwnd, x+210, y+43, hover=.06)
        time.sleep(.65)
        if st.dialogs() or st.overlay():
            break
    menu()
    series = PROFILES[profile][0]
    submitted = False
    try:
        # The menu remembers its last scroll position.
        st.wheel(x+55, y+239, 8 if series in ("360", "nano") else -8)
        time.sleep(.7)
        menu()
        lines = st.ocr((x, area[1]+34, x+104, area[3]-1), 3)
        hits = [ui.center(box) for text, box in lines if box[0] < x+110
                and labels.key(text) in ("serie"+series, series+"series")]
        if len(hits) != 1 or not area[1]+40 < hits[0][1] < area[3]-8:
            raise gui.StudioError("Cannot identify the camera series")
        for attempt in range(3):
            menu()
            st._send(st.hwnd, *hits[0], hover=.06)
            time.sleep(.55)
            menu()
            try:
                point = model_row(st, area, profile)
                break
            except gui.StudioError:
                if attempt == 2:
                    raise
        for _ in range(3):
            menu()
            if model_row(st, area, profile) != point:
                raise gui.StudioError(ui.STALE)
            guard(popup=True)
            menu()
            st._send(st.hwnd, *point, hover=.08)
            time.sleep(.8)
            if not st.dialogs():
                submitted = True
                return
        raise gui.StudioError("Studio kept the Log menu open")
    finally:
        if not submitted:
            # The first click after scrolling can leave the popup open.
            for _ in range(3):
                if ui.identity(st) != expected:
                    break
                menu()
                st._send(st.hwnd, x+210, y+43, hover=.06)
                time.sleep(.7)


def change(st, pid, clip_id, action, profile):
    validate(action, profile)
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "adjust")
    if player.scale != 1 or clips[idx]["type"] != "PanoramaVideo":
        raise gui.StudioError("Use a selected OSV and 100% display scaling")
    curves.tab(st, pid, "basic")
    image_controls.scroll_image(st, player, bottom=False)
    initial = panel(st)
    anchor, enabled, mode = initial
    saved = clips[idx].get("log_recovery")
    result = {"clip_id": clip_id, "enabled": enabled, "mode": mode, "filter": saved}

    def guard(*, popup=False):
        if not popup:
            player.check()
        if (player.running() or framing.selection(st, clips, 1)[1] != [idx]
                or draft.summarize(draft.load(pid)[1]) != old or (not popup and panel(st) != initial)):
            raise gui.StudioError(ui.STALE)

    guard()
    if action == "status":
        return {**result, "status": "verified"}
    if saved and (not saved["linked"] or not saved["enabled"] or not enabled):
        raise gui.StudioError("Cannot verify the active recovery filter")
    if not enabled and action in ("apply", "reset"):
        raise ValueError("Enable Color Recovery before selecting a Log profile")
    if ((action == "enable" and enabled) or (action == "disable" and not enabled)
            or (action in ("reset", "apply") and verified(old, old, idx, action, profile, enabled, mode))):
        return {**result, "status": "unchanged"}

    if (action == "apply" and equivalent_osmo(st, profile, saved)
            and verified(old, old, idx, action, "osmo_360", enabled, mode)):
        return {**result, "status": "equivalent", "requested_profile": profile}
    backup = str(draft.backup(pid))
    try:
        if action == "apply":
            choose(st, player, anchor, profile, guard)
        else:
            x, y = anchor
            point = (x+246, y+10) if action == "reset" else (x+7, y+9)
            for _ in range(3):
                guard()
                st._send(st.hwnd, *point, hover=.08)
                time.sleep(.75)
                player.check()
                if panel(st) != initial or draft.summarize(draft.load(pid)[1]) != old:
                    break
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            time.sleep(.45)
            player.check()
            current = panel(st)
            new = draft.summarize(draft.load(pid)[1])
            if current[0] != anchor or player.running():
                raise gui.StudioError(ui.STALE)
            if current == initial and new == old:
                continue
            status = "verified"
            if not verified(old, new, idx, action, profile, *current[1:]):
                if (action != "apply" or profile != "osmo_360_ii"
                        or not verified(old, new, idx, action, "osmo_360", *current[1:])
                        or not equivalent_osmo(st, profile, timeline.tracks(new)[0][idx].get("log_recovery"))):
                    continue
                status = "equivalent"
            if framing.selection(st, clips, 1)[1] != [idx]:
                raise gui.StudioError(ui.STALE)
            return {"status": status, "clip_id": clip_id, "enabled": current[1],
                    "mode": current[2], "filter": timeline.tracks(new)[0][idx].get("log_recovery"),
                    "requested_profile": profile, "backup": backup}
        raise gui.StudioError("Unconfirmed Color Recovery change")
    except Exception as exc:
        raise gui.StudioError(f"{exc}. Inspect the shot before retrying. Backup: {backup}") from exc
