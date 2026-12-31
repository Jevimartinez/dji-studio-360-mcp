"""Open native inspectors directly from the selected shot's timeline badges."""
from __future__ import annotations

import time

from . import draft, effects, framing, gui, labels, perspective_badge, studio_ui as ui, timeline
from .playback import Player


# Timeline labels use the complete names. The preset tiles in the inspector can truncate them.
CURVES = {
    "custom": ("Custom", "Personalizado"),
    "montage": ("Montage", "Montaje"),
    "hero_moment": ("Hero moment", "Momento heroico"),
    "bullet_time": ("Bullet time", "Tiempo bala"),
    "jump": ("Jump", "Saltar"),
    "fast_in": ("Fast in", "Entrada rápida"),
    "fast_out": ("Fast out", "Salida rápida"),
}


def variable_preset(clip):
    from .speed_graph import preset_for

    if clip.get("speed_type") == 3:
        return preset_for(clip, "status", None)
    return None


def check_graph(st, preset):
    """Read the active tile independently of the preset stored in the draft."""
    from .speed_graph import graph, highlighted_preset

    image = st.shot()
    left, _, right, top = ui._header(st)
    area = (left, top, right, top+round(580*st.s))
    graph(st, 1)
    return highlighted_preset(image, st.ocr(area, 3, image=image), preset, st.s)


def captions(clip):
    result = {}
    if clip["type"] == "PanoramaVideo":
        result["video"] = labels.LABELS.get(clip["view_mode"], (clip["view_mode"],))
    effect = clip.get("effect", {})
    if effect.get("linked") and effect.get("enabled"):
        names = {row["name"] for cat in effects.CATEGORIES for row in effects.catalog(cat)
                 if row["preset"] == effect["preset"]}
        if len(names) == 1:
            result["effects"] = tuple(prefix+next(iter(names)) for prefix in labels.LABELS["effects"])
    panel = clip.get("dashboard", {})
    if panel.get("linked") and panel.get("enabled") and panel.get("template") == "general":
        result["dashboard"] = labels.LABELS["dashboard general"]
    rate = clip.get("speed", 1)
    preset = variable_preset(clip)
    if preset:
        # A selected handle also changes the timeline label before any edit.
        names = CURVES[preset] if preset == "custom" else CURVES[preset]+CURVES["custom"]
        result["speed"] = tuple(prefix+name for prefix in labels.LABELS["variable speed"] for name in names)
    elif rate != 1 and clip.get("speed_type") == 1:
        result["speed"] = tuple(f"{prefix}{rate:g}x" for prefix in labels.LABELS["speed"])
    return result


def locate(st, buttons, clips, idx, boxes):
    groups = framing.video_header_groups(buttons, clips, 1)
    if [g[0] for g in groups] != boxes:
        raise gui.StudioError("Cannot match timeline labels to the selected shot")
    image = st.shot()
    limit = boxes[idx+1][0]-22 if idx+1 < len(boxes) else image.width
    names = captions(clips[idx])
    found = {}
    for box in groups[idx][:-1]:
        left, top, right, bottom = box
        if left < 84 or right > limit:
            continue
        arrow = perspective_badge.arrow(image, box)
        area = (left, top-3, right-12 if arrow else right, bottom+3)
        lines = st.ocr(area, 6, image=image)
        if len(lines) != 1:
            continue
        text = labels.key(lines[0][0])
        matches = [section for section, options in names.items()
                   if any(text == labels.key(name) for name in options)]
        if filter_badge(clips[idx], text):
            matches.append("adjust")
        if not matches:
            continue
        if len(matches) != 1 or matches[0] in found:
            raise gui.StudioError("Ambiguous timeline labels")
        found[matches[0]] = (box, arrow)
    return found


class Badges:
    def __init__(self, st, pid, clip_id):
        if not clip_id:
            raise ValueError("Supply the selected clip_id for a timeline badge")
        self.st = st
        self.player = Player(st, pid)
        if self.player.scale != 1:
            raise gui.StudioError("Use 100% Windows scaling for timeline badges")
        self.frame = self.player.frame()
        self.doc = draft.load(pid)[1]
        self.summary = draft.summarize(self.doc)
        self.clips = timeline.layer_video(self.summary)
        self.idx = framing.video_index(self.summary, clip_id, layers=True)
        self.clip = self.clips[self.idx]

    def read(self):
        st = self.st
        self.player.check()
        boxes, selected = framing.layer_selection(st, self.player, self.summary)
        if selected != [self.idx]:
            raise gui.StudioError("Select just the requested shot with dji_select_clip")
        bottom = st.rel(st.by_id("playerOverlay"))[3]
        buttons = [i for i, c in ui.controls(st) if c.ClassName.startswith("IconTextButton_")
                   and i["role"] == "Button" and i["box"][1] > bottom]
        found = locate(st, buttons, self.clips, self.idx, boxes)
        if (self.player.running() or self.player.frame() != self.frame
                or draft.load(self.player.pid)[1] != self.doc):
            raise gui.StudioError(ui.STALE)
        return found

    def open(self, section):
        if section not in ("status", "video", "effects", "dashboard", "speed", "adjust"):
            raise ValueError("Use the inspector tabs for this section")
        found = self.read()
        if section != "status":
            if section not in found:
                raise gui.StudioError("Show the full requested badge or open the inspector tab instead")
            box, expanded = found[section]
            if not expanded:
                if self.read() != found:
                    raise gui.StudioError(ui.STALE)
                self.st._send(self.st.hwnd, *ui.center(box), hover=.15)
                time.sleep(.8)
        result = ui.inspector(self.st, self.player.pid, "status")
        if result["section"] == "speed" and (preset := variable_preset(self.clip)):
            result["highlighted_preset"] = check_graph(self.st, preset)
            result["preset"] = preset
            result["points"] = self.clip["curve_speeds"]
        if section == "adjust":
            result.update(verify_filter(self.st, self.clip))
        after = self.read()
        if section != "status" and (section != result["section"] or section not in after):
            raise gui.StudioError("Cannot verify the inspector opened by the timeline label")
        if section in ("effects", "dashboard") and result.get("enabled") is not True:
            raise gui.StudioError("The badge and inspector switch disagree")
        return dict(result, via="timeline", clip_id=self.clip["clip_id"], frame=self.frame,
                    visible_badges=list(after)), after


def more_button(image, boxes, idx):
    """Match the selected shot's right outline and the three dots immediately inside it."""
    left, top, _, _ = boxes[idx]
    end = boxes[idx+1][0]-8 if idx+1 < len(boxes) else image.width-6
    top -= 3
    if left < 84 or top < 0 or top+72 >= image.height or end > image.width:
        raise gui.StudioError("Show the selected video clip in the timeline")
    gray = image.convert("L")
    edges = [x for x in range(left+20, end)
             if all(gray.getpixel((x, top+i)) > 185 for i in (6, 14, 25, 48, 66))]
    if not 1 <= len(edges) <= 2 or edges[-1]-edges[0] > 1:
        raise gui.StudioError("Show the complete right edge of the selected shot")
    # A fractional row offset can put the bright dot centers one pixel higher.
    # The popup stays aligned to the clip top, independent of the rasterization.
    for y in (top+10, top+9):
        for x in (edges[-1]-9, edges[-1]-10, edges[-1]-8):
            if (all(gray.getpixel((x+i, y)) >= 155 for i in (-3, 0, 3))
                    and all(gray.getpixel((x+i, y)) < 135 for i in (-6, -1, 2, 6))
                    and all(gray.getpixel((x+i, y+j)) < 120 for i in (-3, 0, 3) for j in (-3, 3))):
                return x, top+10
    raise gui.StudioError("Cannot verify the three dots on the selected shot")


def filter_badge(clip, text):
    """Match the full visible filter code against the shot's native resource."""
    from . import filter_library

    active = clip.get("filter", {})
    if not active.get("enabled") or not active.get("linked"):
        return False
    for prefix in labels.LABELS["filter"]:
        prefix = labels.key(prefix)
        if text.startswith(prefix) and any(
                resource == active.get("resource") and filter_library.match(code, text[len(prefix):])
                for code, resource in filter_library.KNOWN_RESOURCES.items()):
            return True
    return False


def verify_filter(st, clip):
    from . import filter_library, filters

    right, enabled, strength = filters.controls(st)
    active = clip["filter"]
    resource = active["resource"]
    _, preset = filter_library.inspector_caption(st, right, resource)
    if (not enabled or strength != active["strength"] or not preset
            or filter_library.KNOWN_RESOURCES.get(preset["preset"]) != resource):
        raise gui.StudioError("Check the active filter, name and strength")
    return {"library_preset": preset, "filter": active}


def menu_section(clip, text, names):
    text = labels.key(text)
    hits = [section for section in ("effects", "dashboard", "speed")
            if any(labels.key(t) == text for t in names.get(section, ()))]
    if filter_badge(clip, text):
        hits.append("adjust")
    return hits[0] if len(hits) == 1 else None


def more_rows(st, image, point, clip):
    x, y = point
    left, top = x+38, y-10
    if left+175 > image.width or top+62 > image.height:
        raise gui.StudioError("Make room beside the clip for the applied effects menu")
    title = st.ocr((x+15, top+1, x+201, top+28), 3, image=image)
    if (len(title) != 1 or not gui.matches("applied effects", title[0][0])
            or abs(title[0][1][0]-x-23) > 3):
        raise gui.StudioError("Cannot verify the applied effects menu heading")
    gray = image.convert("L")

    def border(bottom):
        columns = range(left+10, left+124, 9)

        def band(row, low, high):
            return all(low <= gray.getpixel((col, row)) <= high for col in columns)

        if band(bottom, 62, 74):
            return True
        # A fractional clip position can soften both horizontal rules. Check
        # the matching top rule and dark inner margins before accepting it.
        return (band(top, 48, 61) and band(top+2, 18, 23)
                and band(bottom, 48, 61) and band(bottom-1, 18, 40) and band(bottom-2, 18, 23))

    edges = [n for n in range(1, 7) if top+29+n*32 < image.height and border(top+29+n*32)]
    if len(edges) != 1:
        raise gui.StudioError("Cannot verify the applied effects menu height")
    names = captions(clip)
    result = {}
    for i in range(edges[0]):
        cy = top+44+i*32
        lines = st.ocr((left, cy-13, left+171, cy+13), 3, image=image)
        if len(lines) != 1:
            continue
        text, box = lines[0]
        if abs(box[0]-left-5) > 3 or abs(ui.center(box)[1]-cy) > 5:
            continue
        section = menu_section(clip, text, names)
        if section in result:
            raise gui.StudioError("Ambiguous applied effect")
        if section:
            result[section] = (left+23, cy)
    return edges[0], result


class MoreMenu(Badges):
    """Use Studio's three-dot menu on a selected timeline shot."""

    def anchor(self):
        self.player.check()
        boxes, selected = framing.layer_selection(self.st, self.player, self.summary)
        if selected != [self.idx]:
            raise gui.StudioError("Select just the requested shot with dji_select_clip")
        point = more_button(self.st.shot(), boxes, self.idx)
        self.guard()
        return point

    def guard(self):
        if (self.player.running() or self.player.frame() != self.frame
                or draft.load(self.player.pid)[1] != self.doc):
            raise gui.StudioError(ui.STALE)

    def popup(self, state):
        dialogs = self.st.dialogs()
        return (ui.identity(self.st) == state and state[:-1] == self.player.state[:-1]
                and len(dialogs) == 1 and dialogs[0].ClassName == "QQuickPopupItem"
                and self.st.rel(dialogs[0]) == (0, 0, *self.st.shot().size))

    def open(self, section):
        if section not in ("status", "effects", "dashboard", "speed", "adjust"):
            raise ValueError("Choose status, effects, dashboard, speed or adjust for the clip menu")
        st = self.st
        point = self.anchor()
        if self.anchor() != point:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(.65)
        state = ui.identity(st)
        if not self.popup(state):
            raise gui.StudioError("Expected the applied effects menu on the selected clip")
        sent = False
        try:
            count, rows = more_rows(st, st.shot(), point, self.clip)
            if section != "status" and section not in rows:
                raise gui.StudioError("The clip menu has no verified entry for this inspector")
            self.guard()
            if not self.popup(state) or more_rows(st, st.shot(), point, self.clip) != (count, rows):
                raise gui.StudioError(ui.STALE)
            self.guard()
            if section != "status":
                sent = True
                st._send(st.hwnd, *rows[section], hover=.15)
                time.sleep(.8)
        finally:
            if not sent and self.popup(state):
                st._send(st.hwnd, *point, hover=.15)
                time.sleep(.65)
        self.player.check()
        result = ui.inspector(st, self.player.pid, "status")
        if section != "status" and result["section"] != section:
            raise gui.StudioError("Cannot verify the inspector opened from the clip menu")
        if section in ("effects", "dashboard") and result.get("enabled") is not True:
            raise gui.StudioError("The applied effect and inspector switch disagree")
        if section == "adjust":
            result.update(verify_filter(st, self.clip))
        if section == "speed" and (preset := variable_preset(self.clip)):
            result.update(preset=preset, highlighted_preset=check_graph(st, preset),
                          points=self.clip["curve_speeds"])
        if self.anchor() != point:
            raise gui.StudioError(ui.STALE)
        return dict(result, via="more", clip_id=self.clip["clip_id"], frame=self.frame,
                    menu_sections=list(rows), unrecognized_rows=count-len(rows))
