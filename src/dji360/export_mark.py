"""Operate the built-in watermark design menu in Studio's export overlay."""
from __future__ import annotations

from contextlib import contextmanager
import time

from . import gui, studio_ui as ui, watermark_design as icons


def selected_series(image):
    if image.size != (268, 276):
        raise gui.StudioError("Unexpected export watermark menu size")
    # This overlay uses a darker rectangle for the selected camera series.
    colors = [image.getpixel((110, 50+32*i))[0] for i in range(len(icons.SERIES))]
    selected = [k for k, c in zip(icons.SERIES, colors) if 50 <= c <= 56]
    if len(selected) != 1 or any(not (50 <= c <= 56 or 66 <= c <= 72) for c in colors):
        raise gui.StudioError("Cannot verify a single watermark series")
    return selected[0]


def tick(image, y):
    """Check both strokes and the empty space around the native checkmark."""
    if image.size != (268, 276) or not 42 <= y <= 265:
        return False
    return (all(min(image.getpixel((x, y+dy))[:3]) > 150 for x, dy in
                ((132, -1), (134, 1), (136, 3), (138, 1), (140, -1), (142, -4)))
            and all(max(image.getpixel((x, y+dy))[:3]) < 115 for x, dy in
                    ((132, 4), (136, -2), (142, 2))))


def series_points(st, image):
    lines = st.ocr((0, 34, 118, 245), 3, image=image)
    return {group: icons.series_row(lines, next(n for n in icons.DESIGNS if icons.family(n) == group))
            for group in icons.SERIES}


def field(st):
    from . import export_controls as controls

    if st.s != .4:
        raise gui.StudioError("Use 100% Windows scaling for export watermark designs")
    checks, states = controls.switches(st)
    pane = gui._form(st)[0]
    combos = [c for c in pane.GetChildren() if c.ControlTypeName == "ComboBoxControl" and c.IsEnabled]
    if len(states) != 5 or not states[4] or len(combos) != 1:
        raise gui.StudioError("Enable the export watermark to select its design")
    combo = combos[0]
    controls._identify(controls.POSITIONS, combo.Name)
    bounds = a, b, c, d = st.rel(pane)
    position = x, y, right, bottom = st.rel(combo)
    if (x != a+63 or right != c-20 or right-x != 245 or bottom-y != 28 or not b <= y-44 < bottom <= d):
        raise gui.StudioError("Cannot locate the export watermark name above Position")

    def unchanged():
        return (st.rel(pane) == bounds and st.rel(combo) == position and combo.IsEnabled
                and checks[4].GetTogglePattern().ToggleState == 1)

    return x, y-44, right, unchanged


@contextmanager
def popup(st):
    from . import export_controls as controls

    over = gui._export_surface(st)[0]
    x, y, right, unchanged = field(st)
    area = x-63, y+32, x+205, y+308
    if area[3] > st.shot().height:
        raise gui.StudioError("Increase the window height to show the export watermark menu")
    controls._dropdown(st, over, (right-18, y+14), unchanged)

    def verify_menu():
        dialogs = gui._export_dialogs(st)
        if (st.overlay() != over or len(dialogs) != 2 or dialogs[1].ClassName != "QQuickPopupItem"
                or st.rel(dialogs[1]) != area or dialogs[1].ProcessId != st.root().ProcessId):
            raise gui.StudioError("Cannot verify the export watermark menu")

    def image():
        verify_menu()
        return st.shot().crop(area)

    try:
        yield over, area, image
    finally:
        if st.overlay() == over and len(gui._export_dialogs(st)) == 2:
            verify_menu()
            st._send(over, x-114, y+12)
            time.sleep(.5)
        if gui._export_surface(st)[0] != over or not unchanged():
            raise gui.StudioError(ui.STALE)


def find(st, area, image, group, name=None):
    """Find a specific design or resolve the checked design in the selected series."""
    left, top, _, _ = area
    names = [name] if name else [k for k in icons.DESIGNS if icons.family(k) == group]
    templates = {k: icons.icon(st, k) for k in names}
    for step in (0, 8, -2, -2):
        frame = image()
        if selected_series(frame) != group:
            raise gui.StudioError(ui.STALE)
        if step:
            st.wheel(left+196, top+170, step)
            time.sleep(.65)
            frame = image()
            if selected_series(frame) != group:
                raise gui.StudioError(ui.STALE)
        matches = []
        for key, icon in templates.items():
            point = icons.match(frame, icon)
            if point and (name or tick(frame, point[1])):
                matches.append((key, point))
        if len(matches) > 1:
            raise gui.StudioError("Ambiguous checked watermark design")
        if matches:
            key, point = matches[0]
            current = image()
            if (selected_series(current) != group or icons.match(current, templates[key]) != point
                    or not name and not tick(current, point[1])):
                raise gui.StudioError(ui.STALE)
            return key, point
    raise gui.StudioError("Could not verify the export watermark icon and selection")


def read(st):
    with popup(st) as (_, area, image):
        frame = image()
        series_points(st, frame)
        return find(st, area, image, selected_series(frame))[0]


def select(st, name):
    group = icons.family(name)
    with popup(st) as (over, area, image):
        left, top, _, _ = area
        frame = image()
        x, y = series_points(st, frame)[group]
        if selected_series(frame) != group:
            if selected_series(image()) != selected_series(frame):
                raise gui.StudioError(ui.STALE)
            st._send(over, left+x, top+y, hover=.06)
            time.sleep(.65)
        _, (x, y) = find(st, area, image, group, name)
        final = image()
        if selected_series(final) != group or icons.match(final, icons.icon(st, name)) != (x, y):
            raise gui.StudioError(ui.STALE)
        if tick(final, y):
            return
        st._send(over, left+x, top+y, hover=.12)
        # Allow a slow Qt popup to close. Never repeat the row click.
        for delay in (.65, .25, .35, .5):
            time.sleep(delay)
            dialogs = gui._export_dialogs(st)
            if st.overlay() != over or len(dialogs) not in (1, 2):
                raise gui.StudioError(ui.STALE)
            if len(dialogs) == 1:
                break
        else:
            raise gui.StudioError("Studio kept the export watermark menu open")
    if read(st) != name:
        raise gui.StudioError("Studio did not confirm the requested export watermark design")


def protect(pid, settings):
    """Studio can apply export options to the saved project on submission."""
    from . import draft

    if settings.get("watermark") is None:
        return None
    before = draft.load(pid)[1]
    mark = draft.watermark_summary(before)
    if not settings["watermark"] and not (mark and mark["enabled"]):
        return None
    backup = str(draft.backup(pid))
    if draft.open_project_ids() != [pid] or draft.load(pid)[1] != before:
        raise gui.StudioError("Project changed during the pre-export backup")
    return before, backup


def report(pid, settings, protection):
    """Keep the new job ID even if the draft has not finished saving."""
    from . import draft, watermark

    before, backup = protection
    result = {"backup": backup, "before": draft.watermark_summary(before), "status": "unconfirmed"}
    try:
        for attempt in range(5):
            if attempt:
                time.sleep(.35)
            after = draft.load(pid)[1]
            mark = draft.watermark_summary(after)
            result["after"] = mark
            expected = {"enabled": settings["watermark"]}
            for key in ("position", "design"):
                if "watermark_"+key in settings:
                    expected[key] = settings["watermark_"+key]
            if watermark.matches(mark, expected) and watermark.preserved(before, after):
                result["status"] = "verified"
                result["changed"] = result["before"] != mark
                break
    except Exception:
        pass
    if result["status"] != "verified":
        result["advice"] = "Inspect the saved project and existing export job before retrying."
    return result
