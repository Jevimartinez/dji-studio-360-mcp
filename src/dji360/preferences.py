"""Studio's global preferences. Mutations use only the native checkboxes."""
from __future__ import annotations

import time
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
    return {"section": section, "status": status, "switches": current, "dialog_open": keep_open,
            "previous": previous[setting]["enabled"] if setting else None}
