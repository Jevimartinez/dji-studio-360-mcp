"""Identify the single-project startup recovery prompt without trusting button IDs."""
import time

from . import draft, gui, studio_ui as ui


def update_prompt(st, remind_later=False):
    """Recognize Studio's native updater separately from other Windows dialogs."""
    dialog = ui.file_dialog(st)
    if not dialog or dialog.Name != "Actualización de software":
        raise gui.StudioError("No Spanish Studio update prompt")
    owner = st.root().ProcessId
    controls = dialog.GetChildren()
    buttons = [c for c in controls if c.ControlTypeName == "ButtonControl"]
    descriptions = [c.Name for c in controls if c.ControlTypeName == "TextControl"
                    and c.Name.startswith("DJI Studio ") and "ya está disponible" in c.Name]
    if (len(descriptions) != 1 or len(buttons) != 3 or dialog.ProcessId != owner
            or any(c.ProcessId != owner for c in buttons)
            or {(c.AutomationId, c.Name) for c in buttons} != {
                ("100", "Omitir esta versión"), ("101", "Recordármelo más tarde"),
                ("102", "Instalar actualización")}):
        raise gui.StudioError("Unexpected update controls")
    if not remind_later:
        return {"status": "pending", "message": descriptions[0]}
    button = next(c for c in buttons if c.AutomationId == "101")
    current = ui.file_dialog(st)
    if (not current or current.NativeWindowHandle != dialog.NativeWindowHandle
            or not button.IsEnabled or button.IsOffscreen or button.Name != "Recordármelo más tarde"):
        raise gui.StudioError(ui.STALE)
    button.GetInvokePattern().Invoke()
    deadline = time.monotonic()+6
    while time.monotonic() < deadline:
        time.sleep(.2)
        if not ui.file_dialog(st):
            return {"status": "postponed"}
    raise gui.StudioError("Update prompt is still visible")


def target(words, boxes):
    # This popup labels the Restore button as cancelBtnForHomeViewConfirm in UIA.
    left, right = sorted(boxes)
    if left[2] >= right[0] or left[1] != right[1]:
        raise gui.StudioError("Ambiguous recovery buttons")
    labels = [[], []]
    header = []
    for word, rect in words:
        x, y = ui.center(rect)
        if y < left[1]:
            header.append(word.casefold())
        for i, (l, t, r, b) in enumerate((left, right)):
            if l < x < r and t < y < b:
                labels[i].append(word.casefold())
    message = "".join(header)
    if (labels != [["cancelar"], ["restaurar"]] or message[:2] not in ("ei", "el")
            or message[2:] != "problemapuedehaberseproducidodurantelaúltimaedición.¿quiererestaurarlo?"):
        raise gui.StudioError("Cannot verify Studio's Spanish startup recovery prompt")
    return ui.center(right)


def prompt(st, pid):
    overlay = st.overlay()
    dialogs = st.dialogs()
    owner = st.root().ProcessId
    if (not overlay or gui.uia.ControlFromHandle(overlay).ProcessId != owner
            or draft.open_project_ids(require_explicit=True) != [pid] or st.tabs()
            or st.by_id("appBar_exportRectangle") or ui.file_dialog(st)
            or len(dialogs) != 1 or dialogs[0].ProcessId != owner or dialogs[0].ClassName != "QQuickPopupItem"):
        raise gui.StudioError("Expected one pending project on Studio's Home recovery screen")
    buttons = dialogs[0].GetChildren()
    if (len(buttons) != 2 or {c.AutomationId for c in buttons} !=
            {"confirmBtnForHomeViewConfirm", "cancelBtnForHomeViewConfirm"}
            or any(c.ControlTypeName != "ButtonControl" or c.ProcessId != owner or not c.IsEnabled for c in buttons)):
        raise gui.StudioError("Unexpected Home controls")
    boxes = sorted(st.rel(c) for c in buttons)
    image = st.shot()
    x, y, _, b = boxes[0]
    h = b-y
    region = x-h, y-4*h, boxes[1][2]+h, b+h
    if h <= 0 or min(region) < 0 or region[2] > image.width or region[3] > image.height:
        raise gui.StudioError("Recovery dialog is not fully visible")
    words = st.ocr(region, 2, True, image=image, words=True)
    point = target(words, boxes)
    return overlay, st.rect(), point, gui.project_name(pid)


def recovered_tab(st, pid):
    """Match the visible tab and the full project path in the Project Information panel."""
    tabs = st.tabs()
    if (len(tabs) != 1 or st.s != .4 or draft.open_project_ids() or st.overlay() or st.dialogs()
            or ui.file_dialog(st) or not st.by_id("appBar_exportRectangle")):
        raise gui.StudioError("Expected one unregistered editor tab at 100% Windows scaling")
    name = gui.project_name(pid)
    tab = st.rel(tabs[0])
    image = st.shot()
    side = image.width-220, 88, image.width, 170
    title = gui.norm_text(name)
    path = gui.norm_text(draft.project_dir(pid).as_posix())
    labels = [word for word, _ in st.ocr(tab, 3, image=image)]
    info = [word for word, _ in st.ocr(side, 2, image=image)]
    if (not title or labels not in ([title], [title, "x"]) or not info or info[0] != title
            or "".join(info[1:]) != path or tab[2]-tab[0] < 80):
        raise gui.StudioError("Cannot verify the recovered tab. Show the Project Information panel")
    return st.rect(), tab, name


def finish(st, pid, name, before, backup):
    deadline = time.monotonic()+45
    while time.monotonic() < deadline:
        time.sleep(.5)
        if (st.overlay() is None and not st.dialogs() and len(st.tabs()) == 1
                and st.by_id("appBar_exportRectangle") and gui.project_name(pid) == name):
            ids = draft.open_project_ids()
            if ids == [pid]:
                status = "opened"
            elif not ids:
                recovered_tab(st, pid)
                status = "needs_reopen"
            else:
                break
            return dict(project_id=pid, name=name, status=status, backup=backup,
                        timeline_matches=draft.summarize(draft.load(pid)[1]) == draft.summarize(before[1]))
    raise gui.StudioError(f"Recovery not confirmed. Inspect Studio before retrying. Backup: {backup}")


def reopen(st, pid, expected_name):
    state = recovered_tab(st, pid)
    _, (_, top, right, bottom), name = state
    if not expected_name or expected_name != name:
        raise ValueError("Confirm the name of the recovered project")
    before = draft.load(pid)
    backup = str(draft.backup(pid))
    if recovered_tab(st, pid) != state or draft.load(pid) != before:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, right-int(37*st.s), (top+bottom)//2)
    for _ in range(24):
        time.sleep(.5)
        if not st.tabs() and not st.dialogs() and not draft.open_project_ids() and gui._is_home(st):
            gui.open_project(st, pid)
            return finish(st, pid, name, before, backup)
    raise gui.StudioError(f"Recovered tab did not close. Check Studio. Backup: {backup}")


def recover(st, pid, action="preview", expected_name=None):
    if type(pid) is not int or pid <= 0:
        raise ValueError("Confirm the pending project ID")
    if action == "reopen":
        return reopen(st, pid, expected_name)
    if action not in ("preview", "restore"):
        raise ValueError("Invalid recovery action")
    state = prompt(st, pid)
    overlay, _, point, name = state
    result = {"project_id": pid, "name": name}
    if action == "preview":
        return dict(result, status="pending")
    if not expected_name or expected_name != name:
        raise ValueError("Confirm expected_name from the recovery preview")
    before = draft.load(pid)
    backup = str(draft.backup(pid))
    if prompt(st, pid) != state or draft.load(pid) != before or st.overlay() != overlay:
        raise gui.StudioError(ui.STALE)
    st._send(overlay, *point)
    return finish(st, pid, name, before, backup)
