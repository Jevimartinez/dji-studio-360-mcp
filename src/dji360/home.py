"""Verified controls on Studio Home with all project tabs closed."""
import re
import time
from typing import Literal

from . import draft, gui, project_settings, studio_ui as ui

Action = Literal["card_menu", "directory", "recently_deleted", "list", "rename", "selection", "select", "select_all", "clear", "cancel"]


def ready(st):
    state = ui.identity(st)
    if (st.s != .4 or state[2] or state[3] or state[-1] or draft.open_project_ids(require_explicit=True)
            or not gui._is_home(st)):
        raise gui.StudioError("Show Home at 100% scaling with no open tabs or dialogs")
    return state


def unique_label(names, pid):
    label = gui.norm_text(names[pid]).casefold()
    return bool(label) and sum(gui.norm_text(n).casefold() == label for n in names.values()) == 1


def visible(st, names):
    cards = gui._cards(st)
    result = []
    image = st.shot()
    for pid, x, y in sorted(cards, key=lambda row: (row[2], row[1])):
        if pid not in names or not unique_label(names, pid) or sum(p == pid for p, _, _ in cards) != 1:
            continue
        box = (x-42, y+54, x+90, y+76)
        if box[0] < 0 or box[2] > image.width or box[3] > image.height:
            continue
        if [t for t, _ in st.ocr(box, 3, image=image)] == [gui.norm_text(names[pid])]:
            result.append({"project_id": pid, "name": names[pid], "point": [x, y]})
    return result


def checked(image, x, y):
    """Match the native red disc and its white check, allowing OCR offsets."""
    box = image.crop((x-12, y-12, x+12, y+12))
    red = sum(max(abs(a-b) for a, b in zip(box.getpixel((i, j)), (242, 36, 67))) < 5
              for i in range(24) for j in range(24))
    white = sum(min(box.getpixel((i, j))) > 215 for i in range(5, 19) for j in range(5, 19))
    return 160 <= red <= 220 and 6 <= white <= 45


def header(st, image, total):
    """Identify selection controls independently of the adjacent Delete button."""
    width = image.width
    buttons = [i["box"] for i, c in ui.controls(st) if i["role"] == "Button" and i["enabled"]
               and c.ClassName.startswith("IconTextLocalGrayButton") and i["box"][1] == 224]
    toggle = (width-137, 224, width-41, 252)
    all_button = (width-241, 224, width-145, 252)

    def label(box):
        return "".join(t for t, _ in st.ocr(box, 3, image=image))

    status = label((230, 204, 880, 274))
    prefix = f"Proyectosrecientes({total})"
    if buttons == [toggle] and status == prefix and label(toggle) == "Selecci...":
        return None, toggle, None
    match = re.fullmatch(re.escape(prefix)+r"([0-9]+)borradoresseleccionados", status)
    if not match or sorted(buttons) != [all_button, toggle] or label(toggle) != "Anular...":
        raise gui.StudioError("Cannot verify the Spanish Home selection controls")
    count = int(match[1])
    if count > total or label(all_button) != ("Anularselecci..." if count == total else "Seleccionarto..."):
        raise gui.StudioError("The selection count and Select All button disagree")
    return count, toggle, all_button


def bin_icon(image, toggle):
    x, y = toggle[0]-36, toggle[1]
    crop = image.crop((x, y, x+28, y+28)).convert("L")
    edges = [(i, 8) for i in range(8, 20)] + [(i, 20) for i in range(9, 19)]
    edges += [(i, j) for j in range(10, 19) for i in (8, 19)]
    if (sum(crop.getpixel(p) > 150 for p in edges) < 36
            or not 8 <= sum(crop.getpixel((i, j)) > 150 for j in range(11, 18) for i in range(11, 17)) <= 25
            or any(crop.getpixel((i, j)) > 110 for i in range(28) for j in (4, 23))):
        raise gui.StudioError("Cannot verify the Recently Deleted icon")
    return x+14, y+14


def bin_page(st):
    image = st.shot()
    words = [t for t, _ in st.ocr((210, 46, 1020, 150), 2, image=image)]
    match = re.fullmatch(r"<?Eliminadosrecientemente\(([0-9]+)\)", words[0]) if words else None
    days = re.fullmatch(r"Losborradoresseeliminarándeformapermanentedentrode([0-9]+)días",
                        "".join(words[1:]))
    controls = ui.controls(st)
    back = [i["box"] for i, c in controls if c.ClassName == "IconTextLocalSelectionButton"
            and i["enabled"] and i["role"] == "Button"]
    if not match or not days or back != [(258, 70, 270, 98)]:
        raise gui.StudioError("Cannot verify the Spanish Recently Deleted page and back button")
    count = int(match[1])
    buttons = [i for i, c in controls if c.ClassName == "IconTextLocalNormalButton" and i["box"][1] == 70]
    if len(buttons) != 2 or any(i["enabled"] != bool(count) for i in buttons):
        raise gui.StudioError("The Recently Deleted controls disagree with the count")
    return {"count": count, "retention_days": int(days[1])}, ui.center(back[0])


def recently_deleted(st):
    """Read the header and return to Home without touching the projects or toolbar."""
    state = ready(st)
    names = project_settings.names()

    def locate():
        image = st.shot()
        count, toggle, _ = header(st, image, len(names))
        if count is not None:
            raise gui.StudioError("Cancel selection mode before opening Recently Deleted")
        return bin_icon(image, toggle)

    point = locate()
    if locate() != point or ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    st.click(*point)
    time.sleep(.65)
    report, back = bin_page(st)
    if bin_page(st) != (report, back) or ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    st.click(*back)
    time.sleep(.65)
    if ready(st) != state or project_settings.names() != names or locate() != point:
        raise gui.StudioError("Cannot confirm return to the original Home grid")
    return report


def selection(st, action, project_ids=None, expected_total=None):
    if action == "select":
        if not project_ids or len(set(project_ids)) != len(project_ids) or expected_total is not None:
            raise ValueError("Select requires a nonempty list of distinct project_ids")
    elif action == "select_all":
        if project_ids is not None or not expected_total:
            raise ValueError("Confirm the full catalog size with expected_total")
    elif action not in ("selection", "clear", "cancel") or project_ids is not None or expected_total is not None:
        raise ValueError("Use selection, clear or cancel without project arguments")
    state = ready(st)
    names = project_settings.names()
    total = len(names)
    if expected_total is not None and total != expected_total:
        raise ValueError("The project count changed")
    if not total:
        raise gui.StudioError("Home has no projects to select")
    cards = visible(st, names)
    points = {c["project_id"]: (c["point"][0]+66, c["point"][1]-56) for c in cards}
    if not set(project_ids or []) <= points.keys():
        raise ValueError("Select only verified visible project IDs from dji_home")

    def read():
        image = st.shot()
        count, toggle, all_button = header(st, image, total)
        chosen = {pid for pid, p in points.items() if checked(image, *p)} if count is not None else set()
        if (ui.identity(st) != state or project_settings.names() != names
                or count is not None and len(chosen) > count):
            raise gui.StudioError(ui.STALE)
        return count, toggle, all_button, chosen

    current = read()

    def click(box, expected, chosen=None):
        nonlocal current
        if read() != current:
            raise gui.StudioError(ui.STALE)
        st.click(*ui.center(box))
        time.sleep(.5)
        current = read()
        if current[0] != expected or chosen is not None and current[3] != chosen:
            raise gui.StudioError("Check the Home selection before retrying")

    if action == "cancel":
        if current[0] is not None:
            click(current[1], None)
    elif action != "selection":
        if action == "clear" and current[0] == total:
            click(current[2], 0, set())
        elif action in ("clear", "select") and current[0] and (
                action == "clear" or current[0] != len(current[3])):
            click(current[1], None)
        if current[0] is None:
            click(current[1], 0, set())
        if action == "select_all" and current[0] != total:
            click(current[2], total, set(points))
        if action == "select":
            for pid in sorted(current[3] ^ set(project_ids)):
                if visible(st, names) != cards:
                    raise gui.StudioError(ui.STALE)
                chosen = current[3] ^ {pid}
                x, y = points[pid]
                click((x-1, y-1, x+1, y+1), len(chosen), chosen)
    if ready(st) != state or visible(st, names) != cards or read() != current:
        raise gui.StudioError(ui.STALE)
    return {"selection_mode": current[0] is not None, "count": current[0] or 0, "total_projects": total,
            "visible_selected_ids": sorted(current[3])}


def home(st, action, project_id=None, expected_name=None, name=None, project_ids=None, expected_total=None):
    if action in ("selection", "select", "select_all", "clear", "cancel"):
        if any(v is not None for v in (project_id, expected_name, name)):
            raise ValueError("Selection takes no single project_id or name")
        return selection(st, action, project_ids, expected_total)
    if project_ids is not None or expected_total is not None:
        raise ValueError("List and rename take no selection arguments")
    if action in ("card_menu", "directory"):
        from . import home_card

        if name is not None or project_id is None or not expected_name:
            raise ValueError("Supply only project_id and expected_name for a card command")
        return home_card.inspect(st, project_id, expected_name, action)
    if action in ("list", "recently_deleted"):
        if any(v is not None for v in (project_id, expected_name, name)):
            raise ValueError("Listing projects or checking the recycle bin takes no project or name")
        if action == "recently_deleted":
            return recently_deleted(st)
    elif action != "rename" or project_id is None or not expected_name or not name:
        raise ValueError("Rename requires project_id, expected_name and name")
    state = ready(st)
    names = project_settings.names()
    if action == "rename":
        project_settings.validate(names, project_id, expected_name, name)
        if sum(c.ClassName.startswith("IconTextLocalGrayButton") for _, c in ui.controls(st)) != 1:
            raise gui.StudioError("Cancel selection mode before renaming a project")
        if not unique_label({**names, project_id: name}, project_id):
            raise ValueError("Choose a visually distinct name")
    cards = visible(st, names)
    if ready(st) != state or project_settings.names() != names:
        raise gui.StudioError(ui.STALE)
    if action == "list":
        return {"cards": cards, "total_projects": len(names)}
    if not any(c["project_id"] == project_id for c in cards):
        raise gui.StudioError("Cannot verify the exact project label on Home")
    before = draft.load_for_write(project_id)[1]["data"]
    if expected_name != name:
        gui.rename_project(st, project_id, name, expected_names=names)
    if (ready(st) != state or project_settings.names() != {**names, project_id: name}
            or draft.load_for_write(project_id)[1]["data"] != before):
        raise gui.StudioError("Inspect Home before retrying. The project list or draft changed unexpectedly")
    return {"status": "verified", "project_id": project_id, "previous_name": expected_name,
            "name": name, "changed": expected_name != name}
