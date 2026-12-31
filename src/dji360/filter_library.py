"""Identify the Studio filter grid by category and visible short codes."""
from __future__ import annotations

import re
import time
from copy import deepcopy
from typing import Literal, get_args

from . import draft, effects, filters, framing, gui, labels, studio_ui as ui, timeline
from .playback import Player

Category = Literal["pro", "urban", "nature", "portrait", "retro", "food", "film", "night",
                   "texture", "black_white", "aerial", "lut"]
CATEGORIES = get_args(Category)
# The third Retro tile shows only an ellipsis in Studio. Keep its slot but do not guess the code.
ROWS = {
    "pro": [s+" Pro" for s in "Vista Grace Radiant Retro Cloud Neon Star Moon Master Vivid Beyond Wild Fast Trace Dome".split()],
    "urban": "U01 U02 U03 U04 U05 U06".split(),
    "nature": "S01 S02 S03 S04 S05 AUT01 AUT02 AUT03 AUT04 AUT05 AUT06".split(),
    "portrait": "N01 N02 N03 N04 N05 N06 P06 P07 P08 P09 P10 P11 P12 P13 P01 P02 P04 P05".split(),
    "retro": "W01 W02 - W04 F12 F13 F14 F15 F01 F03 F06 F07 F08 F09 F10 F11".split(),
    "food": "D10 D11 D12 D14 D16 D18 D01 D02 D03 D04 D05 D06 D07 D08".split(),
    "film": "M03 M04 M05 M06 M07".split(),
    "night": "C01 C02 C03 C04".split(),
    "texture": "T17 T18 T19 T20 T13 T14 T15 T16 T07 T08 T09 T10 T11 T12 T01 T02 T03 T04 T05 T06".split(),
    "black_white": "BW01 BW02 BW03".split(),
    "aerial": "A11 A12 A13 A14 A15 A01 A02 A03 A04 A05 A06 A07 A08 A09 A10 GB01 GB02 GB03 GB04 GB05".split(),
    "lut": [],
}


def match(code, text):
    token = labels.key(text).upper()
    if code == "-":
        return False
    if not re.fullmatch("[A-Z]+[0-9]{2}", code):
        return labels.key(code) == labels.key(text)
    # Normalize ambiguous characters only in the two numeric positions.
    prefix = "U" if token[:-2] == "IJ" else token[:-2]
    suffix = token[-2:].translate(str.maketrans("OILSZ", "01152"))
    return prefix+suffix == code


# Verified on the Spanish Windows build. The displayed number is not the asset suffix.
KNOWN_RESOURCES = {"A01": "FT_StyleAir08", "A02": "FT_StyleAir06", "BW01": "FT_StyleStyle"}


def inspector_caption(st, right, resource):
    """Read the same image at several scales. Never identify a custom LUT by a preset name."""
    area = (right+84, 175, right+275, 205)
    image = st.shot()
    readings = []
    matches = {}
    native = bool(re.fullmatch(r"FT_[A-Za-z0-9_]{1,90}", resource))
    for scale in (3, 4, 2, 5, 6):
        words = st.ocr(area, scale, image=image)
        text = "".join(t for t, _ in words)
        if not text:
            continue
        readings.append(text)
        if not native:
            break
        for category, codes in ROWS.items():
            for code in codes:
                if match(code, text):
                    matches.setdefault((category, code), []).append(text)
    fallback = readings[0] if readings else ""
    if len(matches) != 1:
        return fallback, None
    (category, code), = matches
    hits = matches[category, code]
    if (len(hits) < 2 or KNOWN_RESOURCES.get(code, resource) != resource
            or resource in KNOWN_RESOURCES.values() and KNOWN_RESOURCES.get(code) != resource):
        return fallback, None
    return next((t for t in hits if t == code), hits[0]), dict(category=category, preset=code)


def sidebar(st, category):
    target = 110 if category == "lut" else 190+36*CATEGORIES.index(category)
    for scale in (4, 3, 2):
        lines = st.ocr((24, 87, 130, 585), scale)
        hits = [box for text, box in lines if abs(ui.center(box)[1]-target) <= 6
                and gui.matches("filters "+category, text)]
        if len(hits) == 1:
            return ui.center(hits[0])
    raise gui.StudioError("Cannot verify the filter category in the sidebar")


def check(st, player, old):
    player.check()
    if (player.scale != 1 or player.running() or filters.read(player.pid) != old
            or not any(i.get("panel") == "filters" and i.get("selected") and i["box"] == (128, 38, 150, 79)
                       for i, _ in ui.controls(st))):
        raise gui.StudioError("Pause on the unchanged timeline at 100% Windows scaling with Filters open")


def grid(st, image, category, start_y, bottom, only=None):
    items = ROWS[category]
    result = []
    for idx, code in enumerate(items):
        x, y = 141+92*(idx%3), start_y+112*(idx//3)
        if (only and only != code) or code == "-" or y < 82 or y+104 > bottom:
            continue
        for scale, top in ((3, 80), (4, 80), (2, 80), (3, 72), (4, 72)):
            words = st.ocr((x-3, y+top, x+84, y+top+26), scale, image=image)
            if any(match(code, t) for t, _ in words):
                result.append({"preset": code, "center": [x+40, y+40],
                               "badge": effects.icon_status(image, x+66, y+67),
                               "checkmark": effects.checkmark(image, x, y)})
                break
    return result


def scroll_origin(st, image, category, bottom):
    """Measure the first tile from multiple rows, including neighboring categories."""
    # Studio scrolls all categories in one continuous grid. After visiting Aerial,
    # even a highlighted short section can be entirely above the viewport.
    positions = {}
    top = 0
    for name, codes in ROWS.items():
        positions[name] = top
        top += 112*((len(codes)+2)//3)+43
    offsets = []
    for col in range(3):
        x = 141+92*col
        for t, box in st.ocr((x-3, 82, x+84, bottom), 3, image=image):
            if abs(box[0]-x) > 5:
                continue
            hits = [(name, positions[name]+112*(i//3)) for name, codes in ROWS.items()
                    for i in range(col, len(codes), 3) if match(codes[i], t)]
            if len(hits) == 1:
                name, row = hits[0]
                offsets.append((name, row, box[1]-87-row+positions[category]))
    direct = [item for item in offsets if item[0] == category]
    if len({r for _, r, _ in direct}) >= 2:
        offsets = direct
    if len({r for _, r, _ in offsets}) < 2:
        raise gui.StudioError("Cannot confirm the filter scroll position")
    ys = sorted(y for _, _, y in offsets)
    if max(ys)-min(ys) > 6:
        raise gui.StudioError("Conflicting filter grid offsets")
    return ys[len(ys)//2]


def highlighted(image, y):
    rgb = image.crop((32, y-10, 120, y+10)).convert("RGB")
    return sum(r > 160 and g < 95 and b < 130
               for r, g, b in zip(*[band.tobytes() for band in rgb.split()])) >= 8


def scroll_step(top, bottom):
    if top < 82:
        return 2
    if top + 104 > bottom:
        return -2
    return 0


def browse(st, pid, category, preset=None):
    if category not in ROWS or (preset is not None and (preset not in ROWS[category] or preset == "-")):
        raise ValueError("Choose a listed filter in the requested category")
    player = Player(st, pid)
    old = filters.read(pid)
    ui.panel(st, pid, "filters")
    check(st, player, old)
    if category != "lut":
        side = st.ocr((24, 87, 130, 585), 3)
        if len(side) <= 3:
            hits = [b for t, b in side if abs(ui.center(b)[1]-154) <= 5 and t.casefold().startswith(("bibli", "libra"))]
            if len(hits) != 1:
                raise gui.StudioError("Expand the Studio filter library")
            player.check()
            st._send(st.hwnd, *ui.center(hits[0]), hover=.15)
            time.sleep(.85)
    for _ in range(3):
        point = sidebar(st, category)
        check(st, player, old)
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(1.05)
        image = st.shot()
        bottom = min(st.rel(st.by_id("playerOverlay"))[3]+48, image.height)
        if highlighted(image, point[1]):
            break
    else:
        raise gui.StudioError("Cannot confirm the selected filter category")
    visible = []
    if category != "lut":
        row = ROWS[category].index(preset)//3 if preset else 0
        for attempt in range(6):
            if attempt:
                time.sleep(.85)
                image = st.shot()
            # Studio can restore a previous scroll position, even on a fresh page visit.
            try:
                # Even with its heading visible the last category can settle seven
                # pixels higher, enough to misread most of the download arrows.
                start_y = scroll_origin(st, image, category, bottom)
            except gui.StudioError:
                words = st.ocr((133, 82, 285, 123), 3, image=image)
                if not any(gui.matches("filters "+category, t) for t, _ in words):
                    continue
                start_y = 123
            delta = scroll_step(start_y+112*row, bottom)
            if delta:
                if attempt < 5:
                    check(st, player, old)
                    st.wheel(250, min(450, bottom-80), delta)
                continue
            visible = grid(st, image, category, start_y, bottom)
            if visible and (preset is None or any(a["preset"] == preset for a in visible)):
                break
        else:
            raise gui.StudioError("Cannot verify the requested filter caption")
    check(st, player, old)
    return {"category": category, "presets": [c for c in ROWS[category] if c != "-"],
            "visible": visible}, image.crop((8, 80, 434, bottom))


def target(before, clip_id, filter_id):
    idx = framing.video_index(before, clip_id, layers=True)
    active = timeline.tracks(before)[0][idx].get("filter")
    if active:
        if not active["linked"] or not active["enabled"] or not filter_id or active["id"] != filter_id:
            raise ValueError("Confirm the exact enabled filter ID before replacement")
    elif filter_id is not None:
        raise ValueError("No current filter to replace")
    return idx, active


def verified(before, after, idx, resources):
    expected = deepcopy(before)
    rows = timeline.tracks(after)
    if not rows or len(rows[0]) <= idx:
        return False
    active = rows[0][idx].get("filter")
    clip = timeline.tracks(expected)[0][idx]
    if (not active or not active["linked"] or not active["enabled"] or not active["id"]
            or active["resource"] not in resources or not 0 <= active["strength"] <= 100
            or active["resource"] == clip.get("filter", {}).get("resource")):
        return False
    clip["filter"] = active
    return expected == after


def cache():
    directory = draft.DJI_ROOT / "filter"
    if not directory.is_dir():
        return set()
    return {f.parent.name for f in directory.glob("FT_*/config.json")
            if re.fullmatch("FT_[A-Za-z0-9_]{1,90}", f.parent.name)
            and f.is_file() and f.resolve() == f.absolute()}


def tile(st, category, preset, point):
    x, y = point
    image = st.shot()
    start = y-40-112*(ROWS[category].index(preset)//3)
    bottom = min(st.rel(st.by_id("playerOverlay"))[3]+48, image.height)
    items = grid(st, image, category, start, bottom, only=preset)
    if len(items) != 1 or items[0]["center"] != [x, y]:
        raise gui.StudioError("Filter tile moved. Inspect the library again.")
    return items[0]["badge"]


def locate(st, player, before, category, preset, download):
    report, _ = browse(st, player.pid, category, preset)
    hits = [item for item in report["visible"] if item["preset"] == preset]
    if len(hits) != 1:
        raise gui.StudioError("Confirm a unique filter tile")
    item = hits[0]
    point = tuple(item["center"])
    assets = cache()
    if item["badge"] == "download":
        if not download:
            raise ValueError("This filter requires a Studio download. Use download=true with permission.")
        check(st, player, before)
        if tile(st, category, preset, point) != "download" or cache() != assets:
            raise gui.StudioError(ui.STALE)
        check(st, player, before)
        st._send(st.hwnd, point[0]+26, point[1]+27, hover=.15)
        for _ in range(25):
            time.sleep(1)
            player.check()
            added = cache()-assets
            if added and tile(st, category, preset, point) != "download":
                if len(added) != 1:
                    raise gui.StudioError("Cannot identify a unique new filter in the cache")
                return point, added
        raise gui.StudioError("Cannot confirm Studio finished downloading the filter")
    if item["badge"] != "no_badge" or not assets:
        raise gui.StudioError("Cannot confirm this filter is available locally")
    return point, assets


def download_filter(st, pid, category, preset):
    """Press one download arrow without previewing or applying the filter."""
    if not preset or preset == "-" or preset not in ROWS.get(category, []):
        raise ValueError("Choose one filter preset and its category to download")
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    before = filters.read(pid)
    origin = player.frame()
    assets = cache()
    point, resources = locate(st, player, before, category, preset, True)
    check(st, player, before)
    if tile(st, category, preset, point) != "no_badge":
        raise gui.StudioError("Cannot verify that Studio cleared the filter download icon")
    installed = cache()
    added = installed-assets
    if (not assets <= installed or len(added) > 1 or resources != (added or assets)
            or player.frame() != origin):
        raise gui.StudioError("Check the installed filter and timeline before retrying")
    check(st, player, before)
    bottom = st.rel(st.by_id("playerOverlay"))[3]+48
    report = {"category": category, "preset": preset, "timeline_frame": origin,
              "status": "verified" if added else "unchanged"}
    # A preset's on-screen number does not identify its Studio resource.
    if added:
        report["resource"], = added
    return report, st.shot().crop((8, 80, 434, bottom))


def render_delta(reference, frame):
    """Measure 8-bit RGB differences on two captures with matching geometry."""
    from PIL import ImageChops, ImageStat

    delta = ImageStat.Stat(ImageChops.difference(reference, frame))
    return max(upper for _, upper in delta.extrema), max(delta.mean)


def same_render(peak, mean):
    # Studio can round some channels differently when redrawing a paused OSV.
    return peak <= 2 and mean <= .01


def preview(st, pid, category, preset):
    """Preview a filter on the current frame and verify that Studio restores the pixels."""
    if not preset or preset == "-" or preset not in ROWS.get(category, []):
        raise ValueError("Choose one installed filter in the requested category")
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    before = filters.read(pid)
    origin = player.frame()
    point, resources = locate(st, player, before, category, preset, False)
    check(st, player, before)
    if tile(st, category, preset, point) != "no_badge" or not resources.issubset(cache()):
        raise gui.StudioError(ui.STALE)
    report, image = preview_tile(st, player, before, origin, point)
    return dict(report, category=category, preset=preset), image


def redraw(st, player, before, origin):
    """Clear a retained color preview with a one-frame round trip on the paused player."""
    check(st, player, before)
    if player.frame() != origin or player.edges[-1] < 2:
        raise gui.StudioError(ui.STALE)
    neighbor = origin-1 if origin else 1
    player.move(neighbor)
    check(st, player, before)
    if player.frame() != neighbor:
        raise gui.StudioError(ui.STALE)
    player.move(origin)
    time.sleep(.5)
    check(st, player, before)
    if player.frame() != origin:
        raise gui.StudioError(ui.STALE)


def preview_tile(st, player, before, origin, point, *, neutral=False):
    pid = player.pid

    def guard():
        check(st, player, before)
        if player.frame() != origin:
            raise gui.StudioError(ui.STALE)

    guard()
    if effects.selected_sample(st.shot(), *point):
        raise gui.StudioError(ui.STALE)
    box, original = st.player()
    if original.convert("L").getextrema()[1] < 5:
        raise gui.StudioError("Choose a visible frame to compare the filter")
    guard()
    sample = None
    redrawn = False
    st._send(st.hwnd, *point, hover=.15)
    try:
        for _ in range(12):
            time.sleep(.15)
            guard()
            if not effects.selected_sample(st.shot(), *point):
                continue
            current, image = st.player()
            if current != box or image.size != original.size:
                raise gui.StudioError(ui.STALE)
            if image.convert("L").getextrema()[1] < 5:
                continue
            peak, mean = render_delta(original, image)
            if (neutral and same_render(peak, mean)) or (not neutral and mean > .1):
                sample = image
                break
        else:
            raise gui.StudioError("Cannot verify a visible filter preview")
    finally:
        # Clicking the category can hide the outline while leaving the color
        # preview active when the grid scrolls. Leave the entire panel instead.
        guard()
        ui.panel(st, pid, "media")
        player.check()
        if player.frame() != origin or player.running() or filters.read(pid) != before:
            raise gui.StudioError(ui.STALE)
        ui.panel(st, pid, "filters")
        for attempt in range(12):
            time.sleep(.15)
            guard()
            current, restored = st.player()
            if current != box or restored.size != original.size:
                raise gui.StudioError(ui.STALE)
            peak, mean = render_delta(original, restored)
            if effects.selected_sample(st.shot(), *point):
                continue
            if same_render(peak, mean):
                break
            # A newly imported LUT can persist after the selection has cleared.
            # Only retry when the rendered pixels still match the captured preview.
            if (attempt == 2 and sample is not None and not neutral and mean > .1
                    and same_render(*render_delta(sample, restored))):
                redraw(st, player, before, origin)
                redrawn = True
        else:
            raise gui.StudioError(f"Check the player after leaving the filter preview "
                                  f"(maximum channel delta {peak}, largest channel mean {mean:.6f})")
    return {"timeline_frame": origin, "status": "verified", "restored": True, "exact_pixels": peak == 0,
            "redrawn": redrawn, "max_channel_delta": peak, "max_mean_channel_delta": round(mean, 6)}, sample


def apply(st, pid, clip_id, category, preset, filter_id=None, download=False, *, preview=False):
    if preview and download:
        raise ValueError("Omit download when previewing a filter edit")
    if not preset or preset == "-" or preset not in ROWS.get(category, []):
        raise ValueError("Choose a listed filter code from this category")
    doc = draft.load(pid)[1]
    before = draft.summarize(doc)
    idx, active = target(before, clip_id, filter_id)
    player = Player(st, pid)
    frame = player.frame()

    def plan(operation, edits):
        filters.guard(st, player, before, idx)
        if player.frame() != frame or draft.load(pid)[1] != doc:
            raise gui.StudioError(ui.STALE)
        return {"status": "preview", "clip_id": clip_id, "frame": frame, "filter": active,
                "operation": operation, "category": category, "preset": preset, "edits": edits}

    if active:
        current = filters.change(st, pid, clip_id, filter_id=filter_id)
        if current["filter"] != active:
            raise gui.StudioError(ui.STALE)
        if current["library_preset"] == {"category": category, "preset": preset}:
            if preview:
                return plan("unchanged", 0)
            return dict(current, status="unchanged", preset=preset, category=category)
    else:
        timeline.select_layer(st, player, before, [clip_id])
    filters.guard(st, player, before, idx)
    point, resources = locate(st, player, before, category, preset, download)
    if preset in KNOWN_RESOURCES:
        resources = resources.intersection({KNOWN_RESOURCES[preset]})
        if not resources or active and active["resource"] in resources:
            raise gui.StudioError("Cannot confirm the filter resource and caption. Inspect the shot first.")
    check(st, player, before)
    if tile(st, category, preset, point) != "no_badge" or not resources.issubset(cache()):
        raise gui.StudioError(ui.STALE)
    if preview:
        effects.protected_nodes(doc, clip_id, "apply", style=True)
        return plan("replace" if active else "apply", 1)
    backup = str(draft.backup(pid))
    if (player.frame() != frame or draft.load(pid)[1] != doc
            or tile(st, category, preset, point) != "no_badge" or not resources.issubset(cache())):
        raise gui.StudioError(ui.STALE)
    current = drag(st, player, before, idx, point, resources, backup)
    if current["library_preset"] != {"category": category, "preset": preset}:
        raise gui.StudioError(f"Check the saved filter caption before retrying. Backup: {backup}")
    return dict(current, preset=preset, category=category, backup=backup)


def drag(st, player, before, idx, point, resources, backup):
    pid = player.pid
    clip_id = timeline.tracks(before)[0][idx]["clip_id"]
    frame = player.frame()
    doc = draft.load(pid)[1]
    effects.protected_nodes(doc, clip_id, "apply", style=True)
    filters.guard(st, player, before, idx)
    boxes, selected = framing.layer_selection(st, player, before)
    if (selected != [idx] or player.frame() != frame or draft.load(pid)[1] != doc
            or draft.summarize(doc) != before):
        raise gui.StudioError(ui.STALE)
    ui._drag(st, st.hwnd, point, framing.video_drop(before, boxes[idx][:2], layers=True))
    error = f"Unconfirmed filter. Check the saved clip before retrying. Backup: {backup}"
    deadline = time.monotonic()+20
    while time.monotonic() < deadline:
        time.sleep(.5)
        saved = draft.load(pid)[1]
        after = draft.summarize(saved)
        if after == before:
            continue
        if (not verified(before, after, idx, resources) or player.frame() != frame
                or not effects.application_verified(doc, saved, clip_id, style=True)):
            break
        live = ui.identity(st)
        if live[:2] != player.state[:2] or live[3:5] != player.state[3:5]:
            break
        if live != player.state:
            continue
        try:
            current = filters.change(st, pid, clip_id)
        except (ValueError, gui.StudioError) as exc:
            raise gui.StudioError(error) from exc
        if filters.read(pid) == after and current["filter"] == timeline.tracks(after)[0][idx]["filter"]:
            return current
        break
    raise gui.StudioError(error)
