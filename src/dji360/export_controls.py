"""Inspect Studio's export scope and settings before submitting a job."""
from __future__ import annotations

import re
import time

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


def method(st, selected, *, prepare=False, preview=False):
    """Studio remembers the batch method even after exporting only one shot."""
    over, _ = gui._export_surface(st)
    pane, form = gui._form(st)
    x, y, right, bottom = st.rel(form["EditControl"])
    scale = st.s / .4
    if y < st.rel(pane)[1] or abs(bottom-y-30*scale) > 3:
        raise gui.StudioError("Cannot verify the top of Studio's export form")
    area = (x-round(2*scale), y+round(81*scale), right+round(scale), y+round((117 if selected else 159)*scale))
    current = scope([t for t, _ in st.ocr(area, 3)], selected)
    if current == ("timeline", "individual_clips") and not preview:
        if not prepare:
            raise gui.StudioError("Studio is set to export separate clips")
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
            st._send(over, *ui.center(items[0][1]))
            time.sleep(.7)
        finally:
            if len(gui._export_dialogs(st)) == 2 and st.overlay() == over:
                st._send(over, x-round(140*scale), y+round(146*scale))
                time.sleep(.5)
        return method(st, False)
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


def read(st, selected, *, preview=False):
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

    export_range, export_method = method(st, selected, preview=preview)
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


def inspect(st, pid, clip_id, noise_reduction=None, watermark=None, ten_bit=None, panorama=None):
    if panorama and (clip_id is not None or watermark is not None):
        raise ValueError("Use a full timeline without watermark for panorama preview")
    player = Player(st, pid)
    if player.running():
        raise gui.StudioError("Pause Studio before inspecting the export settings")
    old = draft.summarize(draft.load(pid)[1])
    if clip_id is None:
        seconds = player.edges[-1] / player.fps
        gui.open_export_dialog(st)
    else:
        index = clip_menu.index_of(old, clip_id)
        clip = timeline.tracks(old)[0][index]
        start, end = clip["timeline"]
        seconds = end - start
        clip_menu.invoke(st, pid, old, clip_id, "export selected clips")
    try:
        if ui.identity(st)[3] != (pid,):
            raise gui.StudioError(ui.STALE)
        original_kind = bool(switches(st)[1][1])
        if panorama is not None and panorama != original_kind:
            gui._activate_export(st)
            gui.set_kind(st, panorama)
        state = ui.identity(st)
        _, initial = switches(st)
        try:
            configure(st, noise_reduction, watermark, ten_bit)
            settings = read(st, clip_id is not None, preview=True)
        finally:
            if ui.identity(st) != state:
                raise gui.StudioError(ui.STALE)
            if any(v is not None for v in (noise_reduction, watermark, ten_bit)):
                configure(st, bool(initial[2]), bool(initial[4]) if len(initial) == 5 else None, bool(initial[3]))
                if switches(st)[1] != initial:
                    raise gui.StudioError("Could not restore the initial export switches")
            if panorama is not None and panorama != original_kind:
                gui.set_kind(st, original_kind)
    finally:
        gui.cancel_export_dialog(st)
    if ui.editor(st, pid) != player.state or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": "preview", "clip_id": clip_id, "timeline_seconds": round(seconds, 3), **settings}
