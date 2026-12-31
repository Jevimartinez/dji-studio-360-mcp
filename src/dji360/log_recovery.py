"""Operate Adjust > Basic > Color Recovery and verify the shot's native recovery filter."""
from __future__ import annotations

import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Literal

import psutil

from . import curves, draft, framing, gui, image_controls, labels, studio_ui as ui, timeline

Action = Literal["status", "enable", "disable", "reset", "apply", "expand", "collapse", "auto", "none"]
Profile = Literal["avata_360", "avata_2", "avata", "osmo_360", "osmo_360_ii",
                  "osmo_nano", "air_3s", "air_3", "air_2s", "mini_5_pro", "mini_4_pro", "mini_3_pro",
                  "lito_x1", "flip",
                  "osmo_action_6", "osmo_action_5_pro", "osmo_action_4", "osmo_action_3",
                  "osmo_action_2", "osmo_action", "osmo_pocket_4p_dlog", "osmo_pocket_4p_dlog2",
                  "osmo_pocket_4", "osmo_pocket_3", "osmo_pocket_2", "osmo_pocket",
                  "mavic_4_pro_dlog", "mavic_4_pro_dlogm", "mavic_3_pro_dlog", "mavic_3_pro_dlogm",
                  "mavic_3_classic_dlog", "mavic_3_classic_dlogm", "mavic_3_dlog", "mavic_3_dlogm",
                  "mavic_air_2", "mavic_2_pro", "mavic_2_zoom"]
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
    "osmo_action_6": ("action", "OSMO ACTION 6", "D-LOG M", "LOG_AC6_DLogM"),
    "osmo_action_5_pro": ("action", "OSMO ACTION 5 PRO", "D-LOG M", "LOG_AC5Pro_DLogM"),
    "osmo_action_4": ("action", "OSMO ACTION 4", "D-LOG M", "LOG_AC4_DLogM"),
    "osmo_action_3": ("action", "OSMO ACTION 3", "D-Cinelike", "LOG_AC3_DCinelike"),
    "osmo_action_2": ("action", "OSMO ACTION 2", "D-Cinelike", "LOG_AC2_DCinelike"),
    "osmo_action": ("action", "OSMO ACTION", "D-Cinelike", "LOG_AC_DCinelike"),
    "osmo_pocket_4p_dlog": ("pocket", "OSMO POCKET 4P", "D-LOG", "LOG_Pocket4P_DLog"),
    "osmo_pocket_4p_dlog2": ("pocket", "OSMO POCKET 4P", "D-LOG 2", "LOG_Pocket4P_DLog2"),
    "osmo_pocket_4": ("pocket", "OSMO POCKET 4", "D-LOG", "LOG_Pocket4_DLog"),
    "osmo_pocket_3": ("pocket", "OSMO POCKET 3", "D-LOG M", "LOG_Pocket3_DLogM"),
    "osmo_pocket_2": ("pocket", "OSMO POCKET 2", "D-Cinelike", "LOG_Pocket2_DCinelike"),
    "osmo_pocket": ("pocket", "OSMO POCKET", "D-Cinelike", "LOG_Pocket_DCinelike"),
    "mavic_4_pro_dlog": ("mavic", "DJI MAVIC 4 PRO", "D-LOG", "LOG_Mavic4Pro_DLog"),
    "mavic_4_pro_dlogm": ("mavic", "DJI MAVIC 4 PRO", "D-LOG M", "LOG_Mavic4Pro_DLogM"),
    "mavic_3_pro_dlog": ("mavic", "DJI MAVIC 3 PRO", "D-LOG", "LOG_Mavic3Pro_DLog"),
    "mavic_3_pro_dlogm": ("mavic", "DJI MAVIC 3 PRO", "D-LOG M", "LOG_Mavic3Pro_DLogM"),
    "mavic_3_classic_dlog": ("mavic", "DJI MAVIC 3 CLASSIC", "D-LOG", "LOG_Mavic3Classic_DLog"),
    "mavic_3_classic_dlogm": ("mavic", "DJI MAVIC 3 CLASSIC", "D-LOG M", "LOG_Mavic3Classic_DLogM"),
    "mavic_3_dlog": ("mavic", "DJI MAVIC 3", "D-LOG", "LOG_Mavic3_DLog"),
    "mavic_3_dlogm": ("mavic", "DJI MAVIC 3", "D-LOG M", "LOG_Mavic3_DLogM"),
    "mavic_air_2": ("mavic", "DJI MAVIC AIR 2", "D-Cinelike", "LOG_Mavic2Air_DCinelike"),
    "mavic_2_pro": ("mavic", "DJI MAVIC 2 PRO", "D-LOG M", "LOG_Mavic2Pro_DLogM"),
    "mavic_2_zoom": ("mavic", "DJI MAVIC 2 ZOOM", "D-Cinelike", "LOG_Mavic2Zoom_DCinelike"),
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
    elif action not in ("status", "enable", "disable", "reset", "expand", "collapse", "auto", "none") or profile is not None:
        raise ValueError("Only apply accepts a camera profile")


def recovery_nodes(doc, clip_id):
    """Check ownership and isolate the selected recovery filter and its manual-mode flag."""
    nodes = doc["data"]["nodes"]
    by = {n["id"]: n for n in nodes}
    roots = [n for n in nodes if n["__type__"] == "Draft"]
    shot = by.get(clip_id, {}).copy()
    if (len(by) != len(nodes) or len(roots) != 1
            or shot.get("__type__") not in ("VideoClip", "PanoramaVideo")):
        raise gui.StudioError("Cannot identify a unique video clip for Color Recovery")
    root = roots[0].copy()
    by[root["id"]] = root
    by[clip_id] = shot
    mid = shot.get("metadata_id")
    if mid:
        meta = by.get(mid, {})
        if meta.get("__type__") != "Metadata" or meta.get("parent_id") != clip_id:
            raise gui.StudioError("Cannot verify clip metadata ownership")
        entries = meta.get("entries", {}).copy()
        entries.pop("clip.colorRestoreManual", None)
        if not entries and set(meta) <= {"id", "__type__", "parent_id", "entries"}:
            del by[mid], shot["metadata_id"]
        else:
            by[mid] = dict(meta, entries=entries)
    rows = shot.get("filters", [])
    refs = [row["v"] for row in rows if row["k"] == "LutRecoveryFilter"]
    if not refs:
        return by, root, None
    fid = refs[0]
    node = by.get(fid, {})
    aid = node.get("resource_asset")
    asset = by.get(aid, {})
    links = asset.get("ref_nodes", [])
    if (len(refs) != 1 or node.get("__type__") != "LutRecoveryFilter" or node.get("parent_id") != clip_id
            or asset.get("__type__") != "Asset" or asset.get("type") != 17 or asset.get("scheme") not in (3, 5)
            or root.get("assets", []).count(aid) != 1 or links.count(fid) != 1 or len(links) != len(set(links))):
        raise gui.StudioError("Cannot verify the recovery LUT resource and filter links")
    shot["filters"] = [row for row in rows if row["k"] != "LutRecoveryFilter"]
    del by[fid]
    by[aid] = dict(asset, ref_nodes=[k for k in links if k != fid])
    return by, root, aid


def preserved(before, after, clip_id):
    """Keep other adjustments and raw audio intact, including other clips using the same LUT."""
    old, new = recovery_nodes(before, clip_id), recovery_nodes(after, clip_id)
    for aid in {old[2], new[2]} - {None}:
        # A detached recovery table can remain in the project for re-enabling.
        if aid in old[0] and aid in new[0]:
            for by, _, _ in (old, new):
                by[aid] = dict(by[aid], ref_nodes=by[aid].get("ref_nodes", []))
            continue
        by, root, _ = old if aid in old[0] else new
        if by[aid].get("ref_nodes"):
            return False
        del by[aid]
        root["assets"] = [key for key in root["assets"] if key != aid]
    return old[0] == new[0]


def verified(old, new, idx, action, profile, enabled, mode):
    """Automatic detection may leave the switch on without attaching a LUT."""
    expected = deepcopy(old)
    try:
        original, clips = timeline.layer_video(expected), timeline.layer_video(new)
    except gui.StudioError:
        return False
    if not 0 <= idx < len(original) or len(clips) != len(original):
        return False
    clip, updated = original[idx], clips[idx]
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
    elif action == "none":
        if mode != "none" or saved:
            return False
    elif action in ("reset", "auto"):
        if mode != "auto" or (saved and saved["manual"]):
            return False
    elif action == "enable":
        if mode == "none" and saved:
            return False
        if saved and saved.get("custom_id"):
            from . import recovery_tables

            if not recovery_tables.active(saved, mode):
                return False
        elif mode not in ("auto", "none") and not any(
                saved and saved["profile"] == code and labels.key(title) == mode
                for _, _, title, code in PROFILES.values()):
            return False
    clip.pop("log_recovery", None)
    if saved:
        clip["log_recovery"] = saved
    clip["dlogm_lut"] = bool(saved)
    return expected == new


def style_panel(st, items, anchor, expanded):
    """Distinguish the D-Log style controls from the Basic correction sliders below."""
    x, y = anchor
    lines = st.ocr((x-2, y+62, x+256, y+98), 3)
    if (len(lines) != 2 or labels.key(lines[0][0]) not in ("estilo", "style")
            or not x+65 < lines[1][1][0] < x+170):
        raise gui.StudioError("Cannot verify the Log style selector")
    offset = 185 if expanded else 101
    toggle = st.ocr((x+40, y+offset-4, x+228, y+offset+24), 3)
    captions = ("contraer", "collapse") if expanded else ("ampliar", "expand")
    if len(toggle) != 1 or labels.key(toggle[0][0]) not in captions:
        raise gui.StudioError("Cannot verify the Log style disclosure")
    point = ui.center(toggle[0][1])
    if abs(point[0]-x-128) > 18 or abs(point[1]-y-offset-10) > 4:
        raise gui.StudioError("Unexpected Log style disclosure position")
    details = {"label": lines[1][0], "expanded": expanded}
    if expanded:
        rows = sorted((i for i, c in items if i["role"] == "Slider" and c.ClassName.startswith("LightCenterSlider_")
                       and x < i["box"][0] and y+92 < i["box"][1] < y+180), key=lambda i: i["box"][1])
        if len(rows) != 3:
            raise gui.StudioError("Cannot identify the three Log style sliders")
        details["controls"] = {}
        for index, (key, row) in enumerate(zip(("gain", "protection", "clarity"), rows)):
            top = y+105+28*index
            if (row["box"] != (x+70, top, x+220, top+12) or row.get("value") is None):
                raise gui.StudioError("Unexpected Log style slider")
            details["controls"][key] = {"enabled": row["enabled"], "value": row["value"]}
    return details, point


def read_panel(st):
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    items = ui.controls(st)
    checks = [i for i, _ in items if i["role"] == "CheckBox" and i["box"][0] > right
              and top+44 <= i["box"][1] and i["box"][3] < bottom]
    switches = [i for i in checks if gui.matches("color recovery", i.get("name", ""))]
    basic = [i for i in checks if gui.matches("basic correction", i.get("name", ""))]
    if len(switches) != 1 or len(basic) != 1:
        raise gui.StudioError("Cannot identify the Color Recovery and Basic correction rows")
    switch = switches[0]
    x, y, _, end = switch["box"]
    gap = basic[0]["box"][1]-y
    if (not switch["enabled"] or "checked" not in switch or abs(x-right-21) > 3 or abs(y-top-52) > 3
            or abs(end-y-19) > 2 or min(abs(gap-v) for v in (83, 147, 231)) > 3):
        raise gui.StudioError("Unexpected Color Recovery layout")
    if not switch["checked"]:
        return ((x, y), False, "off"), None, None
    lines = st.ocr((x-2, y+28, x+220, y+58), 3)
    title = [t for t, box in lines if box[0] < x+60 and gui.matches("log mode", t)]
    values = [labels.key(t) for t, box in lines if x+60 <= box[0] < x+180]
    if len(title) != 1 or len(values) != 1:
        raise gui.StudioError("Cannot read the Log mode selector")
    value = values[0]
    mode = "auto" if value.startswith(("deteccionaut", "autodetect")) else value
    if mode in ("none", "ninguno"):
        mode = "none"
    style, point = style_panel(st, items, (x, y), gap > 200) if gap > 100 else (None, None)
    return ((x, y), True, mode), style, point


def panel(st):
    return read_panel(st)[0]


def page_layout(profile):
    """Plan a page of complete headings and modes in Studio's 239 px list viewport."""
    series, model, _, _ = PROFILES[profile]
    groups = {}
    for name, (family, heading, mode, _) in PROFILES.items():
        if family == series:
            groups.setdefault(heading, []).append((name, mode))

    height = sum(32*(1+len(options)) for options in groups.values())
    pages = [(0, ())]
    if height > 239:
        # Go to a known endpoint even if Studio kept a previous scroll offset.
        pages = [(0, (8,)), (height-239, (-8,))]
        if series == "mavic":
            # The two center models need two wheel notches from the top.
            pages.append((144, (8, -1, -1)))
    for offset, steps in pages:
        visible = []
        y = 50-offset
        for heading, options in groups.items():
            last = y+32*len(options)
            if y >= 48 and last <= 259:
                visible.append((heading, y, options))
            y = last+32
        if any(heading == model for heading, _, _ in visible):
            return steps, visible
    raise gui.StudioError("No complete Log menu page for this model")


def model_row(st, area, profile):
    """Verify all complete model groups, including multiple modes under one heading."""
    left, top, right, _ = area
    image = st.shot()
    enhanced = image.convert("L").point(lambda x: min(255, max(0, (x-23)*8))).convert("RGB")
    _, rows = page_layout(profile)
    target = None
    for expected, offset, modes in rows:
        y = top+offset
        region = left+118, y-14, right-11, y+14
        accepted = {labels.key(expected)}
        if expected == "DJI LITO X1":
            # Spanish Windows OCR consistently reads the final digit as a capital I.
            accepted.add("djilitoxi")
        if not any(len(lines := st.ocr(region, zoom, image=enhanced)) == 1
                   and labels.key(lines[0][0]) in accepted for zoom in (3, 4, 5, 2)):
            raise gui.StudioError("Unrecognized camera model in the Log menu")
        for index, (name, caption) in enumerate(modes, 1):
            center = y+32*index
            options = st.ocr((left+140, center-14, right-4, center+14), 3, image=image)
            if len(options) != 1 or labels.key(options[0][0]) != labels.key(caption):
                raise gui.StudioError("Cannot verify recovery profile captions")
            if name == profile:
                target = ui.center(options[0][1])
                if not left+140 <= target[0] < right-10 or abs(target[1]-center) > 4:
                    raise gui.StudioError("Unexpected Log mode position")
    if not target:
        raise gui.StudioError("Missing recovery profile")
    return target


MENU_MODES = ("auto", "none")


def mode_category(lines, area, mode):
    """Auto detection and None each open a second choice on the right."""
    left, top, _, _ = area
    names = [labels.key(text) for text, _ in lines]
    if (len(names) < 4 or not names[1].startswith(("deteccionaut", "autodetect"))
            or names[2] not in ("ninguno", "none") or names[3] not in ("seriepocket", "pocketseries")):
        raise gui.StudioError("Cannot verify Auto detection and None in the Log menu")
    for index, dy in ((1, 82), (2, 118)):
        a, b = ui.center(lines[index][1])
        if not left+10 < a < left+102 or abs(b-top-dy) > 3:
            raise gui.StudioError("Unexpected Log mode category position")
    return ui.center(lines[1 if mode == "auto" else 2][1])


def mode_row(st, area, mode):
    left, top, right, _ = area
    image = st.shot()
    highlighted = tuple(image.getpixel((left+8, top+y))[0] > 40 for y in (82, 118))
    if highlighted != (mode == "auto", mode == "none"):
        raise gui.StudioError("Cannot verify selected Log mode category")
    options = st.ocr((left+140, top+36, right-6, top+64), 3, image=image)
    if not options:
        raise gui.StudioError("Missing Log mode choice")
    # Auto may show a dim detection result beside a truncated caption.
    label = labels.key(options[0][0])
    if mode == "auto":
        if not label.startswith(("det", "aut")):
            raise gui.StudioError("Cannot identify the automatic Log mode")
    elif len(options) != 1 or label not in ("ninguno", "none"):
        raise gui.StudioError("Cannot identify None in the Log menu")
    x, y = ui.center(options[0][1])
    if not left+140 <= x < left+220 or abs(y-top-50) > 4:
        raise gui.StudioError("Unexpected Log mode choice position")
    return x, y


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
    special = profile in MENU_MODES
    series = None if special else PROFILES[profile][0]
    find = mode_row if special else model_row
    submitted = False
    try:
        # The menu remembers its last scroll position.
        st.wheel(x+55, y+239, 8 if special or series in ("360", "nano", "action", "pocket") else -8)
        time.sleep(.7)
        menu()
        lines = st.ocr((x, area[1]+34, x+104, area[3]-1), 3)
        if special:
            category = mode_category(lines, area, profile)
            steps = ()
        else:
            hits = [ui.center(box) for text, box in lines if box[0] < x+110
                    and labels.key(text) in ("serie"+series, series+"series")]
            if len(hits) != 1 or not area[1]+40 < hits[0][1] < area[3]-8:
                raise gui.StudioError("Cannot identify the camera series")
            category = hits[0]
            steps, _ = page_layout(profile)
        for attempt in range(3):
            menu()
            st._send(st.hwnd, *category, hover=.06)
            time.sleep(.55)
            menu()
            for step in steps:
                st.wheel(x+196, area[1]+180, step)
                time.sleep(.65)
                menu()
            try:
                point = find(st, area, profile)
                break
            except gui.StudioError:
                if attempt == 2:
                    raise
        for _ in range(3):
            menu()
            if find(st, area, profile) != point:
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
    player, old, clips, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
    if player.scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for Color Recovery")
    curves.tab(st, pid, "basic")
    image_controls.scroll_image(st, player, bottom=False)
    initial, style, disclosure = read_panel(st)
    frame = player.frame()
    document = draft.load(pid)[1]
    if draft.summarize(document) != old:
        raise gui.StudioError(ui.STALE)
    anchor, enabled, mode = initial
    saved = clips[idx].get("log_recovery")
    result = {"clip_id": clip_id, "enabled": enabled, "mode": mode, "filter": saved, "style": style}

    def guard(*, popup=False):
        if not popup:
            player.check()
        if (player.running() or player.frame() != frame or framing.layer_selection(st, player, old)[1] != [idx]
                or draft.load(pid)[1]["data"] != document["data"]
                or (not popup and read_panel(st) != (initial, style, disclosure))):
            raise gui.StudioError(ui.STALE)

    guard()
    if action == "status":
        return {**result, "status": "verified"}
    if saved and (not saved["linked"] or not saved["enabled"] or not enabled):
        raise gui.StudioError("Cannot verify the active recovery filter")
    if action in ("expand", "collapse"):
        if not style:
            raise ValueError("This Log profile has no style disclosure")
        expanded = action == "expand"
        if expanded == style["expanded"]:
            return {**result, "status": "unchanged"}
        for _ in range(3):
            guard()
            st._send(st.hwnd, *disclosure, hover=.1)
            time.sleep(.65)
            player.check()
            current, info, _ = read_panel(st)
            if (current != initial or not info or info["label"] != style["label"] or player.running()
                    or player.frame() != frame or draft.load(pid)[1]["data"] != document["data"]
                    or framing.layer_selection(st, player, old)[1] != [idx]):
                raise gui.StudioError(ui.STALE)
            if info["expanded"] == expanded:
                return {**result, "status": "verified", "style": info}
        raise gui.StudioError("Cannot confirm the Log style disclosure")
    if not enabled and action in ("apply", "reset", *MENU_MODES):
        raise ValueError("Enable Color Recovery before selecting a Log profile")
    if ((action == "enable" and enabled) or (action == "disable" and not enabled)
            or (action in ("reset", "apply", *MENU_MODES) and verified(old, old, idx, action, profile, enabled, mode))):
        return {**result, "status": "unchanged"}

    if (action == "apply" and equivalent_osmo(st, profile, saved)
            and verified(old, old, idx, action, "osmo_360", enabled, mode)):
        return {**result, "status": "equivalent", "requested_profile": profile}
    recovery_nodes(document, clip_id)
    backup = str(draft.backup(pid))
    try:
        if action == "apply" or action in MENU_MODES:
            choose(st, player, anchor, profile if action == "apply" else action, guard)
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
            current, info, _ = read_panel(st)
            updated = draft.load(pid)[1]
            new = draft.summarize(updated)
            if (current[0] != anchor or player.running() or player.frame() != frame
                    or draft.dashboard_controls(updated, include_source=True)
                    != draft.dashboard_controls(document, include_source=True)
                    or draft.watermark_summary(updated) != draft.watermark_summary(document)):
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
            if (not preserved(document, updated, clip_id) or framing.layer_selection(st, player, new)[1] != [idx]
                    or draft.load(pid)[1]["data"] != updated["data"]):
                raise gui.StudioError(ui.STALE)
            return {"status": status, "clip_id": clip_id, "enabled": current[1],
                    "mode": current[2], "style": info, "filter": timeline.tracks(new)[0][idx].get("log_recovery"),
                    "requested_profile": profile, "backup": backup}
        raise gui.StudioError("Unconfirmed Color Recovery change")
    except Exception as exc:
        raise gui.StudioError(f"{exc}. Inspect the shot before retrying. Backup: {backup}") from exc
