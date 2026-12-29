"""Inspect Studio's export scope and settings before submitting a job."""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from typing import Literal, get_args

from . import clip_menu, draft, export_mark, export_presets, framing, gui, studio_ui as ui, timeline
from .playback import Player


def scope(values, selected):
    if selected and len(values) == 1 and gui.matches("individual clips", values[0]):
        return "selected_clip", "individual_clips"
    if (not selected and len(values) == 2 and gui.matches("entire timeline", values[0])
            and gui.matches("single clip", values[1])):
        return "timeline", "single_clip"
    if (not selected and len(values) == 2 and gui.matches("entire timeline", values[0])
            and gui.matches("individual clips", values[1])):
        return "timeline", "individual_clips"
    raise gui.StudioError("Cannot verify the requested export range and method")


def _dropdown(st, over, point, unchanged):
    """Wait for a popup. Retry only an ignored arrow on a verified, unchanged form."""
    for _attempt in range(2):
        gui._activate_export(st)
        if not unchanged() or gui._export_surface(st)[0] != over:
            raise gui.StudioError(ui.STALE)
        st._send(over, *point)
        for _ in range(8):
            time.sleep(.2)
            count = len(gui._export_dialogs(st))
            if st.overlay() != over or count not in (1, 2):
                raise gui.StudioError(ui.STALE)
            if count == 2:
                time.sleep(.35)
                if len(gui._export_dialogs(st)) != 2 or st.overlay() != over:
                    raise gui.StudioError(ui.STALE)
                return
    raise gui.StudioError("Cannot verify the export dropdown")


def _method_popup(st, over, box):
    _, y, right, _ = box
    point = right-round(19*st.s/.4), y+round(146*st.s/.4)
    _dropdown(st, over, point, lambda: st.rel(gui._form(st)[1]["EditControl"]) == box)


def method(st, selected, *, prepare=False, preview=False, individual=False):
    """Studio remembers the batch method even after exporting only one shot."""
    over, _ = gui._export_surface(st)
    pane, form = gui._form(st)
    x, y, right, bottom = st.rel(form["EditControl"])
    scale = st.s / .4
    if y < st.rel(pane)[1] or abs(bottom-y-30*scale) > 3:
        raise gui.StudioError("Cannot verify the top of Studio's export form")
    area = (x-round(2*scale), y+round(81*scale), right+round(scale), y+round((117 if selected else 159)*scale))
    current = scope([t for t, _ in st.ocr(area, 3)], selected)
    if not selected and not preview and (current[1] == "individual_clips") != individual:
        if not prepare:
            raise gui.StudioError("Studio did not select the requested export method")
        _method_popup(st, over, (x, y, right, bottom))
        try:
            menu = (x+round(25*scale), y+round(162*scale), right, y+round(232*scale))
            items = st.ocr(menu, 3)
            if (len(items) != 2 or not gui.matches("single clip", items[0][0])
                    or not gui.matches("individual clips", items[1][0])
                    or items[0][1][3] >= items[1][1][1] or st.overlay() != over):
                raise gui.StudioError("Unexpected export method choices")
            st._send(over, *ui.center(items[int(individual)][1]))
            time.sleep(.7)
        finally:
            if len(gui._export_dialogs(st)) == 2 and st.overlay() == over:
                st._send(over, x-round(140*scale), y+round(146*scale))
                time.sleep(.5)
        return method(st, False, individual=individual)
    return current


def switches(st):
    gui._export_surface(st)
    pane, form = gui._form(st)
    checks = [k for k in pane.GetChildren() if k.ControlTypeName == "CheckBoxControl"]
    if (len(checks) not in (4, 5) or not gui.matches("video", checks[0].Name)
            or not gui.matches("panorama", checks[1].Name) or checks[2].Name or checks[3].Name
            or not all(c.ClassName.startswith("LightBaseSwitch_") for c in checks[2:4])
            or len(checks) == 5 and not gui.matches("watermark", checks[4].Name)
            or "EditControl" not in form):
        raise gui.StudioError("Unrecognized Studio export controls")
    states = [k.GetTogglePattern().ToggleState for k in checks]
    if ((len(checks), states[:2]) not in ((4, [0, 1]), (5, [1, 0]))
            or any(t not in (0, 1) for t in states)):
        raise gui.StudioError("Cannot verify Studio's export switches")
    return checks, states


def _scroll(st, notches):
    box = st.rel(gui._form(st)[0])
    st.wheel(*ui.center(box), notches)
    time.sleep(.65)


def configure(st, noise_reduction, watermark, ten_bit=None):
    """Use native clicks. UIA Toggle can leave Studio's underlying export settings unchanged."""
    over, _ = gui._export_surface(st)
    for index, value in ((2, noise_reduction), (3, ten_bit), (4, watermark)):
        if value is None:
            continue
        checks, before = switches(st)
        if index >= len(before):
            raise ValueError("Studio has no watermark switch for this export type")
        if before[index] == value:
            continue
        target = checks[index]
        if not target.IsEnabled or gui._export_surface(st)[0] != over:
            raise gui.StudioError("The requested export switch is unavailable")
        expected = before.copy()
        expected[index] = int(value)
        gui._activate_export(st)
        _scroll(st, -12)
        checks, current = switches(st)
        x, y, right, bottom = st.rel(checks[index])
        a, b, c, d = st.rel(gui._form(st)[0])
        if (not (a <= x < right <= c and b <= y < bottom <= d) or not checks[index].IsEnabled
                or current != before or gui._export_surface(st)[0] != over):
            raise gui.StudioError("Studio's export switch moved or is not visible")
        st._send(over, x+round(20*st.s) if index == 4 else (x+right)//2, (y+bottom)//2)
        time.sleep(.6)
        if gui._export_surface(st)[0] != over or switches(st)[1] != expected:
            raise gui.StudioError("Studio did not confirm the requested export switches")
        _scroll(st, 12)


Priority = Literal["speed", "quality"]
Position = Literal["bottom_right", "top_right", "bottom_left", "top_left", "bottom", "top"]
PRIORITIES = get_args(Priority)
POSITIONS = get_args(Position)


def validate_options(noise_reduction, watermark, noise_priority, watermark_position, watermark_design=None):
    if watermark_design is not None and (watermark is not True or watermark_design not in export_mark.icons.DESIGNS):
        raise ValueError("Choose a built-in watermark design with watermark=true")
    if noise_priority is not None and (noise_priority not in PRIORITIES or not noise_reduction):
        raise ValueError("Choose speed or quality with noise_reduction=true")
    if watermark_position is not None and (watermark_position not in POSITIONS or not watermark):
        raise ValueError("Choose a supported position with watermark=true")


def _identify(options, text):
    hits = [value for value in options if gui.matches(f"export {value}", text)]
    if len(hits) != 1:
        raise gui.StudioError("Unrecognized Studio export option")
    return hits[0]


def _choice(st, options):
    if options == export_mark.icons.DESIGNS:
        return export_mark.read(st), None
    checks, states = switches(st)
    pane = gui._form(st)[0]
    a, b, c, d = st.rel(pane)
    scale = st.s / .4
    if options == POSITIONS:
        items = [k for k in pane.GetChildren() if k.ControlTypeName == "ComboBoxControl" and k.IsEnabled]
        if len(states) != 5 or not states[4] or len(items) != 1:
            raise gui.StudioError("Watermark position is unavailable")
        x, y, right, bottom = st.rel(items[0])
        value = _identify(options, items[0].Name)
    else:
        if not states[2]:
            raise gui.StudioError("Noise reduction is disabled")
        _, center = ui.center(st.rel(checks[2]))
        x, y, right, bottom = a, center+round(50*scale), c-round(20*scale), center+round(79*scale)
        lines = st.ocr((x+round(2*scale), y, right-round(24*scale), bottom), 3)
        if len(lines) != 1:
            raise gui.StudioError("Cannot read noise reduction priority")
        value = _identify(options, lines[0][0])
    if not (a <= x < right <= c and b <= y < bottom <= d):
        raise gui.StudioError("Export option outside the visible form")
    return value, (x, y, right, bottom)


def _select(st, options, value):
    if options == export_mark.icons.DESIGNS:
        return export_mark.select(st, value)
    over, _ = gui._export_surface(st)
    current, box = _choice(st, options)
    if current == value:
        return
    x, y, right, bottom = box
    scale = st.s / .4
    point = right-round(18*scale), (y+bottom)//2
    _dropdown(st, over, point, lambda: _choice(st, options) == (current, box))
    try:
        if options == POSITIONS:
            l, t, r, b = st.rel(gui._export_dialogs(st)[1])
            if abs(l-x) > 3 or abs(right-r) > 3 or abs(b-t-196*scale) > 4:
                raise gui.StudioError("Unexpected watermark menu")
        else:
            l, t, r, b = x, bottom+round(4*scale), right, bottom+round(70*scale)
        rows = st.ocr((l+round(29*scale), t, r, b), 3)
        if (tuple(_identify(options, text) for text, _ in rows) != options
                or any(first[1][3] >= second[1][1] for first, second in zip(rows, rows[1:]))
                or st.overlay() != over or len(gui._export_dialogs(st)) != 2):
            raise gui.StudioError("Cannot verify all export choices")
        st._send(over, *ui.center(rows[options.index(value)][1]))
        time.sleep(.65)
    finally:
        if st.overlay() == over and len(gui._export_dialogs(st)) == 2:
            st._send(over, x-round(100*scale), y)
            time.sleep(.5)
    if gui._export_surface(st)[0] != over or _choice(st, options)[0] != value:
        raise gui.StudioError("Studio did not confirm the requested export option")


@contextmanager
def option_scope(st, noise_priority, watermark_position, watermark_design=None, *, preview):
    """Keep the choices active until the caller has inspected or saved the visible form."""
    desired = (("noise_priority", PRIORITIES, noise_priority),
               ("watermark_position", POSITIONS, watermark_position),
               ("watermark_design", export_mark.icons.DESIGNS, watermark_design))
    if all(value is None for _, _, value in desired):
        yield {}
        return
    undo, result = [], {}
    over, _ = gui._export_surface(st)
    at_top = False
    _scroll(st, -12)
    try:
        for key, options, value in desired:
            if value is not None:
                if preview:
                    previous = _choice(st, options)[0]
                    if previous == value:
                        result[key] = value
                        continue
                    undo.append((options, previous))
                _select(st, options, value)
                result[key] = value
        _scroll(st, 12)
        at_top = True
        if gui._export_surface(st)[0] != over:
            raise gui.StudioError(ui.STALE)
        yield result
    finally:
        if gui._export_surface(st)[0] != over:
            raise gui.StudioError(ui.STALE)
        if preview and undo:
            if at_top:
                _scroll(st, -12)
            try:
                for options, value in reversed(undo):
                    _select(st, options, value)
            finally:
                _scroll(st, 12)
        elif not at_top:
            _scroll(st, 12)


def advanced(st, noise_priority, watermark_position, watermark_design=None, *, preview=False):
    with option_scope(st, noise_priority, watermark_position, watermark_design, preview=preview) as choices:
        return choices


def read_choices(st, settings):
    """Read enabled submenus without toggling their parent switches."""
    values = {}
    if not (settings["noise_reduction"] or settings["watermark"]):
        return values
    over = gui._export_surface(st)[0]
    _scroll(st, -12)
    try:
        if settings["noise_reduction"]:
            values["noise_priority"] = _choice(st, PRIORITIES)[0]
        if settings["watermark"]:
            values["watermark_position"] = _choice(st, POSITIONS)[0]
            if getattr(st, "s", None) == .4:
                values["watermark_design"] = export_mark.read(st)
    finally:
        if gui._export_surface(st)[0] != over:
            raise gui.StudioError(ui.STALE)
        _scroll(st, 12)
    if any(k in settings and settings[k] != value for k, value in values.items()):
        raise gui.StudioError("Studio changed an advanced export option")
    return values


RESOLUTIONS = ("720P", "1080P", "2.7K", "4K", "6K", "8K")
FRAME_RATES = (24, 25, 30, 48, 50, 60)


def validate_format(resolution, fps):
    if resolution is not None and resolution.upper() not in RESOLUTIONS:
        raise ValueError(f"Choose a Studio resolution from {RESOLUTIONS}")
    if fps is not None and (type(fps) is not int or fps not in FRAME_RATES):
        raise ValueError(f"Choose a Studio frame rate from {FRAME_RATES}")


def check_format(settings, resolution, fps):
    if resolution and settings["resolution"].split("-")[0].upper() != resolution.upper():
        raise gui.StudioError("The export resolution changed")
    if fps and settings["frame rate"].lower() != f"{fps}fps":
        raise gui.StudioError("The export frame rate changed")


def current_format(st):
    size = gui._row_value(st, "resolution").split("-")[0].upper()
    rate = gui._row_value(st, "frame rate").lower()
    if size not in RESOLUTIONS or rate not in {f"{v}fps" for v in FRAME_RATES}:
        raise gui.StudioError("Cannot identify Studio's original resolution and frame rate")
    return size, int(rate[:-3])


def set_format(st, resolution, fps):
    if resolution:
        gui.choose(st, "resolution", resolution)
    if fps:
        gui.choose(st, "frame rate", f"{fps}fps")


BITRATES = ("low", "recommended", "high", "custom")


def bitrate_mode(text):
    modes = [key for key in BITRATES if gui.matches(key, text)]
    if len(modes) != 1:
        raise ValueError("Choose low, recommended or high, or supply bitrate_mbps")
    return modes[0]


def validate_bitrate(bitrate, mbps):
    if mbps is not None:
        if bitrate is not None or type(mbps) is not int or mbps < 1:
            raise ValueError("Set bitrate_mbps to a positive integer without bitrate")
    elif bitrate is not None and bitrate_mode(bitrate) == "custom":
        raise ValueError("Pass bitrate_mbps for a custom bitrate")


def bitrate_slider(st):
    gui._export_surface(st)
    pane, _ = gui._form(st)
    sliders = [k for k in pane.GetChildren() if k.ControlTypeName == "SliderControl" and k.IsEnabled
               and k.ClassName.startswith("LightBaseSlider_")]
    if len(sliders) != 1 or st.s != .4:
        raise gui.StudioError("Expected one custom bitrate slider at 100% scaling")
    a, b, c, d = st.rel(pane)
    x, y, r, bottom = st.rel(sliders[0])
    if not (a <= x < r <= c and b <= y < bottom <= d and abs(x-a-63) <= 2
            and abs(r-x-138) <= 2 and abs(bottom-y-12) <= 2):
        raise gui.StudioError("Unexpected custom bitrate slider layout")
    units = st.ocr((r+65, y-10, r+107, bottom+10), 3)
    value = sliders[0].GetRangeValuePattern().Value
    if (len(units) != 1 or units[0][0].lower() != "mbps" or not 1 <= value <= 10000
            or int(value) != value):
        raise gui.StudioError("Cannot verify Studio's custom Mbps value")
    return int(value), (x, y, r, bottom)


def set_bitrate(st, bitrate, mbps):
    over, _ = gui._export_surface(st)
    gui.choose(st, "bitrate", "custom" if mbps is not None else bitrate_mode(bitrate))
    if mbps is None:
        return
    value, box = bitrate_slider(st)
    left, top, right, bottom = box
    # Qt reports both bounds as zero. Search the visible slider and confirm every step.
    low, high = left+1, right-1
    while low <= high and value != mbps:
        point = (low+high)//2
        if gui._export_surface(st)[0] != over:
            raise gui.StudioError(ui.STALE)
        st._send(over, point, (top+bottom)//2)
        time.sleep(.35)
        value, current = bitrate_slider(st)
        if current != box:
            raise gui.StudioError(ui.STALE)
        if value < mbps:
            low = point+1
        else:
            high = point-1
    if value != mbps:
        raise gui.StudioError(f"Studio could not select {mbps} Mbps on the current slider")


def read(st, selected, *, preview=False, individual=False):
    overlay, _ = gui._export_surface(st)
    _, states = switches(st)
    pane, form = gui._form(st)
    x, y, right, bottom = st.rel(form["EditControl"])
    scale = st.s / .4
    if abs(bottom-y-30*scale) > 3 or y < st.rel(pane)[1]:
        raise gui.StudioError("Expected the top of Studio's export form")
    image = st.shot()

    def lines(area):
        return [t for t, _ in st.ocr(area, 3, image=image)]

    export_range, export_method = method(st, selected, preview=preview, individual=individual)
    offset = 0 if selected else 44
    presets = lines((x, y+round((148+offset)*scale), right-round(63*scale), y+round((179+offset)*scale)))
    top = st.rel(pane)[1]
    size = lines((x-round(317*scale), top+round(503*scale), x-round(79*scale), top+round(556*scale)))
    estimate = [s for s in size if re.fullmatch(r"\d+(?:[.,]\d+)?[KMG]B?", s, re.I)]
    fields = {key: gui._row_value(st, key) for key in ("resolution", "frame rate", "bitrate")}
    if gui.matches("custom", fields["bitrate"]) and st.s == .4:
        fields["bitrate_mbps"] = bitrate_slider(st)[0]
    if not all(fields.values()) or gui._export_surface(st)[0] != overlay:
        raise gui.StudioError("Studio changed while reading export settings")
    gui.check_export_type(states[0], states[1], bool(states[1]), fields["resolution"])
    return {"range": export_range, "method": export_method, "panorama": bool(states[1]),
            "name": form["EditControl"].GetValuePattern().Value,
            "configured_folder": str(gui.export_folder(panorama=bool(states[1]))),
            "preset_text": presets[0] if len(presets) == 1 else None,
            "estimated_size_text": estimate[0] if len(estimate) == 1 else None,
            "noise_reduction": bool(states[2]), "ten_bit": bool(states[3]),
            "watermark": bool(states[4]) if len(states) == 5 else None, **fields}


MAX_BATCH = 100


def validate_method(individual, clip_id, panorama, watermark, clip_ids=None):
    if clip_ids is not None:
        if clip_id is not None or individual is not None or not 2 <= len(clip_ids) <= MAX_BATCH:
            raise ValueError(f"Pass clip_ids alone for a group of 2 to {MAX_BATCH} shots in timeline order")
        if panorama or watermark:
            raise ValueError("Selected clips require regular video without a watermark")
    if individual is not None and clip_id is not None:
        raise ValueError("Choose either clip_id or a timeline method")
    if individual and (panorama or watermark):
        raise ValueError("Use regular video without a watermark for individual clips")


def video_plan(summary):
    rows = timeline.tracks(summary)
    if len(rows) != 1 or any(c["type"] not in ("VideoClip", "PanoramaVideo") for c in rows[0]):
        raise gui.StudioError("Use one populated video track")
    plan = []
    end = 0
    for clip in rows[0]:
        start, stop = clip["timeline"]
        if not end <= start < stop or not clip["clip_id"]:
            raise gui.StudioError("Cannot determine the export order")
        plan.append({"clip_id": clip["clip_id"], "expected_seconds": round(stop-start, 3)})
        end = stop
    if len({c["clip_id"] for c in plan}) != len(plan):
        raise gui.StudioError("Ambiguous clip IDs in export")
    return plan


def batch_plan(summary, clip_ids=None):
    plan = video_plan(summary)
    if clip_ids is not None:
        return [plan[i] for i in framing.selection_indices(plan, clip_ids)]
    if len(plan) > MAX_BATCH:
        raise gui.StudioError(f"Choose up to {MAX_BATCH} video clips")
    return plan


def open_scope(st, pid, old, clip_id, clip_ids, individual):
    """Choose one native route and preserve its planned output order for verification."""
    if clip_ids is not None:
        plan = batch_plan(old, clip_ids)
        clip_menu.invoke(st, pid, old, clip_ids[-1], "export selected clips", clip_ids=clip_ids)
        return {"clips": plan, "range": "selected_clips"}
    if clip_id is not None:
        index = clip_menu.index_of(old, clip_id, allow_flat=True)
        start, end = timeline.tracks(old)[0][index]["timeline"]
        clip_menu.invoke(st, pid, old, clip_id, "export selected clips")
        return {"clip_id": clip_id, "expected_seconds": round(end-start, 3)}
    selected = {"clips": batch_plan(old)} if individual else {}
    gui.open_export_dialog(st)
    return selected


def restore_options(st, initial, baseline):
    # A preset can leave Studio's watermark enabled across Cancel even when
    # the caller supplied no explicit switches. Restore it on the live form.
    configure(st, bool(initial[2]), bool(initial[4]) if len(initial) == 5 else None, bool(initial[3]))
    if baseline:
        advanced(st, baseline.get("noise_priority"), baseline.get("watermark_position"), baseline.get("watermark_design"))
    if switches(st)[1] != initial:
        raise gui.StudioError("Could not restore the initial export switches")


def inspect(st, pid, clip_id, noise_reduction=None, watermark=None, ten_bit=None, panorama=None,
            noise_priority=None, watermark_position=None, individual_clips=None,
            bitrate=None, bitrate_mbps=None, resolution=None, fps=None, clip_ids=None, preset=None, capture=None,
            include_advanced=False, watermark_design=None):
    saved = export_presets.validate(preset, panorama, resolution, fps, bitrate, bitrate_mbps)
    individual_clips = export_presets.check_scope(saved, clip_id, clip_ids, individual_clips)
    if preset:
        panorama = bool(panorama)
        include_advanced = include_advanced or saved is not None
    validate_format(resolution, fps)
    change_format = resolution is not None or fps is not None
    validate_bitrate(bitrate, bitrate_mbps)
    change_rate = change_format or bitrate is not None or bitrate_mbps is not None
    validate_method(individual_clips, clip_id, panorama, watermark, clip_ids)
    if individual_clips:
        panorama = False
    validate_options(noise_reduction, watermark, noise_priority, watermark_position, watermark_design)
    if watermark_design is not None:
        if clip_id is not None or saved is not None:
            raise ValueError("Use a full timeline without a saved preset to choose a watermark design")
        individual_clips = False
        if panorama is None:
            panorama = False
    if panorama and (clip_id is not None or watermark is not None):
        raise ValueError("Use a full timeline without watermark for panorama preview")
    player = Player(st, pid)
    if player.running():
        raise gui.StudioError("Pause Studio before inspecting the export settings")
    old = draft.summarize(draft.load(pid)[1])
    selected = open_scope(st, pid, old, clip_id, clip_ids, individual_clips)
    try:
        if clip_ids is not None:
            seconds = sum(c["expected_seconds"] for c in selected["clips"])
        elif clip_id is not None:
            seconds = selected["expected_seconds"]
        else:
            seconds = player.edges[-1] / player.fps
        if ui.identity(st)[3] != (pid,):
            raise gui.StudioError(ui.STALE)
        original_kind = bool(switches(st)[1][1])
        change_kind = panorama is not None and panorama != original_kind
        change_switches = any(v is not None for v in (noise_reduction, watermark, ten_bit))
        if (include_advanced or capture or change_kind or change_switches
                or individual_clips is not None or change_rate or preset):
            gui._activate_export(st)
        if change_kind:
            gui.set_kind(st, panorama)
        state = ui.identity(st)
        _, initial = switches(st)
        original = method(st, False, preview=True) if individual_clips is not None else None
        baseline = restore_rate = restore_format = None
        try:
            if original:
                method(st, False, prepare=True, individual=individual_clips)
            if preset:
                from_menu = clip_id is not None or clip_ids is not None
                baseline = read(st, from_menu, preview=True)
                if include_advanced or baseline["watermark"]:
                    baseline.update(read_choices(st, baseline))
                    include_advanced = True
                available = export_presets.choose(st, from_menu, panorama, preset)
            if change_rate:
                mode = bitrate_mode(gui._row_value(st, "bitrate"))
                restore_rate = (None, bitrate_slider(st)[0]) if mode == "custom" else (mode, None)
                if change_format:
                    restore_format = current_format(st)
                    set_format(st, resolution, fps)
                if bitrate is not None or bitrate_mbps is not None:
                    set_bitrate(st, bitrate, bitrate_mbps)
            if change_switches:
                configure(st, noise_reduction, watermark, ten_bit)
            with option_scope(st, noise_priority, watermark_position, watermark_design, preview=True) as choices:
                settings = read(st, clip_id is not None or clip_ids is not None, preview=original is None,
                                individual=bool(individual_clips))
                settings.update(choices)
                if include_advanced:
                    settings.update(read_choices(st, settings))
                if preset:
                    export_presets.verify(settings, preset)
                    settings.update(preset=preset, available_presets=available)
                check_format(settings, resolution, fps)
                if ((bitrate_mbps is not None and settings.get("bitrate_mbps") != bitrate_mbps)
                        or (bitrate is not None and bitrate_mode(settings["bitrate"]) != bitrate_mode(bitrate))):
                    raise gui.StudioError("The bitrate changed during preview")
                if capture:
                    if ui.identity(st) != state or draft.summarize(draft.load(pid)[1]) != old:
                        raise gui.StudioError(ui.STALE)
                    capture(settings)
                if "clips" in selected:
                    settings.update(selected)
        finally:
            if ui.identity(st) != state:
                raise gui.StudioError(ui.STALE)
            if change_switches or baseline is not None:
                restore_options(st, initial, baseline)
            if restore_format:
                set_format(st, *restore_format)
            if restore_rate:
                set_bitrate(st, *restore_rate)
            if restore_format and current_format(st) != restore_format:
                raise gui.StudioError("Could not restore the initial export format")
            if original:
                method(st, False, prepare=True, individual=original[1] == "individual_clips")
            if change_kind:
                gui.set_kind(st, original_kind)
    finally:
        gui.cancel_export_dialog(st)
    if ui.editor(st, pid) != player.state or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    if preset:
        # Choosing Custom again retains values from the last official preset.
        # Cancel and reopen the same scope to check Studio's actual original settings.
        reopened = inspect(st, pid, clip_id, panorama=panorama, individual_clips=individual_clips,
                           clip_ids=clip_ids, include_advanced=include_advanced)
        export_presets.restored(baseline, reopened)
        settings["restored"] = True
    return {"status": "preview", "clip_id": clip_id, "timeline_seconds": round(seconds, 3), **settings}
