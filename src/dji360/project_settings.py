"""Inspect or update the open editor's Project settings dialog."""
from __future__ import annotations

import time

from . import display, draft, gui, studio_ui as ui
from .playback import Player


def validate(names, pid, expected, name):
    if pid not in names:
        raise ValueError("Choose an existing project")
    if expected is not None and expected != names[pid]:
        raise ValueError("Project name changed. Read the current name first")
    if name is None:
        return
    if expected is None:
        raise ValueError("Confirm the current project name with expected_name")
    if (not name or name.strip() != name or len(name) > 64 or not name.isprintable()
            or any(ord(c) > 65535 or c in '<>:"/\\|?*' for c in name) or name.endswith(".")):
        raise ValueError("Use a printable project name of 1–64 characters without path separators")
    if any(n.casefold() == name.casefold() and i != pid for i, n in names.items()):
        raise ValueError("Choose a unique project name")


def names():
    return {p.id: p.name for p in draft.list_projects()}


def read(pid):
    return draft.summarize(draft.load(pid)[1])


def matches_ratio(text, ratio):
    return text.replace(".", ":").replace("-", ":") in (ratio, ratio.replace(":", ""))


def button(view, image, x, y, confirm):
    a, b = (151, 250) if confirm else (44, 148)
    key = "confirm still" if confirm else "cancel still"
    found = [ui.center(r) for t, r in view.ocr((x+a, y+245, x+b, y+292), 3, contrast=True, image=image)
             if gui.matches(key, t)]
    if len(found) != 1:
        raise gui.StudioError("Cannot verify the project settings buttons")
    return found[0]


class Dialog:
    def __init__(self, st, pid, name, ratio):
        self.st = st
        self.view = ui.surface(st)
        self.state = ui.identity(st)
        self.hwnd = self.view.overlay() or self.view.hwnd
        if (self.state[3] != (pid,) or self.view.s != .4 or len(self.state[-1]) != 1
                or self.hwnd == st.hwnd):
            raise gui.StudioError("Expected one Studio project dialog at 100% Windows scaling")
        fields = [(i, c) for i, c in ui.controls(self.view) if i["role"] == "Edit" and i["enabled"]]
        if len(fields) != 1 or fields[0][0].get("value") != name:
            raise gui.StudioError("Cannot match the open project name field")
        item, self.control = fields[0]
        self.x, self.y, r, b = item["box"]
        if (r-self.x, b-self.y) != (241, 28):
            raise gui.StudioError("Unexpected project name field size")
        self.verify(name, ratio)

    def check(self, menu=False):
        state = ui.identity(self.st)
        if (state[:-1] != self.state[:-1] or state[-1][:1] != self.state[-1]
                or len(state[-1]) != 1+menu or (self.view.overlay() or self.view.hwnd) != self.hwnd
                or self.view.rel(self.control)[:2] != (self.x, self.y)):
            raise gui.StudioError(ui.STALE)

    def verify(self, name, ratio):
        self.check()
        x, y = self.x, self.y
        image = self.view.shot()
        box = (x-91, y-64, x+269, y+308)
        lines = self.view.ocr(box, 3, image=image)
        if (not any(gui.matches("project", t) and abs(r[1]-y+50) <= 5 for t, r in lines)
                or self.control.GetValuePattern().Value != name):
            raise gui.StudioError("Cannot verify Project settings for the requested project")
        choices = [(t, r) for t, r in lines if abs(r[0]-x-8) <= 4 and abs(r[1]-y-98) <= 5]
        if not any(matches_ratio(t, ratio) for t, _ in choices):
            area = (x, y+89, x+100, y+117)
            if not any(matches_ratio(t, ratio) for q in (2, 3, 4)
                       for t, _ in self.view.ocr(area, q, image=image)):
                raise gui.StudioError("Cannot verify the project aspect ratio")
        self.cancel = button(self.view, image, x, y, False)
        self.confirm = button(self.view, image, x, y, True)
        self.check()

    def change_name(self, name):
        self.check()
        self.view._send(self.hwnd, self.x+110, self.y+14)
        time.sleep(.35)
        self.check()
        field = self.control.GetValuePattern()
        if not self.control.HasKeyboardFocus or self.control.IsPassword or field.IsReadOnly:
            raise gui.StudioError("Cannot verify the focused project name field")
        field.SetValue("")
        if field.Value != "":
            raise gui.StudioError("Cannot clear the project name field")
        for char in name:
            if (not self.control.HasKeyboardFocus or (self.view.overlay() or self.view.hwnd) != self.hwnd
                    or not gui._user32.PostMessageW(self.hwnd, 0x102, ord(char), 1)):
                raise gui.StudioError(ui.STALE)
            time.sleep(.025)
        time.sleep(.3)
        if field.Value != name:
            raise gui.StudioError("Studio rejected the requested name")

    def change_ratio(self, old, ratio):
        self.check()
        x, y = self.x, self.y
        self.view._send(self.hwnd, x+220, y+103, hover=.15)
        time.sleep(.65)
        self.check(menu=True)
        im = self.view.shot()
        marks = {r: (x+20, y+139+32*i) for i, r in enumerate(display.RATIOS)}
        if display.checked(im, marks, 1) != old:
            raise gui.StudioError("Unexpected project ratio check mark")
        target = marks[ratio][1]
        areas = ((x+28, y+125, x+78, y+284), (x-91, y+120, x+269, y+308),
                 (x+25, target-15, x+100, target+15))
        if not any(matches_ratio(t, ratio) and abs(ui.center(r)[1]-target) <= 4
                   for area in areas for q in (2, 2.5, 3, 4)
                   for t, r in self.view.ocr(area, q, image=im)):
            raise gui.StudioError("Cannot identify the requested project ratio")
        self.check(menu=True)
        self.view._send(self.hwnd, x+84, target, hover=.15)
        time.sleep(.65)
        self.check()

    def close(self, save):
        self.check()
        self.view._send(self.hwnd, *(self.confirm if save else self.cancel), hover=.12)
        for _ in range(16):
            time.sleep(.25)
            if not self.st.dialogs() and not self.st.overlay():
                return
        raise gui.StudioError("Project dialog still open. Inspect before retrying")


def change(st, pid, expected=None, name=None, ratio=None):
    original = names()
    validate(original, pid, expected, name)
    player = Player(st, pid)
    if player.running() or player.scale != 1:
        raise gui.StudioError("Use a paused editor at 100% Windows scaling")
    before = read(pid)
    current = ":".join(map(str, before["ratio"]))
    if current not in display.RATIOS or ratio is not None and ratio not in display.RATIOS:
        raise ValueError("Choose a Studio aspect ratio")
    name, ratio = name or original[pid], ratio or current
    save = (name, ratio) != (original[pid], current)
    backup = str(draft.backup(pid)) if save else None
    player.check()
    ui.open_settings(st, "project")
    dialog = Dialog(st, pid, original[pid], current)
    if ratio != current:
        dialog.change_ratio(current, ratio)
        dialog.verify(original[pid], ratio)
    if name != original[pid]:
        dialog.change_name(name)
    dialog.verify(name, ratio)
    if names() != original or read(pid) != before:
        raise gui.StudioError(ui.STALE)
    dialog.close(save)
    after = dict(before, ratio=list(map(int, ratio.split(":"))))
    for _ in range(25):
        time.sleep(.4)
        try:
            if names() == {**original, pid: name} and read(pid) == after:
                ui.editor(st, pid)
                return {"status": "verified" if save else "unchanged", "name": name, "ratio": ratio,
                        "project_id": pid, "backup": backup}
        except (ValueError, OSError):
            continue
    raise gui.StudioError(f"Unconfirmed project settings. Inspect the project before retrying. Backup: {backup}")


def duplicate(st, pid, expected_name, name):
    """Use Home's Duplicate and Rename commands, keeping the complete timeline."""
    original = names()
    validate(original, pid, expected_name, name)
    if not name or expected_name.casefold() == name.casefold():
        raise ValueError("Choose a new, distinct name for the duplicate")
    if draft.open_project_ids(require_explicit=True) or st.tabs():
        raise gui.StudioError("Close project tabs before duplicating a project on Home")
    before = draft.load_for_write(pid)[1]["data"]
    if names() != original:
        raise gui.StudioError(ui.STALE)
    copy_id = gui.duplicate_project(st, pid)
    try:
        current = names()
        if (copy_id in original or set(current) != set(original) | {copy_id}
                or any(current[i] != value for i, value in original.items())
                or draft.load_for_write(copy_id)[1]["data"] != before):
            raise gui.StudioError("The new copy or project list changed")
        if current[copy_id] != name:
            validate(current, copy_id, current[copy_id], name)
            gui.rename_project(st, copy_id, name)
        if (names() != {**original, copy_id: name} or draft.load_for_write(pid)[1]["data"] != before
                or draft.load_for_write(copy_id)[1]["data"] != before):
            raise gui.StudioError("The source or duplicate changed during verification")
    except Exception as exc:
        raise gui.StudioError(f"Studio created project {copy_id}. Inspect it before retrying. {exc}") from exc
    return {"status": "verified", "project_id": copy_id, "name": name, "source_project_id": pid}
