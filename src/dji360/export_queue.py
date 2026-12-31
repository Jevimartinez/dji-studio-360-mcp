"""Inspect Studio export tasks and cancel a uniquely verified active export."""
from __future__ import annotations

import re
import time
from pathlib import Path

from PIL import ImageChops

from . import draft, gui, studio_ui as ui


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
    else:
        from . import export_history
        report["visible_history"] = export_history.visible(st, image)
    if ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    return report, image


def check_outputs(item, expected_outputs):
    """Only Studio's complete, ordered batch manifest can authorize batch cancellation."""
    from .export_controls import MAX_BATCH

    count = item.get("fragment_count", 1)
    if type(count) is not int or not 1 <= count <= MAX_BATCH:
        raise gui.StudioError("Unexpected export clip count")
    if count == 1:
        if expected_outputs is not None:
            raise ValueError("Omit expected_outputs for a single file")
        return
    folder = Path(item["output"])
    if (item.get("output_folder") != item["output"] or not folder.name
            or not isinstance(expected_outputs, list) or len(expected_outputs) != count
            or item.get("outputs") != expected_outputs):
        raise gui.StudioError("Confirm the output folder and every ordered path from dji_export_status(job=...)")
    draft._local_storage_path(folder)
    for index, value in enumerate(expected_outputs, 1):
        path = folder / f"{folder.name}_clip{index}.mp4"
        if str(path) != value:
            raise gui.StudioError("The numbered export paths do not match the batch folder")
        draft._local_storage_path(path)


def checked_job(pid, job, expected_output, expected_outputs=None):
    """Match the live export to the request and a source on the active timeline."""
    if type(job) is not int or not 1 <= job < 2**63 or not expected_output:
        raise ValueError("Confirm the job ID and exact output from dji_export_status")
    found = gui.export_jobs(job=job)
    if (len(found) != 1 or found[0]["job"] != job or found[0]["status"] != "exporting"
            or found[0]["output"] != expected_output):
        raise gui.StudioError("Expected the same active export and output path")
    check_outputs(found[0], expected_outputs)
    active = draft._db_rows("select id, firstSourcePath from composeList where state=1")
    if len(active) != 1 or active[0][0] != job or not active[0][1]:
        raise gui.StudioError("Expected a single active export")
    project = draft.summarize(draft.load(pid)[1])
    sources = {Path(c["file"]) for t in project["tracks"] for c in t["clips"] if c.get("file")}
    if Path(active[0][1]) not in sources:
        raise gui.StudioError("The export source does not match the open project")
    return found[0]


def trash_icon(image, row):
    """Check the lid, both sides and bottom of the outlined trash icon."""
    def bright(x, y):
        return min(image.getpixel((x, row+y))[:3]) >= 150

    return (image.size == (345, 422) and 105 <= row <= 381
            and all(bright(x, 14) for x in range(300, 314))
            and all(bright(x, 26) for x in range(302, 312))
            and all(bright(302, y) and bright(311, y) and not bright(307, y) for y in range(19, 26)))


def remove_prompt(st, pid, previous):
    state = ui.identity(st)
    dialogs = st.dialogs()
    if (state[:-1] != previous[:-1] or state[3] != (pid,) or len(dialogs) != 2 or not gui._is_queue(dialogs[0])
            or dialogs[1].ClassName != "QQuickPopupItem"):
        raise gui.StudioError("Expected the export removal confirmation")
    image = st.shot()
    if st.rel(dialogs[1]) != (0, 0, *image.size):
        raise gui.StudioError("Unexpected export confirmation overlay")
    cx, cy = image.width//2, image.height//2
    buttons = sorted(i["box"] for i, c in ui.controls(st) if i["role"] == "Button"
                     and c.ClassName.startswith("IconTextButton_") and i["enabled"]
                     and abs(ui.center(i["box"])[0]-cx) < 120 and abs(ui.center(i["box"])[1]-cy) < 80)
    if (len(buttons) != 2 or any(abs(ui.center(b)[0]-cx-dx) > 2 or abs(ui.center(b)[1]-cy-33) > 2
                                or b[2]-b[0] != 88 or b[3]-b[1] != 28 for b, dx in zip(buttons, (-52, 52)))):
        raise gui.StudioError("Cannot verify both export confirmation buttons")
    title = st.ocr((cx-121, cy-56, cx+121, cy+15), 3, image=image)
    if not gui.matches("remove export", "".join(text for text, _ in title)):
        raise gui.StudioError("Cannot verify the export removal message")
    for box, label in zip(buttons, ("cancel still", "confirm still")):
        lines = st.ocr(box, 3, image=image)
        if len(lines) != 1 or not gui.matches(label, lines[0][0]):
            raise gui.StudioError("Cannot verify the export confirmation labels")
    if ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    return state, buttons


def cancel(st, pid, job, expected_output, confirm, expected_outputs=None):
    if type(confirm) is not bool:
        raise ValueError("Confirm must be a boolean")
    requested = checked_job(pid, job, expected_output, expected_outputs)

    def verify_job():
        current = checked_job(pid, job, expected_output, expected_outputs)
        if any(current.get(key) != requested.get(key) for key in
               ("started", "output_folder", "fragment_count", "outputs")):
            raise gui.StudioError("The export job changed. Inspect the active queue")

    report, _ = show(st, pid, "active", 0)
    state, box, _, tab, image = inspect(st, pid)
    items = progress(st, box, image)
    if (report["box"] != box or tab != "active" or len(items) != 1 or items[0].get("job") != job
            or items[0]["row"] != 107 or not trash_icon(image, 107)
            or gui.norm_text(row_name(requested)) != items[0]["label"]):
        raise gui.StudioError("Cannot verify a unique active export row and trash icon")
    verify_job()
    if ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    st._send(state[2], box[0]+307, box[1]+127)
    time.sleep(.65)
    modal, buttons = remove_prompt(st, pid, state)
    verify_job()
    if ui.identity(st) != modal:
        raise gui.StudioError(ui.STALE)
    st._send(modal[2], *ui.center(buttons[int(confirm)]))
    return check_cancel(st, pid, state, job, expected_output, confirm, expected_outputs)


def check_cancel(st, pid, state, job, expected_output, confirm, expected_outputs=None):
    """Studio removes an aborted job from composeList. Never retry confirmation."""
    batch = ({"outputs": expected_outputs, "fragment_count": len(expected_outputs),
              "output_folder": expected_output} if expected_outputs else {})
    for _ in range(20):
        time.sleep(.35)
        current = ui.identity(st)
        if current[:-1] != state[:-1]:
            break
        if current != state:
            continue
        jobs = gui.export_jobs(job=job)
        if not jobs:
            if confirm:
                if batch:
                    # Studio may keep completed clips. Never remove any files ourselves.
                    present = [v for v in expected_outputs if gui._output_size(Path(v)) is not None]
                    return dict(batch, job=job, status="cancelled", output=expected_output,
                                remaining_outputs=present, local_file_available=len(present) == len(expected_outputs))
                return {"job": job, "status": "cancelled", "output": expected_output,
                        "local_file_available": gui._output_size(Path(expected_output)) is not None}
            break
        if jobs[0]["output"] != expected_output:
            break
        check_outputs(jobs[0], expected_outputs)
        status = jobs[0]["status"]
        if status == "done":
            return dict(batch, job=job, status="finished_during_confirmation", output=expected_output)
        if not confirm and status == "exporting":
            return dict(batch, job=job, status="preview", output=expected_output)
    raise gui.StudioError("Cancellation unconfirmed. Inspect the task list and job ID before retrying.")
