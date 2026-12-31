"""Identify the complete Home card menu before choosing a Studio command."""
from pathlib import Path
import time

from . import draft, gui, home, project_settings, studio_ui as ui

COMMANDS = ("rename", "duplicate", "recycle", "directory")
CAPTIONS = ("rename", "duplicate", "recycle draft", "draft directory")


def rows(lines, area, point):
    x, y, right, bottom = area
    if (len(lines) != 4 or abs(bottom-y-132) > 2 or not 120 <= right-x <= 320
            or abs(x-point[0]) > 2 or abs(y-point[1]) > 2):
        raise gui.StudioError("Show the full card with space below and to its right")
    result = {}
    for i, (text, box) in enumerate(lines):
        a, b, c, d = box
        if not (gui.matches(CAPTIONS[i], text) and x+8 < a < c < right and y+i*32+4 < b < d < y+i*32+32):
            raise gui.StudioError("Cannot verify all four Studio project menu commands")
        result[COMMANDS[i]] = ui.center(box)
    return result


def card(st, pid, expected_name):
    state = home.ready(st)
    names = project_settings.names()
    if type(pid) is not int or pid <= 0 or not expected_name or names.get(pid) != expected_name:
        raise ValueError("Confirm the closed project ID and its exact current name")
    if home.header(st, st.shot(), len(names))[0] is not None:
        raise gui.StudioError("Cancel selection mode before using a project card")
    projects = [p for p in draft.list_projects() if p.id == pid and p.name == expected_name]
    path = draft.project_dir(pid)
    if (len(projects) != 1 or Path(projects[0].path) != path or not path.is_dir()
            or path.resolve() != path.absolute()):
        raise gui.StudioError("Expected the original project directory in Studio's local catalog")
    snapshot = draft.load_for_write(pid)
    points = [tuple(c["point"]) for c in home.visible(st, names) if c["project_id"] == pid]
    if len(points) != 1:
        raise gui.StudioError("Show a unique readable Home card")
    return state, names, snapshot, points[0]


def show_menu(st, pid, checked):
    state, names, snapshot, point = checked
    if card(st, pid, names[pid]) != checked:
        raise gui.StudioError(ui.STALE)
    st.right_click(*point)
    time.sleep(.65)
    current = ui.identity(st)
    dialogs = st.dialogs()
    if current[:-1] != state[:-1] or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem":
        raise gui.StudioError("Expected one native Home card menu")
    area = st.rel(dialogs[0])
    image = st.shot()
    choices = rows(st.ocr(area, 3, image=image), area, point)
    if (project_settings.names() != names or draft.load_for_write(pid) != snapshot
            or ui.identity(st) != current or st.shot().crop(area).tobytes() != image.crop(area).tobytes()):
        raise gui.StudioError(ui.STALE)
    return choices


def selected_folder(path, *, opened=False):
    """Read only matching Explorer folder views. Never send input to Explorer."""
    from win32com.client import Dispatch
    from pywintypes import com_error

    folder = path if opened else path.parent
    name = folder.name.casefold()
    windows = {w.NativeWindowHandle for w in gui.uia.GetRootControl().GetChildren()
               if w.ClassName == "CabinetWClass" and (w.Name.casefold() == name
                                                      or w.Name.casefold().startswith(name + " - "))}
    if not windows:
        return False
    for view in Dispatch("Shell.Application").Windows():
        try:
            if int(view.HWND) not in windows or Path(view.Document.Folder.Self.Path) != folder:
                continue
            if opened:
                return True
            selection = view.Document.SelectedItems()
            if selection.Count == 1 and Path(selection.Item(0).Path) == path:
                return True
        except (com_error, AttributeError):
            continue
    return False


def inspect(st, pid, expected_name, action):
    if action not in ("card_menu", "directory"):
        raise ValueError("Choose card_menu or directory")
    checked = card(st, pid, expected_name)
    state, names, snapshot, _ = checked
    choices = show_menu(st, pid, checked)
    info = {"status": "verified", "project_id": pid, "name": expected_name}
    if action == "card_menu":
        # Dismiss via the empty header strip, away from the cards and recycle bin.
        st.click(550, 227)
        info["commands"] = list(choices)
    else:
        path = draft.project_dir(pid)
        st.click(*choices["directory"])
        for _ in range(20):
            time.sleep(.4)
            if selected_folder(path):
                break
        else:
            raise gui.StudioError("Studio may have opened Explorer. Cannot verify the selected draft folder.")
        info["path"] = str(path)
    time.sleep(.6)
    if home.ready(st) != state or project_settings.names() != names or draft.load_for_write(pid) != snapshot:
        raise gui.StudioError(ui.STALE)
    return info
