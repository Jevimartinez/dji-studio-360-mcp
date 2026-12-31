"""Identify completed Studio jobs and open their native folder action."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import time

from PIL import ImageOps

from . import draft, export_queue as queue, gui, studio_ui as ui


def icons(image, y):
    """Match the green completion tick and the separate folder outline."""
    if image.size != (345, 422) or not 112 <= y <= 352:
        return False

    def green(x, dy):
        r, g, b = image.getpixel((x, y+dy))[:3]
        return g-r > 90 and g > b

    def bright(x, dy):
        return min(image.getpixel((x, y+dy))[:3]) >= 130

    tick = [(92, 0), (103, 0), (97, -6), (97, 5), (95, -1), (97, 1), (100, -2)]
    return (all(green(*p) for p in tick)
            and all(bright(303, i) and bright(314, i) and not bright(308, i) for i in range(-2, 4))
            and all(bright(i, 4) and bright(i, -5) for i in range(304, 314))
            and all(bright(i, -3) for i in range(310, 315))
            and not bright(305, -3) and not bright(308, 7))


def timestamp(text, started, today):
    try:
        when = datetime.fromisoformat(started)
    except (ValueError, TypeError):
        return False
    if text.casefold().startswith(("hoy", "today")):
        if when.date() != today:
            return False
        text = text[3:] if text.casefold().startswith("hoy") else text[5:]
        fmt = "%H%M%S"
    else:
        fmt = "%Y%m%d%H%M%S"
    # Windows OCR sometimes drops a colon. Require every date and time digit.
    return re.sub(r"[:./-]", "", text) == when.strftime(fmt)


def visible(st, image):
    if image.size != (345, 422) or st.s != .4:
        return []
    rows = []
    jobs = [job for job in gui.export_jobs(100) if job["status"] == "done"]
    for y in range(112, 353):
        if not icons(image, y):
            continue
        titles = st.ocr((90, y-50, 324, y-29), 3, image=image)
        if len(titles) != 1 or abs(titles[0][1][0]-92) > 3:
            continue
        name = titles[0][0]
        candidates = [job for job in jobs if gui.norm_text(queue.row_name(job)) == name]
        if not candidates or "..." in name or "…" in name:
            continue
        stamp = image.crop((109, y-11, 264, y+11))
        # Faint grey digits can disappear from the time even when the date reads correctly.
        enhanced = ImageOps.autocontrast(stamp.convert("L")).convert("RGB")
        for crop, zoom in ((stamp, 3), (enhanced, 2), (enhanced, 3), (stamp, 5), (stamp, 2)):
            dates = st.ocr(None, zoom, image=crop)
            if len(dates) != 1:
                continue
            hits = [job for job in candidates if timestamp(dates[0][0], job["started"], datetime.now().date())]
            if len(hits) == 1:
                item = hits[0]
                rows.append(dict(job=item["job"], label=name, row=y, local_file_available=item["local_file_available"]))
                break
    return rows


def target(job, expected_output):
    if type(job) is not int or not 0 < job < 2**63 or not expected_output:
        raise ValueError("Confirm the job ID and exact output from dji_export_status")
    found = gui.export_jobs(job=job)
    if (len(found) != 1 or found[0]["job"] != job or found[0]["status"] != "done"
            or found[0]["output"] != expected_output or not found[0]["local_file_available"]):
        raise gui.StudioError("Choose a completed job with a matching available local output")
    item = found[0]
    path = draft._local_storage_path(Path(item.get("output_folder", item["output"])))
    if "output_folder" in item:
        if not path.is_dir() or not path.name:
            raise gui.StudioError("Cannot verify the output folder")
    elif path.suffix.casefold() not in (".mp4", ".mov") or not path.is_file():
        raise gui.StudioError("Cannot verify the local output video")
    return item, path


def explorer_result(path, folder):
    """Studio selects a single file, but opens a clip directory directly."""
    from .home_card import selected_folder

    return selected_folder(path, opened=folder)


def reveal(st, pid, job, expected_output):
    item, path = target(job, expected_output)
    report, _ = queue.show(st, pid, "history", 0)
    hits = [row for row in report.get("visible_history", []) if row["job"] == job]
    if len(hits) != 1:
        raise gui.StudioError("Scroll the history panel until the complete job row is visible")
    state, box, _, tab, image = queue.inspect(st, pid)
    if (tab != "history" or box != report["box"] or visible(st, image) != report["visible_history"]
            or target(job, expected_output) != (item, path) or ui.identity(st) != state):
        raise gui.StudioError(ui.STALE)
    folder = "output_folder" in item
    result = dict(job=job, output=expected_output)
    result["opened_folder" if folder else "selected_path"] = str(path)
    if explorer_result(path, folder):
        return dict(result, status="already_visible")
    if (target(job, expected_output) != (item, path) or ui.identity(st) != state
            or st.shot().crop(box).tobytes() != image.tobytes()):
        raise gui.StudioError(ui.STALE)
    st._send(state[2], box[0]+309, box[1]+hits[0]["row"], hover=.15)
    for _ in range(16):
        time.sleep(.35)
        if explorer_result(path, folder):
            if target(job, expected_output) != (item, path):
                raise gui.StudioError(ui.STALE)
            return dict(result, status="verified")
    raise gui.StudioError("Studio may have opened Explorer. Cannot verify the output location.")
