"""DJI Studio's default text tile and selected title inspector."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal, get_args

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player

Action = Literal["add", "edit", "preset", "remove"]
Preset = Literal["none", "white_black", "black_white", "yellow_black", "pink", "blue", "green",
                 "red_white", "white_blue", "brown", "purple"]
COLORS = (((255, 255, 255), (0, 0, 0)), ((255, 255, 255), (0, 0, 0)),
          ((0, 0, 0), (255, 255, 255)), ((255, 216, 0), (0, 0, 0)),
          ((249, 204, 232), (253, 76, 135)), ((204, 227, 249), (76, 165, 253)),
          ((195, 207, 71), (70, 92, 55)), ((255, 59, 48), (255, 255, 255)),
          ((255, 255, 255), (29, 62, 156)), ((255, 213, 158), (107, 62, 38)),
          ((255, 255, 255), (176, 38, 255)))


def read(pid):
    return draft.summarize(draft.load(pid)[1])


def items(summary):
    tracks = timeline.layer_rows(summary, 3)
    if (len(tracks) < 2 or tracks[0]["type"] != 1
            or any(t["type"] != 3 or not t["clips"] for t in tracks[1:])):
        raise gui.StudioError("Use one video track with fully visible native titles above it")
    clips = [c for t in tracks[1:] for c in t["clips"]]
    ids = [c.get("clip_id") for c in tracks[0]["clips"]+clips]
    if not all(ids) or len(set(ids)) != len(ids) or any(c["type"] != "TextClip" for c in clips):
        raise gui.StudioError("Cannot identify unique title clips")
    return clips


def title(summary, cid=None):
    found = [c for c in items(summary) if cid is None or c["clip_id"] == cid]
    if len(found) != 1:
        raise gui.StudioError("Confirm one exact native title ID")
    return found[0]


def validate(action, clip_id, text, preset):
    if action not in get_args(Action) or not clip_id:
        raise ValueError("Confirm the video or title clip ID")
    if (action == "preset") != (preset is not None) or preset is not None and preset not in get_args(Preset):
        raise ValueError("Use a known preset only with the preset action")
    if action in ("add", "edit"):
        if (not text or not text.strip() or len(text) > 200 or any(ord(c) > 65535 for c in text)
                or not text.replace("\n", " ").isprintable()):
            raise ValueError("Provide 1 to 200 printable characters. Line breaks are allowed")
    elif text is not None:
        raise ValueError("Use text only to add or edit a title")


def insertion(before, clip_id, fps, frame, layer):
    tracks = timeline.layer_rows(before, 3)
    if not tracks or tracks[0]["type"] != 1:
        raise gui.StudioError("Use one video track with optional titles above it")
    if len(tracks) > 1:
        items(before)
    clips = tracks[0]["clips"]
    indices = [i for i, c in enumerate(clips) if c["clip_id"] == clip_id]
    if len(indices) != 1 or clips[0]["timeline"][0] != 0:
        raise ValueError("Confirm the video clip on a timeline starting at zero")
    idx = indices[0]
    start, end = timeline.ranges([clips[idx]], fps)[0]
    if frame is None:
        frame = start
    if type(frame) is not int or not start <= frame < end:
        raise ValueError("Choose a frame inside the specified video clip")
    if frame+round(3*fps) > round(clips[-1]["timeline"][1]*fps):
        raise ValueError("Leave at least three seconds of video from the title start")
    if layer is not None and (type(layer) is not int or not 1 <= layer <= len(tracks)):
        raise ValueError("Use an existing title layer or the next layer above it")
    for row in range(1, len(tracks)+1):
        if layer is not None and layer != row:
            continue
        if row == len(tracks) or all(b <= frame or frame+round(3*fps) <= a
                                     for a, b in timeline.ranges(tracks[row]["clips"], fps)):
            return idx, frame, row
    raise ValueError("The chosen title layer is occupied during that interval")


def inserted(before, after, start, layer):
    seen = {c["clip_id"] for t in before["tracks"] for c in t["clips"]}
    try:
        extra = [c for c in items(after) if c["clip_id"] not in seen]
    except gui.StudioError:
        return None
    rows = timeline.layer_rows(after, 3)
    if len(extra) != 1 or not 1 <= layer < len(rows) or extra[0] not in rows[layer]["clips"]:
        return None
    item = extra[0]
    cid = item["clip_id"]
    if (item["timeline"] != [start, round(start+3, 3)] or not gui.matches("default text", item.get("text", ""))
            or not item.get("text_style") or without(after, cid) != before):
        return None
    return cid


def added(before, after, start):
    return inserted(before, after, start, 1) is not None


def rgb(values):
    return tuple(round(v*255) for v in values)


def styled(before, after, preset, cid=None):
    a, b = deepcopy(before), deepcopy(after)
    old, new = title(a, cid)["text_style"], title(b, cid)["text_style"]
    color, stroke = COLORS[get_args(Preset).index(preset)]
    if (rgb(new.get("color", [])) != color or rgb(new.get("stroke_color", [])) != (*stroke, 255 if preset != "none" else 0)
            or new.get("stroke_width", 0) != (64 if preset != "none" else 0)):
        return False
    for style in (old, new):
        for key in ("color", "stroke_color", "stroke_width"):
            style.pop(key, None)
    return a == b


def check(player, before):
    player.check()
    if player.running() or read(player.pid) != before:
        raise gui.StudioError(ui.STALE)


def wait(player, before, accept, backup):
    for _ in range(40):
        time.sleep(.5)
        try:
            after = read(player.pid)
        except (ValueError, OSError):
            continue
        if after == before:
            continue
        if accept(after):
            player.check()
            return after
        break
    raise gui.StudioError(f"Unconfirmed title edit. Inspect the text and timeline before retrying. Backup: {backup}")


def field(st, item):
    fields = [(i, c) for i, c in ui.controls(st) if i.get("id") == "textContentArea"
              and i["role"] == "Edit" and i["enabled"] and i.get("value") == item["text"]]
    if len(fields) != 1 or fields[0][1].IsPassword or fields[0][1].GetValuePattern().IsReadOnly:
        raise gui.StudioError("Select the title and scroll its inspector to the top")
    i, c = fields[0]
    x, y, r, b = i["box"]
    if (y, r-x, b-y) != (96, 256, 61) or x != st.rel(st.by_id("playerOverlay"))[2]+21:
        raise gui.StudioError("Unexpected text inspector layout")
    return c, x, y


def top_field(st, player, before, cid=None):
    """Bring the selected title back into view without scrolling another inspector."""
    item = title(before, cid)
    try:
        return field(st, item)
    except gui.StudioError:
        right = st.rel(st.by_id("playerOverlay"))[2]
        anchors = [i for i, _ in ui.controls(st) if i.get("id") == "strokeCheckBox"
                   and i["role"] == "CheckBox" and i["box"][0] == right+21]
        if len(anchors) != 1:
            raise
    from .image_controls import scroll_image

    check(player, before)
    scroll_image(st, player, bottom=False)
    check(player, before)
    return field(st, item)


def selected_field(st, player, before, cid):
    """For duplicate captions the inspector alone cannot identify the selected clip."""
    if len(items(before)) > 1 or any(t["type"] == 2 for t in before["tracks"]):
        from . import title_range

        title_range.select(st, player, before, [cid])
        return field(st, title(before, cid))
    return top_field(st, player, before, cid)


def without(summary, cid):
    """Remove just this clip and compact an emptied text track."""
    expected = deepcopy(summary)
    item = title(expected, cid)
    tracks = expected["tracks"]
    for index, track in enumerate(tracks[1:], 1):
        if item in track["clips"]:
            track["clips"].remove(item)
            if not track["clips"]:
                tracks.pop(index)
                for pos, row in enumerate(tracks[index:], index):
                    if "track" in row:
                        row["track"] = pos
            return expected


def lower_origin(st, item):
    """Recover the scrolled title origin using two independent accessible controls."""
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    x = right+21
    controls = [i for i, _ in ui.controls(st)]
    stroke = [i for i in controls if i.get("id") == "strokeCheckBox" and i["role"] == "CheckBox"
              and i["enabled"] and i["box"][0] == x and i.get("checked") == format_value(item, "stroke")]
    if len(stroke) != 1:
        raise gui.StudioError("Cannot verify the title stroke switch")
    y = ui.center(stroke[0]["box"])[1]-524
    sliders = [i for i in controls if i["role"] == "Slider" and i["enabled"]
               and i["box"] == (x+67, y+705, x+184, y+729)]
    if (len(sliders) != 1 or sliders[0].get("value") != format_value(item, "scale")
            or y+510 < top or y+729 >= bottom+58):
        raise gui.StudioError("Expand the title inspector to show stroke and scale")
    return x, y


def visible_row(st, y):
    _, top, _, end = st.rel(st.by_id("playerOverlay"))
    if not top+14 <= y < end+58-14:
        raise gui.StudioError("Expand the title inspector to show the entire control")


def format_origin(st, player, before, x, y, dy, cid=None):
    from .image_controls import scroll_image

    # Qt exposes sliders even when they are clipped behind the timeline.
    if y+dy+14 >= st.rel(st.by_id("playerOverlay"))[3]+58:
        check(player, before)
        scroll_image(st, player, bottom=True)
        check(player, before)
        x, y = lower_origin(st, title(before, cid))
    visible_row(st, y+dy)
    return x, y


def add(st, player, before, clip_id, backup, frame, layer):
    from . import title_range

    idx, target, row = insertion(before, clip_id, player.fps, frame, layer)
    clips = before["tracks"][0]["clips"]
    direct = len(before["tracks"]) == 1 and frame is None
    if not direct and before["markers"]:
        raise ValueError("Use a timeline without markers for frame placement")
    ui.panel(st, player.pid, "text")
    if not direct:
        player.move(target)
    lines = st.ocr((131, 88, 232, 218), 3)
    caption = "".join(t for t, r in sorted(lines, key=lambda a: a[1][1]) if 124 <= r[1] < 204)
    if (not gui.matches("default text", caption) or not any(gui.matches("basic transitions", t) for t, r in lines)
            or not any(i.get("panel") == "text" and i.get("selected") for i, _ in ui.controls(st))):
        raise gui.StudioError("Expected the Basic default text tile")
    boxes, _ = framing.selection(st, clips, player.scale)
    x, y = boxes[idx][:2]
    if boxes[0][0] != 106 or y < 180:
        raise gui.StudioError("Fit the entire track and scroll to the start")
    start = clips[idx]["timeline"][0] if direct else round(target/player.fps, 3)

    def place(point):
        check(player, before)
        ui._drag(st, st.hwnd, (181, 163), point)
        return wait(player, before, lambda data: inserted(before, data, start, row), backup)

    if direct:
        after = place((x-21, y-25))
    else:
        switches = timeline.switches(st, 1)[1]
        try:
            if not switches["snapping"]:
                timeline.options(st, player.pid, "snapping", True)
            if len(timeline.layer_rows(before, 3)) > 1:
                _, cursor, _, _, current, _ = title_range.locate(st, player, before)
                if current != boxes:
                    raise gui.StudioError(ui.STALE)
            else:
                cursor = title_range.indicator(st, y, 1)
                if cursor-84 < target-1:
                    raise gui.StudioError("Zoom to at least one pixel per frame")
            cy = y-25-32*(row-1)
            if (title_range.indicator(st, y, row) != cursor or player.frame() != target
                    or timeline.switches(st, 1)[1] != dict(switches, snapping=True)):
                raise gui.StudioError(ui.STALE)
            after = place((cursor+1, cy))
        finally:
            if not switches["snapping"]:
                player.check()
                if timeline.switches(st, 1)[1] == dict(switches, snapping=True):
                    timeline.options(st, player.pid, "snapping", False)
        if timeline.switches(st, 1)[1] != switches or player.frame() != target:
            raise gui.StudioError(f"Check the title, timeline options and frame. Backup: {backup}")
    cid = inserted(before, after, start, row)
    if not direct and title_range.select(st, player, after, None)["clip_ids"] != [cid]:
        raise gui.StudioError(f"Check the newly inserted title. Backup: {backup}")
    return after, cid


def edit(st, player, before, text, backup, cid):
    item = title(before, cid)
    control, x, y = field(st, item)
    check(player, before)
    st.click(x+78, y+14)
    time.sleep(.4)
    check(player, before)
    pattern = control.GetValuePattern()
    if not control.HasKeyboardFocus or pattern.Value != item["text"]:
        raise gui.StudioError("Cannot verify the focused title field")
    expected = deepcopy(before)
    title(expected, cid)["text"] = text
    pattern.SetValue(text)
    return wait(player, before, lambda after: expected == after, backup)


def marked(image, x, y, idx):
    r, g, b = image.getpixel((x+1+44*(idx % 6), y+148+44*(idx // 6)))
    return r > 165 and g < 95 and b < 125


def style(st, player, before, preset, backup, cid):
    item = title(before, cid)
    idx = get_args(Preset).index(preset)
    for _ in range(3):
        _, x, y = field(st, item)
        if marked(st.shot(), x, y, idx):
            break
        check(player, before)
        st._send(st.hwnd, x+18+44*(idx % 6), y+148+44*(idx // 6), hover=.1)
        time.sleep(.85)
        if marked(st.shot(), x, y, idx):
            break
    if not marked(st.shot(), x, y, idx):
        raise gui.StudioError(f"Unconfirmed style selection. Inspect the title. Backup: {backup}")
    if styled(before, before, preset, cid) and read(player.pid) == before:
        return before
    return wait(player, before, lambda after: styled(before, after, preset, cid), backup)


def remove(st, player, before, backup, cid):
    # The Delete key must reach the selected text clip alone, never an editor field or video shot.
    item = title(before, cid)
    field(st, item)
    if not gui._user32.PostMessageW(st.hwnd, 7, 0, 0):
        raise gui.StudioError("Cannot focus the Studio timeline")
    time.sleep(.45)
    control, _, _ = field(st, item)
    boxes, active = framing.selection(st, before["tracks"][0]["clips"], player.scale)
    anchors = [b for b, c in zip(boxes, before["tracks"][0]["clips"])
               if c["timeline"][0] == item["timeline"][0]]
    if active or len(anchors) > 1 or control.HasKeyboardFocus:
        raise gui.StudioError("Select only the title on a fully visible timeline")
    if anchors and len(before["tracks"]) == 2:
        x, y = anchors[0][:2]
    else:
        from . import title_range

        bounds, _, _, ids, _, _ = title_range.locate(st, player, before)
        if ids != [item["clip_id"]]:
            raise gui.StudioError("Select only the title before removal")
        x, y = bounds[cid][0]+22, bounds[cid][2][1]+25
    if not title_outline(st.shot(), x, y):
        raise gui.StudioError("Cannot verify the selected text clip outline")
    expected = without(before, cid)
    check(player, before)
    if control.HasKeyboardFocus or st.overlay():
        raise gui.StudioError(ui.STALE)
    for msg, param in ((256, 0x1530001), (257, 0xC1530001)):
        if not gui._user32.PostMessageW(st.hwnd, msg, 46, param):
            raise gui.StudioError(f"Unconfirmed title removal. Inspect the timeline. Backup: {backup}")
        time.sleep(.12)
    return wait(player, before, lambda after: expected == after, backup)


def title_outline(image, x, y):
    gray = image.convert("L")
    for row in (y-35, y-17):
        if not any(sum(gray.getpixel((u, v)) > 210 for u in range(x-10, x+10)) >= 15
                   for v in range(row-1, row+2)):
            return False
    r, g, b = image.getpixel((x-17, y-31))
    return r < 65 and g > 100 and b > 90


def change(st, pid, action, clip_id, text=None, preset=None, frame=None, layer=None):
    if action != "add" and (frame is not None or layer is not None):
        raise ValueError("Use frame and layer only when adding a title")
    validate(action, clip_id, text, preset)
    player = Player(st, pid)
    if player.running() or player.scale != 1:
        raise gui.StudioError("Pause and use 100% Windows scaling")
    before = read(pid)
    if action != "add":
        item = title(before, clip_id)
        if item["clip_id"] != clip_id:
            raise ValueError("Confirm the exact title clip ID")
        selected_field(st, player, before, clip_id)
        if action == "edit" and item["text"] == text:
            return {"status": "unchanged", "title": item}
    backup = str(draft.backup(pid))
    if action in ("add", "edit"):
        current = before
        if action == "add":
            current, clip_id = add(st, player, before, clip_id, backup, frame, layer)
        if title(current, clip_id)["text"] == text:
            after = current
        else:
            after = edit(st, player, current, text, backup, clip_id)
    elif action == "preset":
        after = style(st, player, before, preset, backup, clip_id)
    else:
        after = remove(st, player, before, backup, clip_id)
    return {"status": "unchanged" if before == after else "verified", "backup": backup,
            "title": title(after, clip_id) if action != "remove" else None}


Format = Literal["bold", "italic", "left", "center", "right", "stroke", "font_size",
                 "opacity", "stroke_width", "stroke_opacity", "scale", "x", "y", "rotate", "reset_transform",
                 "align_left", "center_x", "align_right", "align_top", "center_y", "align_bottom", "color", "stroke_color"]
ALIGN = ("left", "center", "right")
POINTS = {"bold": (79, 359), "italic": (115, 359), "stroke": (7, 524),
          "left": (83, 435), "center": (115, 435), "right": (147, 435)}
NUMBERS = {"font_size": (323, 10, 200), "opacity": (471, 1, 100),
           "stroke_width": (596, 1, 64), "stroke_opacity": (632, 1, 100), "scale": (717, 50, 200)}


def lit(image, x, y):
    rgb_image = image.crop((x-8, y-8, x+8, y+8)).convert("RGB")
    pixels = rgb_image.load()
    return sum(r > 160 and g < 100 and b < 140 for x in range(16) for y in range(16)
               for r, g, b in [pixels[x, y]]) >= 15


def arguments(setting, enabled, value, rgb_values=None):
    if setting in ("color", "stroke_color"):
        if (not isinstance(rgb_values, (list, tuple)) or len(rgb_values) != 3
                or any(type(v) is not int or not 0 <= v <= 255 for v in rgb_values)):
            raise ValueError("Provide rgb as three integers from 0 to 255")
    elif rgb_values is not None:
        raise ValueError("Use rgb only for color or stroke_color")
    if setting not in get_args(Format):
        raise ValueError("Choose a text formatting control")
    if (setting in ("bold", "italic", "stroke")) != (enabled is not None):
        raise ValueError("Only bold, italic and stroke take an enabled state")
    if setting in ("x", "y", "rotate"):
        from .image_controls import LIMITS
        lo, hi = LIMITS[setting]
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"Use an integer from {lo} to {hi} for {setting}")
    elif setting in NUMBERS:
        _, lo, hi = NUMBERS[setting]
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"Use an integer from {lo} to {hi} for {setting}")
    elif value is not None:
        raise ValueError("This formatting control does not take a number")


def format_value(item, setting):
    style = item["text_style"]
    if setting in ALIGN:
        return style.get("align", 0) == ALIGN.index(setting)
    if setting == "scale":
        return item["transform"]["scale_x"]
    if setting == "opacity":
        return round(100*style.get("alpha", 0))
    if setting == "stroke_width":
        return style.get("stroke_width", 0)/2
    if setting in ("stroke", "stroke_opacity"):
        alpha = style["stroke_color"][3]
        return alpha > 0 if setting == "stroke" else round(alpha*100)
    return style.get(setting, False)


def formatted(before, after, setting, want, cid=None):
    old, new = deepcopy(before), deepcopy(after)
    a, b = title(old, cid), title(new, cid)
    if format_value(b, setting) != want:
        return False
    if setting == "scale":
        if b["transform"]["scale_y"] != want:
            return False
        for item in (a, b):
            for key in ("scale_x", "scale_y"):
                item["transform"].pop(key)
    elif setting in ("stroke_opacity", "stroke"):
        for item in (a, b):
            item["text_style"]["stroke_color"] = item["text_style"]["stroke_color"][:3]
    else:
        key = "align" if setting in ALIGN else "alpha" if setting == "opacity" else setting
        for item in (a, b):
            item["text_style"].pop(key, None)
    return old == new


def press(st, player, before, setting, want, origin, cid):
    item = title(before, cid)
    dx, dy = POINTS[setting]
    for _ in range(3):
        x, y = origin
        current = field(st, item)[1:] if y == 96 else lower_origin(st, item)
        if current != origin:
            raise gui.StudioError(ui.STALE)
        visible_row(st, y+dy)
        image = st.shot()
        if lit(image, x+dx, y+dy) == want:
            return
        if setting in ALIGN:
            visible = [key for key in ALIGN if lit(image, x+POINTS[key][0], y+POINTS[key][1])]
            if visible != [ALIGN[item["text_style"].get("align", 0)]]:
                raise gui.StudioError("Unexpected alignment selection")
        check(player, before)
        st._send(st.hwnd, x+dx, y+dy, hover=.15)
        time.sleep(.8)
        if lit(st.shot(), x+dx, y+dy) == want:
            return
    raise gui.StudioError("Inspect the title formatting controls before retrying")


def format_title(st, pid, clip_id, setting, enabled=None, value=None, rgb_values=None):
    from .image_controls import enter_number

    arguments(setting, enabled, value, rgb_values)
    player = Player(st, pid)
    before = read(pid)
    item = title(before, clip_id)
    if player.scale != 1 or player.running() or not clip_id or item["clip_id"] != clip_id:
        raise gui.StudioError("Pause and select the requested title at 100% Windows scaling")
    _, x, y = selected_field(st, player, before, clip_id)
    from . import title_position

    if setting in title_position.POINTS:
        return title_position.change(st, player, before, setting, value, clip_id)
    if not any(gui.matches("text settings", t) for t, _ in st.ocr((x-9, y+221, x+269, y+301), 3)):
        raise gui.StudioError("Cannot verify the title formatting section")
    if setting in ("color", "stroke_color"):
        from . import title_color
        return title_color.change(st, player, before, x, y, setting, tuple(rgb_values), clip_id)
    if setting in ("stroke_width", "stroke_opacity") and not format_value(item, "stroke"):
        raise ValueError("Enable the stroke before adjusting it")
    if setting == "scale" and not item["transform"]["proportional"]:
        raise ValueError("Use a proportional title scale")
    want = True if setting in ALIGN else value if setting in NUMBERS else enabled
    previous = format_value(item, setting)
    dy = NUMBERS[setting][0] if setting in NUMBERS else POINTS[setting][1]
    x, y = format_origin(st, player, before, x, y, dy, clip_id)
    if setting in NUMBERS:
        sy = y+NUMBERS[setting][0]
        sliders = [i for i, _ in ui.controls(st) if i["role"] == "Slider" and i["enabled"]
                   and i["box"] == (x+67, sy-12, x+184, sy+12)]
        if len(sliders) != 1 or sliders[0].get("value") != previous:
            raise gui.StudioError("Title slider and saved value disagree")
    else:
        dx, dy = POINTS[setting]
        if lit(st.shot(), x+dx, y+dy) != previous:
            raise gui.StudioError("Title button and saved value disagree")
    if previous == want:
        return {"status": "unchanged", "title": item}
    backup = str(draft.backup(pid))
    check(player, before)
    if setting in NUMBERS:
        if (field(st, item)[1:] if y == 96 else lower_origin(st, item)) != (x, y):
            raise gui.StudioError(ui.STALE)
        visible_row(st, sy)
        enter_number(st, pid, (x+220, sy), value, 1)
    else:
        press(st, player, before, setting, want, (x, y), clip_id)
    after = wait(player, before, lambda data: formatted(before, data, setting, want, clip_id), backup)
    return {"status": "verified", "title": title(after, clip_id), "backup": backup}
