"""Native Adjust > Basic > Color Recovery > Custom LUT on a selected video clip."""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Literal

from . import curves, draft, framing, gui, image_controls, labels, log_recovery, luts, recovery_tables as tables
from . import studio_ui as ui, timeline

Action = Literal["list", "import", "apply", "delete"]
Route = Literal["plus", "menu"]


def validate(action, clip_id, file, name, route, confirm, expected_sha256):
    if action == "delete" and confirm:
        if not isinstance(expected_sha256, str) or not re.fullmatch("[a-f0-9]{64}", expected_sha256):
            raise ValueError("Supply the sha256 from the recovery LUT delete preview")
    elif expected_sha256 is not None:
        raise ValueError("Only confirmed deletion accepts expected_sha256")
    if action not in ("list", "import", "apply", "delete") or (action == "list") != (clip_id is None) or clip_id == "":
        raise ValueError("Supply the selected video clip ID for import, apply or delete only")
    if (action == "import") != (file is not None) or (action in ("apply", "delete")) != (name is not None):
        raise ValueError("Supply a local file for import or an installed name for apply or delete")
    if route is not None and (action != "import" or route not in ("plus", "menu")):
        raise ValueError("Only import accepts a route")
    if action == "list" and confirm:
        raise ValueError("Listing LUTs does not accept confirmation")
    if name is not None:
        tables.checked_name(name)


def caption(text, names):
    """Match one visible row, rejecting duplicate stems and ambiguous OCR prefixes."""
    short = text.endswith(("...", "…"))
    key = luts.caption_key(text)
    if short and len(key) < 4:
        return None
    hits = [n for n in names if (luts.caption_key(n).startswith(key) if short else luts.caption_key(n) == key)]
    return hits[0] if len(hits) == 1 else None


def row_point(st, area, names, name):
    left, top, right, bottom = area
    lines = st.ocr((left+140, top+34, left+222, bottom-1), 3)
    hits = []
    for text, box in lines:
        x, y = ui.center(box)
        if (abs(box[0]-left-149) <= 4 and top+48 <= y <= bottom-15
                and caption(text, names) == name):
            hits.append((x, y))
    if len(hits) > 1:
        raise gui.StudioError("Ambiguous recovery LUT rows")
    return hits[0] if hits else None


def picker_controls(st, dialog):
    """Windows may expose Open as either a button or a split button for the same route."""
    if (dialog.ProcessId != st.root().ProcessId or not gui.matches("open", dialog.Name)
            or not dialog.Exists(.2)):
        raise gui.StudioError("Expected Studio's Open dialog")
    children = dialog.GetChildren()
    types = [c for c in children if c.ControlTypeName == "ComboBoxControl" and c.AutomationId == "1136"]
    buttons = [c for c in children if c.ControlTypeName in ("ButtonControl", "SplitButtonControl")
               and c.AutomationId == "1"
               and gui.matches("open", c.Name) and c.IsEnabled]
    edit = dialog.EditControl(AutomationId="1148")
    if (len(types) != 1 or len(buttons) != 1 or not edit.Exists(1) or edit.IsPassword or not edit.IsEnabled
            or not types[0].GetValuePattern().Value.lower().endswith("(*.cube *.3dl)")):
        raise gui.StudioError("Cannot verify the Color Recovery file picker")
    return edit.GetValuePattern(), buttons[0]


def pick(st, pid, path, data, names, document):
    deadline = time.monotonic()+8
    while not (dlg := ui.file_dialog(st)) and time.monotonic() < deadline:
        time.sleep(.25)
    if not dlg or draft.open_project_ids() != [pid]:
        raise gui.StudioError("Expected the recovery LUT picker")
    field, _ = picker_controls(st, dlg)
    field.SetValue(str(path))
    current = ui.file_dialog(st)
    if (not current or current.NativeWindowHandle != dlg.NativeWindowHandle
            or draft.open_project_ids() != [pid] or draft.load(pid)[1]["data"] != document["data"]
            or tables.catalog() != names or luts.read(path) != data):
        raise gui.StudioError(ui.STALE)
    field, button = picker_controls(st, current)
    if field.Value != str(path) or not button.GetInvokePattern().Invoke():
        raise gui.StudioError("Studio rejected the recovery LUT file")


def verified(old, new, idx, custom_id):
    """Studio must link the requested table to this shot without changing any other shot."""
    expected = deepcopy(old)
    try:
        original, clips = timeline.layer_video(expected), timeline.layer_video(new)
    except gui.StudioError:
        return False
    if not 0 <= idx < len(original) or len(clips) != len(original):
        return False
    saved = clips[idx].get("log_recovery")
    if not custom_id or saved != {"custom_id": custom_id, "profile": None, "linked": True,
                                  "manual": True, "enabled": True, "factor": 1}:
        return False
    shot = original[idx]
    shot.update(log_recovery=saved, dlogm_lut=True)
    return expected == new


class Panel:
    def __init__(self, st, pid, clip_id, names):
        player, old, _, idx = image_controls.image_panel(st, pid, clip_id, "adjust", allow_flat=True)
        if player.scale != 1:
            raise gui.StudioError("Use 100% Windows scaling for Color Recovery LUTs")
        curves.tab(st, pid, "basic")
        image_controls.scroll_image(st, player, bottom=False)
        self.st, self.pid, self.player = st, pid, player
        self.names, self.old, self.idx, self.clip_id = names, old, idx, clip_id
        self.document = draft.load(pid)[1]
        self.initial = log_recovery.read_panel(st)
        (x, y), enabled, _ = self.initial[0]
        if not enabled:
            raise ValueError("Enable Color Recovery before using its custom LUT menu")
        if draft.summarize(self.document) != old:
            raise gui.StudioError(ui.STALE)
        self.frame = player.frame()
        self.area = x, y+59, x+256, y+335
        self.popup = (*player.state[:-1], (self.area,))
        self.arrow = x+210, y+43
        self.plus = x+244, y+43
        self.guard()

    def menu(self):
        dialogs = self.st.dialogs()
        if (len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
                or ui.identity(self.st) != self.popup):
            raise gui.StudioError("Unexpected recovery LUT menu")

    def guard(self, popup=False, *, names=None, applied=None):
        if popup:
            self.menu()
        else:
            self.player.check()
        if (self.player.running() or self.player.frame() != self.frame
                or framing.layer_selection(self.st, self.player, self.old if applied is None else applied)[1] != [self.idx]
                or tables.catalog() != (self.names if names is None else names)
                or applied is None and draft.load(self.pid)[1]["data"] != self.document["data"]
                or not popup and applied is None and log_recovery.read_panel(self.st) != self.initial):
            raise gui.StudioError(ui.STALE)

    def close(self):
        for _ in range(3):
            if ui.file_dialog(self.st) or ui.identity(self.st) != self.popup:
                return
            self.menu()
            self.st._send(self.st.hwnd, *self.arrow, hover=.1)
            time.sleep(.6)
        if self.st.dialogs():
            raise gui.StudioError("Studio kept the Color Recovery menu open")

    @contextmanager
    def custom(self):
        st = self.st
        left, top, _, bottom = self.area
        for _ in range(3):
            self.guard()
            st._send(st.hwnd, *self.arrow, hover=.1)
            time.sleep(.65)
            if st.dialogs() or st.overlay():
                break
        self.menu()
        try:
            st.wheel(left+55, top+180, 8)
            time.sleep(.7)
            for _ in range(3):
                self.menu()
                lines = st.ocr((left, top+34, left+104, bottom-1), 3)
                log_recovery.mode_category(lines, self.area, "auto")
                text, box = lines[0]
                if (not labels.key(text).startswith(("lutpersonaliz", "customlut"))
                        or abs(ui.center(box)[1]-top-50) > 3):
                    raise gui.StudioError("Cannot identify the Custom LUT category")
                if st.shot().getpixel((left+8, top+50))[0] > 40:
                    break
                self.menu()
                st._send(st.hwnd, *ui.center(box), hover=.13)
                time.sleep(.7)
            self.guard(True)
            if st.shot().getpixel((left+8, top+50))[0] <= 40:
                raise gui.StudioError("Cannot confirm the Custom LUT category")
            yield
        finally:
            self.close()

    def locate(self, name):
        left, top, _, _ = self.area
        for step in (0, 12, *([-1]*min(len(self.names), 48))):
            self.menu()
            if step:
                self.st.wheel(left+186, top+180, step)
                time.sleep(.65)
                self.menu()
            point = row_point(self.st, self.area, self.names, name)
            if point:
                return point
            if len(self.names) <= 5 and step:
                break
        raise gui.StudioError("Cannot locate a unique visible LUT row. Check for similar filenames.")

    def finish_import(self, name):
        # The picker can exit before Studio reopens the Log menu. A single
        # empty dialog list is not enough to conclude that the editor is ready.
        expected = (*self.names, name)
        quiet = 0
        for _ in range(12):
            time.sleep(.25)
            if ui.file_dialog(self.st):
                quiet = 0
                continue
            live = ui.identity(self.st)
            if live == self.popup:
                self.guard(True, names=expected)
                self.close()
                quiet = 0
            elif live == self.player.state:
                quiet += 1
                if quiet == 4:
                    self.guard(names=expected)
                    return
            else:
                raise gui.StudioError(ui.STALE)
        raise gui.StudioError("Check the imported LUT and close the Color Recovery menu")

    def add(self, path, data, route):
        st = self.st
        left, top, right, _ = self.area

        def open_file():
            for _ in range(3):
                self.guard(route == "menu")
                point = self.plus
                if route == "menu":
                    opts = st.ocr((left+140, top+36, right, top+64), 3)
                    if len(opts) != 1 or not labels.key(opts[0][0]).startswith(("importarlut", "importlut", "importcustom")):
                        raise gui.StudioError("Cannot verify Import LUT in the Log menu")
                    point = ui.center(opts[0][1])
                    self.menu()
                if ui.file_dialog(st) or luts.read(path) != data:
                    raise gui.StudioError(ui.STALE)
                st._send(st.hwnd, *point, hover=.15)
                time.sleep(1)
                if ui.file_dialog(st):
                    break
            pick(st, self.pid, path, data, self.names, self.document)
            end = time.monotonic()+15
            while time.monotonic() < end:
                time.sleep(.5)
                if ui.file_dialog(st):
                    continue
                try:
                    current = tables.catalog()
                    if current == self.names:
                        continue
                    if current != (*self.names, path.name):
                        break
                    if tables.content(path.name) == data:
                        return
                except (OSError, ValueError, gui.StudioError):
                    continue
            raise gui.StudioError("Unconfirmed recovery LUT import. Inspect the library before retrying.")

        if route == "menu":
            with self.custom():
                open_file()
        else:
            open_file()
        self.finish_import(path.name)

    def apply(self, name, data, custom_id):
        st = self.st
        with self.custom():
            point = self.locate(name)
            for _ in range(3):
                self.guard(True)
                if tables.content(name) != data or row_point(st, self.area, self.names, name) != point:
                    raise gui.StudioError(ui.STALE)
                self.menu()
                st._send(st.hwnd, *point, hover=.13)
                time.sleep(.85)
                if not st.dialogs():
                    break
        end = time.monotonic()+15
        while time.monotonic() < end:
            time.sleep(.45)
            self.player.check()
            saved = draft.load(self.pid)[1]
            new = draft.summarize(saved)
            if new == self.old:
                continue
            if (not verified(self.old, new, self.idx, custom_id) or tables.content(name) != data
                    or not log_recovery.preserved(self.document, saved, self.clip_id)
                    or draft.dashboard_controls(saved, include_source=True)
                    != draft.dashboard_controls(self.document, include_source=True)
                    or draft.watermark_summary(saved) != draft.watermark_summary(self.document)):
                break
            self.guard(applied=new)
            anchor, enabled, mode = log_recovery.panel(st)
            if (enabled and anchor == self.initial[0][0] and tables.matches_mode(name, self.names, mode)
                    and draft.load(self.pid)[1]["data"] == saved["data"]):
                return
        raise gui.StudioError("Unconfirmed recovery LUT. Inspect Color Recovery before retrying.")

    def delete(self, name, data, checked, backup):
        st = self.st
        left, top, right, bottom = self.area
        expected = tuple(n for n in self.names if n != name)
        with self.custom():
            point = self.locate(name)
            y = point[1]

            def verify_row(*, menu_open=False):
                self.guard(True)
                current = row_point(st, self.area, self.names, name)
                # The ellipsis menu changes the contrast of the same caption.
                # Require the unique name again and keep the original click targets.
                if (current is None or not menu_open and current != point
                        or abs(current[0]-point[0]) > 3 or abs(current[1]-y) > 1
                        or tables.content(name) != data or luts.read(backup) != data):
                    raise gui.StudioError(ui.STALE)

            def delete_row():
                self.menu()
                options = st.ocr((left+168, y+11, right, y+45), 3)
                if len(options) == 1 and labels.key(options[0][0]) in ("eliminar", "delete"):
                    a, b = ui.center(options[0][1])
                    if abs(a-left-207) <= 8 and abs(b-y-30) <= 4:
                        return a, b
                return None

            if y+45 > bottom or delete_row():
                raise gui.StudioError("Cannot safely open the recovery LUT row menu")
            for _ in range(3):
                verify_row()
                self.menu()
                st._send(st.hwnd, left+227, y, hover=.15)
                time.sleep(.8)
                button = delete_row()
                if button:
                    break
            if not button:
                raise gui.StudioError("Cannot identify Delete in the recovery LUT menu")
            # This action removes a shared directory immediately, without a second prompt.
            if tables.references(name) != (0, checked):
                raise gui.StudioError(ui.STALE)
            verify_row(menu_open=True)
            if delete_row() != button:
                raise gui.StudioError(ui.STALE)
            self.menu()
            st._send(st.hwnd, *button, hover=.15)
            time.sleep(1)
        self.guard(names=expected)
        if (tables.root() / name).exists() or luts.read(backup) != data:
            raise gui.StudioError("Unconfirmed removal from the recovery LUT catalog")


def change(st, pid, action="list", clip_id=None, file=None, name=None, route=None, confirm=False,
           expected_sha256=None):
    validate(action, clip_id, file, name, route, confirm, expected_sha256)
    ui.editor(st, pid)
    names = tables.catalog()
    if action == "list":
        return {"status": "listed", "shared_library": True,
                "entries": [{"name": n, "custom_id": draft.recovery_id("LOG_CUSTOM/"+n)} for n in names]}
    result = {"action": action, "clip_id": clip_id, "shared_library": action in ("import", "delete")}
    if action == "import":
        path, data, info = tables.source(file)
        route = route or "plus"
        result.update(info, route=route)
        if tables.import_status(path.name, data, names) == "already listed":
            return dict(result, status="already listed")
    else:
        if name not in names:
            raise ValueError("Choose an installed Color Recovery LUT")
        data = tables.content(name)
        result.update(tables.describe(name, data))
    panel = Panel(st, pid, clip_id, names)
    if action == "apply" and verified(panel.old, panel.old, panel.idx, result["custom_id"]):
        if not tables.matches_mode(name, names, panel.initial[0][2]):
            raise gui.StudioError("The live Log mode differs from the saved custom LUT")
        return dict(result, status="unchanged")
    if action == "delete":
        used, checked = tables.references(name)
        result.update(referencing_projects=used, checked_projects=checked)
        panel.guard()
        if confirm and (expected_sha256 != result["sha256"] or used or not checked):
            raise gui.StudioError("The recovery LUT changed or a saved project may still reference it")
    if not confirm:
        return dict(result, status="preview")
    if action == "delete":
        table_backup = luts.backup_table(data, Path(name).suffix.lower())
        try:
            panel.delete(name, data, checked, table_backup)
        except Exception as exc:
            raise gui.StudioError(f"{exc}. Inspect the recovery LUT library. Table backup: {table_backup}") from exc
        return dict(result, status="verified", backup=str(table_backup))
    if action == "apply":
        log_recovery.recovery_nodes(panel.document, clip_id)
    backup = str(draft.backup(pid))
    try:
        if action == "import":
            panel.add(path, data, route)
        else:
            panel.apply(name, data, result["custom_id"])
        return dict(result, status="verified", backup=backup)
    except Exception as exc:
        raise gui.StudioError(f"{exc}. Check the shared library and the shot. Draft backup: {backup}") from exc
