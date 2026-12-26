"""Studio's native JPEG frame capture dialog, separate from a window screenshot."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Literal

from PIL import Image

from . import draft, gui, media, studio_ui as ui
from .playback import Player

Resolution = Literal["720P", "1080P", "2.7K", "4K", "1440x720", "3840x1920", "7776x3888"]
IMAGE = ("720P", "1080P", "2.7K", "4K")
PANO = ("1440x720", "3840x1920", "7776x3888")


def destination(output):
    p = Path(output)
    if (not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", p.stem)
            or p.suffix != ".jpg" or ".." in p.parts or media.local_path(p) != p
            or not p.parent.is_dir() or os.path.lexists(p)):
        raise ValueError("Use a new local .jpg in an existing folder, with letters, digits, underscores or hyphens")
    return p


def parse(text, panorama):
    value = text.replace("×", "x").replace("X", "x").replace("<", "x").replace("(", "x")
    match = re.fullmatch(r"(?:(720P|1080P|2\.7K|4K)-)?(\d{3,4})x(\d{3,4})", value)
    if match:
        label, w, h = match.groups()
        if (panorama and value in PANO) or (not panorama and label in IMAGE):
            return label or value, (int(w), int(h))
    raise gui.StudioError("Cannot verify the displayed JPEG resolution")


def form(st, pid):
    identity = ui.identity(st)
    if identity[3] != (pid,) or not identity[2] or len(identity[-1]) != 1:
        raise gui.StudioError("Expected one native snapshot dialog")
    items = ui.controls(st)
    checks = [(i, c) for i, c in items if i["role"] == "CheckBox"]
    edits = [(i, c) for i, c in items if i["role"] == "Edit" and i["enabled"]]
    if (len(checks) != 2 or len(edits) != 1
            or not all(i["enabled"] and gui.matches(name, i.get("name", ""))
                       for (i, _), name in zip(checks, ("still", "pano still")))
            or [i.get("checked") for i, _ in checks] not in ([True, False], [False, True])):
        raise gui.StudioError("Cannot identify the still and panorama controls")
    x, y, right, bottom = edits[0][0]["box"]
    buttons = [i["box"] for i, c in items if i["role"] == "Button" and i["enabled"]
               and c.ClassName == "QQuickRectangle" and i["box"][0] == x and i["box"][1] > bottom]
    if len(buttons) != 1 or abs(buttons[0][2]-right) > 2:
        raise gui.StudioError("Missing snapshot resolution field")
    return identity, checks, edits[0], buttons[0]


def label(st, area, name, contrast=False):
    for zoom in (3, 2):
        hits = [ui.center(box) for text, box in st.ocr(area, zoom, contrast) if gui.matches(name, text)]
        if len(hits) == 1:
            return hits[0]
    raise gui.StudioError(f"Missing snapshot control: {name}")


def read_frame(path, size):
    """Decode only a complete, stable JPEG at the local output Studio just wrote."""
    try:
        if path.resolve() != path or not path.is_file():
            return None
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if before.st_nlink != 1 or not 0 < before.st_size <= 128*1024*1024:
                return None
            with Image.open(stream, formats=["JPEG"]) as image:
                if image.size != size or image.width*image.height > 32_000_000:
                    return None
                image.load()
                after = path.stat()
                if (path.resolve() != path or not os.path.samestat(before, after) or after.st_nlink != 1
                        or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns)):
                    return None
                image.thumbnail((2048, 2048))
                preview = image.convert("RGB")
                preview.info.clear()
                return preview
    except OSError:
        return None


def verify_file(path, size):
    return read_frame(path, size) is not None


def capture(st, pid, expected_frame, panorama, resolution, output, *, include_image=False):
    if include_image and output is None:
        raise ValueError("Supply a new JPEG output to return a native image")
    path = None if output is None else destination(output)
    choices = PANO if panorama else IMAGE
    if resolution is not None and resolution not in choices:
        raise ValueError(f"Choose one of {choices}")
    player = Player(st, pid)
    scale = player.scale
    if (player.running() or player.frame() != expected_frame or expected_frame >= player.edges[-1]
            or st.by_id("playerOverlay") is None):
        raise gui.StudioError("Pause on a visible frame in single view")
    original = draft.load(pid)[1]
    player.check()
    st._send(st.hwnd, player.box[2]-round(50*scale), player.button[1], hover=.06)
    time.sleep(.85)
    identity, checks, edit, button = form(st, pid)
    x, y, right, bottom = button

    def region(a, b, c, d):
        return x+round(a*scale), y+round(b*scale), right+round(c*scale), y+round(d*scale)

    def guard(expected=identity):
        if (ui.identity(st) != expected or player.frame() != expected_frame
                or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)

    def push(point, expected=identity):
        guard(expected)
        st._send(identity[2], *point, hover=.06)
        time.sleep(.55)

    def current():
        lines = st.ocr(region(-1, -3, 1, 30), 3)
        if len(lines) != 1:
            raise gui.StudioError("Cannot read the snapshot size")
        return parse(lines[0][0], panorama)

    def footer(name):
        return label(st, region(32, 55, 14, 116), name, True)

    submit = False
    try:
        if not checks[int(panorama)][0]["checked"]:
            push(ui.center(checks[int(panorama)][0]["box"]))
        state, checks, edit, box = form(st, pid)
        if state != identity or box != button or not checks[int(panorama)][0]["checked"]:
            raise gui.StudioError("Studio did not select the requested image type")
        selected, size = current()
        if resolution is not None and selected != resolution:
            push((right-round(17*scale), ui.center(button)[1]))
            menu = ui.identity(st)
            if (menu[:-1] != identity[:-1] or len(menu[-1]) != 2 or menu[-1][:1] != identity[-1]
                    or any(d.ClassName != "QQuickPopupItem" for d in st.dialogs())):
                raise gui.StudioError("Unexpected snapshot resolution menu")
            # Check the selection mark in the open list before choosing another row.
            left = x+round(19*scale)
            top = bottom+round(22*scale)
            d = round(6*scale)
            image = st.shot().convert("L")
            marks = []
            for i, name in enumerate(choices):
                cy = top+round(i*32*scale)
                if sum(image.crop((left-d, cy-d, left+d, cy+d)).histogram()[150:]) >= 6*scale*scale:
                    marks.append(name)
            if marks != [selected]:
                raise gui.StudioError("Cannot confirm the snapshot dropdown")
            push((x+round(50*scale), top+round(choices.index(resolution)*32*scale)), menu)
            guard()
            selected, size = current()
            if selected != resolution:
                raise gui.StudioError("Studio did not confirm the requested image size")
        result = {"frame": expected_frame, "panorama": panorama, "resolution": selected, "size": size}
        if path:
            ui.choose_folder(st, identity, label(st, region(180, -68, 9, -24), "change folder"), path.parent)
            state, checks, edit, box = form(st, pid)
            guard()
            edit[1].GetValuePattern().SetValue(path.stem)
            time.sleep(.8)
            point = footer("confirm still")
            if (state != identity or box != button or not checks[int(panorama)][0]["checked"]
                    or edit[1].GetValuePattern().Value != path.stem or current() != (selected, size)
                    or destination(path) != path):
                raise gui.StudioError(ui.STALE)
            guard()
            submit = True
            st._send(identity[2], *point, hover=.15)
    finally:
        if not submit and not ui.file_dialog(st) and ui.identity(st) == identity:
            push(footer("cancel still"))
    if not path:
        player.check()
        return {**result, "status": "preview"}
    deadline = time.monotonic()+35
    while time.monotonic() < deadline:
        time.sleep(.5)
        if st.overlay():
            continue
        image = read_frame(path, size)
        if image is not None:
            player.check()
            if player.running() or player.frame() != expected_frame or draft.load(pid)[1] != original:
                raise gui.StudioError("Studio saved a JPEG but the project or frame changed. Check the output.")
            result.update(status="saved", output=str(path))
            if include_image:
                result["preview_size"] = image.size
                if image.getbbox() is None:
                    result["preview_warning"] = "The native JPEG is entirely black. Check the saved frame."
                return result, image
            return result
    raise gui.StudioError("Unconfirmed snapshot. Check Studio and the output folder before retrying.")
