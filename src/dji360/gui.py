"""Drive DJI Studio's window in the background.

Reads the screen with PrintWindow + Windows OCR + UI Automation and clicks by posting messages to
DJI Studio's own window. The mouse, keyboard focus and other windows are never touched.

Every step checks that DJI Studio reached the expected state and retries if not: Qt swallows the first
click after a popup closes, so a click alone proves nothing.
"""
from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as w
import difflib
import os
import re
import subprocess
import threading
import time
import unicodedata
from _ctypes import COMError
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageOps

import uiautomation as uia

from . import draft, install
from .editor_lock import editor_access
from .labels import COPY_SUFFIX, matches, option_matches, row_center

_user32, _gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
_user32.GetWindowDC.restype = w.HDC
_user32.GetWindowDC.argtypes = [w.HWND]
_user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
_user32.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
_user32.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT,
                                        ctypes.POINTER(ctypes.c_size_t)]
_user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
_user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_user32.ScreenToClient.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
_user32.FindWindowExW.restype = w.HWND
_user32.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
_user32.GetWindow.restype = w.HWND
_user32.GetWindow.argtypes = [w.HWND, w.UINT]
_gdi32.CreateCompatibleDC.restype = w.HDC
_gdi32.CreateCompatibleDC.argtypes = [w.HDC]
_gdi32.CreateCompatibleBitmap.restype = w.HBITMAP
_gdi32.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
_gdi32.SelectObject.restype = w.HGDIOBJ
_gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
_gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
_gdi32.DeleteDC.argtypes = [w.HDC]
_gdi32.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]

BASE_DPI = 240  # offsets below were measured at 250 % scaling
LOCK = threading.RLock()


class StudioError(RuntimeError):
    pass


class StudioNotResponding(StudioError):
    """The editor failed the bounded message-loop probe."""


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD),
                ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD),
                ("biClrImportant", w.DWORD)]


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace(" ", "")
    return s.replace("\u4e00", "-").replace("—", "-").replace("×", "x")


# ---------------------------------------------------------------- finding DJI Studio

def _find_hwnd() -> int | None:
    pids = {p.pid for p in draft.studio_processes()}
    found: list[tuple[int, int]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
    def cb(h, _):
        pid = w.DWORD()
        _user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and _user32.IsWindowVisible(h):
            t = ctypes.create_unicode_buffer(128)
            _user32.GetWindowTextW(h, t, 128)
            if t.value == "DJI Studio":
                r = w.RECT()
                _user32.GetWindowRect(h, ctypes.byref(r))
                found.append(((r.right - r.left) * (r.bottom - r.top), h))
        return True

    _user32.EnumWindows(cb, 0)
    return max(found)[1] if found else None


NOT_RESPONDING = ("DJI Studio did not respond. Wait for the editor and read the saved project "
                  "before retrying an edit.")


def responsive(hwnd):
    """Probe the message loop with WM_NULL, without invoking UI Automation or sending input."""
    result = ctypes.c_size_t()
    # SMTO_BLOCK | SMTO_ABORTIFHUNG | SMTO_ERRORONEXIT
    return bool(_user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 0x23, 1500, ctypes.byref(result)))


def require_response(hwnd):
    if not responsive(hwnd):
        raise StudioNotResponding(NOT_RESPONDING)


def dialog_handles(pid):
    """Filter native top-level dialogs before requesting accessibility data."""
    seen, own = set(), set()
    hwnd = None
    while True:
        hwnd = _user32.FindWindowExW(None, hwnd, "#32770", None)
        if not hwnd:
            return own
        if hwnd in seen or len(seen) >= 512:
            raise StudioError("The list of Windows dialogs changed")
        seen.add(hwnd)
        owner = w.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and _user32.IsWindowVisible(hwnd):
            own.add(hwnd)


class Studio:
    """One DJI Studio main window. Coordinates are pixels from the window's top-left.

    Since 1.2 dialogs open in a second window, "AppOverlay", of the same size exactly on top of the main one;
    while it is up, that is the window to look at and to click.
    """

    def __init__(self, hwnd: int):
        self.hwnd = hwnd
        self.s = _user32.GetDpiForWindow(hwnd) / BASE_DPI
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE: restore without stealing focus
            time.sleep(1.0)

    # -- looking
    def rect(self) -> tuple[int, int, int, int]:
        return self._window_rect(self.hwnd)

    @staticmethod
    def _window_rect(hwnd):
        r = w.RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(r)):
            raise StudioError("Cannot locate Studio's window")
        return r.left, r.top, r.right, r.bottom

    def overlay(self) -> int | None:
        h = None
        while h := _user32.FindWindowExW(None, h, None, "AppOverlay"):
            if _user32.GetWindow(h, 4) == self.hwnd and _user32.IsWindowVisible(h):  # 4 = GW_OWNER
                return h
        return None

    def fullscreen_overlay(self):
        left, top, right, bottom = self.rect()
        for c in self.children():
            if (c.AutomationId == "playerOverlay" and c.NativeWindowHandle
                    and _user32.IsWindowVisible(c.NativeWindowHandle)
                    and self.rel(c) == (0, 0, right-left, bottom-top)):
                return c
        return None

    def player(self, allow_preview=False):
        """The GPU preview is a separate child window and may be black in the parent capture."""
        names = ("editor_render", "mediaPreview_render") if allow_preview else ("editor_render",)
        render = next((w for w in self.children() if w.Name in names and w.NativeWindowHandle), None)
        if render is None or render.ProcessId != self.root().ProcessId:
            raise StudioError("No visible Studio player")
        box = self.rel(render)
        if box[2] <= box[0] or box[3] <= box[1]:
            raise StudioError("The player is not visible")
        return box, self._capture(render.NativeWindowHandle)

    def shot(self, include_player: bool = False) -> Image.Image:
        im, over = self._capture(self.hwnd), self.overlay()
        if include_player and any(c.AutomationId == "playerOverlay" for c in self.children()):
            box, frame = self.player(allow_preview=True)
            im.paste(frame, box[:2])
            for c in self.children():
                if c.Name != "multiView_render" or not c.NativeWindowHandle:
                    continue
                if c.ProcessId == self.root().ProcessId and _user32.IsWindowVisible(c.NativeWindowHandle):
                    im.paste(self._capture(c.NativeWindowHandle), self.rel(c)[:2])
        if over:
            parent, popup = self.rect(), self._window_rect(over)
            top = self._capture(over)  # black where it is see-through
            if (self.overlay() != over or self.rect() != parent or self._window_rect(over) != popup
                    or top.size != (popup[2]-popup[0], popup[3]-popup[1])
                    or im.size != (parent[2]-parent[0], parent[3]-parent[1])):
                raise StudioError("Studio moved during the screenshot. Inspect the window again")
            # Windows may reposition AppOverlay separately after a display change.
            # Keep screenshots, UI Automation and directed clicks in editor coordinates.
            r, g, b = top.split()
            solid = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v else 0)
            im = im.point(lambda v: v // 2)
            im.paste(top, (popup[0]-parent[0], popup[1]-parent[1]), solid)
        return im

    @staticmethod
    def _capture(hwnd: int) -> Image.Image:
        require_response(hwnd)
        box = w.RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(box))
        W, H = box.right - box.left, box.bottom - box.top
        dc = _user32.GetWindowDC(hwnd)
        mem = _gdi32.CreateCompatibleDC(dc)
        bmp = _gdi32.CreateCompatibleBitmap(dc, W, H)
        old = _gdi32.SelectObject(mem, bmp)
        try:
            if not _user32.PrintWindow(hwnd, mem, 2):  # PW_RENDERFULLCONTENT
                raise StudioError("could not capture the DJI Studio window")
            hdr = _BITMAPINFOHEADER(40, W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
            buf = ctypes.create_string_buffer(W * H * 4)
            _gdi32.GetDIBits(mem, bmp, 0, H, buf, ctypes.byref(hdr), 0)
            return Image.frombuffer("RGB", (W, H), buf.raw, "raw", "BGRX", 0, 1)
        finally:
            _gdi32.SelectObject(mem, old)
            _gdi32.DeleteObject(bmp)
            _gdi32.DeleteDC(mem)
            _user32.ReleaseDC(hwnd, dc)

    def ocr(self, box: tuple[int, int, int, int] | None = None, zoom: float = 1.0, contrast: bool = False,
            *, image=None, words: bool = False) -> list[tuple[str, tuple]]:
        """[(normalised text, (x0, y0, x1, y1) in window coordinates)]"""
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter

        im = self.shot() if image is None else image
        ox, oy = (box[0], box[1]) if box else (0, 0)
        if box:
            im = im.crop(box)
        if contrast:
            # White text on a red action button is clearest in the green channel.
            im = im.getchannel("G").point(lambda x: 255 if x > 145 else 0).convert("RGB")
        if zoom != 1:
            im = im.resize((int(im.width * zoom), int(im.height * zoom)), Image.LANCZOS)
        dwr = DataWriter()
        dwr.write_bytes(im.convert("RGBA").tobytes("raw", "BGRA"))
        sb = SoftwareBitmap.create_copy_from_buffer(dwr.detach_buffer(), BitmapPixelFormat.BGRA8, im.width, im.height)
        engine = OcrEngine.try_create_from_language(Language(os.getenv("DJI360_OCR", "en-US"))) \
            or OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise StudioError("Windows OCR has no language pack installed")

        async def go():
            return await engine.recognize_async(sb)

        out = []
        lines = _run_async(go).lines
        items = [word for line in lines for word in line.words] if words else lines
        for line in items:
            rs = [line.bounding_rect] if words else [x.bounding_rect for x in line.words]
            x0, y0 = min(r.x for r in rs), min(r.y for r in rs)
            x1, y1 = max(r.x + r.width for r in rs), max(r.y + r.height for r in rs)
            out.append((norm_text(line.text), (int(x0 / zoom + ox), int(y0 / zoom + oy),
                                               int(x1 / zoom + ox), int(y1 / zoom + oy))))
        return out

    # -- accessibility
    def root(self):
        require_response(self.hwnd)
        return uia.ControlFromHandle(self.hwnd)

    def children(self) -> list:
        return self.root().GetChildren()

    def rel(self, ctrl) -> tuple[int, int, int, int]:
        r, (x0, y0, _, _) = ctrl.BoundingRectangle, self.rect()
        return r.left - x0, r.top - y0, r.right - x0, r.bottom - y0

    def by_id(self, aid: str):
        if aid == "playerOverlay":
            # Multi-view reuses this ID on all four side windows. Neither the
            # main overlay nor a side window spans the entire player toolbar.
            found = [c for c in self.children() if c.AutomationId == aid
                     and c.NativeWindowHandle and _user32.IsWindowVisible(c.NativeWindowHandle)]
            if len(found) > 1 or any(c.Name == "multiView_overlay" for c in found):
                raise StudioError("Switch to single view with dji_multiview(enabled=false) first")
            return found[0] if found else None
        return next((k for k in self.children() if k.AutomationId == aid), None)

    def dialogs(self) -> list:
        # since 1.2 the editor also keeps a "playerOverlay" window over the player at all times
        found = [k for k in self.children() if k.ControlTypeName == "WindowControl"
                 and k.AutomationId != "playerOverlay" and k.Name != "AppOverlay"]
        over = self.overlay()
        if over:
            found += [k for k in uia.ControlFromHandle(over).GetChildren() if k.ControlTypeName == "WindowControl"]
        return found

    def tabs(self) -> list:
        ts = [k for k in self.children() if k.AutomationId.startswith("delegateItemForProjectListView")]
        return sorted(ts, key=lambda k: int(re.sub(r"\D", "", k.AutomationId) or 0))

    # -- acting
    def _target(self) -> int:
        """The window that takes clicks and keys."""
        over = self.overlay()
        if over is None:
            return self.hwnd
        if _export_open(self) and _user32.GetWindowLongW(over, -20) & 0x20:  # WS_EX_TRANSPARENT
            # DJI Studio sometimes leaves the overlay click-through; clicking the window behind it makes it solid
            # again. With a dialog up, the export button there does nothing.
            button = self.by_id("appBar_exportRectangle")
            if button is not None:
                a, b, c, d = self.rel(button)
                self._send(self.hwnd, (a + c) // 2, (b + d) // 2)
                time.sleep(0.3)
        return over if self.dialogs() else self.hwnd

    def _send(self, hwnd: int, x: int, y: int, down: int = 0x0201, up: int = 0x0202, key: int = 1,
              hover: float = 0.08) -> None:
        require_response(hwnd)
        x0, y0, _, _ = self.rect()
        p = w.POINT(x0 + int(x), y0 + int(y))
        _user32.ScreenToClient(hwnd, ctypes.byref(p))
        at = ((p.y & 0xFFFF) << 16) | (p.x & 0xFFFF)
        _user32.PostMessageW(hwnd, 0x0200, 0, at)
        time.sleep(hover)
        _user32.PostMessageW(hwnd, down, key, at)
        time.sleep(0.06)
        _user32.PostMessageW(hwnd, up, 0, at)

    def click(self, x: int, y: int) -> None:
        self._send(self._target(), x, y)

    def right_click(self, x: int, y: int) -> None:
        self._send(self._target(), x, y, 0x0204, 0x0205, 2, 0.15)

    def type_text(self, text: str) -> None:
        hwnd = self._target()
        for ch in text:
            _user32.PostMessageW(hwnd, 0x0102, ord(ch), 1)
            time.sleep(0.03)

    def press_enter(self) -> None:
        hwnd = self._target()
        _user32.PostMessageW(hwnd, 0x0100, 0x0D, 0x001C0001)
        time.sleep(0.05)
        _user32.PostMessageW(hwnd, 0x0101, 0x0D, 0xC01C0001)

    def click_ctrl(self, ctrl) -> None:
        a, b, c, d = self.rel(ctrl)
        self.click((a + c) // 2, (b + d) // 2)

    def wheel(self, x: int, y: int, notches: int) -> None:
        x0, y0, _, _ = self.rect()
        wp = ((notches * 120) & 0xFFFF) << 16
        lp = (((y0 + int(y)) & 0xFFFF) << 16) | ((x0 + int(x)) & 0xFFFF)
        _user32.PostMessageW(self._target(), 0x020A, wp, lp)

    def until(self, act: Callable[[], None], done: Callable[[], bool], what: str, tries: int = 6,
              wait: float = 2.0) -> None:
        """Do `act` until `done`; never repeats the action once the state is reached."""
        if done():
            return
        for _ in range(tries):
            act()
            end = time.time() + wait
            while time.time() < end:
                time.sleep(0.25)
                if done():
                    time.sleep(0.25)
                    return
        p = w.POINT()
        _user32.GetCursorPos(ctypes.byref(p))
        x0, y0, x1, y1 = self.rect()
        hint = (" The mouse pointer is resting on DJI Studio's window, which can cancel background clicks: "
                "move it off the window and try again.") if x0 <= p.x < x1 and y0 <= p.y < y1 else ""
        raise StudioError(f"DJI Studio did not respond: {what}.{hint}")


def _run_async(factory):
    box: dict = {}

    def target():
        try:
            box["v"] = asyncio.run(factory())
        except BaseException as e:  # re-raised in the caller's thread
            box["e"] = e

    t = threading.Thread(target=target)
    t.start()
    t.join(30)
    if "e" in box:
        raise box["e"]
    if "v" not in box:
        raise StudioError("OCR timed out")
    return box["v"]


def _launch(exe: Path) -> None:
    """Start DJI Studio the way a double-click does: from Explorer, not as a child of this server.

    MCP clients stop a server by killing everything it started (on Windows through a job object), and a DJI
    Studio started here would go down with it, unsaved work and all."""
    if not draft.studio_running():
        subprocess.run([str(Path(os.environ["SystemRoot"]) / "explorer.exe"), str(exe)], timeout=30)  # explorer hands it to the shell and exits


@contextmanager
def studio(launch: bool = True, *, allow_fullscreen=False):
    """Exclusive access to the DJI Studio window (starts DJI Studio if it is not running)."""
    with LOCK, editor_access(), uia.UIAutomationInitializerInThread():
        hwnd = _find_hwnd()
        if hwnd is None and launch:
            exe = install.exe()
            if exe is None:
                raise StudioError("DJI Studio not found; set the DJI_STUDIO_EXE environment variable")
            _launch(exe)
            end = time.time() + 60
            while hwnd is None and time.time() < end:
                time.sleep(1)
                hwnd = _find_hwnd()
            time.sleep(5)
        if hwnd is None:
            raise StudioError("DJI Studio is not running")
        require_response(hwnd)
        try:
            window = Studio(hwnd)
            # UI Automation still lists the hidden timeline and toolbar under the full-screen player.
            if not allow_fullscreen and window.fullscreen_overlay() is not None:
                raise StudioError("Exit full screen with dji_fullscreen before operating the editor")
            yield window
        except COMError as exc:
            # A native edit might already be saved. Never replay it after an accessibility failure.
            if not responsive(hwnd):
                raise StudioNotResponding(NOT_RESPONDING) from exc
            raise StudioError("Studio accessibility failed. Inspect the editor and read the saved "
                              "project before retrying an edit.") from exc


# ---------------------------------------------------------------- projects

def _is_home(st: Studio) -> bool:
    return st.by_id("appBar_exportRectangle") is None and any(matches("home", t.split("(")[0]) for t, _ in st.ocr())


def go_home(st: Studio) -> None:
    _no_dialog(st)
    if _is_home(st):
        return
    menu = min((k for k in st.children() if k.ControlTypeName == "ButtonControl"),
               key=lambda k: k.BoundingRectangle.left)
    a, b, c, d = st.rel(menu)
    st.until(lambda: st.click(c + int((270 if st.tabs() else 60) * st.s), (b + d) // 2), lambda: _is_home(st), "open the home page")


def _no_dialog(st: Studio) -> None:
    if st.dialogs():
        raise StudioError("a dialog is open in DJI Studio; close it first")


def project_name(pid: int) -> str:
    for p in draft.list_projects():
        if p.id == pid:
            return p.name
    raise StudioError(f"no DJI Studio project with id {pid}")


def _cards(st: Studio) -> list[tuple[int, int, int]]:
    """Project cards visible on the home page: (project id, x, y of the thumbnail centre).

    A label is assigned to the project whose name it resembles most, because OCR misreads
    brackets and dashes. Ambiguous matches are excluded.
    """
    projects = [(p.id, p.name) for p in draft.list_projects()]
    top = int(540 * st.s)
    W, H = st.rect()[2] - st.rect()[0], st.rect()[3] - st.rect()[1]
    best: list[list] = []  # [score, x0, y0, matching ids]; OCR at two sizes, the better reading of a label wins
    for zoom in (1.6, 1.0):
        # Windows OCR can deskew a large crop differently at each zoom.
        # Avoid interpreting the shifted second reading as another thumbnail.
        if len({pid for score, _, _, ids in best if score >= 0.9 for pid in ids}) == len(projects):
            break
        for text, (x0, y0, x1, y1) in st.ocr((int(500 * st.s), top, W, H), zoom):
            label = _bare(text)
            scored = []
            for pid, name in projects:
                # The Spanish build still appends a Chinese copy suffix.
                stem, suffix = name.removesuffix(COPY_SUFFIX), COPY_SUFFIX
                if name.endswith(suffix) and text.startswith(norm_text(stem) + "-"):
                    score = 0.96 if any(other.startswith(stem + '-') and other != name for _, other in projects) else 1.01
                else:
                    score = difflib.SequenceMatcher(None, label, _bare(norm_text(name))).ratio()
                scored.append((score, pid))
            score = max((r for r, _ in scored), default=0)
            if score < 0.75:
                continue
            entry = [score, x0, y0, [pid for r, pid in scored if r == score]]
            same = next((e for e in best if abs(e[1] - x0) < 120 * st.s and abs(e[2] - y0) < 160 * st.s), None)
            if same is None:
                best.append(entry)
            elif score > same[0]:
                same[:] = entry
    return [(pid, x0 + int(90 * st.s), y0 - int(150 * st.s)) for score, x0, y0, ids in best if len(ids) == 1 and score >= 0.9 for pid in ids]


def open_project(st: Studio, pid: int) -> None:
    _no_dialog(st)
    ids = draft.open_project_ids()
    if len(st.tabs()) != len(ids):
        raise StudioError("Project tabs changed. Try again once Studio has finished loading.")
    if pid in ids:  # already open: select its tab
        st.click_ctrl(st.tabs()[ids.index(pid)])
        st.until(lambda: st.click_ctrl(st.tabs()[ids.index(pid)]),
                 lambda: st.by_id("appBar_exportRectangle") is not None, f"select project {pid}")
        time.sleep(0.8)
        return
    name = project_name(pid)
    go_home(st)
    W = st.rect()[2] - st.rect()[0]
    for _ in range(12):
        for x, y in [(x, y) for cid, x, y in _cards(st) if cid == pid]:
            before = set(draft.open_project_ids())
            st.until(lambda: st.click(x, y), lambda: st.by_id("appBar_exportRectangle") is not None,
                     f"open project '{name}'", wait=6)
            end = time.time() + 6
            while time.time() < end and set(draft.open_project_ids()) == before:
                time.sleep(0.3)
            if pid in draft.open_project_ids():
                time.sleep(1.5)
                return
            for wrong in set(draft.open_project_ids()) - before:  # same name, other project
                close_project(st, wrong)
            go_home(st)
        st.wheel(W // 2, int(1200 * st.s), -5)
        time.sleep(0.8)
    raise StudioError(f"project '{name}' (id {pid}) was not found on DJI Studio's home page")


def _card_menu(st: Studio, pid: int, item: str) -> tuple[int, int]:
    """Right-click a project card and pick a menu item by its exact text (never by position)."""
    go_home(st)
    cards = _cards(st)
    spots = [(x, y) for cid, x, y in cards if cid == pid]
    if len(spots) != 1 or any(cid != pid and (x, y) in spots for cid, x, y in cards):
        raise StudioError(f"project {pid} is not uniquely visible on the home page ({len(spots)} matches)")
    x, y = spots[0]
    st.until(lambda: st.right_click(x, y), lambda: bool(st.dialogs()), "open the project menu")
    time.sleep(0.4)
    menu = st.rel(st.dialogs()[0])
    box = menu

    def dismiss():
        st.click(int(1700 * st.s), int(1500 * st.s))  # empty area

    def pick():  # reads the menu again before every click: Delete sits right next to the other items
        for zoom in (1.6, 1.0, 2.0):
            hits = [r for t, r in st.ocr(box, zoom) if matches(item, t)]
            if len(hits) == 1:
                a, b, c, d = hits[0]
                st.click((a + c) // 2, (b + d) // 2)
                return
        dismiss()
        raise StudioError(f"menu item '{item}' was not found")

    def gone() -> bool:  # closed, or replaced by another popup (the rename box)
        dialogs = st.dialogs()
        return not dialogs or st.rel(dialogs[0]) != menu

    try:
        st.until(pick, gone, f"choose '{item}'", wait=1.5)
    except StudioError:
        dismiss()
        raise
    return x, y


def duplicate_project(st: Studio, pid: int) -> int:
    source = draft.load_for_write(pid)[1]["signature"]
    before = {p.id for p in draft.list_projects()}
    _card_menu(st, pid, "duplicate")
    end = time.time() + 15
    while time.time() < end:
        time.sleep(0.5)
        new = [p.id for p in draft.list_projects() if p.id not in before]
        if len(new) > 1:
            raise StudioError("Multiple projects appeared during duplication. No draft was edited.")
        if new and draft.draft_dir(new[0]).is_dir():
            time.sleep(1.0)
            if draft.load_for_write(new[0])[1]["signature"] != source:
                raise StudioError("The new draft differs from the template. No changes were made to it.")
            return new[0]
    raise StudioError(f"DJI Studio did not duplicate project {pid}")


def selected_name(image):
    """Check that the inline name is selected and pad both ends for Windows OCR."""
    width, height = image.size
    if (width, height) != (120, 16):
        raise StudioError("Unexpected Home name editor size")
    bg = image.getpixel((0, 0))
    end = next((x for x in range(width) if image.getpixel((x, 0)) != bg), width)
    if (min(bg) < 225 or not 1 <= end < width or any(
            image.getpixel((x, y)) != bg if x < end else max(image.getpixel((x, y))) > 60
            for y in (0, height-1) for x in range(width))):
        raise StudioError("Cannot verify the selected text in the Home name editor")
    return ImageOps.expand(image.crop((0, 0, end, height)), border=8, fill=bg)


def rename_project(st: Studio, pid: int, name: str, *, expected_names=None) -> None:
    old = {p.id: p.name for p in draft.list_projects()}
    if expected_names is not None and old != expected_names:
        raise StudioError("The project list changed before rename")
    x, _ = _card_menu(st, pid, "rename")
    end = time.time() + 4
    while time.time() < end and not st.dialogs():
        time.sleep(0.2)
    time.sleep(0.6)
    edits = st.dialogs()
    if len(edits) != 1:
        raise StudioError("The rename box did not open")
    left, top, right, bottom = st.rel(edits[0])
    if not left <= x <= right or bottom - top > 100 * st.s:
        raise StudioError("the rename box did not open")
    if expected_names is not None:
        box = left, top, right, bottom
        labels = [t for t, _ in st.ocr(zoom=3, image=selected_name(st.shot().crop(box)))]
        current = st.dialogs()
        if (labels != [norm_text(old[pid])] or len(current) != 1 or st.rel(current[0]) != box
                or current[0].ClassName != "QQuickPopupItem" or not current[0].HasKeyboardFocus
                or st.tabs() or st.overlay() or {p.id: p.name for p in draft.list_projects()} != old):
            raise StudioError("Cannot verify the original name and focused Home editor")
    st.type_text(name)
    time.sleep(0.3)
    if expected_names is not None:
        current = st.dialogs()
        if len(current) != 1 or st.rel(current[0]) != box or not current[0].HasKeyboardFocus:
            raise StudioError("The Home name editor changed. Inspect the project before retrying")
    st.press_enter()
    time.sleep(1.2)
    now = {p.id: p.name for p in draft.list_projects()}
    changed = {i: (old[i], now.get(i)) for i in old if now.get(i) != old[i]}
    if set(changed) - {pid}:
        raise StudioError(f"renamed the wrong project: {changed}")
    if now.get(pid) != name:
        raise StudioError(f"rename failed: the project is called '{now.get(pid)}'")


def new_project(st: Studio, name: str, template: int | None = None, ratio: str | None = None) -> int:
    """DJI Studio throws away empty projects when they close, so start from a duplicate and empty it."""
    if not name.strip() or len(name) > 64 or any(ord(c) < 32 or ord(c) > 65535 for c in name):
        raise ValueError("Use a project name of 1-64 printable characters")
    if any(p.name.casefold() == name.casefold() for p in draft.list_projects()):
        raise StudioError("Choose a unique project name")
    if template is None:
        nova = [p for p in draft.list_projects() if p.format == "nova" and not p.open_in_studio]
        if not nova:
            raise StudioError("Save and close a project with a clip in DJI Studio first")
        template = next((p.id for p in nova if p.name == "StudioSeed"), nova[0].id)
    # Check before creating a copy if Studio has not written its tab list yet.
    draft.open_project_ids(require_explicit=True)
    pid = duplicate_project(st, template)
    rename_project(st, pid, name)
    draft.make_blank(pid, ratio)
    return pid


def close_project(st: Studio, pid: int) -> None:
    """Close a project's tab. DJI Studio saves it on close."""
    _no_dialog(st)
    ids = draft.open_project_ids()
    tabs = st.tabs()
    if len(tabs) != len(ids):
        raise StudioError(f"Studio shows {len(tabs)} tabs and lists {len(ids)} projects. Check dji_recovery after a restart.")
    if pid not in ids:
        return
    _, b, c, d = st.rel(tabs[ids.index(pid)])
    st.until(lambda: st.click(c - int(37 * st.s), (b + d) // 2) if draft.open_project_ids() == ids else None,
             lambda: pid not in draft.open_project_ids(), f"close project {pid}", tries=2, wait=6)
    time.sleep(1.0)


# ---------------------------------------------------------------- export

def _confirm(st: Studio):
    for dlg in st.dialogs():
        for k in dlg.GetChildren():
            if k.AutomationId == "globalExportConfirm":
                return dlg, k
    return None, None


def _export_open(st: Studio) -> bool:
    return _confirm(st)[1] is not None


def open_export_dialog(st: Studio) -> None:
    def act():
        k = st.by_id("appBar_exportRectangle")
        if k is None:
            raise StudioError("no project is open in DJI Studio")
        st.click_ctrl(k)

    st.until(act, lambda: _export_open(st), "open the export dialog", wait=5)
    time.sleep(0.8)


def _is_queue(dlg) -> bool:
    return dlg.ClassName == "QQuickPopupItem" and any(
        item.AutomationId == "globalExportButtonEntrance" and item.ControlTypeName == "TabItemControl"
        for bar in dlg.GetChildren() if bar.ControlTypeName == "TabControl" for item in bar.GetChildren()
    )


def _export_dialogs(st: Studio):
    dialogs = st.dialogs()
    if getattr(st, "_export_queue", None) and st.overlay() == st._export_queue:
        return [d for d in dialogs if not _is_queue(d)]
    return dialogs


def _activate_export(st: Studio) -> None:
    over, _ = _export_surface(st)
    if not _user32.GetWindowLongW(over, -20) & 0x20:
        return
    # Studio's own task panel enables mouse input on a click-through overlay.
    # It must fit to the right of the form. Never click any job or queue action.
    button = st.by_id("exportListButton")
    if not button or not button.IsEnabled or button.ProcessId != st.root().ProcessId:
        raise StudioError("Cannot identify Studio's export task button")
    a, b, c, d = st.rel(button)
    right = st.rel(_form(st)[0])[2]
    if c - right < 900*st.s or _export_surface(st)[0] != over:
        raise StudioError("Widen the Studio window before opening export tasks")
    st._send(st.hwnd, (a+c)//2, (b+d)//2)
    time.sleep(.8)
    panels = [dlg for dlg in st.dialogs() if _is_queue(dlg)]
    if len(panels) == 1 and st.overlay() == over:
        st._export_queue = over
        if st.rel(panels[0])[0] <= right:
            raise StudioError("Studio's task list obscures the export settings")
    if _export_surface(st)[0] != over or _user32.GetWindowLongW(over, -20) & 0x20:
        raise StudioError("Studio did not enable the export dialog")


def _dismiss_queue(st: Studio) -> None:
    over = getattr(st, "_export_queue", None)
    if not over:
        return
    for _ in range(24):
        if st.overlay() != over:
            return
        dialogs = st.dialogs()
        if len(dialogs) == 1 and _is_queue(dialogs[0]):
            if uia.ControlFromHandle(over).ProcessId != st.root().ProcessId:
                raise StudioError("Studio's task panel changed")
            x, y, _, _ = st.rel(dialogs[0])
            st._send(over, x-round(60*st.s), y+round(60*st.s))
            time.sleep(.6)
            return
        if _export_open(st):
            return
        time.sleep(.25)


def _export_surface(st: Studio):
    dlg, confirm = _confirm(st)
    over = st.overlay()
    if (dlg is None or len(_export_dialogs(st)) != 1 or not over
            or uia.ControlFromHandle(over).ProcessId != st.root().ProcessId):
        raise StudioError("Expected one export dialog owned by DJI Studio")
    return over, confirm


def _cancel_point(st: Studio, over):
    current, confirm = _export_surface(st)
    dialog, _ = _confirm(st)
    buttons = [c for c in dialog.GetChildren() if c.ControlTypeName == "ButtonControl"
               and not c.AutomationId and c.IsEnabled and c.ClassName.startswith("BaseConfirmBtn_")]
    if current != over or len(buttons) != 1:
        raise StudioError("Cannot identify the export Cancel button")
    x, y, right, bottom = st.rel(buttons[0])
    a, b, _, d = st.rel(confirm)
    if not (x < right < a and abs(b-y) <= 2 and abs(d-bottom) <= 2 and bottom-y > 12):
        raise StudioError("Cannot separate Cancel from Export")
    rows = st.ocr((x-2, y-2, right+2, bottom+2), 3, True)
    if len(rows) != 1 or not matches("cancel export", rows[0][0]):
        raise StudioError("Missing export Cancel label")
    return (x+right)//2, (y+bottom)//2


def cancel_export_dialog(st: Studio) -> None:
    if not _export_open(st):
        return
    over, _ = _export_surface(st)
    # A click-through Qt overlay can ignore Cancel. Notify only Studio's
    # dialog of focus, then send Escape there without changing OS focus.
    for focus in (False, True):
        if focus:
            if _export_surface(st)[0] != over:
                raise StudioError("Export dialog changed before focus recovery")
            _user32.PostMessageW(over, 0x0007, st.hwnd, 0)
            time.sleep(.25)
            # On first launch the filename editor may consume Escape.
            if _export_surface(st)[0] != over:
                raise StudioError("Export dialog changed before keyboard navigation")
            _user32.PostMessageW(over, 0x0100, 9, 0x000F0001)
            _user32.PostMessageW(over, 0x0101, 9, 0xC00F0001)
            time.sleep(.25)
        if _export_surface(st)[0] != over:
            raise StudioError("Export dialog changed before cancellation")
        _user32.PostMessageW(over, 0x0100, 27, 0x00010001)
        time.sleep(.08)
        _user32.PostMessageW(over, 0x0101, 27, 0xC0010001)
        for _ in range(6):
            time.sleep(.2)
            if not _export_dialogs(st):
                _dismiss_queue(st)
                return
        if _export_surface(st)[0] != over:
            raise StudioError("Export dialog changed during cancellation")
    # Some forms ignore both Escape attempts after the Windows folder picker.
    _activate_export(st)
    point = _cancel_point(st, over)
    if _cancel_point(st, over) != point or _export_surface(st)[0] != over:
        raise StudioError("Export dialog moved before cancellation")
    st._send(over, *point)
    for _ in range(12):
        time.sleep(.2)
        if not _export_dialogs(st):
            _dismiss_queue(st)
            return
    raise StudioError("Studio did not dismiss the export dialog")


def _form(st: Studio):
    dlg, _ = _confirm(st)
    if dlg is None:
        raise StudioError("the export dialog is not open")
    pane = next(k for k in dlg.GetChildren() if k.ControlTypeName == "PaneControl")
    return pane, {k.Name or k.ControlTypeName: k for k in reversed(pane.GetChildren())}


def _row(st: Studio, label: str) -> tuple[int, tuple[int, int, int, int]]:
    """(y centre of a form row, form pane rect). The form scrolls: for panoramic video it has two more rows, and bitrate is
    below the fold."""
    for scroll in (0, -3, -3, 12, 0):
        pane, _ = _form(st)
        box = st.rel(pane)
        if scroll:
            st.wheel((box[0] + box[2]) // 2, (box[1] + box[3]) // 2, scroll)
            time.sleep(0.6)
        y = row_center(st.ocr(box, 1.6), box, st.s, label)
        if y is not None:
            return y, box
    raise StudioError(f"'{label}' is not shown in the export dialog")


def _row_value(st: Studio, label: str) -> str:
    y, box = _row(st, label)
    vals = [t for t, (x0, y0, _, y1) in st.ocr(box, 1.6) if abs((y0 + y1) // 2 - y) < 32 * st.s and x0 > box[0] + 140 * st.s]
    if label == "bitrate" and st.s == .4 and not any(
            matches(name, v) for name in ("high", "recommended", "low", "custom") for v in vals):
        # Short Spanish values such as Alta can disappear in a full-pane OCR pass.
        area = (box[0]+63, y-21, box[0]+228, y+23)
        lines = st.ocr(area, 3.5, True)
        if len(lines) == 1 and matches("high", lines[0][0]):
            return lines[0][0]
    return vals[0] if vals else ""


def _popup(st: Studio) -> bool:
    return len(_export_dialogs(st)) >= 2


def _options(st: Studio, label_y: int, box) -> list[tuple[str, int, int]]:
    """Items of the open dropdown: (text, x, y)."""
    left, right = box[0] + int(150 * st.s), box[2]
    area = (left, label_y + int(40 * st.s), right, st.rect()[3] - st.rect()[1] - int(20 * st.s))
    items = []
    for text, (x0, y0, x1, y1) in st.ocr(area, zoom=1.6):
        indent = (x0 - left) / st.s
        text = re.sub(r"^[✓✔√vV~\-]+", "", text) if indent < 90 else text
        if 35 <= indent <= 150:
            items.append((text, (x0 + x1) // 2, (y0 + y1) // 2))
    if st.s == .4:
        # Keep the checkmark out of the crop. A full pane can lose 720P or misread 2.7K.
        crop = (left+26, area[1], left+159, min(area[3], area[1]+133))
        rows = st.ocr(crop, 4)
        rates = ("low", "recommended", "high", "custom")
        if ([t.upper() for t, _ in rows] == ["720P", "1080P", "2.7K", "4K"]
                or len(rows) == 4 and all(matches(key, t) for key, (t, _) in zip(rates, rows))):
            return [(t, (a+c)//2, (b+d)//2) for t, (a, b, c, d) in rows]
        rates = st.ocr((crop[0], crop[1], crop[2], min(area[3], area[1]+162)), 3)
        if [t.lower() for t, _ in rates] in (["24fps", "25fps", "30fps", "48fps", "50fps"],
                                             ["25fps", "30fps", "48fps", "50fps", "60fps"]):
            return [(t, (a+c)//2, (b+d)//2) for t, (a, b, c, d) in rates]
    # Short 4K/6K/8K labels are often skipped at desktop scale.
    if st.s < 0.6:
        crop = (left + round(68 * st.s), area[1], left + round(260 * st.s),
                min(area[3], area[1] + round(415 * st.s)))
        for text, (x0, y0, x1, y1) in st.ocr(crop, zoom=1.6 / st.s):
            if re.fullmatch(r"[468]K", text, re.I) and not any(t == text for t, _, _ in items):
                items.append((text, (x0 + x1) // 2, (y0 + y1) // 2))
    return sorted(items, key=lambda item: item[2])


def _find_in_list(st: Studio, label_y: int, box, pick: Callable[[str], bool]) -> tuple[tuple | None, list[str]]:
    """Look through the open dropdown for an item. The list shows about five items and scrolls (60fps sits
    below the fold while 50fps is chosen), so it is read from the top down. Returns (item or None, all items)."""
    def scroll(items, notches):
        st.wheel(items[len(items) // 2][1], items[len(items) // 2][2], notches)
        time.sleep(0.4)

    items = _options(st, label_y, box)
    if items:
        scroll(items, 10)  # to the top
        items = _options(st, label_y, box)
    names: list[str] = []
    for _ in range(24):
        if not items:
            break
        names += [t for t, _, _ in items if t not in names]
        hit = next((i for i in items if pick(i[0])), None)
        if hit:
            return hit, names
        scroll(items, -1)
        after = _options(st, label_y, box)
        if [i[0] for i in after] == [i[0] for i in items]:
            break
        items = after
    return None, names


def _bare(t: str) -> str:
    return re.sub(r"[^\w]", "", t.lower())


def _number(t: str) -> str:
    """The leading number of an option ('60' in '60fps', '4' in '4K-3840x2160'): it has to match exactly."""
    m = re.match(r"\D*(\d+)", norm_text(t))
    return m.group(1) if m else ""


def choose(st: Studio, label: str, want: str) -> str:
    """Set one dropdown of the export dialog; returns the value DJI Studio now shows."""
    want_n = norm_text(want)
    now = _row_value(st, label)
    if option_matches(want_n, now):
        return now
    y, box = _row(st, label)
    st.until(lambda: st.click(box[2] - int(140 * st.s), y), lambda: _popup(st), f"open the {label} list", wait=1.5)
    match, names = _find_in_list(st, y, box, lambda t: option_matches(want_n, t))
    if match is None and _number(want_n):  # OCR slips, such as '60fbs'; never another number
        close = difflib.get_close_matches(want_n.lower(), [n.lower() for n in names], 1, 0.6)
        if close and _number(close[0]) == _number(want_n):
            match, _ = _find_in_list(st, y, box, lambda t: t.lower() == close[0])
    if match is None:
        st.until(lambda: st.click(box[0] - int(80 * st.s), y), lambda: not _popup(st), f"close the {label} list", wait=1.5)
        raise StudioError(f"{label} has no option '{want}'. Offered: {names}")
    st.until(lambda: st.click(match[1], match[2]), lambda: not _popup(st), f"pick {want} in {label}", wait=1.5)
    time.sleep(0.6)
    now = _row_value(st, label)
    if not option_matches(want_n, now):
        raise StudioError(f"{label}: wanted {want}, DJI Studio shows '{now}'")
    return now


def list_options(st: Studio, label: str) -> list[str]:
    y, box = _row(st, label)
    st.until(lambda: st.click(box[2] - int(140 * st.s), y), lambda: _popup(st), f"open the {label} list", wait=1.5)
    _, names = _find_in_list(st, y, box, lambda t: False)
    st.until(lambda: st.click(box[0] - int(80 * st.s), y), lambda: not _popup(st), f"close the {label} list", wait=1.5)
    return names


def set_kind(st: Studio, panorama: bool) -> None:
    kind = "panorama" if panorama else "video"
    _, form = _form(st)
    name = next((k for k in form if matches(kind, k)), None)
    if name is None or (not form[name].IsEnabled and form[name].GetTogglePattern().ToggleState != 1):
        raise StudioError(f"Cannot identify an enabled {kind} export option")

    def checked() -> bool:
        try:
            return _form(st)[1][name].GetTogglePattern().ToggleState == 1
        except Exception:
            return False

    if not checked():
        pane = st.rel(_form(st)[0])  # back to the top of the form, where the choice is
        st.wheel((pane[0] + pane[2]) // 2, (pane[1] + pane[3]) // 2, 12)
        time.sleep(0.5)
        st.until(lambda: st.click_ctrl(_form(st)[1][name]), checked, f"select {name}", wait=1.5)
        time.sleep(0.6)


def set_name(st: Studio, name: str) -> None:
    edit = _form(st)[1].get("EditControl")
    edit = edit or next(k for k in _form(st)[0].GetChildren() if k.ControlTypeName == "EditControl")
    edit.GetValuePattern().SetValue(name)
    time.sleep(0.4)
    if edit.GetValuePattern().Value != name:
        raise StudioError("could not set the export file name")


def export_folder(*, panorama: bool = False) -> Path:
    """Read the preference for this export type, including first use."""
    from .media import local_path

    ini = draft.DJI_ROOT / "setting.ini"
    key = "key_export_pano_folder" if panorama else "key_export_folder"
    if ini.is_file():
        for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
            field, _, value = line.partition("=")
            if field == key and value.strip().strip('"'):
                return local_path(value.strip().strip('"'))
    return local_path(Path.home() / "Videos")


def export_name(name: str, folders, pending=()) -> str:
    base = name[:-4] if name.lower().endswith(".mp4") else name
    if (not base or not base.isprintable() or base != base.strip() or base.endswith(".")
            or re.search(r'[\\/:*?"<>|]', base) or len(base.encode("utf-16-le")) > 470
            or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
                            base.split(".", 1)[0].rstrip(), flags=re.I)):
        raise ValueError("Use a valid local MP4 base name, without folder or device names")
    reserved = {key.casefold() for p in pending for key in (Path(p).name, Path(p).stem)}
    for n in range(1, 1001):
        final = base if n == 1 else f"{base} ({n})"
        if final.casefold() not in reserved and not any(
                os.path.lexists(f / (final + suffix)) for f in folders for suffix in ("", ".mp4")):
            return final
    raise StudioError("Choose a different export name")


def check_export_type(video: int, pano: int, panorama: bool, resolution: str) -> None:
    if (video, pano) != (int(not panorama), int(panorama)):
        raise StudioError("Expected only the requested video type to be selected")
    if panorama:
        dimensions = re.search(r"(\d{3,5})x(\d{3,5})$", norm_text(resolution).lower())
        if not dimensions or int(dimensions[1]) != 2 * int(dimensions[2]):
            raise StudioError("Cannot verify a 2:1 panorama in Studio's export form")


def _submit_export(st: Studio) -> None:
    target = st._target()
    over, button = _export_surface(st)
    if target != over or not button.IsEnabled:
        raise StudioError("The export button is disabled")
    a, b, c, d = st.rel(button)
    st._send(over, (a+c)//2, (b+d)//2)
    for _ in range(20):
        time.sleep(.25)
        if not _export_open(st):
            return
        if len(_export_dialogs(st)) != 1:
            break
    raise StudioError("Export submission unconfirmed. Check Studio and dji_export_status before retrying.")


def _output_size(path: Path):
    from .media import local_path

    try:
        # Never probe a network share or resolve a relative path from a queue entry.
        file = local_path(path)
        if file.is_file():
            return file.stat().st_size
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def export_jobs(limit: int = 5, *, job: int | None = None) -> list[dict]:
    """Read recent jobs or a specific ID even after it leaves the recent list."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Choose a queue limit between 1 and 100")
    if job is not None and (type(job) is not int or not 1 <= job < 2**63):
        raise ValueError("Choose a positive Studio job ID")
    from .export_controls import MAX_BATCH

    where = "" if job is None else f" where id={job}"
    columns = {row[1] for row in draft._db_rows("pragma table_info(composeList)")}
    fragments = "isMultiFragment, fragmentCount" if {"isMultiFragment", "fragmentCount"} <= columns else "0, 0"
    rows = draft._db_rows(f"select id, outPath, state, createTime, {fragments} from composeList"
                          f"{where} order by id desc limit {limit}")
    out = []
    for jid, path, state, created, individual, count in rows:
        p = Path(path or "")
        extra = {}
        if individual:
            extra = {"output_folder": str(p) if path else "", "fragment_count": count}
            size = None
            if path and p.name and type(count) is int and 1 <= count <= MAX_BATCH:
                # Derive only Studio's numbered paths. Never enumerate an arbitrary queue directory.
                files = [p / f"{p.name}_clip{i}.mp4" for i in range(1, count+1)]
                sizes = [_output_size(file) for file in files]
                if all(value is not None for value in sizes):
                    size = sum(sizes)
                if count == 1:
                    p = files[0]
                elif job is not None:
                    extra["outputs"] = [str(file) for file in files]
        else:
            size = _output_size(p)
        out.append({"job": jid, "output": str(p) if path else "", **extra,
                    "status": {1: "exporting", 2: "done"}.get(state, f"state {state}"),
                    "studio_state": state, "started": created,
                    "local_file_available": size is not None, "size_mb": round((size or 0) / 1e6, 1)})
    return out


def _wait_export_ready(st, pid):
    """Let a transient completion notification expire. Never interact with an open dialog."""
    ids = draft.open_project_ids()
    if set(ids) - {pid}:
        raise StudioError("Close other project tabs before export so the active project can be verified.")
    for _ in range(24):
        if not st.dialogs():
            break
        time.sleep(.25)
    if draft.open_project_ids() != ids:
        raise StudioError("Project changed while waiting for the export window")
    _no_dialog(st)


def start_export(st: Studio, pid: int, name: str | None, panorama: bool, resolution: str | None, fps: int | None,
                 bitrate: str | None, *, clip_id: str | None = None, noise_reduction: bool | None = None,
                 ten_bit: bool | None = None, watermark: bool | None = None,
                 noise_priority: str | None = None, watermark_position: str | None = None,
                 individual_clips: bool = False, bitrate_mbps: int | None = None,
                 clip_ids: list[str] | None = None, expected_project=None, expected_folder: str | None = None,
                 output_folder: str | None = None, preset: str | None = None,
                 watermark_design: str | None = None) -> dict:
    from . import clip_menu, export_controls, export_destination, export_mark, export_presets

    saved = export_presets.validate(preset, panorama, resolution, fps, bitrate, bitrate_mbps)
    export_presets.check_scope(saved, clip_id, clip_ids, individual_clips)
    export_controls.validate_format(resolution, fps)
    export_controls.validate_bitrate(bitrate, bitrate_mbps)
    export_controls.validate_method(individual_clips or None, clip_id, panorama, watermark, clip_ids)
    export_controls.validate_options(noise_reduction, watermark, noise_priority, watermark_position, watermark_design)
    if watermark_design is not None and saved is not None:
        raise ValueError("Omit watermark_design when selecting a saved preset")
    if clip_id is not None and watermark:
        raise ValueError("Studio omits watermarks in selected-clip output. Export the full timeline for a watermark.")
    if panorama and watermark is not None:
        raise ValueError("Panoramic output does not offer a watermark")
    if clip_id is not None and panorama:
        raise ValueError("Selected clip export requires regular video")
    previous = export_destination.check_destination(panorama, expected_folder)
    destination = previous if output_folder is None else export_destination.local_folder(output_folder)
    pick_folder = destination != previous
    _wait_export_ready(st, pid)
    open_project(st, pid)
    if draft.open_project_ids() != [pid]:
        raise StudioError("The active project could not be verified")
    from_menu = clip_id is not None or clip_ids is not None
    old = draft.summarize(draft.load(pid)[1]) if individual_clips or from_menu or pick_folder else None
    if expected_project is not None and old != expected_project:
        raise StudioError("The timeline changed between selected export jobs")
    folders_before = export_destination.preferences()
    if folders_before[int(panorama)] != previous:
        raise StudioError("The export folder changed before setup")
    configured = folders_before
    if pick_folder and not panorama:
        # Studio can stop accepting input on a selected-clip form after the
        # Windows picker closes. Save the regular preference first, then open
        # a fresh form for the requested scope. No submission is retried.
        if clip_id is not None:
            clip_menu.index_of(old, clip_id, allow_flat=True)
        elif individual_clips or clip_ids is not None:
            export_controls.batch_plan(old, clip_ids)
        export_name(name if name is not None else project_name(pid), ())
        export_destination.change(st, pid, False, destination, previous, True)
        configured = (destination, folders_before[1])
        if draft.summarize(draft.load(pid)[1]) != old:
            raise StudioError("The timeline changed during folder selection")
    selected = export_controls.open_scope(st, pid, old, clip_id, clip_ids, individual_clips)
    try:
        _activate_export(st)
        set_kind(st, panorama)
        export_controls.method(st, from_menu, prepare=True, individual=individual_clips)
        if preset:
            export_presets.choose(st, from_menu, panorama, preset)
        export_controls.set_format(st, resolution, fps)
        if bitrate is not None or bitrate_mbps is not None:
            export_controls.set_bitrate(st, bitrate, bitrate_mbps)
        options = {"noise_reduction": noise_reduction, "ten_bit": ten_bit, "watermark": watermark}
        requested = {key: value for key, value in options.items() if value is not None}
        if requested:
            export_controls.configure(st, **options)
        choices = export_controls.advanced(st, noise_priority, watermark_position, watermark_design)
        folders = {*folders_before, destination, Path.home() / "Videos"}
        jobs = export_jobs(50)
        pending = [j.get("output_folder", j["output"]) for j in jobs if j["status"] != "done"]
        final = export_name(name if name is not None else project_name(pid), folders, pending)
        set_name(st, final)
        settings = {k: _row_value(st, k) for k in ("resolution", "frame rate", "bitrate")}
        export_controls.check_format(settings, resolution, fps)
        if bitrate is not None and export_controls.bitrate_mode(settings["bitrate"]) != export_controls.bitrate_mode(bitrate):
            raise StudioError("The bitrate changed during setup")
        if bitrate_mbps is not None:
            if not matches("custom", settings["bitrate"]) or export_controls.bitrate_slider(st)[0] != bitrate_mbps:
                raise StudioError("Cannot confirm the requested custom bitrate")
            settings["bitrate_mbps"] = bitrate_mbps
        checks = [k for k in _form(st)[0].GetChildren() if k.ControlTypeName == "CheckBoxControl"]
        def checked(label):
            hits = [k.GetTogglePattern().ToggleState for k in checks if matches(label, k.Name)]
            if len(hits) != 1:
                raise StudioError("Cannot verify the export type")
            return hits[0]

        check_export_type(checked("video"), checked("panorama"), panorama, settings["resolution"])
        if draft.open_project_ids() != [pid]:
            raise StudioError("Project changed during export setup")
        if not selected and not requested:
            export_controls.method(st, False)
        if selected or requested or preset:
            preview = export_controls.read(st, from_menu, individual=individual_clips)
            settings.update({key: preview[key] for key in options})
            if ((selected and draft.summarize(draft.load(pid)[1]) != old) or preview["panorama"] != panorama
                    or any(preview[k] != v for k, v in requested.items())
                    or preview["name"] != final or any(preview[k] != v for k, v in settings.items())):
                raise StudioError("The clip or export settings changed")
            if saved or choices:
                preview.update(choices)
                choices = export_controls.read_choices(st, preview)
                preview.update(choices)
            if preset:
                export_presets.verify(preview, preset)
                settings["preset"] = preset
        settings.update(choices)
        if pick_folder and panorama:
            export_controls._scroll(st, 12)
            configured = export_destination.pick(st, pid, panorama, destination, folders_before, old)
            time.sleep(.8)
            _activate_export(st)
        protection = None
        if not (from_menu or panorama or individual_clips):
            protection = export_mark.protect(pid, settings)
        jobs = export_jobs(50)
        before = {j["job"] for j in jobs}
        pending = [j.get("output_folder", j["output"]) for j in jobs if j["status"] != "done"]
        if (export_name(final + ".mp4", folders, pending) != final
                or _form(st)[1]["EditControl"].GetValuePattern().Value != final
                or export_destination.preferences() != configured
                or output_folder is not None and export_destination.local_folder(output_folder) != destination
                or pick_folder and draft.summarize(draft.load(pid)[1]) != old):
            raise StudioError("The export destination changed during setup")
    except Exception:
        from . import studio_ui
        if not studio_ui.file_dialog(st) and draft.open_project_ids() == [pid]:
            cancel_export_dialog(st)
            if (pick_folder and panorama and configured != folders_before
                    and configured == (destination, previous) and export_destination.preferences() == configured
                    and draft.summarize(draft.load(pid)[1]) == old):
                export_destination.choose(st, pid, folders_before[0], (destination, previous), old)
        raise
    _submit_export(st)
    _dismiss_queue(st)
    end = time.time() + 20
    while time.time() < end:
        new = [j for j in export_jobs(20) if j["job"] not in before]
        for job in new:
            if export_destination.job_matches(job, destination, final, selected):
                result = {**job, **selected, "settings": settings}
                if protection:
                    result["project_watermark"] = export_mark.report(pid, settings, protection)
                if pick_folder:
                    expected = (folders_before[0], destination) if panorama else (destination, folders_before[1])
                    result["folder_change"] = {"previous": str(previous), "requested": str(destination),
                                               "preferences_verified": export_destination.preferences() == expected}
                return result
        time.sleep(0.5)
    raise StudioError("No job matched the requested output path. Check dji_export_status before retrying")


def wait_export(job: int, seconds: float) -> dict:
    end = time.time() + seconds
    while True:
        j = next(iter(export_jobs(job=job)), None)
        if j is None or j["status"] != "exporting" or time.time() >= end:
            return j or {"job": job, "status": "unknown"}
        time.sleep(1.5)
