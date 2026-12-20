"""Inspect and operate live DJI Studio controls. All coordinates are window-relative pixels."""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import ImageChops
from pydantic import Field, model_validator

from . import draft, gui, media
from .specs import _Strict

Point = tuple[int, int]
Box = tuple[int, int, int, int]
Kind = Literal["click", "double_click", "right_click", "drag", "scroll", "edit", "toggle", "slider"]
STALE = "Studio changed. Inspect the window again before acting."
MATERIALS = ("media", "music", "filters", "effects", "motion", "transitions", "text", "dashboard")
MATERIAL_IDS = ("File", "Music", "Filter", "Filter", "DashBoard", "DashBoard", "Text", "DashBoard")


class Action(_Strict):
    kind: Kind
    ref: str | None = Field(None, description="Control or word ref from dji_inspect")
    point: Point | None = Field(None, description="Alternative to ref for icons. Window [x,y] in pixels")
    end: Point | None = Field(None, description="Drag destination in window pixels")
    text: str | None = Field(None, min_length=1, max_length=256)
    checked: bool | None = None
    fraction: float | None = Field(None, ge=0, le=1, description="Horizontal slider position from left to right")
    notches: int | None = Field(None, ge=-12, le=12)

    @model_validator(mode="after")
    def check(self):
        if (self.ref is None) == (self.point is None):
            raise ValueError("Choose exactly one control reference or point")
        extra = {"drag": "end", "edit": "text", "toggle": "checked", "slider": "fraction", "scroll": "notches"}
        if self.kind in ("edit", "toggle", "slider") and not self.ref:
            raise ValueError("Use a live accessibility control for this action")
        for key in extra.values():
            if (getattr(self, key) is not None) != (extra.get(self.kind) == key):
                raise ValueError(f"Check the {key} argument for {self.kind}")
        if self.notches == 0 or self.text and (not self.text.isprintable() or any(ord(c)>65535 for c in self.text)):
            raise ValueError("Use nonzero scroll steps or printable single-line text")
        return self


@dataclass
class Snapshot:
    token: str
    created: float
    identity: tuple
    image: object
    items: dict


_last: Snapshot | None = None


def identity(st):
    """Refuse unrelated OS windows and ambiguous project tabs."""
    root = st.root()
    ids = tuple(draft.open_project_ids())
    overlay = st.overlay()
    if len(ids) > 1 or len(ids) != len(st.tabs()):
        raise gui.StudioError("Keep at most one project tab open for direct controls")
    if file_dialog(st):
        raise gui.StudioError("Finish the Windows file dialog before operating Studio")
    if overlay and gui.uia.ControlFromHandle(overlay).ProcessId != root.ProcessId:
        raise gui.StudioError("Unexpected window over Studio")
    return st.hwnd, root.ProcessId, overlay, ids, st.rect(), tuple(st.rel(d) for d in st.dialogs())


def center(box):
    a, b, c, d = box
    return (a+c)//2, (b+d)//2


def check_point(point, size):
    if not (0 <= point[0] < size[0] <= 32767 and 0 <= point[1] < size[1] <= 32767):
        raise ValueError("Point outside the current Studio image")
    return point


def _value(c, role):
    try:
        if role == "CheckBox":
            return {"checked": {0: False, 1: True}.get(c.GetTogglePattern().ToggleState)}
        if role == "Slider":
            return {"value": c.GetRangeValuePattern().Value}
        if role in ("Edit", "ComboBox"):
            return {"value": c.GetValuePattern().Value[:256]}
        if role == "TabItem":
            return {"selected": bool(c.GetSelectionItemPattern().IsSelected)}
    except Exception:
        pass  # Qt does not implement every accessibility pattern for every control.
    return {}


def controls(st):
    root, overlay = st.root(), st.overlay()
    pid = root.ProcessId
    if overlay:
        root = gui.uia.ControlFromHandle(overlay)
    x, y, right, bottom = st.rect()
    found = []
    pending = [(root, 0)]
    for _ in range(512):
        if not pending:
            break
        c, depth = pending.pop()
        if c.ProcessId != pid or c.IsPassword or c.IsOffscreen:
            continue
        if depth < 16:
            pending.extend((child, depth+1) for child in reversed(c.GetChildren()[:512]))
        role = c.ControlTypeName.removesuffix("Control")
        if role in ("Pane", "Window", "Tab", "Group", "List", "Custom", "ScrollBar"):
            continue
        box = st.rel(c)
        a, b, w, h = box
        if not (0 <= a < w <= right-x and 0 <= b < h <= bottom-y):
            continue
        item = {"role": role, "box": box, "enabled": bool(c.IsEnabled), **_value(c, role)}
        if c.AutomationId:
            item["id"] = c.AutomationId[:160]
        if c.Name:
            item["name"] = c.Name[:160]
        found.append((item, c))
    tabs = sorted([i for i, _ in found if i["role"] == "TabItem" and i.get("id","").startswith("titleBarFor")],
                  key=lambda item: item["box"][0])
    if [t["id"] for t in tabs] == [f"titleBarFor{k}TypeIcon" for k in MATERIAL_IDS]:
        for tab, panel in zip(tabs, MATERIALS):
            tab["panel"] = panel
    return found


def inspect(st, region=None, words=True):
    global _last
    _last = None
    state = identity(st)
    image = st.shot(True)
    w, h = image.size
    a, b, c, d = region or (0, 0, w, h)
    if not (0 <= a < c <= w and 0 <= b < d <= h):
        raise ValueError("Use [left,top,right,bottom] inside Studio")
    items = {}
    for i, (item, _) in enumerate(controls(st)):
        x, y = center(item["box"])
        if a <= x < c and b <= y < d:
            items[f"u{i}"] = item
    if words:
        zoom = min(3, 3800/max(c-a, d-b))
        for i, (label, rect) in enumerate(st.ocr((a,b,c,d), zoom, image=image, words=True)[:300]):
            items[f"w{i}"] = {"role": "Word", "name": label[:100], "box": rect}
    if state != identity(st):
        raise gui.StudioError(STALE)
    token = secrets.token_hex(12)
    _last = Snapshot(token, time.monotonic(), state, image, items)
    return {"snapshot": token, "project_id": next(iter(state[3]), None), "window_size": image.size,
            "image_origin": [a,b], "overlay": bool(state[2]), "controls": items}, image.crop((a,b,c,d))


def _unchanged(old, new, point):
    if old.size != new.size:
        raise gui.StudioError(STALE)
    x, y = check_point(point, old.size)
    area = (max(0,x-14), max(0,y-9), min(old.width,x+15), min(old.height,y+10))
    if ImageChops.difference(old.crop(area), new.crop(area)).getbbox():
        raise gui.StudioError(STALE)


def _drag(st, hwnd, start, end):
    # A media drag creates a temporary AppOverlay for the floating thumbnail.
    # Qt keeps mouse capture on the window where the drag started.
    owner = gui.uia.ControlFromHandle(hwnd).ProcessId
    def send(msg, flags, x, y):
        if (not gui._user32.IsWindowVisible(hwnd)
                or gui.uia.ControlFromHandle(hwnd).ProcessId != owner
                or (hwnd != st.hwnd and st.overlay() != hwnd)
                or not gui._user32.PostMessageW(hwnd, msg, flags, (y<<16) | x)):
            raise gui.StudioError("Studio drag target changed")
        time.sleep(0.025)

    send(0x200, 0, *start)
    send(0x201, 1, *start)
    x, y = start
    try:
        for i in range(1, 25):
            x, y = (a + (b-a)*i//24 for a, b in zip(start, end))
            send(0x200, 1, x, y)
    finally:
        gui._user32.PostMessageW(hwnd, 0x202, 0, (y<<16) | x)


def enter(st, control, text):
    """Qt numeric fields need real edit events. ValuePattern alone may update only the display."""
    point = center(st.rel(control))
    hwnd = st.overlay() or st.hwnd
    st._send(hwnd, *point)
    st._send(hwnd, *point, 0x203, 0x202)
    time.sleep(0.16)
    if (control.IsPassword or not control.HasKeyboardFocus or control.GetValuePattern().IsReadOnly
            or (st.overlay() or st.hwnd) != hwnd):
        raise gui.StudioError("Cannot verify a writable focused Studio field")
    for ch in text:
        if not control.HasKeyboardFocus or not gui._user32.PostMessageW(hwnd, 0x102, ord(ch), 1):
            raise gui.StudioError("Studio edit field lost focus")
        time.sleep(0.02)
    if not control.HasKeyboardFocus or st._target() != hwnd:
        raise gui.StudioError("Studio edit field changed before Enter")
    st.press_enter()


def act(st, token, action):
    global _last
    snap, _last = _last, None
    if not snap or token != snap.token or time.monotonic()-snap.created > 180 or identity(st) != snap.identity:
        raise gui.StudioError(STALE)
    item, control = {}, None
    if action.ref is not None:
        item = snap.items.get(action.ref)
        if not item or item.get("enabled") is False:
            raise ValueError("Unknown or disabled Studio control")
        if item["role"] != "Word":
            matches = [c for live, c in controls(st) if live == item]
            if len(matches) != 1:
                raise gui.StudioError(STALE)
            control = matches[0]
        point = center(item["box"])
    else:
        point = action.point
    required = {"edit": "Edit", "toggle": "CheckBox", "slider": "Slider"}.get(action.kind)
    if required and item.get("role") != required:
        raise ValueError(f"This action requires a {required} control")
    if action.kind == "slider":
        a, b, c, d = item["box"]
        point = (a + round((c-a-1)*action.fraction), (b+d)//2)
    if action.kind == "toggle":
        if item.get("checked") is None:
            raise gui.StudioError("Cannot read current checkbox state")
        if item["checked"] == action.checked:
            return {"status": "already_set"}
    fresh = st.shot(True)
    _unchanged(snap.image, fresh, point)
    if action.end:
        _unchanged(snap.image, fresh, action.end)
    if identity(st) != snap.identity:
        raise gui.StudioError(STALE)
    hwnd = st.overlay() or st.hwnd
    if action.kind == "drag":
        _drag(st, hwnd, point, action.end)
    elif action.kind == "scroll":
        st.wheel(*point, action.notches)
    elif action.kind == "edit":
        enter(st, control, action.text)
    elif action.kind == "right_click":
        st._send(hwnd, *point, 0x204, 0x205, 2)
    else:
        st._send(hwnd, *point)
        if action.kind == "double_click":
            st._send(hwnd, *point, 0x203, 0x202)
    time.sleep(0.5)
    result = {"status": "sent", "point": point}
    if required:
        try:
            result.update(_value(control, required))
        except Exception:
            pass
        if action.kind == "toggle" and result.get("checked") == action.checked:
            result["status"] = "verified"
    return result


def editor(st, pid):
    state = identity(st)
    if state[3] != (pid,) or state[2] or state[-1] or st.by_id("appBar_exportRectangle") is None:
        raise gui.StudioError("Open just the requested project in the editor with no dialogs")
    return state


def panel(st, pid, name):
    state = editor(st, pid)
    tabs = [i for i, _ in controls(st) if i.get("panel") == name]
    if len(tabs) != 1 or not tabs[0]["enabled"]:
        raise gui.StudioError("Cannot identify a unique enabled material tab")
    if not tabs[0].get("selected"):
        if editor(st, pid) != state:
            raise gui.StudioError(STALE)
        st.click(*center(tabs[0]["box"]))
        time.sleep(0.7)
    if editor(st, pid) != state or not any(i.get("panel") == name and i.get("selected") for i, _ in controls(st)):
        raise gui.StudioError("Studio did not confirm the requested tab")
    return {"panel": name, "status": "verified"}


def _video(pid):
    tracks = draft.summarize(draft.load(pid)[1])["tracks"]
    videos = [c for t in tracks for c in t["clips"] if c["type"] in ("VideoClip", "PanoramaVideo")]
    if len(videos) != 1:
        raise gui.StudioError("Use a single video clip for verified speed changes")
    return videos[0]


def speed(st, pid, rate):
    """Set constant speed via the numeric field in the visible speed panel."""
    if not 0.1 <= rate <= 100 or round(rate, 2) != rate:
        raise ValueError("Provide a speed from 0.1 to 100 with at most two decimal places")
    state = editor(st, pid)
    old = _video(pid)
    player = st.by_id("playerOverlay")
    if not player:
        raise gui.StudioError("Studio player missing")
    _, top, right, bottom = st.rel(player)
    panel_box = (right, top, state[4][2]-state[4][0], bottom)
    labels = st.ocr(panel_box, 2)
    if not any(gui.matches("constant speed", label) for label, _ in labels):
        raise gui.StudioError("Select the clip and show Speed > Constant speed")
    fields = [(i, c) for i, c in controls(st) if i["role"] == "Edit" and i["enabled"]
              and i.get("value", "").lower().endswith(("x", "×")) and i["box"][0] >= right
              and top <= i["box"][1] < bottom]
    if len(fields) != 1:
        raise gui.StudioError("Cannot identify the playback speed field")
    backup = str(draft.backup(pid))
    if editor(st, pid) != state or old != _video(pid):
        raise gui.StudioError(STALE)
    enter(st, fields[0][1], f"{rate:g}")
    end = time.monotonic() + 6
    while time.monotonic() < end:
        time.sleep(0.35)
        if editor(st, pid) != state:
            raise gui.StudioError(STALE)
        clip = _video(pid)
        duration = clip["timeline"][1] - clip["timeline"][0]
        if (clip["clip_id"] == old["clip_id"] and clip["source_in"] == old["source_in"]
                and clip["source_out"] == old["source_out"] and (clip.get("speed_type") == 1 or rate == 1)
                and abs(clip.get("speed", 1) - rate) < 0.0001
                and abs(duration - (clip["source_out"]-clip["source_in"])/rate) < 0.05):
            return {"status": "verified", "rate": rate, "seconds": duration, "backup": backup}
    return {"status": "unconfirmed", "backup": backup, "next": "Check Studio and read the draft before retrying."}


def file_dialog(st):
    pid = st.root().ProcessId
    found = {c.NativeWindowHandle: c for c in st.children() + gui.uia.GetRootControl().GetChildren()
             if c.ProcessId == pid and c.ClassName == "#32770" and c.NativeWindowHandle and not c.IsOffscreen}
    if len(found) > 1:
        raise gui.StudioError("Multiple Studio file dialogs")
    return next(iter(found.values()), None)


def import_media(st, pid, file):
    """Import one local media file using Studio's own Import command and Windows picker."""
    path = media.source(file, (".osv", ".mp4", ".mov", ".jpg", ".jpeg", ".png"))
    name = Path(path).name
    panel(st, pid, "media")
    state = editor(st, pid)

    def tiles():
        return [i for i, _ in controls(st) if i["role"] == "Button"
                and i.get("id","").startswith("delegateItem") and i.get("name","").casefold() == name.casefold()]

    if tiles():
        raise gui.StudioError("A tile already has this filename. Verify its source before using it.")
    tabs = [i["box"] for i, _ in controls(st) if "panel" in i]
    top = max(t[3] for t in tabs)
    area = (min(t[0] for t in tabs), top, max(t[2] for t in tabs), top+round(130*st.s))
    hits = [box for label, box in st.ocr(area, 3, words=True) if gui.matches("import", label)]
    if len(hits) != 1 or file_dialog(st) or editor(st, pid) != state:
        raise gui.StudioError("Cannot verify the Import button in Studio")
    st.click(*center(hits[0]))
    deadline = time.monotonic()+8
    while not (dlg := file_dialog(st)) and time.monotonic() < deadline:
        time.sleep(0.25)
    if not dlg or not gui.matches("open", dlg.Name) or draft.open_project_ids() != [pid]:
        raise gui.StudioError("Expected Studio's Open dialog")
    edit = dlg.EditControl(AutomationId="1148")
    button = dlg.SplitButtonControl(AutomationId="1")
    if not edit.Exists(2) or not button.Exists(2):
        raise gui.StudioError("Cannot verify the filename and Open controls")
    pattern = edit.GetValuePattern()
    pattern.SetValue(str(Path(path)))
    if (pattern.Value != str(Path(path)) or draft.open_project_ids() != [pid]
            or dlg.ProcessId != st.root().ProcessId or not dlg.Exists(0.1)):
        raise gui.StudioError("Studio filename changed before import")
    button.GetInvokePattern().Invoke()
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(0.5)
        if file_dialog(st):
            continue
        if editor(st, pid) != state:
            break
        if len(tiles()) == 1:
            return {"status": "verified", "tile": name, "project_id": pid}
    return {"status": "unconfirmed", "next": "Inspect the media library before retrying."}
