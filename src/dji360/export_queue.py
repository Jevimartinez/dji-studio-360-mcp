"""Show Studio's native task list without operating on a job."""
from __future__ import annotations

import re
import time
from pathlib import Path

from PIL import ImageChops

from . import gui, studio_ui as ui


def active_tab(image, tabs, box):
    if (len(tabs) != 2 or not all(i["enabled"] for i in tabs)
            or tabs[1].get("id") != "globalExportButtonEntrance"):
        raise gui.StudioError("Cannot verify the two export task tabs")
    x, y, right, bottom = box
    a, b = [item["box"] for item in tabs]
    if (not x < a[0] < a[2] < b[0] < b[2] < right or abs(a[1]-b[1]) > 2
            or not all(y < tab[1] < tab[3] < y+(bottom-y)/4 for tab in (a, b))):
        raise gui.StudioError("Unexpected export task header")
    # Both Qt tabs report IsSelected=False. Studio renders the active label in white.
    left, right = [image.crop(tab).convert("L").getextrema()[1] for tab in (a, b)]
    if left >= 210 and 110 <= right <= 180:
        return "active"
    if right >= 210 and 110 <= left <= 180:
        return "history"
    raise gui.StudioError("Ambiguous export task tab highlight")


def inspect(st, pid):
    state = ui.identity(st)
    dialogs = st.dialogs()
    if (state[3] != (pid,) or not state[2] or len(dialogs) != 1 or not gui._is_queue(dialogs[0])
            or gui._user32.GetWindowLongW(state[2], -20) & 0x20):
        raise gui.StudioError("Expected only the export task list")
    box = st.rel(dialogs[0])
    tabs = sorted([i for i, _ in ui.controls(st) if i["role"] == "TabItem"], key=lambda i: i["box"][0])
    image = st.shot()
    current = active_tab(image, tabs, box)
    if ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    return state, box, tabs, current, image.crop(box)


def bar_percent(image, y, caption):
    """Match the printed percentage to the filled part of Studio's two-pixel bar."""
    match = re.search(r"(?<![0-9])([0-9]{1,3})%$", caption)
    if not match or int(match[1]) > 100 or not 0 <= y < image.height-1:
        return None
    percent = int(match[1])
    region = image.crop((92, y, 317, y+2)).convert("RGB")
    pixels = region.load()
    for row in range(2):
        filled = []
        for x in range(region.width):
            r, g, b = pixels[x, row]
            if r > 165 and g < 95 and b < 125:
                filled.append(x)
            elif x == len(filled) and 102 < r <= 165 and 65 <= g <= b <= 105:
                # An antialiased boundary can blend red with the unfilled grey rail.
                continue
            elif not (70 <= r <= 110 and abs(r-g) <= 5 and abs(b-g) <= 5):
                return None
        if filled != list(range(len(filled))) or abs(len(filled)*100/225-percent) > 1.1:
            return None
    return percent


def row_name(job):
    if job.get("output_folder"):
        return f'{Path(job["output_folder"]).name}({job["fragment_count"]}clips)'
    return Path(job["output"]).name


def progress(st, box, image):
    """Use one screenshot for labels and bar fills. Never infer a job from row order."""
    if image.size != (345, 422) or st.s != .4:
        return []
    x, top = box[:2]
    bars = [i["box"] for i, c in ui.controls(st) if i["role"] == "ProgressBar"
            and c.ClassName.startswith("ProgressBar_")]
    if not bars:
        return []
    jobs = [job for job in gui.export_jobs(100) if job["status"] == "exporting"]
    result = []
    for left, y, right, bottom in bars:
        if left-x != 92 or right-left != 225 or bottom-y != 2 or not 105 <= y-top <= 381:
            continue
        row = y-top
        lines = st.ocr((85, row-44, 335, row+39), 3, image=image)
        titles = [t for t, (_, b, _, d) in lines if row-35 <= b < d < row-5]
        captions = [t for t, (_, b, _, d) in lines if row+5 <= b < d <= row+35 and t.endswith("%")]
        if len(titles) != 1 or len(captions) != 1:
            continue
        percent = bar_percent(image, row, captions[0])
        if percent is None:
            continue
        matches = [j for j in jobs if gui.norm_text(row_name(j)) == titles[0]]
        item = {"label": titles[0], "progress_percent": percent, "row": row}
        if len(matches) == 1:
            item["job"] = matches[0]["job"]
        result.append(item)
    return result


def wait_panel(st):
    """A submission notification can briefly overlap the automatically opened queue."""
    for _ in range(28):
        dialogs = st.dialogs()
        overlay = st.overlay()
        if not dialogs and not overlay:
            return
        if (len(dialogs) == 1 and gui._is_queue(dialogs[0]) and overlay
                and not gui._user32.GetWindowLongW(overlay, -20) & 0x20):
            return
        time.sleep(.25)
    raise gui.StudioError("A dialog is covering the export task list")


def show(st, pid, panel, scroll):
    if panel not in ("active", "history", "close") or scroll not in (-1, 0, 1) or panel == "close" and scroll:
        raise ValueError("Choose active or history to scroll, with -1 for older or 1 for newer")
    wait_panel(st)
    if not st.overlay():
        state = ui.editor(st, pid)
        if panel == "close":
            return {"status": "closed"}, None
        button = st.by_id("exportListButton")
        if not button or not button.IsEnabled or button.ProcessId != state[1] or ui.editor(st, pid) != state:
            raise gui.StudioError("Studio's export task button is unavailable")
        st.click_ctrl(button)
        time.sleep(.8)
        wait_panel(st)
    state, box, tabs, current, image = inspect(st, pid)
    if panel == "close":
        st._export_queue = state[2]
        gui._dismiss_queue(st)
        ui.editor(st, pid)
        return {"status": "closed"}, None
    if current != panel:
        st._send(state[2], *ui.center(tabs[int(panel == "history")]["box"]))
        time.sleep(.7)
        after, area, _, current, image = inspect(st, pid)
        if after != state or area != box or current != panel:
            raise gui.StudioError("Studio did not select the requested export tab")
    report = {"status": "open", "panel": panel, "box": box}
    if scroll:
        st.wheel(*ui.center(box), scroll)
        time.sleep(1.2)
        after, area, _, current, next_image = inspect(st, pid)
        if after != state or area != box or current != panel:
            raise gui.StudioError(ui.STALE)
        report["image_changed"] = ImageChops.difference(image, next_image).getbbox() is not None
        image = next_image
    if panel == "active":
        report["visible_progress"] = progress(st, box, image)
        if ui.identity(st) != state:
            raise gui.StudioError(ui.STALE)
    return report, image
