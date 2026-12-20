"""Show Studio's native task list without operating on a job."""
from __future__ import annotations

import time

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


def show(st, pid, panel, scroll):
    if panel not in ("active", "history", "close") or scroll not in (-1, 0, 1) or panel == "close" and scroll:
        raise ValueError("Choose active or history to scroll, with -1 for older or 1 for newer")
    if not st.overlay():
        state = ui.editor(st, pid)
        if panel == "close":
            return {"status": "closed"}, None
        button = st.by_id("exportListButton")
        if not button or not button.IsEnabled or button.ProcessId != state[1] or ui.editor(st, pid) != state:
            raise gui.StudioError("Studio's export task button is unavailable")
        st.click_ctrl(button)
        time.sleep(.8)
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
    return report, image
