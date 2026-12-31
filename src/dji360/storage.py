"""Read and change the two global folder settings through Studio's owned pickers."""
from __future__ import annotations

from pathlib import Path
import time
from typing import Literal

from win32com.shell import shell, shellcon

from . import draft, export_destination, gui, preferences, studio_ui as ui
from .playback import Player

Kind = Literal["drafts", "downloads"]
ROWS = {"drafts": (107, "Ubicacióndealmacenamientodelosborradores:"),
        "downloads": (191, "Rutadedescargapredeterminada")}


def address(caption):
    prefix, sep, location = caption.partition(": ")
    if prefix not in ("Dirección", "Address") or not sep or not location:
        raise gui.StudioError("Cannot identify the Windows folder address")
    if location in ("Descargas", "Downloads"):
        location = shell.SHGetKnownFolderPath(shellcon.FOLDERID_Downloads, 0, None)
    return export_destination.local_folder(location)


def matches(text, path):
    # Studio elides the middle. OCR also confuses a lowercase L with capital I.
    def normalized(value):
        return "".join(value.replace("\\", "/").split()).casefold().replace("l", "i")

    actual = normalized(str(path))
    shown = normalized(text).replace("…", "...")
    if "..." not in shown:
        return shown == actual
    left, _, right = shown.partition("...")
    return (len(left) >= 5 and len(right) >= 5 and len(actual) > len(left)+len(right)
            and actual.startswith(left) and actual.endswith(right))


def controls(dialog):
    dialog.check()
    if not dialog.active("paths"):
        raise gui.StudioError(ui.STALE)
    view = dialog.view
    buttons = sorted(i["box"] for i, _ in ui.controls(view)
                     if i["role"] == "Button" and i["enabled"] and i["box"][0] >= 110)
    if buttons != [(367, y-14, 439, y+14) for y, _ in ROWS.values()]:
        raise gui.StudioError("Expected both Edit buttons in Global settings")
    image = view.shot()
    lines = view.ocr((125, 49, 454, 223), 3, image=image)
    result = {}
    for kind, (y, heading) in ROWS.items():
        labels = [t for t, box in lines if abs(ui.center(box)[1]-(y-34)) <= 5 and abs(box[0]-137) <= 4]
        edits = [t for t, box in lines if abs(ui.center(box)[1]-y) <= 4 and abs(ui.center(box)[0]-403) <= 4]
        values = [t for t, box in lines if abs(ui.center(box)[1]-y) <= 5 and abs(box[0]-145) <= 4]
        if labels != [heading] or edits != ["Editar"] or len(values) != 1:
            raise gui.StudioError("Cannot identify the Spanish path settings and Edit controls")
        result[kind] = values[0]
    return result


def picker(dialog, kind, labels, guard, *, folder=None, expected=None, confirm=False):
    st, view = dialog.st, dialog.view
    if controls(dialog) != labels:
        raise gui.StudioError(ui.STALE)
    guard()
    dialog.check()
    view._send(view.hwnd, 403, ROWS[kind][0], hover=.15)
    for _ in range(24):
        time.sleep(.25)
        window = ui.file_dialog(st)
        if window:
            break
    if not window:
        raise gui.StudioError("Studio did not open a folder picker")
    hwnd = window.NativeWindowHandle

    def check():
        current = ui.file_dialog(st)
        if (not current or current.NativeWindowHandle != hwnd or current.ProcessId != dialog.state[1]
                or gui._user32.GetWindow(hwnd, 4) != view.hwnd or not gui.matches("select folder", current.Name)
                or st.overlay() or not window.Exists(.2)):
            raise gui.StudioError(ui.STALE)

    check()
    cancel = window.ButtonControl(AutomationId="2")
    if not cancel.Exists(2) or not gui.matches("cancel export", cancel.Name) or not cancel.IsEnabled:
        raise gui.StudioError("Cannot identify Cancel in the folder picker")
    submitted = False
    try:
        bar = window.ToolBarControl(AutomationId="1001")
        field = window.EditControl(AutomationId="1152")
        accept = window.ButtonControl(AutomationId="1")
        if (not bar.Exists(2) or not field.Exists(2) or field.IsPassword or not accept.Exists(2)
                or not gui.matches("select folder", accept.Name) or bar.ClassName != "ToolbarWindow32"):
            raise gui.StudioError("Cannot verify the folder picker controls")
        pattern = field.GetValuePattern()
        # A newly opened Windows picker can briefly show its previous location.
        for _ in range(12):
            state = (bar.Name, pattern.Value)
            time.sleep(.35)
            check()
            if state != (bar.Name, pattern.Value) or not state[0]:
                continue
            try:
                previous = address(state[0])
            except (ValueError, gui.StudioError):
                continue
            if matches(labels[kind], previous):
                break
        else:
            raise gui.StudioError("The picker address and Studio path disagree")
        if expected is not None and previous != expected:
            raise gui.StudioError("The storage folder changed. Preview it again")
        if folder is not None and folder != previous:
            requested = str(folder).rstrip("\\") + "\\"
            pattern.SetValue(requested)
            for delay in (.15, .4):
                time.sleep(delay)
                check()
                if bar.Name != state[0] or pattern.Value != requested:
                    raise gui.StudioError("The folder field changed. Preview again")
            if confirm:
                guard()
                check()
                if (not accept.IsEnabled or not gui.matches("select folder", accept.Name)
                        or export_destination.local_folder(folder) != folder
                        or bar.Name != state[0] or pattern.Value != requested):
                    raise gui.StudioError(ui.STALE)
                submitted = True
                if not accept.GetInvokePattern().Invoke():
                    raise gui.StudioError("Inspect the global folder setting before retrying")
    finally:
        if not submitted:
            check()
            if not cancel.IsEnabled or not gui.matches("cancel export", cancel.Name):
                raise gui.StudioError(ui.STALE)
            cancel.GetInvokePattern().Invoke()
        for _ in range(24):
            time.sleep(.25)
            if not ui.file_dialog(st):
                time.sleep(.55)
                break
        dialog.check()
    return previous


def change(st, pid, kind, folder=None, expected_folder=None, confirm=False):
    if (kind not in ROWS or type(confirm) is not bool or confirm != (expected_folder is not None)
            or confirm and folder is None):
        raise ValueError("Choose drafts or downloads. Preview first, then confirm both folder and expected_folder")
    new = export_destination.local_folder(folder) if folder is not None else None
    expected = export_destination.local_folder(expected_folder) if expected_folder is not None else None
    player = Player(st, pid)
    frame = player.frame()
    if player.running() or player.scale != 1:
        raise gui.StudioError("Pause at 100% Windows scaling")
    original = draft.load(pid)
    before = draft.summarize(original[1])
    catalog = draft._db_rows("select id, projectPath from project_draft_v2 order by id")

    def guard():
        preferences.check_idle(pid, player.state[1], before)
        if (draft._db_rows("select id, projectPath from project_draft_v2 order by id") != catalog
                or draft.load(pid) != original):
            raise gui.StudioError("Inspect the project locations and saved timeline before continuing")

    guard()
    ui.open_settings(st, "global")
    dialog = preferences.Preferences(st, pid)
    dialog.select("paths")
    try:
        labels = controls(dialog)
        old = picker(dialog, kind, labels, guard, folder=new, expected=expected, confirm=confirm)
        current = controls(dialog)
        edited = confirm and old != new
        expected_labels = dict(labels)
        if edited:
            expected_labels[kind] = current[kind]
        if current != expected_labels:
            raise gui.StudioError("Unexpected change to Studio's global paths")
        guard()
    finally:
        if not ui.file_dialog(st) and not dialog.view.dialogs() and not dialog.view.overlay():
            dialog.close()
    player.check()
    guard()
    actual = old
    if edited:
        # Reopen the settings window so the picker starts from the committed location.
        ui.open_settings(st, "global")
        dialog = preferences.Preferences(st, pid)
        dialog.select("paths")
        try:
            actual = picker(dialog, kind, current, guard, expected=new)
        finally:
            if not ui.file_dialog(st) and not dialog.view.dialogs() and not dialog.view.overlay():
                dialog.close()
        player.check()
        guard()
    if player.frame() != frame or player.running():
        raise gui.StudioError("Check playback and the current folder before retrying")
    status = "verified" if edited or new is None else "unchanged" if old == new else "preview"
    result = dict(status=status, kind=kind, persistent=True, configured_folder=str(actual))
    if new is not None:
        result.update(folder=str(new), expected_folder=str(old))
    return result
