"""Preview or replace a normal-speed OSV through Studio's native Replace Clip window."""
from __future__ import annotations

import time
from copy import deepcopy
from pathlib import Path

from . import clip_menu, draft, gui, media, native, studio_ui as ui, timeline


def plan(summary, clip_id, source, duration, apply, expected_keys, expected_groups):
    index = clip_menu.index_of(summary, clip_id)
    clip = timeline.tracks(summary)[0][index]
    length = round(clip["timeline"][1]-clip["timeline"][0], 3)
    if (clip.get("view_mode") != "free view" or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1
            or summary["markers"] or duration < length or length <= 0):
        raise ValueError("Use a normal-speed Free View shot, no markers and a long enough replacement OSV")
    if Path(clip["file"]) == Path(source):
        raise ValueError("Choose a different source file")
    groups = [g["id"] for g in clip.get("keyframe_groups", [])]
    if apply and (expected_keys != len(clip["keyframes"]) or (expected_groups or []) != groups):
        raise ValueError("Confirm the framing key count and all tracking group IDs that Studio will discard")
    return index, {"clip_id": clip_id, "duration": length, "keys_at_risk": len(clip["keyframes"]),
                   "groups_at_risk": groups, "source": source}


def confirmed(old, new, idx, result, keep):
    rows = timeline.tracks(new)
    if len(rows) != 1 or len(rows[0]) <= idx:
        return False
    actual = rows[0][idx]
    baseline = deepcopy(old)
    clips = timeline.tracks(baseline)[0]
    before = clips[idx]
    if (actual["clip_id"] != before["clip_id"] or actual["type"] != before["type"]
            or actual["timeline"] != before["timeline"] or Path(actual["file"]) != Path(result["source"])
            or actual["source_in"] != 0 or abs(actual["source_out"]-result["duration"]) > .002
            or actual.get("keyframes") or actual.get("keyframe_groups")):
        return False
    if keep:
        ignore = {"source_in", "source_out", "file", "keyframes", "keyframe_groups", "static_view"}
        def effects(clip):
            return {k: v for k, v in clip.items() if k not in ignore}
        if effects(before) != effects(actual):
            return False
    clips[idx] = actual
    return baseline == new


def dialog(st, pid):
    items = st.dialogs()
    if (draft.open_project_ids() != [pid] or len(st.tabs()) != 1 or st.overlay() or ui.file_dialog(st)
            or len(items) != 1 or not items[0].ClassName.startswith("MaterialReplaceWindow_")):
        raise gui.StudioError("Expected the native Replace Clip dialog")
    owner = st.root().ProcessId
    hwnd = items[0].NativeWindowHandle
    if (not hwnd or items[0].ProcessId != owner or gui._user32.GetWindow(hwnd, 4) != st.hwnd
            or not gui._user32.IsWindowVisible(hwnd)):
        raise gui.StudioError("Cannot verify the replacement window owner")
    window = gui.Studio(hwnd)
    checks = [i for i, _ in ui.controls(window) if i["role"] == "CheckBox" and i["enabled"]
              and gui.matches("keep video effects", i.get("name", ""))]
    views = [c for c in window.children() if c.Name == "materialReplace_render"
             and c.NativeWindowHandle and c.ProcessId == owner and gui._user32.IsWindowVisible(c.NativeWindowHandle)]
    if len(checks) != 1 or len(views) != 1:
        raise gui.StudioError("Cannot verify the replacement preview or effect switch")
    return window, checks[0], views[0].NativeWindowHandle


def replace(st, pid, clip_id, source, keep, apply, expected_keys, expected_groups):
    path = media.source(source, (".osv",))
    info = media.probe(path)
    old = draft.summarize(draft.load(pid)[1])
    idx, result = plan(old, clip_id, path, info.duration, apply, expected_keys, expected_groups)
    backup = str(draft.backup(pid)) if apply else None
    player = clip_menu.invoke(st, pid, old, clip_id, "replace clip")
    ui.pick_open_file(st, pid, path)
    for _ in range(60):
        time.sleep(.4)
        if not ui.file_dialog(st) and st.dialogs():
            time.sleep(.9)
            break
    window, check, view = dialog(st, pid)
    size = window.rect()
    scale = window.s/.4
    width, height = size[2]-size[0], size[3]-size[1]
    if not native._find(window, (0, 0, width, round(40*scale)), "replace clip"):
        raise gui.StudioError("Cannot verify the Replace Clip title")

    def guard():
        active, item, child = dialog(st, pid)
        if (window.hwnd != active.hwnd or size != active.rect() or child != view
                or check["box"] != item["box"] or draft.summarize(draft.load(pid)[1]) != old):
            raise gui.StudioError(ui.STALE)
        return item.get("checked")

    for _ in range(3):
        value = guard()
        if value == keep:
            break
        if type(value) is not bool:
            raise gui.StudioError("Unknown keep-effects state")
        point = check["box"][0]+round(7*scale), ui.center(check["box"])[1]
        window._send(window.hwnd, *point, hover=.15)
        time.sleep(.5)
    if guard() != keep:
        raise gui.StudioError("Studio did not confirm the requested effects setting")
    image = window._capture(view)
    area = round(152*scale), height-round(68*scale), width, height
    action = "replace" if apply else "cancel still"
    result.update(keep_effects=keep)
    for _ in range(3):
        point = native._find(window, area, action, contrast=True)
        if not point or guard() != keep:
            raise gui.StudioError(ui.STALE)
        window._send(window.hwnd, *point, hover=.25)
        for _ in range(10):
            time.sleep(.2)
            if not gui._user32.IsWindowVisible(window.hwnd):
                break
        if not gui._user32.IsWindowVisible(window.hwnd):
            break
    deadline = time.monotonic()+18
    while time.monotonic() < deadline:
        time.sleep(.45)
        if st.dialogs() or st.overlay():
            continue
        if ui.editor(st, pid) != player.state:
            raise gui.StudioError(ui.STALE)
        new = draft.summarize(draft.load(pid)[1])
        if not apply and new == old:
            return {**result, "status": "preview"}, image
        if apply and confirmed(old, new, idx, result, keep):
            updated = timeline.tracks(new)[0][idx]
            return {**result, "status": "verified", "backup": backup,
                    "view_mode": updated["view_mode"], "static_view": updated.get("static_view")}, image
        if new != old:
            break
    raise gui.StudioError(f"Unconfirmed replacement. Inspect the shot before retrying. Backup: {backup}")
