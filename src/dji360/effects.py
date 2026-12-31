"""Inspect Studio's Effects catalog, without fetching resources from the network."""
from __future__ import annotations

import json
import re
import time
from copy import deepcopy
from typing import Literal, get_args

from . import draft, framing, gui, labels, studio_ui as ui, timeline
from .playback import Player

Category = Literal["basic", "split", "light", "retro"]
LibraryCategory = Literal[Category, "favorites"]
CATEGORIES = get_args(Category)


def catalog(category):
    if category not in CATEGORIES:
        raise ValueError("Choose an effect category")
    path = draft.DJI_ROOT / "effect" / "cloud_resource.json"
    if not path.is_file() or path.stat().st_size > 4_000_000:
        raise gui.StudioError("Open Studio's Effects library to load its catalog")
    groups = json.loads(path.read_text(encoding="utf-8-sig"))["resources"]
    hits = [g for g in groups if gui.matches("effect "+category, g["name"])]
    if len(hits) != 1:
        raise gui.StudioError("Cannot identify the selected effect collection")
    result = []
    for row in hits[0]["resources"]:
        if (row.get("type") != "effect" or not re.fullmatch(r"FT_[a-zA-Z0-9_]{1,90}", row["slug"])
                or not row["name"] or not row["name"].isprintable() or len(row["name"]) > 120):
            raise gui.StudioError("Unexpected Studio effect metadata")
        result.append({"preset": row["slug"], "name": row["name"]})
    if not result or len({a["preset"] for a in result}) != len(result):
        raise gui.StudioError("Expected distinct effect IDs in the selected collection")
    return result


def checkmark(image, x, y):
    """Recognize the white tick in the top left of an 80-pixel library tile."""
    # The caption baseline used to infer y can shift a few pixels after scrolling.
    mark = image.crop((x+4, y+1, x+24, y+27)).convert("L")
    stroke = [(i, i+5) for i in range(4, 9)] + [(i, 21-i) for i in range(9, 16)]
    gaps = [(i, j) for i, v in stroke for j in (v-3, v+3)]
    for offset in range(7):
        # On dark film borders the first antialiased pixel can be dimmer
        # than the rest of the tick. Require its bright continuation below.
        tip = mark.getpixel((4, 9+offset))
        if ((tip >= 175 or (tip >= 145 and mark.getpixel((4, 10+offset)) >= 175))
                and all(mark.getpixel((u, v+offset)) >= 175 for u, v in stroke[1:])
                and all(mark.getpixel((u, v+offset)) < 155 for u, v in gaps)):
            return True
    return False


def icon_status(image, x, y):
    """Classify Studio's circular download badge. A bright thumbnail can be ambiguous."""
    icon = image.crop((x-8, y-8, x+8, y+8)).convert("L")
    white = sum(icon.histogram()[150:])
    if white < 12:
        return "no_badge"
    if (30 <= white <= 100 and sum(icon.crop((4, 10, 12, 14)).histogram()[150:]) >= 10
            and sum(icon.crop((6, 1, 10, 7)).histogram()[150:]) >= 6):
        return "download"
    # On a dark thumbnail the arrow foot can be only one bright pixel tall.
    # Require the stem, both diagonal wings, dark gaps and the entire foot.
    if 24 <= white <= 60:
        for foot in range(10, 14):
            lit = [(x, foot) for x in range(4, 12)]
            lit.extend((x, foot-y) for x in (7, 8) for y in range(3, 10))
            lit.extend((x, foot-y) for x, y in ((4, 6), (5, 5), (6, 4), (9, 4), (10, 5), (11, 6)))
            gaps = [(x, foot-y) for x in (5, 10) for y in (2, 7, 8)]
            if (all(icon.getpixel(p) >= 145 for p in lit)
                    and all(icon.getpixel(p) < 105 for p in gaps)):
                return "download"
    return "unknown"


def caption(name, text):
    # Windows OCR frequently reads a lowercase L as an uppercase I.
    parts = [labels.key(s).replace("l", "i") for s in text.replace("…", "...").split("...")]
    actual = labels.key(name).replace("l", "i")
    return parts == [actual] or (len(parts) == 2 and min(map(len, parts)) >= 3
                                 and actual.startswith(parts[0]) and actual.endswith(parts[1]))


def visible(items, columns, bottom):
    """Confirm complete tiles using the column, caption and another tile on the same row."""
    rows = {}
    for col, lines in enumerate(columns):
        x = 141+92*col
        for text, rect in lines:
            y = rect[1]-87
            if abs(rect[0]-x) > 6 or y < 82 or y+104 > bottom:
                continue
            hits = [i for i in range(col, len(items), 3) if caption(items[i]["name"], text)]
            if len(hits) == 1:
                rows.setdefault(hits[0]//3, []).append((hits[0], y))
    result = {}
    for row, hits in rows.items():
        ys = sorted(p[1] for p in hits)
        if max(ys)-min(ys) > 5 or len({i for i, _ in hits}) != len(hits):
            continue
        if len(hits) < 2 and 3*row+1 < len(items):
            continue
        y = ys[len(ys)//2]
        for i, _ in hits:
            result[items[i]["preset"]] = (141+92*(i%3), y)
    return result


def check(st, player, before):
    player.check()
    if (player.scale != 1 or player.running() or draft.summarize(draft.load(player.pid)[1]) != before
            or not any(i.get("panel") == "effects" and i.get("selected") and i["box"] == (182, 38, 204, 79)
                       for i, _ in ui.controls(st))):
        raise gui.StudioError("Pause on the unchanged timeline at 100% Windows scaling with Effects open")


def fill_rows(items, boxes):
    """For browsing only, mark a missing caption if both other tiles establish the row."""
    located = boxes.copy()
    for start in range(0, len(items)-2, 3):
        row = [a["preset"] for a in items[start:start+3]]
        missing = [key for key in row if key not in boxes]
        if len(missing) != 1:
            continue
        left, right = [boxes[key][1] for key in row if key in boxes]
        if left == right:
            located[missing[0]] = 141+92*row.index(missing[0]), left
    return located


def confirm_caption(st, image, name, x, y, items=None):
    """Retry an isolated label when Windows splits or omits words in a column."""
    if items:
        # Studio elides the middle of long labels. Require both ends, a unique
        # match across the collection and the same reading at two OCR scales.
        area = x-4, y+80, x+89, y+107
        readings = []
        for zoom in (2, 3):
            lines = st.ocr(area, zoom, image=image)
            if len(lines) != 1:
                break
            word, r = lines[0]
            if (abs(r[0]-x) > 3 or abs(r[1]-y-87) > 3 or r[2] > x+84
                    or [a["name"] for a in items if caption(a["name"], word)] != [name]):
                break
            readings.append(word.casefold().replace("…", "..."))
        if len(readings) == 2 and readings[0] == readings[1]:
            return True
    for left, top, width, height, zoom in ((0, 82, 84, 24, 2), (-13, 80, 76, 29, 1.5),
                                           (-2, 76, 84, 33, 1.5), (-2, 75, 88, 33, 2)):
        for dy in (0, 1, -1, 2, -2):
            box = x+left, y+top+dy, x+left+width, y+top+height+dy
            lines = st.ocr(box, zoom, image=image)
            if len(lines) == 1:
                word, r = lines[0]
                if (abs(r[0]-x) <= 3 and abs(r[1]-y-87) <= 3 and r[2] <= x+84
                        and gui.norm_text(name).casefold() == word.casefold()):
                    return True
    return False


def page(st, items):
    image = st.shot()
    bottom = min(st.rel(st.by_id("playerOverlay"))[3]+48, image.height)
    columns = [st.ocr((x-3, 83, x+84, bottom), 3, image=image) for x in (141, 233, 325)]
    matched = visible(items, columns, bottom)
    located = fill_rows(items, matched)
    for item in items:
        key = item["preset"]
        if key in located and key not in matched and confirm_caption(st, image, item["name"], *located[key], items):
            matched[key] = located[key]
    return image, located, matched


def sidebar_button(st, image, label, y):
    area = (18, 86, 120, 128) if y == 110 else (18, 132, 125, 179)
    lines = st.ocr(area, 3, image=image)
    if len(lines) == 1:
        name, box = lines[0]
        if (gui.matches(label, name) and abs(box[0]-36) <= 5 and box[2] <= 110
                and abs(ui.center(box)[1]-y) <= 4):
            return ui.center(box)
    raise gui.StudioError("Cannot identify the library sidebar button")


def favorites_selected(image):
    # The label turns red when Studio collapses the other categories.
    pixels = (image.getpixel((x, y))[:3] for y in range(102, 119) for x in range(35, 82))
    return sum(r >= 170 and g < 80 and b < 100 for r, g, b in pixels) >= 30


def favorites(st, pid):
    before = draft.summarize(draft.load(pid)[1])
    player = Player(st, pid)
    ui.panel(st, pid, "effects")
    return favorites_page(st, player, lambda: check(st, player, before))


def favorites_page(st, player, guard):
    guard()
    origin = player.frame()
    image = st.shot()
    point = sidebar_button(st, image, "effect favorites", 110)
    if not favorites_selected(image):
        guard()
        current = st.shot()
        if (point != sidebar_button(st, current, "effect favorites", 110)
                or favorites_selected(current) or player.frame() != origin):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(1)
        image = st.shot()
    sidebar_button(st, image, "effect favorites", 110)
    if not favorites_selected(image):
        raise gui.StudioError("Studio did not select Favorites")
    lines = st.ocr((133, 90, 429, 600), 3, image=image)
    empty = (len(lines) == 1 and gui.matches("no effect favorites", lines[0][0])
             and abs(ui.center(lines[0][1])[0]-281) <= 10)
    guard()
    if player.frame() != origin or not favorites_selected(st.shot()):
        raise gui.StudioError(ui.STALE)
    return {"category": "favorites", "status": "verified", "timeline_frame": origin,
            "empty": True if empty else None}, image.crop((8, 80, 434, 818))


def category_button(st, player, before, category, y):
    for attempt in range(2):
        for scale in (4, 3, 2):
            lines = st.ocr((18, 88, 125, 365), scale)
            hits = [r for t, r in lines if abs(ui.center(r)[1]-y) <= 6 and gui.matches("effect "+category, t)]
            if len(hits) == 1:
                return hits[0], scale
        if attempt:
            break
        check(st, player, before)
        image = st.shot()
        if not favorites_selected(image):
            break
        sidebar_button(st, image, "effect favorites", 110)
        point = sidebar_button(st, image, "collapsed effects", 154)
        player.check()
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(1)
        check(st, player, before)
    raise gui.StudioError("Expand Studio's effects list")


def browse(st, pid, category, preset=None):
    before = draft.summarize(draft.load(pid)[1])
    player = Player(st, pid)
    ui.panel(st, pid, "effects")
    check(st, player, before)
    items = catalog(category)
    if preset is not None and not any(a["preset"] == preset for a in items):
        raise ValueError("Choose a preset from the current effect category")
    y = 190+36*CATEGORIES.index(category)
    button, scale = category_button(st, player, before, category, y)
    for attempt in range(2):
        if attempt:
            # Returning from the inspector can leave the grid halfway through a
            # collection. Reconfirm the sidebar before a second absolute click.
            check(st, player, before)
            lines = st.ocr((18, 88, 125, 365), scale)
            refreshed = [r for t, r in lines if gui.matches("effect "+category, t)]
            if (len(refreshed) != 1 or abs(ui.center(refreshed[0])[1]-y) > 6
                    or any(abs(a-b) > 3 for a, b in zip(button, refreshed[0]))):
                raise gui.StudioError(ui.STALE)
            button = refreshed[0]
        player.check()
        st._send(st.hwnd, *ui.center(button), hover=.15)
        time.sleep(1.05)
        image, boxes, matched = page(st, items)
        if len(boxes) < min(9, len(items)) or (preset and preset not in boxes):
            time.sleep(.65)
            image, boxes, matched = page(st, items)
        # A selected category can ignore a second click while its first rows
        # are above the viewport. Only scroll inside a positively matched grid.
        for scroll in range(10):
            headings = st.ocr((133, 87, 230, 610), 3, image=image)
            if boxes and any(gui.matches("effect "+category, t) for t, _ in headings):
                break
            if len(matched) < 4 or scroll == 9:
                break
            check(st, player, before)
            st.wheel(266, 370, 3)
            time.sleep(.8)
            image, updated, matched = page(st, items)
            if updated == boxes:
                break
            boxes = updated
        if boxes and any(gui.matches("effect "+category, t) for t, _ in headings):
            break
    else:
        raise gui.StudioError("Cannot identify the active Studio effect collection")
    if preset is not None:
        order = {a["preset"]: i for i, a in enumerate(items)}
        for _ in range(12):
            if preset in boxes or order[preset] <= max(order[key] for key in boxes):
                break
            check(st, player, before)
            st.wheel(266, 370, -3)
            time.sleep(.8)
            image, next_boxes, matched = page(st, items)
            if boxes == next_boxes or not next_boxes:
                break
            boxes = next_boxes
        if preset not in boxes:
            raise gui.StudioError("Cannot verify the requested effect tile")
    result = []
    for item in items:
        if item["preset"] in boxes:
            x, y = boxes[item["preset"]]
            identified = "caption" if item["preset"] in matched else "row_only"
            result.append(dict(item, badge=icon_status(image, x+66, y+67), identified_by=identified,
                               checkmark=checkmark(image, x, y), cached=cached(item["preset"]), center=[x+40, y+40]))
    check(st, player, before)
    for item in items:
        if info := parameter_info(item["preset"]):
            item["installed_parameters"] = info
    return {"category": category, "presets": items, "visible": result}, image.crop((8, 80, 434, 818))


Parameter = Literal["blur", "blurSize", "strength", "style_factor", "speed", "horizon", "vertical", "all"]
Action = Literal["apply", "enable", "disable", "status", "set", "slider", "increase", "decrease", "reset", "reset_parameter"]


def cached(preset):
    if not re.fullmatch(r"FT_[a-zA-Z0-9_]{1,90}", preset):
        raise ValueError("Invalid Studio effect ID")
    config = draft.DJI_ROOT / "effect" / preset / "config.json"
    return config.is_file() and config.resolve() == config.absolute()


# Only accept local numeric metadata. Never open a resource's input or script.
TITLES = {"strength": "Strength", "style_factor": "Strength", "speed": "Speed",
          "blur": "Blur", "blurSize": "BlurSize", "horizon": "Horizon", "vertical": "Vertical"}


def parameter_info(preset):
    """Report a complete ordered set of recognized numeric rows, or no rows."""
    try:
        if not cached(preset):
            return []
        path = draft.DJI_ROOT / "effect" / preset / "config.json"
        if path.stat().st_size > 65536:
            return []
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, RecursionError, OSError):
        return []
    if (not isinstance(data, dict) or data.get("objectType") != "filter"
            or type(data.get("version")) is not int or data["version"] != 0):
        return []
    spec = data.get("filter")
    # The installed Focus resource uses a legacy slug inside its V2 directory.
    expected = "FT_Focus02" if preset == "FT_FocusV2" else preset
    if not isinstance(spec, dict) or spec.get("slug") != expected:
        return []
    rows = spec.get("parameters")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 6:
        return []
    result = []
    used = set()
    for row in rows:
        if (not isinstance(row, dict) or row.get("type") != "float"
                or type(row.get("mutable")) is not int or row["mutable"] != 1):
            return []
        key = row.get("identifier")
        if (not isinstance(key, str) or key not in TITLES or row.get("title") != TITLES[key]
                or TITLES[key] in used):
            return []
        low, high, default = (row.get(k) for k in ("minimum", "maximum", "default"))
        if (not all(type(v) in (int, float) and -10000 <= v <= 10000 and round(v, 2) == v
                    for v in (low, high, default)) or low >= high or not low <= default <= high):
            return []
        used.add(TITLES[key])
        result.append({"parameter": key, "min": low, "max": high, "default": default})
    return result


def target(before, action, clip_id, effect_id, category, preset, download):
    idx = framing.video_index(before, clip_id, layers=True)
    active = timeline.tracks(before)[0][idx].get("effect")
    if active and (not active.get("linked") or not effect_id or active["id"] != effect_id):
        raise ValueError("Confirm the exact current effect ID from dji_read_project")
    if action == "apply":
        if not active and effect_id is not None:
            raise ValueError("The clip has no effect to replace")
        if category not in (*CATEGORIES, "favorites") or not preset:
            raise ValueError("Supply both category and preset for application")
        if category == "favorites" and download:
            raise ValueError("Favorites uses installed effects only")
        if active and (not active["enabled"] or active["preset"] == preset):
            raise ValueError("Enable the current effect and choose a different replacement")
    elif action not in ("enable", "disable") or preset is not None or category is not None or download or not active:
        raise ValueError("Enable or disable an existing effect by ID without a new preset")
    return idx, active


def protected_nodes(doc, clip_id, action, *, style=False, retained=()):
    """Compare native nodes by ID, including unrounded audio, framing and overlay data."""
    kind, code = ("StyleFilter", 7) if style else ("EffectFilter", 6)
    nodes = doc["data"]["nodes"]
    keep = {n["id"]: n for n in nodes}
    if len(keep) != len(nodes) or clip_id not in keep:
        raise gui.StudioError("Cannot verify unique project nodes")
    clip = keep[clip_id]
    filters = clip.get("filters", [])
    refs = [row["v"] for row in filters if row["k"] == kind]
    if not refs and action == "apply":
        return keep
    if len(refs) != 1:
        raise gui.StudioError("Expected one matching filter reference on the target shot")
    fx = keep.get(refs[0], {})
    if fx.get("__type__") != kind or fx.get("parent_id") != clip_id:
        raise gui.StudioError("Cannot verify filter ownership")
    if action != "apply":
        field = "factor" if style else "effect_params"
        if action in ("enable", "disable"):
            field = "disable"
        keep[fx["id"]] = {k: v for k, v in fx.items() if k != field}
        return keep

    # A replacement may reuse an asset shared by another shot. Ignore only
    # the selected shot's link. Keep every other reference and its metadata.
    asset = keep.get(fx.get("resource_asset"), {})
    links = asset.get("ref_nodes", [])
    roots = [n for n in nodes if n["__type__"] == "Draft"]
    if (asset.get("__type__") != "Asset" or asset.get("type") != code or links.count(fx["id"]) != 1
            or len(roots) != 1 or roots[0].get("assets", []).count(asset["id"]) != 1):
        raise gui.StudioError("Cannot verify the filter resource links")
    keep[clip_id] = dict(clip, filters=[row for row in filters if row["k"] != kind])
    del keep[fx["id"]]
    if len(links) > 1:
        keep[asset["id"]] = dict(asset, ref_nodes=[key for key in links if key != fx["id"]])
    elif asset["id"] in retained:
        # Studio can leave the last resource in the project for later reuse.
        # Keep its ID, all metadata and exact position in the asset list.
        keep[asset["id"]] = {k: v for k, v in asset.items() if k != "ref_nodes"}
    else:
        root = roots[0]
        keep[root["id"]] = dict(root, assets=[key for key in root["assets"] if key != asset["id"]])
        del keep[asset["id"]]
    return keep


def application_verified(doc, saved, clip_id, *, style=False):
    """Allow retained or reused assets only when every other link is unchanged."""
    def assets(data):
        return {n["id"] for n in data["data"]["nodes"] if n.get("__type__") == "Asset"}

    retained = assets(doc) & assets(saved)
    return (protected_nodes(doc, clip_id, "apply", style=style, retained=retained)
            == protected_nodes(saved, clip_id, "apply", style=style, retained=retained))


def verified(before, after, idx, action, preset):
    a, b = deepcopy(before), deepcopy(after)
    rows = timeline.tracks(b)
    if not rows or len(rows[0]) <= idx:
        return False
    old = timeline.tracks(a)[0][idx].pop("effect", None)
    new = rows[0][idx].pop("effect", None)
    if a != b or not new or not new["linked"] or not new["id"]:
        return False
    if action == "apply":
        return new["preset"] == preset and new["enabled"]
    return old is not None and new == dict(old, enabled=action == "enable")


def switch(st, active, controls=None):
    item = ui.inspector_switch(st, "effects", controls)
    if not item or item["checked"] != active["enabled"]:
        raise gui.StudioError("The Effects switch does not match the saved clip")
    return item["box"][0]+7, 106


def source_page(st, category, items, preset):
    if category != "favorites":
        return page(st, items)
    from . import favorites

    index = next((i for i, row in enumerate(items) if row["preset"] == preset), None)
    if index is None:
        raise ValueError("Choose an effect from Favorites")
    image = st.shot()
    x, y = favorites.tile(st, "effects", items[index], index, image)
    points = {preset: (x-40, y-40)}
    return image, points, points


def locate(st, player, before, category, preset, download):
    if category == "favorites":
        from . import favorites

        if download:
            raise ValueError("Favorites uses installed effects only")
        items = favorites.items("effects")
        favorites.list_page(st, player.pid, "effects")
        check(st, player, before)
        _, _, points = source_page(st, category, items, preset)
        x, y = points[preset]
        return x+40, y+40, items
    report, _ = browse(st, player.pid, category, preset)
    hits = [a for a in report["visible"] if a["preset"] == preset and a["identified_by"] == "caption"]
    if len(hits) != 1:
        raise gui.StudioError("Only a directly matched effect caption can be applied")
    item = hits[0]
    x, y = item["center"]
    if not cached(preset):
        if not download:
            raise ValueError("This effect requires a Studio download. Use download=true with permission.")
        if item["badge"] != "download":
            raise gui.StudioError("Cannot verify a download arrow for this effect")
        check(st, player, before)
        image, _, direct = page(st, report["presets"])
        if (direct.get(preset) != (x-40, y-40) or icon_status(image, x+26, y+27) != "download"
                or cached(preset)):
            raise gui.StudioError(ui.STALE)
        check(st, player, before)
        st._send(st.hwnd, x+26, y+27, hover=.15)
        for _ in range(20):
            time.sleep(1)
            player.check()
            if cached(preset):
                time.sleep(.8)
                break
        if not cached(preset):
            raise gui.StudioError("Studio has not finished downloading the effect")
        # Populating the library can move a row after the download. Read its
        # own caption again before the final independent check at drag time.
        for delay in (0, .6, 1.2):
            if delay:
                time.sleep(delay)
            check(st, player, before)
            _, _, direct = page(st, report["presets"])
            if preset in direct:
                break
        else:
            raise gui.StudioError("Cannot verify the downloaded effect caption")
        left, top = direct[preset]
        x, y = left+40, top+40
    return x, y, report["presets"]


def download_effect(st, pid, category, preset):
    """Press Studio's download button without starting a sample or dragging a tile."""
    if not preset or category not in CATEGORIES:
        raise ValueError("Choose one effect preset and its category to download")
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    origin = player.frame()
    installed = cached(preset)
    x, y, items = locate(st, player, before, category, preset, True)
    image, _, direct = page(st, items)
    check(st, player, before)
    if (player.frame() != origin or not cached(preset) or direct.get(preset) != (x-40, y-40)):
        raise gui.StudioError("Check the installed effect and the current timeline")
    return {"category": category, "preset": preset, "cached": True, "timeline_frame": origin,
            "status": "unchanged" if installed else "verified"}, image.crop((8, 80, 434, 818))


def outlined(image, x, y):
    """Studio marks the selected sample with a red border on all four sides."""
    if not (40 <= x <= image.width-40 and 40 <= y <= image.height-40):
        return False

    def red(a, b):
        r, g, blue = image.getpixel((x+a, y+b))[:3]
        return abs(r-242) < 15 and abs(g-36) < 15 and abs(blue-67) < 15

    for side, outer in ((-39, -40), (38, 39)):
        # The lower edge can be antialiased to a single solid line.
        if (max(sum(red(i, row) for i in range(-32, 32)) for row in (side, outer)) < 60
                or sum(red(side, i) for i in range(-32, 32)) < 60):
            return False
    return sum(red(i, 0) for i in range(-32, 32)) < 60


def selected_sample(image, x, y):
    # The caption baseline can be up to three pixels off the actual tile.
    return any(outlined(image, x, y+offset) for offset in (0, -1, 1, -2, 2))


def sample_row(st, image, x, y, name):
    if selected_sample(image, x, y):
        return y
    # Studio may reposition the last collection when playback begins.
    # Stay in the same column and require the complete caption again.
    for row in range(max(123, y-80), min(image.height-67, y+81)):
        r, g, b = image.getpixel((x-15, row-39))[:3]
        if (abs(r-242) < 15 and abs(g-36) < 15 and abs(b-67) < 15 and outlined(image, x, row)
                and confirm_caption(st, image, name, x-40, row-40)):
            return row
    return None


def preview(st, pid, category, preset):
    """Play one cached sample and return to exactly the same timeline position."""
    from . import playback

    if not preset or not cached(preset):
        raise ValueError("Choose an installed effect ID. Preview does not download assets.")
    player = Player(st, pid)
    if player.scale != 1 or player.running() or player.indicator is None:
        raise gui.StudioError("Pause and show the timeline playhead at 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    origin = player.frame()
    x, y, items = locate(st, player, before, category, preset, False)
    name, = [item["name"] for item in items if item["preset"] == preset]
    check(st, player, before)
    image, _, matched = source_page(st, category, items, preset)
    handle = st.rel(player.indicator)
    # Validate that the same handle can be clicked to leave preview.
    playback.ruler_position(handle, image.size)
    if (matched.get(preset) != (x-40, y-40) or not cached(preset)
            or player.frame() != origin or selected_sample(image, x, y)):
        raise gui.StudioError(ui.STALE)
    check(st, player, before)
    sample_frame, sample = play_sample(st, pid, player, before, origin, (x, y), name, handle)
    return {"status": "verified", "category": category, "preset": preset, "sample_frame": sample_frame,
            "timeline_frame": origin}, sample


def wait_sample(st, pid, player, before, point, name, handle):
    x, y = point
    previous = None
    for _ in range(35):
        time.sleep(.12)
        if ui.editor(st, pid) != player.state:
            raise gui.StudioError(ui.STALE)
        pos = None if player.indicator.IsEnabled else sample_row(st, st.shot(), x, y, name)
        if pos is None:
            previous = None
            continue
        y = pos
        current = player.frame()
        if previous is not None and current > previous and player.running():
            break
        previous = current
    else:
        raise gui.StudioError("Cannot verify playback of the selected library sample")
    if st.rel(player.indicator) != handle or draft.summarize(draft.load(pid)[1]) != before:
        raise gui.StudioError(ui.STALE)
    return y


def play_sample(st, pid, player, before, origin, point, name, handle):
    """Effects and camera movements share the library sample player."""
    from . import playback

    x, y = point
    returned = False
    st._send(st.hwnd, x, y, hover=.15)
    try:
        y = wait_sample(st, pid, player, before, point, name, handle)
        time.sleep(.45)
        _, sample = st.player()
        sample_frame = player.frame()
        if (player.indicator.IsEnabled or not selected_sample(st.shot(), x, y)
                or sample.convert("L").getextrema()[1] < 5):
            raise gui.StudioError("Check Studio's library preview and render window")
    finally:
        if (ui.editor(st, pid) == player.state and not player.indicator.IsEnabled
                and st.rel(player.indicator) == handle and draft.summarize(draft.load(pid)[1]) == before):
            playback.return_to_timeline(st, pid)
            restore_frame(st, pid, player.state, before, origin, handle)
            returned = True
    if not returned:
        raise gui.StudioError(ui.STALE)
    return sample_frame, sample


def restore_frame(st, pid, state, before, origin, handle):
    """Studio can leave the slider at the sample's last frame despite an unchanged playhead."""
    restored = Player(st, pid)

    def verify():
        restored.check()
        if (restored.state != state or restored.indicator is None or st.rel(restored.indicator) != handle
                or restored.running() or draft.summarize(draft.load(pid)[1]) != before):
            raise gui.StudioError(ui.STALE)

    verify()
    if restored.frame() != origin:
        restored.move(origin)
        verify()
    if restored.frame() != origin:
        raise gui.StudioError("Check the timeline after leaving the library preview")


def change(st, pid, clip_id, action, category=None, preset=None, effect_id=None, download=False, value=None,
           parameter=None, *, values=None, preview=False):
    if action in ("status", "set", "slider", "increase", "decrease", "reset", "reset_parameter"):
        from . import effect_controls

        if category is not None or preset is not None or download:
            raise ValueError("Omit the library options when using the Effects inspector")
        if action == "status" and preview:
            raise ValueError("Use status without preview")
        return effect_controls.change(st, pid, clip_id, action, effect_id, value, parameter,
                                      values=values, preview=preview)
    if values is not None:
        raise ValueError("Use values only for Effects inspector adjustments")
    if preview and download:
        raise ValueError("Omit download when previewing an effect edit")
    if preview and action in ("enable", "disable") and not effect_id:
        raise ValueError("Supply the current effect ID before previewing a switch")
    if preview and action == "apply" and not (category and preset):
        raise ValueError("Supply a category and preset for an application preview")
    if value is not None or parameter is not None:
        raise ValueError("Supply parameter and value only for Effects inspector adjustments")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, active = target(before, action, clip_id, effect_id, category, preset, download)
    protected = protected_nodes(doc, clip_id, action)
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    frame = player.frame()

    def guard():
        player.check()
        boxes, selected = framing.layer_selection(st, player, before)
        if (player.running() or player.frame() != frame or draft.load(pid)[1] != doc or selected != [idx]):
            raise gui.StudioError(ui.STALE)
        return boxes[idx][:2]

    timeline.select_layer(st, player, before, [clip_id])
    guard()
    if action == "apply":
        x, y, items = locate(st, player, before, category, preset, download)
        left, top = guard()
        check(st, player, before)
        _, _, direct = source_page(st, category, items, preset)
        if direct.get(preset) != (x-40, y-40) or not cached(preset):
            raise gui.StudioError(ui.STALE)
        if preview:
            from .effect_controls import configuration

            defaults = configuration(preset)
            if guard() != (left, top):
                raise gui.StudioError(ui.STALE)
            return {"status": "preview", "clip_id": clip_id, "frame": frame, "effect": active,
                    "operation": "replace" if active else "apply", "category": category,
                    "target": {"preset": preset, "enabled": True, "parameters": defaults or None},
                    "edits": 1}
    else:
        ui.inspector(st, pid, "effects")
        point = switch(st, active)
        guard()
        want = action == "enable"
        if preview:
            if switch(st, active) != point:
                raise gui.StudioError(ui.STALE)
            return {"status": "preview", "clip_id": clip_id, "frame": frame, "effect": active,
                    "operation": action, "target": dict(active, enabled=want),
                    "edits": int(active["enabled"] != want)}
        if active["enabled"] == want:
            return {"status": "unchanged", "clip_id": clip_id, "effect": active}
    backup = str(draft.backup(pid))
    position = guard()
    if action == "apply":
        if position != (left, top):
            raise gui.StudioError(ui.STALE)
        ui._drag(st, st.hwnd, (x, y), framing.video_drop(before, position, layers=True))
    else:
        if switch(st, active) != point:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.15)
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        if (verified(before, after, idx, action, preset)
                and (application_verified(doc, saved, clip_id) if action == "apply"
                     else protected_nodes(saved, clip_id, action) == protected)):
            # A replacement can save before its transient notification disappears.
            live = ui.identity(st)
            if live[:2] != player.state[:2] or live[3:5] != player.state[3:5]:
                break
            if live != player.state:
                continue
            player.check()
            if player.running() or player.frame() != frame:
                break
            result = timeline.tracks(after)[0][idx]["effect"]
            return {"status": "verified", "clip_id": clip_id, "effect": result, "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed effect change. Check dji_read_project before retrying. Backup: {backup}")
