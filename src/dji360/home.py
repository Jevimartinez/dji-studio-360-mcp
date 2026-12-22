"""Verified controls on Studio Home with all project tabs closed."""
from typing import Literal

from . import draft, gui, project_settings, studio_ui as ui

Action = Literal["list", "rename"]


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


def home(st, action, project_id=None, expected_name=None, name=None):
    if action == "list":
        if any(v is not None for v in (project_id, expected_name, name)):
            raise ValueError("List takes no project or name")
    elif action != "rename" or project_id is None or not expected_name or not name:
        raise ValueError("Rename requires project_id, expected_name and name")
    state = ready(st)
    names = project_settings.names()
    if action == "rename":
        project_settings.validate(names, project_id, expected_name, name)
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
