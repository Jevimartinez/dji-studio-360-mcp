"""Inspect Studio's export scope and settings before submitting a job."""
from __future__ import annotations

import re

from . import clip_menu, draft, gui, studio_ui as ui, timeline
from .playback import Player


def scope(values, selected):
    if selected and len(values) == 1 and gui.matches("individual clips", values[0]):
        return "selected_clip", "individual_clips"
    if (not selected and len(values) == 2 and gui.matches("entire timeline", values[0])
            and gui.matches("single clip", values[1])):
        return "timeline", "single_clip"
    raise gui.StudioError("Cannot verify the requested export range and method")


def read(st, selected):
    overlay, _ = gui._export_surface(st)
    pane, form = gui._form(st)
    checks = [k for k in pane.GetChildren() if k.ControlTypeName == "CheckBoxControl"]
    if (len(checks) != 5 or not gui.matches("video", checks[0].Name)
            or not gui.matches("panorama", checks[1].Name) or checks[2].Name or checks[3].Name
            or not gui.matches("watermark", checks[4].Name) or "EditControl" not in form):
        raise gui.StudioError("Unrecognized Studio export controls")
    states = [k.GetTogglePattern().ToggleState for k in checks]
    if states[:2] not in ([0, 1], [1, 0]) or any(t not in (0, 1) for t in states):
        raise gui.StudioError("Cannot verify Studio's export switches")
    x, y, right, bottom = st.rel(form["EditControl"])
    scale = st.s / .4
    if abs(bottom-y-30*scale) > 3 or y < st.rel(pane)[1]:
        raise gui.StudioError("Expected the top of Studio's export form")
    image = st.shot()

    def lines(area):
        return [t for t, _ in st.ocr(area, 3, image=image)]

    def region(top, end):
        return (x-round(2*scale), y+round(top*scale), right+round(scale), y+round(end*scale))

    area = region(81, 117 if selected else 159)
    export_range, method = scope(lines(area), selected)
    offset = 0 if selected else 44
    presets = lines((x, y+round((148+offset)*scale), right-round(63*scale), y+round((179+offset)*scale)))
    size = lines((x-round(317*scale), y+round(459*scale), x-round(79*scale), y+round(512*scale)))
    estimate = [s for s in size if re.fullmatch(r"\d+(?:[.,]\d+)?[KMG]B?", s, re.I)]
    fields = {key: gui._row_value(st, key) for key in ("resolution", "frame rate", "bitrate")}
    if not all(fields.values()) or gui._export_surface(st)[0] != overlay:
        raise gui.StudioError("Studio changed while reading export settings")
    return {"range": export_range, "method": method, "panorama": bool(states[1]),
            "name": form["EditControl"].GetValuePattern().Value,
            "configured_folder": str(gui.export_folder(panorama=bool(states[1]))),
            "preset_text": presets[0] if len(presets) == 1 else None,
            "estimated_size_text": estimate[0] if len(estimate) == 1 else None,
            "noise_reduction": bool(states[2]), "watermark": bool(states[4]), **fields}


def inspect(st, pid, clip_id):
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
        settings = read(st, clip_id is not None)
    finally:
        gui.cancel_export_dialog(st)
    if ui.editor(st, pid) != player.state or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": "preview", "clip_id": clip_id, "timeline_seconds": round(seconds, 3), **settings}
