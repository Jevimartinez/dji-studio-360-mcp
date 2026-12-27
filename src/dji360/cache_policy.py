"""Studio's global CacheCleaner controls. Never write the INI or invoke the trash buttons."""
from __future__ import annotations

import hashlib
import json
import re
import time
from copy import deepcopy
from typing import Literal, get_args

from . import draft, gui, preferences as prefs, studio_ui as ui
from .playback import Player

Cache = Literal["resource", "system"]
Mode = Literal["off", "size", "age"]
CACHES = get_args(Cache)
MODES = get_args(Mode)
CODES = {0: "off", 3: "size", 1: "age"}
LABELS = ("deshabilitarborradoautomático", "borrarportamaño", "borrarportiempo")
LIMITS = {"size": "limit_gb", "age": "age_days"}


def saved(path):
    """Include inactive limits so a mode preview describes what Studio will enable."""
    keys = {f"{cache}_{field}" for cache in CACHES for field in ("mode", "maxBytes", "ageDays", "maxCount")}
    values = {}
    active = False
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("["):
            active = line.strip() == "[CacheCleaner]"
        key, sep, text = line.partition("=")
        key = key.strip()
        if active and sep and key in keys:
            if key in values or not re.fullmatch(r"-?[0-9]{1,18}", text.strip()):
                raise gui.StudioError("Ambiguous cache preference")
            values[key] = int(text)
    if values.keys() != keys:
        raise gui.StudioError("Studio has not saved both complete cache policies")
    policies = {}
    for cache in CACHES:
        mode = CODES.get(values[cache+"_mode"])
        size, remainder = divmod(values[cache+"_maxBytes"], 2**30)
        age = values[cache+"_ageDays"]
        if (not mode or remainder or size <= 0 or age <= 0 or values[cache+"_maxCount"] != -1):
            raise gui.StudioError("Unrecognized Studio cache policy")
        policies[cache] = dict(mode=mode, limit_gb=size, age_days=age)
    return policies


def validate(cache, mode, limit_gb, age_days, confirm, expected_revision, accept_cleanup):
    if type(confirm) is not bool or type(accept_cleanup) is not bool:
        raise ValueError("Confirm changes and cleanup consent with booleans")
    if cache not in CACHES or mode is not None and mode not in MODES:
        raise ValueError("Choose a cache and a supported cleanup mode")
    if (mode is not None) + (limit_gb is not None) + (age_days is not None) != 1:
        raise ValueError("Change just one of mode, limit_gb or age_days")
    for value in (limit_gb, age_days):
        if value is not None and (type(value) is not int or not 1 <= value <= 99999):
            raise ValueError("Use a positive whole number of up to five digits")
    if (confirm and not expected_revision) or (not confirm and (expected_revision is not None or accept_cleanup)):
        raise ValueError("Preview first, then confirm with the returned expected_revision")


def plan(pid, owner, previous, cache, mode, limit_gb, age_days):
    expected = deepcopy(previous)
    old, new = previous[cache], expected[cache]
    if mode is not None:
        new["mode"] = mode
        cleanup = mode != "off" and mode != old["mode"]
    else:
        key = "limit_gb" if limit_gb is not None else "age_days"
        if LIMITS.get(old["mode"]) != key:
            raise ValueError("Select the matching cache mode before editing its active limit")
        new[key] = limit_gb if limit_gb is not None else age_days
        cleanup = new[key] < old[key]
    payload = json.dumps([pid, owner, previous, cache, mode, limit_gb, age_days], sort_keys=True)
    revision = hashlib.sha256(payload.encode()).hexdigest()
    result = dict(cache=cache, previous=old, requested=new, already_set=old == new,
                  expected_revision=revision, requires_cleanup_consent=cleanup)
    if cleanup:
        result["warning"] = "Studio may automatically remove cached files. Project Undo cannot restore them."
    return result, expected


def normalize(text):
    return gui.norm_text(text).casefold()


def inspect(dialog, policies):
    """Bind the two file entries to their visible selectors and active numeric fields."""
    dialog.check()
    if not dialog.active("cache"):
        raise gui.StudioError(ui.STALE)
    view = dialog.view
    pairs = ui.controls(view)
    items = [i for i, _ in pairs]
    controls = prefs.cache_controls(items)
    image = view.shot()
    fields = {}
    for name, control in zip(CACHES, controls):
        policy = policies[name]
        mode = policy["mode"]
        if normalize(control["name"]) != LABELS[MODES.index(mode)]:
            raise gui.StudioError("The saved policy and Studio selector disagree")
        box, value = prefs.cache_limit(view, items, image, control["box"][1])
        if mode == "off":
            if box:
                raise gui.StudioError("Unexpected limit on a disabled cache")
            continue
        key = LIMITS[mode]
        if value != {key: policy[key]}:
            raise gui.StudioError("Check the saved cache limit, displayed value and unit")
        fields[name], = [c for i, c in pairs if i["role"] == "Edit" and i["box"] == box]
    if len(fields) != sum(i["role"] == "Edit" for i in items):
        raise gui.StudioError("Unexpected input on the cache page")
    return controls, fields


def set_limit(dialog, policies, cache, value, guard):
    view = dialog.view
    _, fields = inspect(dialog, policies)
    field = fields[cache]
    if not field.IsEnabled or field.IsPassword or field.GetValuePattern().IsReadOnly:
        raise gui.StudioError("The cache limit is read-only")
    box = view.rel(field)
    guard()
    view._send(view.hwnd, *ui.center(box), hover=.15)
    time.sleep(.4)
    _, fields = inspect(dialog, policies)
    field = fields[cache]
    pattern = field.GetValuePattern()
    guard()
    dialog.check()
    original = pattern.Value
    active = policies[cache]
    if (original != str(active[LIMITS[active["mode"]]]) or view.rel(field) != box or not field.IsEnabled or field.IsPassword or pattern.IsReadOnly
            or not field.HasKeyboardFocus or view._target() != view.hwnd):
        raise gui.StudioError("Cannot verify the focused cache limit")
    pattern.SetValue(str(value))
    time.sleep(.3)
    if (not field.HasKeyboardFocus or view._target() != view.hwnd or view.rel(field) != box
            or field.IsPassword or not field.IsEnabled or pattern.IsReadOnly):
        raise gui.StudioError("Cache limit lost focus. Inspect Global settings before continuing")
    if pattern.Value != str(value):
        pattern.SetValue(original)
        raise gui.StudioError("Studio rejected the requested cache limit")
    view.press_enter()


def change(st, pid, cache, mode=None, limit_gb=None, age_days=None, confirm=False,
           expected_revision=None, accept_cleanup=False):
    validate(cache, mode, limit_gb, age_days, confirm, expected_revision, accept_cleanup)
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    owner, frame = player.state[1], player.frame()
    doc = draft.load(pid)[1]
    summary = draft.summarize(doc)
    path = draft.DJI_ROOT / "setting.ini"
    previous = saved(path)
    result, expected = plan(pid, owner, previous, cache, mode, limit_gb, age_days)
    if confirm:
        if result["expected_revision"] != expected_revision:
            raise gui.StudioError("The preview changed. Check both policies and preview again")
        if result["requires_cleanup_consent"] and not accept_cleanup:
            raise ValueError("Only set accept_cleanup=true with permission to allow automatic cache removal")

    def guard(choices=None):
        if choices is not None and tuple(map(normalize, choices)) != LABELS:
            raise gui.StudioError("Cannot identify the three Spanish cache options")
        prefs.check_idle(pid, owner, summary)
        if saved(path) != previous or draft.load(pid)[1] != doc:
            raise gui.StudioError(ui.STALE)

    guard()
    ui.open_settings(st, "global")
    dialog = prefs.Preferences(st, pid)
    dialog.select("cache")
    controls, _ = inspect(dialog, previous)
    index = CACHES.index(cache)
    apply = confirm and not result["already_set"]
    if apply and mode is not None:
        prefs.cache_menu(dialog, controls, index, select=MODES.index(mode), guard=guard)
    else:
        guard(prefs.cache_menu(dialog, controls, index))
        if apply:
            set_limit(dialog, previous, cache, limit_gb if limit_gb is not None else age_days, guard)
    goal = expected if apply else previous
    for _ in range(12):
        if saved(path) == goal:
            break
        time.sleep(.35)
    else:
        raise gui.StudioError("Unconfirmed cache policy. Inspect Global settings before retrying")
    inspect(dialog, goal)
    dialog.close()
    player.check()
    if (player.running() or player.frame() != frame or draft.load(pid)[1] != doc or saved(path) != goal):
        raise gui.StudioError("Recheck Studio and both global cache policies")
    status = "preview" if not confirm else "verified" if apply else "unchanged"
    return dict(result, status=status, policies=goal)
