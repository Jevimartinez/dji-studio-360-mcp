"""Inspect and operate live DJI Studio controls. All coordinates are window-relative pixels."""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import ImageChops
from pydantic import Field, model_validator

from . import draft, gui, labels, media
from .specs import _Strict

Point = tuple[int, int]
Box = tuple[int, int, int, int]
Kind = Literal["click", "hover", "invoke", "double_click", "right_click", "drag", "scroll", "edit", "toggle", "slider"]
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
        if self.kind in ("edit", "toggle", "slider", "invoke") and not self.ref:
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


def surface(st):
    """Studio preferences and project settings may use a separate owned Qt window."""
    dialogs = [c for c in st.dialogs() if c.NativeWindowHandle and c.NativeWindowHandle != st.overlay()]
    if not dialogs:
        return st
    if len(dialogs) != 1:
        raise gui.StudioError("Ambiguous Studio dialogs")
    dlg = dialogs[0]
    hwnd = dlg.NativeWindowHandle
    if (dlg.ProcessId != st.root().ProcessId or not dlg.ClassName.startswith("CustomWindow_")
            or gui._user32.GetWindow(hwnd, 4) != st.hwnd or not gui._user32.IsWindowVisible(hwnd)):
        raise gui.StudioError("Unsupported dialog. Only Studio-owned Qt windows can be controlled.")
    return gui.Studio(hwnd)


def identity(st):
    """Refuse unrelated OS windows and ambiguous project tabs."""
    root = st.root()
    ids = tuple(draft.open_project_ids())
    overlay = st.overlay()
    if len(ids) != len(st.tabs()):
        raise gui.StudioError("Studio's visible tabs disagree with the project list. Check dji_recovery after a restart.")
    if len(ids) > 1:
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


def highlighted_material(tabs, image):
    """Qt sometimes clears every selected flag when focus returns from a dialog."""
    if len(tabs) != len(MATERIALS):
        return None
    hits = []
    for tab in tabs:
        x, y, r, b = tab["box"]
        if (r-x, b-y) != (22, 41):
            return None
        pixels = image.crop((x, y, r, b)).convert("RGB").load()

        def count(start, end):
            return sum(1 for u in range(22) for v in range(start, end)
                       if pixels[u, v][0] > 175 and pixels[u, v][1] < 100 and pixels[u, v][2] < 140)

        icon, caption = count(0, 23), count(23, 41)
        if icon >= 30 and caption >= 10:
            hits.append(tab)
        elif icon or caption:
            return None
    return hits[0] if len(hits) == 1 else None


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
        if not overlay and not any(t.get("selected") for t in tabs) and st.s == .4:
            highlighted = highlighted_material(tabs, st.shot())
            if highlighted is not None and highlighted["enabled"]:
                highlighted["selected"] = True
                highlighted["selection_source"] = "highlight"
    return found


def inspect(st, region=None, words=True, contrast=False):
    global _last
    _last = None
    parent = st
    st = surface(parent)
    state = (identity(parent), st.hwnd, st.rect())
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
        for i, (label, rect) in enumerate(st.ocr((a,b,c,d), zoom, contrast, image=image, words=True)[:300]):
            items[f"w{i}"] = {"role": "Word", "name": label[:100], "box": rect}
    if state != (identity(parent), surface(parent).hwnd, st.rect()):
        raise gui.StudioError(STALE)
    token = secrets.token_hex(12)
    _last = Snapshot(token, time.monotonic(), state, image, items)
    return {"snapshot": token, "project_id": next(iter(state[0][3]), None), "window_size": image.size,
            "surface": "studio" if parent is st else "dialog",
            "image_origin": [a,b], "overlay": bool(st.overlay()), "controls": items}, image.crop((a,b,c,d))


def _unchanged(old, new, point):
    if old.size != new.size:
        raise gui.StudioError(STALE)
    x, y = check_point(point, old.size)
    area = (max(0,x-14), max(0,y-9), min(old.width,x+15), min(old.height,y+10))
    if ImageChops.difference(old.crop(area), new.crop(area)).getbbox():
        raise gui.StudioError(STALE)


def _drag(st, hwnd, start, end, *, refine_x=None):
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
        if refine_x is not None:
            for x in refine_x(x):
                send(0x200, 1, x, y)
    finally:
        gui._user32.PostMessageW(hwnd, 0x202, 0, (y<<16) | x)


def enter(st, control, text, speed_field=False):
    """Qt numeric fields need real edit events. ValuePattern alone may update only the display."""
    point = center(st.rel(control))
    hwnd = st.overlay() or st.hwnd
    st._send(hwnd, *point)
    time.sleep(0.25)
    if (control.IsPassword or not control.HasKeyboardFocus or control.GetValuePattern().IsReadOnly
            or (st.overlay() or st.hwnd) != hwnd):
        raise gui.StudioError("Cannot verify a writable focused Studio field")
    pattern = control.GetValuePattern()
    original = pattern.Value
    suffix = original[-1:] if speed_field and original.endswith(("x", "×")) else ""
    pattern.SetValue("")
    if pattern.Value not in ("", suffix):
        pattern.SetValue(original.removesuffix(suffix))
        raise gui.StudioError("Could not clear the field safely")
    for ch in text:
        if not control.HasKeyboardFocus or not gui._user32.PostMessageW(hwnd, 0x102, ord(ch), 1):
            raise gui.StudioError("Studio edit field lost focus")
        time.sleep(0.02)
    if not control.HasKeyboardFocus or st._target() != hwnd:
        raise gui.StudioError("Studio edit field changed before Enter")
    if speed_field and pattern.Value.removesuffix(suffix) != text:
        pattern.SetValue(original.removesuffix(suffix))
        raise gui.StudioError("The speed field rejected the requested multiplier")
    st.press_enter()


def act(st, token, action):
    global _last
    snap, _last = _last, None
    if not snap or token != snap.token or time.monotonic()-snap.created > 180:
        raise gui.StudioError(STALE)
    parent = st
    st = surface(parent)
    if (identity(parent), st.hwnd, st.rect()) != snap.identity:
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
        point = (min(c-1, a + round((c-a)*action.fraction)), (b+d)//2)
    if action.kind == "toggle":
        if item.get("checked") is None:
            raise gui.StudioError("Cannot read current checkbox state")
        if item["checked"] == action.checked:
            return {"status": "already_set"}
    fresh = st.shot(True)
    _unchanged(snap.image, fresh, point)
    if action.end:
        _unchanged(snap.image, fresh, action.end)
    if (identity(parent), surface(parent).hwnd, st.rect()) != snap.identity:
        raise gui.StudioError(STALE)
    hwnd = st.overlay() or st.hwnd
    if action.kind == "invoke" or (action.kind == "click" and item.get("role") == "MenuItem"):
        if item.get("role") not in ("MenuItem", "Button"):
            raise ValueError("Invoke requires a visible menu item or button")
        pattern = control.GetInvokePattern()
        if not pattern or not pattern.Invoke():
            raise gui.StudioError("Studio did not accept the requested invocation")
    elif action.kind == "hover":
        x, y = point
        if not gui._user32.PostMessageW(hwnd, 0x200, 0, (y<<16) | x):
            raise gui.StudioError("Hover failed")
    elif action.kind == "drag":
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


def _video(pid, summary=None):
    tracks = (draft.summarize(draft.load(pid)[1]) if summary is None else summary)["tracks"]
    videos = [c for t in tracks for c in t["clips"] if c["type"] in ("VideoClip", "PanoramaVideo")]
    if len(videos) != 1:
        raise gui.StudioError("Use a single video clip for verified speed changes")
    return videos[0]


class SpeedTarget:
    """Keep the original single-video path and require a verified selection for explicit clip IDs."""

    def __init__(self, st, pid, clip_id):
        self.st, self.pid, self.clip_id = st, pid, clip_id
        from .playback import Player
        from .timeline import tracks
        from .tracking_cut import framing_nodes

        doc = draft.load(pid)[1]
        self.original = draft.summarize(doc)
        self.protected = framing_nodes(doc)
        if clip_id is None:
            self.before = _video(pid, self.original)
            self.initial_audio = self.audio_state(doc)
            return
        self.player = Player(st, pid)
        rows = tracks(self.original)
        if len(rows) != 1 or any(c["type"] not in ("PanoramaVideo", "VideoClip") for c in rows[0]):
            raise gui.StudioError("Use a single visible video track")
        self.clips = rows[0]
        self.idx = next((i for i, c in enumerate(self.clips) if c["clip_id"] == clip_id), None)
        if self.idx is None:
            raise ValueError("The clip ID is missing from this project")
        self.before = self.clips[self.idx]
        self.initial_audio = self.audio_state(doc)
        self.check()

    def audio_state(self, doc):
        filters = [n for n in doc["data"]["nodes"] if n.get("__type__") == "AudioBasicFilter"
                   and n.get("parent_id") == self.before["clip_id"]]
        if len(filters) > 1:
            raise gui.StudioError("Ambiguous audio filters for the selected shot")
        return bool(filters[0].get("disable")) if filters else None

    def snapshot(self):
        from .tracking_cut import framing_nodes

        doc = draft.load(self.pid)[1]
        if framing_nodes(doc) != self.protected:
            raise gui.StudioError("Framing or tracking data changed. Inspect the shot before continuing.")
        self.saved_audio = self.audio_state(doc)
        return draft.summarize(doc)

    def check(self):
        if self.clip_id is None:
            if _video(self.pid, self.snapshot()) != self.before:
                raise gui.StudioError(STALE)
            return
        from .framing import selection
        self.player.check()
        if self.player.running() or selection(self.st, self.clips, self.player.scale, allow_flat=True)[1] != [self.idx]:
            raise gui.StudioError("Pause and select the target shot with dji_select_clip")
        if self.snapshot() != self.original:
            raise gui.StudioError("Studio changed the speed mode. Read the saved clip before continuing.")

    def read(self):
        summary = self.snapshot()
        if self.clip_id is None:
            return check_retime([self.before], [_video(self.pid, summary)], 0)
        from .timeline import tracks
        rows = tracks(summary)
        if len(rows) != 1:
            raise gui.StudioError(STALE)
        return check_retime(self.clips, rows[0], self.idx)


def check_retime(before, after, index):
    """Studio can ripple later shots but must preserve their duration and all other settings."""
    if len(before) != len(after):
        raise gui.StudioError(STALE)
    shift = after[index]["timeline"][1] - before[index]["timeline"][1]
    timing = {"speed", "speed_type", "curve_type", "curve_speeds"}
    for i, (old, new) in enumerate(zip(before, after)):
        ignored = {"timeline"} | (timing if i == index else set())
        if any(old.get(k) != new.get(k) for k in (old.keys() | new.keys()) - ignored):
            raise gui.StudioError("Unexpected change to a shot. Inspect the project before retrying.")
        delta = [y-x for x, y in zip(old["timeline"], new["timeline"])]
        if (i < index and any(delta) or i == index and delta[0]
                or i > index and (abs(delta[0]-delta[1]) > .002
                                  or min(abs(delta[0]), abs(delta[0]-shift)) > .002)):
            raise gui.StudioError("Unexpected movement on the timeline")
    return after[index]


def constant_controls(items, area):
    """Match the constant-speed slider to the multiplier field on the same row."""
    left, top, right, bottom = area
    panel = [(i, c) for i, c in items if i["enabled"] and i["box"][0] > left and i["box"][2] <= right
             and top <= i["box"][1] < bottom]
    fields = [i for i, c in panel if i["role"] == "Edit" and c.ClassName.startswith("TextField_")
              and str(i.get("value", "")).lower().endswith(("x", "×"))]
    sliders = [i for i, c in panel if i["role"] == "Slider" and c.ClassName.startswith("Slider_")]
    if len(fields) != 1 or len(sliders) != 1:
        raise gui.StudioError("Cannot identify the constant speed controls")
    field, slider = fields[0], sliders[0]
    box = slider["box"]
    x, y = center(box)
    if (box != (x-92, y-6, x+92, y+6) or field["box"] != (x+108, y-12, x+164, y+12)):
        raise gui.StudioError("Unexpected constant speed slider layout")
    position = slider.get("value")
    try:
        rate = float(field["value"][:-1].strip().replace(",", "."))
    except ValueError as exc:
        raise gui.StudioError("Unreadable constant speed") from exc
    if not isinstance(position, (float, int)) or not 0 <= position <= 1 or not .1 <= rate <= 64:
        raise gui.StudioError("Unexpected constant speed or slider position")
    return box, round(position*100, 4), rate


def speed_slider(st, pid, clip_id, percent):
    """Get or set Studio's nonlinear constant speed slider on one selected clip."""
    if not clip_id:
        raise ValueError("Select the clip and supply clip_id to use the constant speed slider")
    if percent is not None and (type(percent) is not int or not 0 <= percent <= 100):
        raise ValueError("Use an integer slider_percent from 0 to 100")
    target = SpeedTarget(st, pid, clip_id)
    old = target.before
    if target.player.scale != 1 or old.get("speed_type") == 3:
        raise gui.StudioError("Use 100% Windows scaling and a constant-speed clip")
    _speed_mode(st, pid, False)
    _, top, right, bottom = st.rel(st.by_id("playerOverlay"))
    area = (right, top, st.shot().width, bottom)
    box, position, rate = constant_controls(controls(st), area)
    target.check()
    if abs(old.get("speed", 1)-rate) > .0001:
        raise gui.StudioError("The speed field differs from the saved clip")
    result = {"clip_id": clip_id, "slider_percent": position, "rate": rate,
              "seconds": round(old["timeline"][1]-old["timeline"][0], 3)}
    if percent is None or percent == position:
        return {**result, "status": "verified" if percent is None else "unchanged"}
    backup = str(draft.backup(pid))
    target.check()
    if constant_controls(controls(st), area) != (box, position, rate):
        raise gui.StudioError(STALE)
    x = box[0]+6+round(172*percent/100)
    st.click(x, center(box)[1])
    time.sleep(.6)
    target.player.check()
    updated = constant_controls(controls(st), area)
    current, actual, multiplier = updated
    # Studio snaps the low end to tenths of a multiplier. Return the actual value.
    if current != box or abs(actual-percent) > 1.2:
        raise gui.StudioError(f"Unconfirmed slider position. Check the clip. Backup: {backup}")
    if updated == (box, position, rate):
        target.check()
        return {**result, "status": "unchanged", "requested_percent": percent}
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        shot = target.read()
        if shot == old:
            continue
        duration = shot["timeline"][1]-shot["timeline"][0]
        expected = (old["source_out"]-old["source_in"])/multiplier
        if (shot.get("speed_type") == 1 and abs(shot.get("speed", 1)-multiplier) < .0001
                and abs(duration-expected) < 1/target.player.fps + .002 + .001/multiplier):
            target.player.check()
            if constant_controls(controls(st), area) == updated:
                return {"status": "verified", "clip_id": clip_id, "rate": multiplier, "seconds": round(duration, 3),
                        "slider_percent": actual, "requested_percent": percent, "backup": backup,
                        "audio_filter_disabled": {"before": target.initial_audio, "after": target.saved_audio}}
        break
    raise gui.StudioError(f"Unconfirmed slider speed. Check Studio before retrying. Backup: {backup}")


def speed(st, pid, rate, clip_id=None):
    """Set constant speed via the numeric field in the visible speed panel."""
    if not 0.1 <= rate <= 64 or round(rate, 2) != rate:
        raise ValueError("Provide a speed from 0.1 to 64 with at most two decimal places")
    state = editor(st, pid)
    target = SpeedTarget(st, pid, clip_id)
    old = target.before
    backup = str(draft.backup(pid))
    _speed_mode(st, pid, False)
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
    target.check()
    if editor(st, pid) != state:
        raise gui.StudioError(STALE)
    enter(st, fields[0][1], f"{rate:g}", speed_field=True)
    end = time.monotonic() + 15
    while time.monotonic() < end:
        time.sleep(0.35)
        if editor(st, pid) != state:
            raise gui.StudioError(STALE)
        clip = target.read()
        duration = clip["timeline"][1] - clip["timeline"][0]
        if (clip["clip_id"] == old["clip_id"] and clip["source_in"] == old["source_in"]
                and clip["source_out"] == old["source_out"] and (clip.get("speed_type") == 1 or rate == 1)
                and abs(clip.get("speed", 1) - rate) < 0.0001
                and abs(duration - (clip["source_out"]-clip["source_in"])/rate) < 0.05):
            return {"status": "verified", "clip_id": old["clip_id"], "rate": rate, "seconds": duration, "backup": backup,
                    "audio_filter_disabled": {"before": target.initial_audio, "after": target.saved_audio}}
    return {"status": "unconfirmed", "backup": backup, "next": "Check Studio and read the draft before retrying."}


def file_dialog(st):
    pid = st.root().ProcessId
    # Querying every desktop application's accessibility tree on each frame
    # can stall Studio controls and raise unrelated COM errors.
    handles = gui.dialog_handles(pid)
    children = [c for c in st.children() if c.ClassName == "#32770"]
    found = {c.NativeWindowHandle: c for c in children if c.ProcessId == pid and c.NativeWindowHandle
             and not c.IsOffscreen}
    for handle in handles - found.keys():
        item = gui.uia.ControlFromHandle(handle)
        if (not item or item.ProcessId != pid or item.ClassName != "#32770"
                or item.NativeWindowHandle != handle or item.IsOffscreen):
            raise gui.StudioError("Studio file dialog changed")
        found[handle] = item
    if len(found) > 1:
        raise gui.StudioError("Multiple Studio file dialogs")
    return next(iter(found.values()), None)


class FolderPickerNotOpened(gui.StudioError):
    """No Windows dialog appeared after clicking Change."""


def choose_folder(st, state, point, folder):
    if identity(st) != state:
        raise gui.StudioError(STALE)
    st._send(state[2], *point)
    for _ in range(24):
        time.sleep(.25)
        dialog = file_dialog(st)
        if dialog:
            break
    if not dialog:
        raise FolderPickerNotOpened("Studio did not open the folder picker")
    if not gui.matches("select folder", dialog.Name):
        raise gui.StudioError("Cannot verify Studio's folder picker")
    edit = dialog.EditControl(AutomationId="1152")
    button = dialog.ButtonControl(AutomationId="1")
    if (not edit.Exists(2) or not button.Exists(2) or not gui.matches("select folder", button.Name)
            or edit.IsPassword or dialog.ProcessId != state[1]):
        raise gui.StudioError("Unexpected folder picker controls")
    handle = dialog.NativeWindowHandle

    def check_picker():
        current = file_dialog(st)
        if (not current or current.NativeWindowHandle != handle or current.ProcessId != state[1]
                or not gui.matches("select folder", current.Name) or not dialog.Exists(.2)
                or st.overlay() != state[2] or tuple(draft.open_project_ids()) != state[3]):
            raise gui.StudioError(STALE)

    # Windows initializes the location asynchronously and can overwrite an
    # early edit. Check the same value again after the picker settles.
    pattern = edit.GetValuePattern()
    previous = pattern.Value
    stable = 0
    for _ in range(10):
        time.sleep(.4)
        check_picker()
        value = pattern.Value
        stable = stable+1 if value == previous else 0
        if stable >= 3:
            break
        previous = value
    else:
        raise gui.StudioError("Studio's folder picker is still changing")
    # Mark the final component as a directory to avoid a partial-name completion.
    requested = str(folder).rstrip("\\/") + "\\"
    pattern.SetValue(requested)
    for delay in (.1, .25):
        time.sleep(delay)
        check_picker()
        if pattern.Value != requested:
            cancel = dialog.ButtonControl(AutomationId="2")
            if cancel.Exists(1) and gui.matches("cancel export", cancel.Name) and cancel.IsEnabled:
                check_picker()
                cancel.GetInvokePattern().Invoke()
                time.sleep(.6)
            raise gui.StudioError("The folder field changed. Check Studio's destination before trying again")
    if not button.IsEnabled or not gui.matches("select folder", button.Name):
        raise gui.StudioError(STALE)
    if not button.GetInvokePattern().Invoke():
        raise gui.StudioError("Studio rejected the folder selection")
    for _ in range(24):
        time.sleep(.3)
        if not file_dialog(st):
            time.sleep(.45)
            if identity(st) == state:
                return
            break
    raise gui.StudioError("Folder selection did not return to the same Studio dialog")


def pick_open_file(st, pid, path):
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
        raise gui.StudioError("Studio filename changed before opening")
    if not button.GetInvokePattern().Invoke():
        raise gui.StudioError("Studio rejected the file selection")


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
    pick_open_file(st, pid, path)
    if wait_import(st, state, tiles):
        return {"status": "verified", "tile": name, "project_id": pid}
    return {"status": "unconfirmed", "next": "Inspect the media library before retrying."}


def wait_import(st, state, tiles):
    """Only observe after Open. Decoding a new OSV can stall the editor's message loop."""
    deadline = time.monotonic()+45
    while time.monotonic() < deadline:
        time.sleep(.5)
        try:
            if file_dialog(st):
                continue
            live = identity(st)
            if live[:2] != state[:2] or live[3:5] != state[3:5]:
                break
            if live[2] or live[-1] or st.by_id("appBar_exportRectangle") is None:
                continue
            if len(tiles()) == 1:
                return identity(st) == state
        except gui.StudioNotResponding:
            # Never repeat Import or Open. Retry only the read on the original window.
            continue
    return False


SECTIONS = ("video", "image", "audio", "adjust", "beauty", "speed", "effects", "dashboard")
PRESETS = ("none", "custom", "montage", "hero_moment", "bullet_time", "jump", "fast_in", "fast_out")


def _header(st):
    player = st.by_id("playerOverlay")
    if player is None:
        raise gui.StudioError("Select a timeline clip first")
    _, y, x, _ = st.rel(player)
    l, _, r, _ = st.rect()
    return x, max(0, y-round(110*st.s)), r-l-1, y-1


def _dashboard_words(words):
    """The Spanish tab can end at 'Panel de inst' until Studio scrolls it into view."""
    for i, (word, box) in enumerate(words):
        if gui.matches("dashboard", word):
            yield box
        elif word.casefold() == "panel" and i+2 < len(words):
            (prefix, middle), (tail, last) = words[i+1:i+3]
            suffix = labels.key(tail)
            after_speed = (i > 0 and gui.matches("speed", words[i-1][0])
                           and 16 <= box[0]-words[i-1][1][2] <= 26
                           and abs(center(words[i-1][1])[1]-center(box)[1]) <= 4)
            # Without Effects the tab follows Speed and the fade clips two more letters.
            if (prefix.casefold() == "de" and (len(suffix) >= 4 or after_speed and suffix in ("in", "ins"))
                    and "instrumentos".startswith(suffix)
                    and all(abs(center(a)[1]-center(b)[1]) <= 4 and 0 <= b[0]-a[2] <= 12
                            for a, b in ((box, middle), (middle, last)))):
                yield box[0], min(box[1], middle[1], last[1]), last[2], max(box[3], middle[3], last[3])


def _sections(st, image):
    area = _header(st)
    words = st.ocr(area, min(4, 3600/(area[2]-area[0])), image=image, words=True)
    found = {}
    for section in SECTIONS:
        hits = (list(_dashboard_words(words)) if section == "dashboard"
                else [box for word, box in words if gui.matches(section, word)])
        if len(hits) > 1:
            raise gui.StudioError("Ambiguous inspector labels")
        if hits:
            found[section] = hits[0]
    return found


def inspector_switch(st, section, items=None):
    """A badge can open its panel without scrolling the tab strip. Check the actual switch."""
    right = st.rel(st.by_id("playerOverlay"))[2]
    top = {"dashboard": 90, "effects": 97}[section]
    if items is None:
        items = controls(st)
    matches = [i for i, _ in items if i["role"] == "CheckBox" and i["enabled"]
               and gui.matches(section, i.get("name", "")) and i["box"][1] == top
               and i["box"][0]-right in (13, 21)]
    if len(matches) == 1 and type(matches[0].get("checked")) is bool:
        return matches[0]
    return None


def _next_tab(tabs, section):
    if section in tabs:
        return section
    # Studio centers the chosen tab. Walk toward the requested section even when
    # Adjust and every tab on the opposite side have scrolled completely away.
    visible = sorted(tabs, key=lambda name: tabs[name][0])
    if len(visible) < 2:
        return None
    positions = [SECTIONS.index(name) for name in visible]
    if positions != sorted(positions):
        raise gui.StudioError("Unexpected inspector tab order")
    target = SECTIONS.index(section)
    if target < positions[0]:
        return visible[0]
    if target > positions[-1]:
        return visible[-1]
    return None


def speed_visible(st, image, right, edge, top):
    """A timeline shortcut can leave the Speed tab outside the visible strip."""
    scale = st.s / .4
    captions = st.ocr((right, top+round(9*scale), edge, top+round(46*scale)), 3, image=image)
    return (len(captions) == 2 and captions[0][1][2] < captions[1][1][0]
            and gui.matches("constant speed", captions[0][0])
            and gui.matches("variable speed", captions[1][0]))


def inspector_status(st, pid, state):
    """Read the selected panel and the visible portion of the strip without scrolling."""
    image = st.shot()
    tabs = _sections(st, image)
    items = controls(st)
    switches = {name: item for name in ("effects", "dashboard")
                if (item := inspector_switch(st, name, items)) is not None}
    bright = [name for name, box in tabs.items() if image.crop(box).convert("L").getextrema()[1] > 213]
    candidates = set(bright).union(switches)
    if not candidates:
        # Opening the perspective badge also leaves the strip at its old position.
        right, _, edge, top = _header(st)
        rock = [i for i, _ in items if i["role"] == "CheckBox" and i.get("name") == "RockSteady"
                and i["box"][0]-right in (13, 21) and i["box"][1] == 186]
        if len(rock) == 1:
            lines = st.ocr((right, top+44, edge, top+80), 3, image=image)
            if sum(gui.matches(mode, word) for word, _ in lines
                   for mode in ("free view", "camera view", "direction lock")) == 1:
                candidates.add("video")
        elif speed_visible(st, image, right, edge, top):
            candidates.add("speed")
        elif any(i["role"] == "CheckBox" and gui.matches("filter", i.get("name", ""))
                 for i, _ in items):
            # The clip's More menu can open Adjust > Filter without scrolling the tab strip.
            from . import filters
            filters.controls(st)
            candidates.add("adjust")
    if len(candidates) != 1 or editor(st, pid) != state:
        raise gui.StudioError("Cannot verify a single active inspector on the selected shot")
    section, = candidates
    result = {"status": "verified", "section": section,
              "visible_tabs": sorted(tabs, key=lambda name: tabs[name][0])}
    if section in switches:
        result["enabled"] = switches[section]["checked"]
    elif section == "dashboard":
        raise gui.StudioError("Cannot verify the Dashboard switch")
    return result


def _recenter_speed(st, pid, state, image):
    """Undo can leave only the tail of Dashboard visible above the Speed panel."""
    from . import framing, timeline
    from .playback import Player

    left, top, right, bottom = area = _header(st)
    if st.s != .4 or not speed_visible(st, image, left, right, bottom):
        return False
    player = Player(st, pid)
    doc = draft.load(pid)[1]
    summary = draft.summarize(doc)
    frame = player.frame()
    clips = timeline.layer_video(summary)

    def verify():
        player.check()
        if (player.state != state or player.running() or player.frame() != frame
                or draft.load(pid)[1] != doc):
            raise gui.StudioError(STALE)
        return framing.layer_selection(st, player, summary)[1]

    selected = verify()
    if len(selected) != 1 or not 0 <= selected[0] < len(clips):
        return False
    clip = clips[selected[0]]
    if clip.get("keyframe_groups"):
        return False
    current = st.shot()
    if (image.crop(area).tobytes() != current.crop(area).tobytes()
            or not speed_visible(st, current, left, right, bottom) or verify() != selected):
        raise gui.StudioError(STALE)
    timeline.select_layer(st, player, summary, [])
    if verify():
        raise gui.StudioError(STALE)
    timeline.select_layer(st, player, summary, [clip["clip_id"]])
    if verify() != selected:
        raise gui.StudioError(STALE)
    return True


def inspector(st, pid, section):
    """Follow stable neighboring tabs and stop on missing tabs or a repeated layout."""
    state = editor(st, pid)
    if section == "status":
        return inspector_status(st, pid, state)
    if section not in SECTIONS:
        raise ValueError("Unknown inspector section")
    visited = set()
    recentered = False
    for _ in range(len(SECTIONS)+1):
        image = st.shot()
        tabs = _sections(st, image)
        if section in ("effects", "dashboard") and inspector_switch(st, section):
            if editor(st, pid) != state:
                raise gui.StudioError(STALE)
            return {"section": section, "status": "verified"}
        if not tabs and not recentered and _recenter_speed(st, pid, state, image):
            recentered = True
            continue
        step = _next_tab(tabs, section)
        if step is None:
            break
        box = tabs[step]
        highlighted = image.crop(box).convert("L").getextrema()[1] > 213
        if highlighted:
            if step == section and section != "dashboard":
                return {"section": section, "status": "verified"}
            break
        key = (step, tuple(sorted(tabs)))
        if key in visited:
            break
        if editor(st, pid) != state:
            raise gui.StudioError(STALE)
        # Reopening a tracked shot can start a delayed horizontal scroll.
        # Never click a label that moved while we were checking the editor.
        area = _header(st)
        current = st.shot()
        if (image.size != current.size or image.crop(area).tobytes() != current.crop(area).tobytes()):
            time.sleep(.35)
            continue
        visited.add(key)
        st.click(*center(box))
        time.sleep(.65)
        # Wait for the strip to settle before identifying another intermediate tab.
        for _ in range(3):
            previous = st.shot().crop(area)
            time.sleep(.15)
            if previous.tobytes() == st.shot().crop(area).tobytes():
                break
    raise gui.StudioError("Could not verify the requested section. Select the clip and inspect its tabs.")


def _speed_mode(st, pid, variable):
    inspector(st, pid, "speed")
    state = editor(st, pid)
    left, _, right, top = _header(st)
    area = (left, top, right, top+round(580*st.s))
    mode = "variable speed" if variable else "constant speed"
    for attempt in range(3):
        labels = st.ocr(area, 3)
        hits = [box for text, box in labels if gui.matches(mode, text)]
        if len(hits) != 1 or editor(st, pid) != state:
            break
        grid = any(gui.matches("jump", text) for text, _ in labels)
        if grid == variable and (grid or any(i["role"] == "Edit" and i["box"][0] >= left
                and i.get("value", "").lower().endswith(("x", "×")) for i, _ in controls(st))):
            return labels
        if attempt < 2:
            a, b, c, d = hits[0]
            st.click((a+3*c)//4, (b+d)//2)
            time.sleep(0.8)
    raise gui.StudioError(f"Open Speed > {mode} and verify the selected clip")


def _preset_point(labels, preset, scale):
    """Use the localized caption and the two-row layout to reject a partial or shifted grid."""
    coords = {}
    for name in PRESETS:
        caption = "custom speed" if name == "custom" else name
        hits = [center(box) for label, box in labels if gui.matches(caption, label)]
        if len(hits) == 1:
            coords[name] = hits[0]
    if not all(name in coords for name in ("none", "montage", "jump", preset)):
        raise gui.StudioError("Could not read the Studio speed preset labels")
    x, y = coords["none"]
    dx = (coords["montage"][0] - x)/2
    dy = coords["jump"][1] - y
    i = PRESETS.index(preset)
    px, py = coords[preset]
    if (not 100*scale < dx < 250*scale or not 150*scale < dy < 300*scale
            or abs(px - x - i%4*dx) > dx/3 or abs(py - y - i//4*dy) > dy/4):
        raise gui.StudioError("Unrecognized Studio speed preset grid")
    return px, round(py-dy/2)


def preset_active(image, point, scale):
    x, y = point
    d = round(60*scale)
    region = image.crop((x-d, y-d, x+d, y+d)).convert("RGB")
    pixels = region.load()
    return sum(pixels[a, b][0] > 180 and max(pixels[a, b][1:]) < 115
               for b in range(2*d) for a in range(2*d)) >= max(6, round(80*scale*scale))


def curve(st, pid, preset, clip_id=None):
    target = SpeedTarget(st, pid, clip_id)
    before = target.before
    state = editor(st, pid)
    backup = str(draft.backup(pid))
    labels = _speed_mode(st, pid, True)
    point = _preset_point(labels, preset, st.s)
    for attempt in range(4):
        if editor(st, pid) != state:
            raise gui.StudioError(STALE)
        if preset_active(st.shot(), point, st.s) or (attempt and target.read() != before):
            break
        target.check()
        st._send(st.hwnd, *point, hover=.04)
        time.sleep(.8)
    end = time.monotonic() + 15
    while time.monotonic() < end:
        time.sleep(0.6)
        if editor(st, pid) != state:
            raise gui.StudioError(STALE)
        item = target.read()
        if (item["clip_id"] != before["clip_id"] or item["source_in"] != before["source_in"]
                or item["source_out"] != before["source_out"]):
            raise gui.StudioError("Studio changed the source range. Inspect the project before retrying.")
        if not preset_active(st.shot(), point, st.s):
            continue
        if ((preset == "none" and item.get("speed_type") != 3)
                or (item.get("speed_type") == 3 and item.get("curve_type") == PRESETS.index(preset)
                    and len(item.get("curve_speeds", [])) >= 2)):
            return {"status": "verified", "clip_id": before["clip_id"], "preset": preset, "timeline": item["timeline"],
                    "points": item.get("curve_speeds", []), "backup": backup,
                    "audio_filter_disabled": {"before": target.initial_audio, "after": target.saved_audio}}
    return {"status": "unconfirmed", "backup": backup, "next": "Inspect the saved clip before retrying."}


def open_settings(st, page):
    """Navigate the Studio menu through typed accessible menu items."""
    original = identity(st)
    if original[2] or original[-1]:
        raise gui.StudioError("Close the current menu or dialog before opening settings")
    available = [i for i, _ in controls(st) if i["role"] == "Button" and i["enabled"]
                 and i["box"][0] < st.s*55 and i["box"][1] < st.s*50]
    if len(available) != 1:
        raise gui.StudioError("Cannot identify the Studio main menu")
    button = available[0]["box"]
    if not any(gui.matches("menu", t) for t, _ in st.ocr(button, 4)) or original != identity(st):
        raise gui.StudioError("Cannot confirm the Studio menu caption")
    st.click(*center(button))
    for label in ("preferences", page):
        time.sleep(0.55)
        if not st.overlay() or identity(st)[3] != original[3]:
            raise gui.StudioError("Studio menu changed")
        items = [c for i, c in controls(st) if i["role"] == "MenuItem" and i["enabled"]
                 and gui.matches(label, i.get("name", ""))]
        if len(items) != 1 or not items[0].GetInvokePattern().Invoke():
            raise gui.StudioError(f"Cannot identify or open {label} in Studio")
    time.sleep(0.8)
    view = surface(st)
    if view is st and not st.dialogs():
        raise gui.StudioError("Studio did not show a settings dialog")
    return {"requested": page, "status": "dialog_open", "next": "Inspect the dialog before editing."}
