"""Open native inspectors directly from the selected shot's timeline badges."""
from __future__ import annotations

import time

from . import draft, effects, framing, gui, labels, perspective_badge, studio_ui as ui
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
        self.clips = framing.video_layer(self.summary)
        self.idx = framing.video_index(self.summary, clip_id)
        self.clip = self.clips[self.idx]

    def read(self):
        st = self.st
        self.player.check()
        boxes, selected = framing.video_selection(st, self.summary, 1)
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
        if section not in ("status", "video", "effects", "dashboard", "speed"):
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
        after = self.read()
        if section != "status" and (section != result["section"] or section not in after):
            raise gui.StudioError("Cannot verify the inspector opened by the timeline label")
        if section in ("effects", "dashboard") and result.get("enabled") is not True:
            raise gui.StudioError("The badge and inspector switch disagree")
        return dict(result, via="timeline", clip_id=self.clip["clip_id"], frame=self.frame,
                    visible_badges=list(after)), after
