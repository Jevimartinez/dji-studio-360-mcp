"""Inspect Studio's export scope and settings before submitting a job."""
from __future__ import annotations

import re
import time
from typing import Literal, get_args

from . import clip_menu, draft, gui, studio_ui as ui, timeline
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
        if gui._export_surface(st)[0] != over:
            raise gui.StudioError(ui.STALE)
        st._send(over, right-round(19*scale), y+round(146*scale))
        time.sleep(.6)
        if len(gui._export_dialogs(st)) != 2 or st.overlay() != over:
            raise gui.StudioError("Cannot verify Studio's export method list")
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


def configure(st, noise_reduction, watermark, ten_bit=None, *, click=False):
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
        if click:
            _scroll(st, -12)
            checks, current = switches(st)
            x, y, right, bottom = st.rel(checks[index])
            a, b, c, d = st.rel(gui._form(st)[0])
            if (not (a <= x < right <= c and b <= y < bottom <= d) or not checks[index].IsEnabled
                    or current != before or gui._export_surface(st)[0] != over):
                raise gui.StudioError("Studio's export switch moved or is not visible")
            st._send(over, x+round(20*st.s) if index == 4 else (x+right)//2, (y+bottom)//2)
        else:
            target.GetTogglePattern().Toggle()
        time.sleep(.6)
        if gui._export_surface(st)[0] != over or switches(st)[1] != expected:
            raise gui.StudioError("Studio did not confirm the requested export switches")
        if click:
            _scroll(st, 12)


Priority = Literal["speed", "quality"]
Position = Literal["bottom_right", "top_right", "bottom_left", "top_left", "bottom", "top"]
PRIORITIES = get_args(Priority)
POSITIONS = get_args(Position)


def validate_options(noise_reduction, watermark, noise_priority, watermark_position):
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
    over, _ = gui._export_surface(st)
    current, box = _choice(st, options)
    if current == value:
        return
    x, y, right, bottom = box
    scale = st.s / .4
    if gui._export_surface(st)[0] != over:
        raise gui.StudioError(ui.STALE)
    st._send(over, right-round(18*scale), (y+bottom)//2)
    time.sleep(.6)
    if len(gui._export_dialogs(st)) != 2 or st.overlay() != over:
        raise gui.StudioError("Expected one export options menu")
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


def advanced(st, noise_priority, watermark_position, *, preview=False):
    desired = (("noise_priority", PRIORITIES, noise_priority),
               ("watermark_position", POSITIONS, watermark_position))
    if not any(value is not None for _, _, value in desired):
        return {}
    undo, result = [], {}
    over, _ = gui._export_surface(st)
    _scroll(st, -12)
    try:
        for key, options, value in desired:
            if value is not None:
                undo.append((options, _choice(st, options)[0]))
                _select(st, options, value)
                result[key] = value
        return result
    finally:
        if gui._export_surface(st)[0] != over:
            raise gui.StudioError(ui.STALE)
        if preview:
            for options, value in reversed(undo):
                _select(st, options, value)
        _scroll(st, 12)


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


def validate_method(individual, clip_id, panorama, watermark):
    if individual is not None and clip_id is not None:
        raise ValueError("Choose either clip_id or a timeline method")
    if individual and (panorama or watermark):
        raise ValueError("Use regular video without a watermark for individual clips")


def batch_plan(summary):
    rows = timeline.tracks(summary)
    if (len(rows) != 1 or len(rows[0]) > MAX_BATCH
            or any(c["type"] not in ("VideoClip", "PanoramaVideo") for c in rows[0])):
        raise gui.StudioError(f"Use one populated track of up to {MAX_BATCH} video clips")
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


def inspect(st, pid, clip_id, noise_reduction=None, watermark=None, ten_bit=None, panorama=None,
            noise_priority=None, watermark_position=None, individual_clips=None):
    validate_method(individual_clips, clip_id, panorama, watermark)
    if individual_clips:
        panorama = False
    validate_options(noise_reduction, watermark, noise_priority, watermark_position)
    if panorama and (clip_id is not None or watermark is not None):
        raise ValueError("Use a full timeline without watermark for panorama preview")
    player = Player(st, pid)
    if player.running():
        raise gui.StudioError("Pause Studio before inspecting the export settings")
    old = draft.summarize(draft.load(pid)[1])
    plan = batch_plan(old) if individual_clips else None
    if clip_id is None:
        seconds = player.edges[-1] / player.fps
        gui.open_export_dialog(st)
    else:
        index = clip_menu.index_of(old, clip_id, allow_flat=True)
        clip = timeline.tracks(old)[0][index]
        start, end = clip["timeline"]
        seconds = end - start
        clip_menu.invoke(st, pid, old, clip_id, "export selected clips")
    try:
        if ui.identity(st)[3] != (pid,):
            raise gui.StudioError(ui.STALE)
        original_kind = bool(switches(st)[1][1])
        change_kind = panorama is not None and panorama != original_kind
        if change_kind or noise_priority or watermark_position or individual_clips is not None:
            gui._activate_export(st)
        if change_kind:
            gui.set_kind(st, panorama)
        state = ui.identity(st)
        _, initial = switches(st)
        original = method(st, False, preview=True) if individual_clips is not None else None
        try:
            if original:
                method(st, False, prepare=True, individual=individual_clips)
            configure(st, noise_reduction, watermark, ten_bit)
            choices = advanced(st, noise_priority, watermark_position, preview=True)
            settings = {**read(st, clip_id is not None, preview=original is None, individual=bool(individual_clips)),
                        **choices}
            if plan:
                settings["clips"] = plan
        finally:
            if ui.identity(st) != state:
                raise gui.StudioError(ui.STALE)
            if any(v is not None for v in (noise_reduction, watermark, ten_bit)):
                configure(st, bool(initial[2]), bool(initial[4]) if len(initial) == 5 else None, bool(initial[3]))
                if switches(st)[1] != initial:
                    raise gui.StudioError("Could not restore the initial export switches")
            if original:
                method(st, False, prepare=True, individual=original[1] == "individual_clips")
            if change_kind:
                gui.set_kind(st, original_kind)
    finally:
        gui.cancel_export_dialog(st)
    if ui.editor(st, pid) != player.state or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": "preview", "clip_id": clip_id, "timeline_seconds": round(seconds, 3), **settings}
