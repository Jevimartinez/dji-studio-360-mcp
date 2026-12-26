"""Use Studio's folder picker and verify the corresponding queue paths."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import time

import win32file

from . import draft, export_controls, gui, media, studio_ui as ui
from .playback import Player


def local_folder(folder):
    path = Path(folder)
    if (not path.is_absolute() or len(path.drive) != 2 or ".." in path.parts
            or win32file.GetDriveType(path.anchor) not in (2, 3, 6)):
        raise ValueError("Choose an existing folder on a local drive")
    for parent in (*reversed(path.parents), path):
        if os.path.lexists(parent) and os.lstat(parent).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Use the local folder directly without links or junctions")
    if media.local_path(path) != path or not path.is_dir():
        raise ValueError("Choose an existing local directory")
    return path


def preferences():
    return (gui.export_folder(), gui.export_folder(panorama=True))


def check_destination(panorama, expected_folder):
    current = gui.export_folder(panorama=panorama)
    if expected_folder is not None and current != Path(expected_folder):
        raise gui.StudioError("Studio's export folder changed. Check dji_export_folder before submitting")
    return current


def job_matches(job, folder, name, selected):
    if selected:
        count = len(selected["clips"]) if "clips" in selected else 1
        return (job.get("fragment_count") == count and bool(job.get("output_folder"))
                and Path(job["output_folder"]) == folder / name)
    return "output_folder" not in job and Path(job["output"]) == folder / (name+".mp4")


def button(st, panorama):
    gui._export_surface(st)
    if bool(export_controls.switches(st)[1][1]) != panorama:
        raise gui.StudioError("Unexpected export type")
    pane, form = gui._form(st)
    x, y, right, bottom = st.rel(form["EditControl"])
    a, b, c, d = st.rel(pane)
    if (st.s != .4 or not a <= x < right <= c or not b <= y < bottom < y+76 <= d
            or abs(bottom-y-30) > 2 or right-x < 150):
        raise gui.StudioError("Show the top of Studio's export form at 100% Windows scaling")
    labels = st.ocr((right-59, y+43, right+3, y+76), 4)
    if len(labels) != 1 or not gui.matches("change folder", labels[0][0]):
        raise gui.StudioError("Cannot identify the Change button beside the export path")
    return ui.center(labels[0][1])


def pick(st, pid, panorama, new, before, summary):
    """Studio updates the regular preference immediately, even in the panorama dialog."""
    state = ui.identity(st)
    point = button(st, panorama)
    if (state[3] != (pid,) or preferences() != before or local_folder(new) != new
            or draft.summarize(draft.load(pid)[1]) != summary or button(st, panorama) != point):
        raise gui.StudioError(ui.STALE)
    try:
        ui.choose_folder(st, state, point, new)
    except ui.FolderPickerNotOpened:
        # Retry only Change, never a confirmation or a partially completed selection.
        if ui.file_dialog(st) or ui.identity(st) != state:
            raise gui.StudioError(ui.STALE)
        gui._activate_export(st)
        if (button(st, panorama) != point or local_folder(new) != new or preferences() != before
                or draft.summarize(draft.load(pid)[1]) != summary or ui.file_dialog(st)):
            raise gui.StudioError(ui.STALE)
        ui.choose_folder(st, state, point, new)
    for _ in range(24):
        current = preferences()
        if current == (new, before[1]) or panorama and current == (before[0], new):
            if bool(export_controls.switches(st)[1][1]) == panorama:
                return current
            break
        time.sleep(.25)
    raise gui.StudioError("Unconfirmed destination. Read both export folders before retrying")


def choose(st, pid, new, before, summary):
    gui.open_export_dialog(st)
    try:
        gui._activate_export(st)
        gui.set_kind(st, False)
        pick(st, pid, False, new, before, summary)
    finally:
        if not ui.file_dialog(st) and draft.open_project_ids() == [pid]:
            gui.cancel_export_dialog(st)


def change(st, pid, panorama=False, folder=None, expected_folder=None, confirm=False):
    if confirm and (folder is None or expected_folder is None):
        raise ValueError("Confirm both folder and expected_folder from the preview")
    player = Player(st, pid)
    frame = player.frame()
    if player.running():
        raise gui.StudioError("Pause the timeline before inspecting export folders")
    before = preferences()
    index = int(panorama)
    current = before[index]
    if expected_folder is not None and Path(expected_folder) != current:
        raise gui.StudioError("The configured folder changed. Preview the destination again")
    result = {"panorama": panorama, "configured_folder": str(current), "persistent": True}
    if folder is None:
        return {**result, "status": "verified"}
    new = local_folder(folder)
    if new == current:
        return {**result, "status": "unchanged"}
    if not confirm:
        return {**result, "status": "preview", "expected_folder": str(current), "folder": str(new),
                "requires_export": panorama, "apply_with": "dji_export" if panorama else "dji_export_folder"}
    if panorama:
        raise ValueError("A panoramic folder requires dji_export with panorama=true and output_folder")
    if player.scale != 1:
        raise gui.StudioError("Use 100% Windows scaling for the export folder picker")
    original = draft.summarize(draft.load(pid)[1])
    choose(st, pid, new, before, original)
    after = preferences()
    player.check()
    if after[index] != new or after[1-index] != before[1-index]:
        raise gui.StudioError("Studio changed during folder selection. Check both destinations before exporting")
    if player.running() or player.frame() != frame or draft.summarize(draft.load(pid)[1]) != original:
        raise gui.StudioError("Studio saved the folder, but the timeline or playback position changed. "
                              "Inspect the project before exporting")
    return {**result, "status": "verified", "previous_folder": str(current), "configured_folder": str(new)}
