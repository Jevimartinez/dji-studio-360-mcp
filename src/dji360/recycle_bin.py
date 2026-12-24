"""Reversible Studio Home actions. Never manipulate project files or catalog rows."""
from __future__ import annotations

import hashlib
import time

from . import draft, gui, home, home_card, project_settings, studio_ui as ui


def revision(snapshot, pid, name, deleted_at=0):
    path, _ = snapshot
    digest = hashlib.sha256(f"{pid}/{deleted_at}/{name}\0".encode("utf-8"))
    digest.update(path.read_bytes())
    return digest.hexdigest()


def deleted():
    rows = draft._db_rows("select id, name, suffixNumber, deleteTime from project_draft_v2 "
                          "where is_deleted=1 order by deleteTime desc")
    return {pid: (f"{name} ({suffix})" if suffix else name, stamp) for pid, name, suffix, stamp in rows}


def check_revision(snapshot, expected_revision, confirm, pid, name, deleted_at=0):
    token = revision(snapshot, pid, name, deleted_at)
    if (confirm or expected_revision is not None) and expected_revision != token:
        raise ValueError("Confirm the exact expected_revision from a fresh preview")
    return token


def dialog(st, state):
    current = ui.identity(st)
    width, height = st.shot().size
    if (current[:2] != state[:2] or not current[2] or current[3:5] != state[3:5]
            or current[5] != ((0, 0, width, height),)):
        raise gui.StudioError("Expected one Studio-owned confirmation overlay")
    return current, (width+1)//2, height//2


def prompt(st, state):
    current, x, y = dialog(st, state)
    image = st.shot()
    words = st.ocr((x-130, y-90, x+130, y+45), 3, image=image)
    if "".join(t for t, _ in words) != ("¿MoveraEliminadosrecientemente?Mover1borradoresaEliminados"
                                       "recientemente.Losborradoressepuedenrecuperarenunplazode30días"):
        raise gui.StudioError("Cannot verify the Spanish recovery notice for exactly one draft")
    buttons = [(x-96, y+55, x-8, y+83), (x+8, y+55, x+96, y+83)]
    actual = [i["box"] for i, c in ui.controls(st) if i["role"] == "Button" and i["enabled"]
              and c.ClassName.startswith("IconTextButton_") and abs(i["box"][0]-x) <= 124
              and abs(i["box"][1]-y) <= 100]
    if sorted(actual) != buttons:
        raise gui.StudioError("Cannot identify the two confirmation buttons")
    for box, label, color in zip(buttons, ("Cancelar", "Eliminar"), ((104, 105, 109), (242, 36, 67))):
        pixel = image.getpixel((box[0]+7, box[1]+8))
        if (any(abs(a-b) > 4 for a, b in zip(pixel, color))
                or [t for t, _ in st.ocr(box, 3, image=image)] != [label]):
            raise gui.StudioError("Cannot confirm the Cancel and Delete buttons")
    return current, [ui.center(b) for b in buttons]


def recycle(st, pid, expected_name, expected_revision=None, confirm=False):
    checked = home_card.card(st, pid, expected_name)
    state, names, snapshot, _ = checked
    token = check_revision(snapshot, expected_revision, confirm, pid, expected_name)
    prior = deleted()
    if pid in prior:
        raise gui.StudioError("Project is already in Recently Deleted")
    info = {"project_id": pid, "name": expected_name, "expected_revision": token, "retention_days": 30}
    if confirm:
        info["backup"] = str(draft.backup(pid))
    choices = home_card.show_menu(st, pid, checked)
    st.click(*choices["recycle"])
    time.sleep(.8)
    dialog_state, points = prompt(st, state)
    if (project_settings.names() != names or deleted() != prior or draft.load_for_write(pid) != snapshot
            or revision(snapshot, pid, expected_name) != token or prompt(st, state) != (dialog_state, points)):
        raise gui.StudioError(ui.STALE)
    st.click(*points[int(confirm)])
    for _ in range(24):
        time.sleep(.5)
        if st.dialogs() or st.overlay():
            continue
        after = deleted()
        if confirm and pid not in after:
            continue
        expected = names.copy()
        if confirm:
            del expected[pid]
            if after[pid][0] != expected_name or not after[pid][1]:
                break
            after.pop(pid)
        if (after != prior or home.ready(st) != state or project_settings.names() != expected):
            break
        if draft.load_for_write(pid) != snapshot:
            break
        return {**info, "status": "verified" if confirm else "preview"}
    raise gui.StudioError("Check Home and Recently Deleted before retrying. No permanent removal was requested.")


def enter(st, state, names, prior):
    def locate():
        image = st.shot()
        count, toggle, _ = home.header(st, image, len(names))
        if count is not None:
            raise gui.StudioError("Cancel selection mode before opening Recently Deleted")
        return home.bin_icon(image, toggle)

    point = locate()
    if locate() != point or ui.identity(st) != state or deleted() != prior:
        raise gui.StudioError(ui.STALE)
    st.click(*point)
    time.sleep(.65)
    report, back = home.bin_page(st)
    if (report["count"] != len(prior) or deleted() != prior or project_settings.names() != names
            or ui.identity(st) != state):
        raise gui.StudioError("Recently Deleted and the Studio catalog disagree")
    return report, back


def leave(st, state, names, prior, back):
    report, current = home.bin_page(st)
    if (current != back or report["count"] != len(prior) or ui.identity(st) != state
            or deleted() != prior or project_settings.names() != names):
        raise gui.StudioError(ui.STALE)
    st.click(*back)
    time.sleep(.65)
    if home.ready(st) != state or project_settings.names() != names or deleted() != prior:
        raise gui.StudioError("Cannot verify the original Home grid")


def restore_target(names, prior, pid, expected_name):
    if (type(pid) is not int or pid <= 0 or not expected_name or pid not in prior
            or prior[pid][0] != expected_name or not prior[pid][1] or pid in names):
        raise ValueError("Confirm the project ID and name from Recently Deleted")
    labels = {key: pair[0] for key, pair in prior.items()}
    if not home.unique_label({**names, **labels}, pid):
        raise ValueError("Cannot distinguish this name in the active and deleted projects")


def find_card(st, name, days):
    image = st.shot()
    words = st.ocr((240, 110, image.width, image.height), 1.6, image=image)
    hits = [box for text, box in words if text == gui.norm_text(name)]
    if len(hits) != 1:
        raise gui.StudioError("Show a single readable card in Recently Deleted")
    x, y, _, _ = hits[0]
    if not (250 <= x < image.width-180 and 240 <= y <= image.height-56):
        raise gui.StudioError("Keep the full deleted card visible with room for its popup")
    lines = st.ocr((x-6, y-7, x+127, y+54), 3, image=image)
    if (len(lines) != 3 or lines[0][0] != gui.norm_text(name) or not lines[2][0].endswith("días")
            or not lines[2][0][:-4].isdecimal() or not 1 <= int(lines[2][0][:-4]) <= days):
        raise gui.StudioError("Cannot confirm the deleted project label and remaining days")
    return (x+42, y-80), int(lines[2][0][:-4])


def recover_point(lines, area, point):
    x, y, right, bottom = area
    if (len(lines) != 2 or lines[0][0] != "Recuperar"
            or not lines[1][0].startswith("Eliminardeformape")
            or (x, y) != point or not 115 <= right-x <= 240 or bottom-y != 68):
        raise gui.StudioError("Cannot verify the Spanish Recover command")
    for i, (_, (a, b, c, d)) in enumerate(lines):
        if not (x+5 < a < c <= right and y+i*32+4 < b < d < y+i*32+32):
            raise gui.StudioError("Unexpected Recover menu layout")
    return ui.center(lines[0][1])


def restore(st, pid, expected_name, expected_revision=None, confirm=False):
    state = home.ready(st)
    names, prior = project_settings.names(), deleted()
    restore_target(names, prior, pid, expected_name)
    snapshot = draft.load_for_write(pid)
    token = check_revision(snapshot, expected_revision, confirm, pid, expected_name, prior[pid][1])
    report, back = enter(st, state, names, prior)
    try:
        point, days = find_card(st, expected_name, report["retention_days"])
    except gui.StudioError:
        leave(st, state, names, prior, back)
        raise
    info = {"project_id": pid, "name": expected_name, "expected_revision": token, "remaining_days": days}
    if not confirm:
        leave(st, state, names, prior, back)
        return {**info, "status": "preview"}
    if (find_card(st, expected_name, report["retention_days"]) != (point, days)
            or ui.identity(st) != state or project_settings.names() != names or deleted() != prior):
        raise gui.StudioError(ui.STALE)
    st.right_click(*point)
    time.sleep(.7)
    current = ui.identity(st)
    dialogs = st.dialogs()
    if current[:-1] != state[:-1] or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem":
        raise gui.StudioError("Expected the deleted card's menu")
    area = st.rel(dialogs[0])
    image = st.shot()
    hit = recover_point(st.ocr(area, 3, image=image), area, point)
    if (ui.identity(st) != current or deleted() != prior or project_settings.names() != names
            or draft.load_for_write(pid) != snapshot or st.shot().crop(area).tobytes() != image.crop(area).tobytes()):
        raise gui.StudioError(ui.STALE)
    st.click(*hit)
    expected = {**names, pid: expected_name}
    remaining = {key: item for key, item in prior.items() if key != pid}
    for _ in range(24):
        time.sleep(.5)
        if st.dialogs() or st.overlay() or pid in deleted():
            continue
        if (deleted() != remaining or project_settings.names() != expected
                or draft.load_for_write(pid)[1]["data"] != snapshot[1]["data"]):
            break
        leave(st, state, expected, remaining, back)
        return {**info, "status": "verified"}
    raise gui.StudioError("Unconfirmed recovery. Check Home before retrying.")
