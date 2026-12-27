"""Studio's global preferences. Use the native dialog for all changes."""
from __future__ import annotations

import re
import time
from collections import Counter
from pathlib import Path
from typing import Literal, get_args

from . import draft, gui, studio_ui as ui
from .playback import Player

Section = Literal["advanced", "paths", "cache", "media", "codecs", "environment"]
Setting = Literal["log_preview", "log_add_to_track", "hide_loop_merge_prompt",
                  "hardware_decode", "hardware_encode"]
SECTIONS = get_args(Section)
ROWS = {
    "advanced": (("usage_data", 85), ("quicklook", 210)),
    "media": (("log_preview", 87), ("log_add_to_track", 115), ("hide_loop_merge_prompt", 183)),
    "codecs": (("hardware_decode", 85), ("hardware_encode", 110)),
}
KEYS = {"log_preview": "auto_log_restore_preview", "log_add_to_track": "auto_log_restore_add_track",
        "hide_loop_merge_prompt": "loop_video_merge_no_remind",
        "hardware_decode": "hardware_decode_on", "hardware_encode": "hardware_encode_on"}


def general_value(path, key):
    """Read only one key from General. Never write the INI."""
    general = False
    values = []
    with path.open(encoding="utf-8-sig") as file:
        for line in file:
            if line.startswith("["):
                general = line.strip() == "[General]"
            name, sep, value = line.partition("=")
            if general and sep and name.strip() == key:
                values.append(value.strip().lower())
    if not values:
        return None  # Studio can omit a default until its first change.
    if len(values) != 1:
        raise gui.StudioError("Ambiguous Studio preference")
    return values[0]


def persisted(path, setting):
    value = general_value(path, KEYS[setting])
    if value is None:
        return None
    if value not in ("true", "false"):
        raise gui.StudioError("Expected a boolean Studio preference")
    return value == "true"


def validate(section, setting, enabled):
    if section not in SECTIONS or (setting is None) != (enabled is None):
        raise ValueError("Choose a settings section and provide both setting and enabled for a change")
    if setting is not None and (setting not in KEYS or setting not in dict(ROWS.get(section, ()))):
        raise ValueError("Choose a writable media or codecs preference in its own section")


def checkboxes(section, items):
    controls = sorted((i for i in items if i["role"] == "CheckBox"), key=lambda i: i["box"][1])
    rows = ROWS.get(section, ())
    if len(controls) != len(rows):
        raise gui.StudioError("Unexpected number of global settings switches")
    result = {}
    for (name, y), item in zip(rows, controls):
        if item["box"] != (137, y, 169, y+28) or type(item.get("checked")) is not bool:
            raise gui.StudioError("Unrecognized Studio checkbox")
        result[name] = {"enabled": item["checked"], "writable": item["enabled"] and name in KEYS}
    return result


def usage(view, image, y):
    """Treat the OCR estimate as unavailable when repeated reads disagree."""
    votes = Counter()
    for zoom in (3, 4, 5):
        labels = view.ocr((209, y-13, 270, y+13), zoom, image=image)
        if len(labels) != 1:
            continue
        label = labels[0][0].upper().replace(",", ".")
        if re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,2})?[KMGT]?B", label):
            votes[label] += 1
    return next((text for text, count in votes.items() if count >= 2), None)


def cache_controls(items):
    controls = sorted((i for i in items if i["role"] == "ComboBox"), key=lambda i: i["box"][1])
    if (len(controls) != 2 or any(i["box"] != (215, y, 439, y+28) or not i["enabled"] or not i.get("name")
                                  for y, i in zip((93, 236), controls))):
        raise gui.StudioError("Expected the two cache management menus")
    return controls


def cache_choices(items, lines, image, y, current):
    options = sorted((i for i in items if i["role"] == "ListItem"), key=lambda i: i["box"][1])
    if len(options) != 3 or len(lines) != 3:
        raise gui.StudioError("Cannot verify all cache management options")
    lines = sorted(lines, key=lambda entry: entry[1][1])
    choices, selected = [], []
    for index, (option, (text, box)) in enumerate(zip(options, lines)):
        top = y+36+32*index
        if (option["box"] != (219, top, 435, top+28) or not option["enabled"]
                or not top <= box[1] < box[3] <= top+28 or not text):
            raise gui.StudioError("Unexpected cache management row")
        choices.append(text)
        if image.crop((227, top+8, 243, top+20)).convert("L").getextrema()[1] > 170:
            selected.append(index)
    if (len(selected) != 1 or len(set(choices)) != 3
            or gui.norm_text(current).casefold() != gui.norm_text(choices[selected[0]]).casefold()):
        raise gui.StudioError("The checked cache option differs from the selector")
    choices[selected[0]] = current
    return choices


def cache_menu(dialog, controls, index, *, select=None, guard=None):
    """Read the three choices. Only a guarded edit may click a checked menu layout."""
    view = dialog.view
    control = controls[index]
    y = control["box"][1]
    area = (215, y+32, 439, y+132)

    def menu_open():
        windows = view.dialogs()
        return (ui.identity(dialog.st) == dialog.state and not view.overlay() and len(windows) == 1
                and view.rel(windows[0]) == area and ui.surface(dialog.st).hwnd == view.hwnd)

    def read():
        if not menu_open():
            raise gui.StudioError("Cannot verify the open cache menu")
        menu = view.shot()
        lines = view.ocr((243, area[1], 439, area[3]), 3, image=menu)
        return cache_choices([i for i, _ in ui.controls(view)], lines, menu, y, control["name"])

    dialog.check()
    if not dialog.active("cache") or cache_controls([i for i, _ in ui.controls(view)]) != controls:
        raise gui.StudioError(ui.STALE)
    view._send(view.hwnd, 423, y+14, hover=.15)
    time.sleep(.6)
    sent = False
    try:
        choices = read()
        if select is not None:
            if type(select) is not int or not 0 <= select <= 2 or not guard or choices != read():
                raise gui.StudioError(ui.STALE)
            guard(choices)
            if not menu_open():
                raise gui.StudioError(ui.STALE)
            sent = True
            view._send(view.hwnd, 340, y+50+32*select, hover=.14)
            time.sleep(.8)
    finally:
        if not sent and menu_open():
            view._send(view.hwnd, 423, y+14, hover=.15)
            time.sleep(.6)
    dialog.check()
    if not sent and cache_controls([i for i, _ in ui.controls(view)]) != controls:
        raise gui.StudioError("Cache management changed while inspecting the menu")
    return choices


def cache_limit(view, items, image, y):
    """Recognize the number only with the matching field position and unit."""
    matches = []
    for key, x, unit in (("limit_gb", 366, "gb"), ("age_days", 359, "días")):
        box = (x, y+36, x+48, y+60)
        for item in items:
            if item["role"] == "Edit" and item["box"] == box:
                matches.append((key, box, unit, item.get("value", "")))
    if not matches:
        return None, {}
    if len(matches) != 1:
        raise gui.StudioError("Ambiguous cache limit fields")
    key, box, unit, text = matches[0]
    labels = view.ocr((box[2]+1, y+35, 449, y+61), 2, image=image)
    if (re.fullmatch(r"[0-9]{1,5}", text) and len(labels) == 1 and labels[0][0].casefold() == unit):
        return box, {key: int(text)}
    return box, {}


def cache_report(dialog):
    """Inspect both native menus, leaving the active choices unchanged."""
    view = dialog.view
    dialog.check()
    items = [i for i, _ in ui.controls(view)]
    controls = cache_controls(items)
    image = view.shot()
    result = {}
    for index, key in enumerate(("resource", "system")):
        y = controls[index]["box"][1]
        box, limit = cache_limit(view, items, image, y)
        result[key] = {"mode": controls[index]["name"], **limit,
                       "usage_ocr": usage(view, image, y+(88 if box else 56)),
                       "options_ocr": cache_menu(dialog, controls, index)}
    return result


class Preferences:
    def __init__(self, st, pid):
        self.st = st
        self.view = ui.surface(st)
        self.state = ui.identity(st)
        if (self.state[3] != (pid,) or self.view.hwnd == st.hwnd or self.view.s != .4
                or self.view.shot().size != (468, 444)):
            raise gui.StudioError("Expected Global settings at 100% Windows scaling")
        self.check()

    def check(self):
        if (ui.identity(self.st) != self.state or ui.surface(self.st).hwnd != self.view.hwnd
                or self.view.overlay() or self.view.dialogs()
                or not any(gui.matches("global", t) for t, _ in self.view.ocr((95, 0, 410, 40), 3))):
            raise gui.StudioError(ui.STALE)

    def active(self, section):
        image = self.view.shot()
        y = 73+40*SECTIONS.index(section)
        return (image.convert("L").getpixel((13, y)) > 40 and
                any(gui.matches("settings "+section, t) for t, _ in
                    self.view.ocr((116, 45, 455, 89), 3, image=image)))

    def select(self, section):
        for _ in range(3):
            self.check()
            if self.active(section):
                return
            self.view._send(self.view.hwnd, 53, 73+40*SECTIONS.index(section), hover=.15)
            time.sleep(.6)
        if not self.active(section):
            raise gui.StudioError("Cannot verify the requested global settings page")

    def read(self, section):
        self.check()
        if not self.active(section):
            raise gui.StudioError(ui.STALE)
        return checkboxes(section, [i for i, _ in ui.controls(self.view)])

    def close(self):
        for _ in range(3):
            self.check()
            icon = self.view.shot().crop((440, 14, 452, 26)).convert("L")
            if not 10 <= sum(icon.histogram()[120:]) <= 40:
                raise gui.StudioError("Cannot identify the Close icon")
            self.view._send(self.view.hwnd, 446, 20, hover=.15)
            time.sleep(.7)
            if not self.st.dialogs() and not self.st.overlay():
                return
        raise gui.StudioError("Check Global settings before continuing")


def change(st, pid, section, setting=None, enabled=None, keep_open=False):
    validate(section, setting, enabled)
    player = Player(st, pid)
    if player.running() or player.scale != 1:
        raise gui.StudioError("Pause and use 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    ui.open_settings(st, "global")
    dialog = Preferences(st, pid)
    dialog.select(section)
    previous = dialog.read(section)
    status = "verified"
    current = previous
    details = {"cache": cache_report(dialog)} if section == "cache" else {}
    if section == "environment":
        details.update(detection_report(detection_snapshot(draft.DJI_ROOT / "setting.ini")))
    if setting:
        ini = draft.DJI_ROOT / "setting.ini"
        old = previous[setting]["enabled"]
        if not previous[setting]["writable"] or persisted(ini, setting) not in (None, old):
            raise gui.StudioError("Disabled preference or saved state differs from Studio")
        if old == enabled:
            status = "unchanged"
        else:
            expected = {**previous, setting: {"enabled": enabled, "writable": True}}
            for _ in range(3):
                if dialog.read(section) != previous or persisted(ini, setting) not in (None, old):
                    break
                dialog.view._send(dialog.view.hwnd, 144, dict(ROWS[section])[setting]+14, hover=.14)
                time.sleep(1)
                current = dialog.read(section)
                if current != previous:
                    break
            for _ in range(10):
                if current == expected and persisted(ini, setting) == enabled:
                    break
                time.sleep(.35)
                current = dialog.read(section)
            else:
                raise gui.StudioError("Unconfirmed global preference. Check the dialog before retrying")
    if not keep_open:
        dialog.close()
        ui.editor(st, pid)
    if draft.summarize(draft.load(pid)[1]) != before:
        raise gui.StudioError("The project changed while checking preferences")
    return {**details, "section": section, "status": status, "switches": current, "dialog_open": keep_open,
            "previous": previous[setting]["enabled"] if setting else None}


def restart_buttons(items, notice, captions):
    """Only recognize the verified Spanish auto-save and restart prompt."""
    boxes = sorted(i["box"] for i in items if i["role"] == "Button" and i["enabled"])
    expected = [(138, 279, 226, 307), (242, 279, 330, 307), (367, 169, 439, 197)]
    message = "".join(t.casefold() for t, _ in sorted(notice, key=lambda x: x[1][1]))
    message = message.replace("eiproyecto", "elproyecto")
    if (boxes != expected or len(captions) != 2 or message !=
            "djistudiosereiniciaráycomprobaráautomáticamenteelentornodefuncionamiento."
            "elproyectoseguardaráautomáticamente"):
        raise gui.StudioError("Cannot verify the Spanish environment restart notice")
    for box, label in zip(expected, ("Cancelar", "Reiniciar")):
        x, y, r, b = box
        if not any(t == label and x <= l < right <= r and y <= top < bottom <= b
                   for t, (l, top, right, bottom) in captions):
            raise gui.StudioError("Cannot identify the two restart buttons")
    return ui.center(expected[0]), ui.center(expected[1])


def restart_prompt(dialog):
    view = dialog.view
    popups = view.dialogs()
    if (len(popups) != 1 or popups[0].ClassName != "QQuickPopupItem"
            or view.rel(popups[0]) != (0, 0, 468, 444) or view.overlay()
            or ui.identity(dialog.st) != dialog.state or ui.surface(dialog.st).hwnd != view.hwnd):
        raise gui.StudioError(ui.STALE)
    image = view.shot()
    return restart_buttons([i for i, _ in ui.controls(view)], view.ocr((112, 125, 355, 260), 3, image=image),
                           view.ocr((125, 265, 341, 315), 3, contrast=True, image=image))


def single_instance(owner):
    """Studio can keep its unversioned launcher alive as the parent of the editor."""
    processes = {p.pid: p for p in draft.studio_processes()}
    if set(processes) == {owner}:
        return True
    if len(processes) != 2 or owner not in processes:
        return False
    editor = processes[owner]
    launcher = processes.get(editor.ppid())
    if not launcher or launcher.pid == owner:
        return False
    app = Path(editor.exe())
    parent = Path(launcher.exe())
    return (re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", app.parent.name) is not None
            and app.name == parent.name and app.parent.parent == parent.parent)


def check_idle(pid, owner, before):
    if (draft.open_project_ids(require_explicit=True) != [pid]
            or not single_instance(owner)
            or draft._db_rows("select id from composeList where state is null or state != 2")
            or draft.summarize(draft.load(pid)[1]) != before):
        raise gui.StudioError("Use one saved project, one Studio instance and a finished export queue")


def detection_snapshot(path):
    # The timestamp can be a serialized Qt value. Compare it locally without exposing it.
    return tuple(general_value(path, key) for key in
                 ("last_detected_date", "detect_spend_time", "detect_result", "detect_started", "start_by_detect"))


def detection_report(snapshot, previous=None):
    date, elapsed, result, started, by_check = snapshot
    known = result if result in ("success", "failed", "failure", "fail") else "unknown"
    if previous is None:
        return {"last_result": known}
    # Qt stores a calendar date. On a confirmed process restart the elapsed
    # run time can distinguish two successful checks on the same day.
    fresh = bool(date and (date, elapsed) != previous[:2] and started == by_check == "true"
                 and elapsed and elapsed.isdecimal() and known != "unknown")
    return {"check_result": known if fresh else "unverified"}


def after_restart(window, pid, before, previous, backup):
    from . import recovery

    result = {"status": "restarted", "project_id": pid, "backup": backup, "recovery_pending": None,
              "check_result": "unverified", "timeline_matches": None}
    for _ in range(12):
        time.sleep(.5)
        try:
            result.update(detection_report(detection_snapshot(draft.DJI_ROOT / "setting.ini"), previous))
            result["timeline_matches"] = draft.summarize(draft.load(pid)[1]) == before
            if window.tabs() and draft.open_project_ids() == [pid] and not window.dialogs():
                result["recovery_pending"] = False
            elif window.overlay() and window.dialogs():
                recovery.prompt(window, pid)
                result["recovery_pending"] = True
        except (OSError, RuntimeError, ValueError, gui.StudioError):
            continue
        if result["recovery_pending"] is not None:
            break
    return result


def environment(st, pid, restart=False):
    player = Player(st, pid)
    if player.running() or player.scale != 1:
        raise gui.StudioError("Pause and use 100% Windows scaling")
    owner = st.root().ProcessId
    before = draft.summarize(draft.load(pid)[1])
    check_idle(pid, owner, before)
    previous = detection_snapshot(draft.DJI_ROOT / "setting.ini")
    backup = str(draft.backup(pid)) if restart else None
    ui.open_settings(st, "global")
    dialog = Preferences(st, pid)
    dialog.select("environment")
    view = dialog.view
    buttons = [i["box"] for i, c in ui.controls(view) if i["role"] == "Button" and i["enabled"]
               and c.ClassName.startswith("IconTextButton_")]
    if (buttons != [(367, 169, 439, 197)] or not dialog.active("environment")
            or not any(t == "Comprob..." for t, _ in view.ocr((125, 44, 458, 210), 3))):
        raise gui.StudioError("Cannot identify the Spanish environment check button")
    dialog.check()
    view._send(view.hwnd, *ui.center(buttons[0]), hover=.15)
    time.sleep(.8)
    cancel, confirm = restart_prompt(dialog)
    check_idle(pid, owner, before)
    if restart_prompt(dialog) != (cancel, confirm):
        raise gui.StudioError(ui.STALE)
    if not restart:
        view._send(view.hwnd, *cancel, hover=.15)
        time.sleep(.8)
        dialog.check()
        dialog.close()
        player.check()
        check_idle(pid, owner, before)
        return {"status": "preview", "project_id": pid, "auto_save": True, "restart_required": True}
    check_idle(pid, owner, before)
    view._send(view.hwnd, *confirm, hover=.15)
    end = time.monotonic()+60
    while time.monotonic() < end:
        time.sleep(1)
        hwnd = gui._find_hwnd()
        if hwnd:
            next_owner = gui.uia.ControlFromHandle(hwnd).ProcessId
            if next_owner != owner and single_instance(next_owner):
                return after_restart(gui.Studio(hwnd), pid, before, previous, backup)
    raise gui.StudioError(f"Restart not verified. Inspect Studio before retrying. Backup: {backup}")
