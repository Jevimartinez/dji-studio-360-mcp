"""Native Studio media library selection and source lookup."""
from __future__ import annotations

from pathlib import Path

from . import clip_menu, draft, gui, studio_ui as ui, timeline


def outlined(image, box, scale):
    x, y, right, bottom = box
    height = round(72*scale)
    if abs(right-x-140*scale) > 3 or bottom-y < height:
        return False

    def red(i, j):
        r, g, b = image.getpixel((i, j))[:3]
        return abs(r-242) < 15 and abs(g-36) < 15 and abs(b-67) < 15

    xs = range(x+round(14*scale), right-round(14*scale))
    ys = range(y+round(8*scale), y+height-round(8*scale))
    def side(i):
        if sum(red(i, j) for j in ys) > .85*len(ys):
            return True
        # The source preview cursor can cover one vertical border with a white line.
        inside = 1 if i < (x+right)//2 else -1
        return (scale == 1 and all(red(i+inside, j) and min(image.getpixel((i, j))[:3]) > 245 for j in ys)
                and sum(red(i-inside, j) for j in ys) >= .45*len(ys))

    return (all(sum(red(i, j) for i in xs) > .85*len(xs) for j in (y, y+height-1))
            and all(side(i) for i in (x+round(6*scale), right-round(6*scale)-1))
            and sum(red(i, y+height//2) for i in xs) < .85*len(xs))


def tile(st, name, scale):
    items = [i for i, _ in ui.controls(st)]
    if not any(i.get("panel") == "media" and i.get("selected") for i in items):
        raise gui.StudioError("Studio did not select the media library")
    tiles = [i for i in items if i["role"] == "Button" and i.get("id", "").startswith("delegateItem")]
    matches = [i for i in tiles if i.get("name", "").casefold() == name.casefold()]
    if len(matches) != 1:
        raise gui.StudioError("Cannot identify a unique source in the visible media grid")
    image = st.shot()
    if [i for i in tiles if outlined(image, i["box"], scale)] != matches:
        raise gui.StudioError("Cannot verify the highlighted source tile")
    return matches[0]["box"]


def reveal(st, pid, clip_id):
    old = draft.summarize(draft.load(pid)[1])
    idx = clip_menu.index_of(old, clip_id, allow_flat=True)
    name = Path(timeline.tracks(old)[0][idx]["file"]).name
    player = clip_menu.invoke(st, pid, old, clip_id, "show in media")
    player.check()
    box = tile(st, name, player.scale)
    if draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": "verified", "clip_id": clip_id, "tile": name, "box": box}


def favorite_row(lines, box, scale):
    x, y, right, bottom = box
    if (len(lines) != 3 or not gui.matches("show folder", lines[0][0])
            or not gui.matches("remove from list", lines[2][0])
            or abs(bottom-y-100*scale) > 4):
        raise gui.StudioError("Cannot verify all three media context actions")
    for n, (_, rect) in enumerate(lines):
        a, b, c, d = rect
        if not (x < a < c < right and y+(4+n*32)*scale <= b < d <= y+(32+n*32)*scale):
            raise gui.StudioError("Unexpected media context row geometry")
    text, rect = lines[1]
    enabled = gui.matches("unfavorite", text)
    if not enabled and not gui.matches("favorite", text):
        raise gui.StudioError("Cannot verify Studio's favorite action")
    return enabled, ui.center(rect)


def favorite(st, pid, filename, enabled):
    from . import export_queue, library_options as options
    from .playback import Player
    import time

    if not filename or Path(filename).name != filename or not filename.isprintable():
        raise ValueError("Provide the tile's exact filename without a path")
    player = Player(st, pid)
    if player.running():
        raise gui.StudioError("Pause Studio before changing favorites")
    old = draft.summarize(draft.load(pid)[1])
    ui.panel(st, pid, "media")
    state, _, _, mode = options.toolbar(st, pid)
    if mode != "grid" or options.menu(st, pid, (options.FILTERS,), (None,))[0] != ("all",):
        raise gui.StudioError("Select the grid and all items with dji_media_library")
    scale = player.scale

    def locate():
        matches = [i for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"]
                   and i.get("id", "").startswith("delegateItem") and i.get("name", "").casefold() == filename.casefold()]
        if len(matches) != 1 or ui.editor(st, pid) != state:
            raise gui.StudioError("Expected one visible tile matching that filename")
        a, b, c, d = area = matches[0]["box"]
        if abs(c-a-140*scale) > 3 or abs(d-b-102*scale) > 3 or b < 125*scale:
            raise gui.StudioError("Expected a complete tile in the media grid")
        return area

    area = locate()
    x, y = (area[0]+area[2])//2, area[1]+round(32*scale)

    def visit(desired):
        if locate() != area or draft.summarize(draft.load(pid)[1]) != old:
            raise gui.StudioError(ui.STALE)
        # The task popup keeps Studio's shared overlay interactive in the background.
        export_queue.show(st, pid, "active", 0)
        over = st.overlay()
        st._export_queue = over
        dismiss = False
        try:
            if not over or st.rel(st.dialogs()[0])[0] <= area[2] or ui.identity(st)[3] != (pid,):
                raise gui.StudioError("Studio's task popup obscures the media grid")
            st._send(st.hwnd, x, y, 0x0204, 0x0205, 2, .15)
            time.sleep(.65)
            current = ui.identity(st)
            menus = gui._export_dialogs(st)
            if (current[2] != over or current[3] != (pid,) or len(current[-1]) != 2 or len(menus) != 1
                    or menus[0].ClassName != "QQuickPopupItem"):
                raise gui.StudioError("Unexpected Studio media popup")
            box = st.rel(menus[0])
            if abs(box[0]-x) > 3 or abs(box[1]-y) > 3:
                raise gui.StudioError("Unexpected location of the media menu")
            dismiss = True
            marked, point = favorite_row(st.ocr(box, 3), box, scale)
            if (not outlined(st._capture(st.hwnd), area, scale) or ui.identity(st) != current
                    or draft.summarize(draft.load(pid)[1]) != old):
                raise gui.StudioError(ui.STALE)
            if desired is not None and marked != desired:
                st._send(over, *point)
                dismiss = False
            return marked
        finally:
            if over and st.overlay() == over:
                if dismiss and len(st.dialogs()) == 2 and not gui._user32.GetWindowLongW(over, -20) & 0x20:
                    st._send(over, x-round(18*scale), y)
                time.sleep(.65)
                if len(st.dialogs()) == 1 and gui._is_queue(st.dialogs()[0]):
                    gui._dismiss_queue(st)

    before = visit(enabled)
    changed = enabled is not None and enabled != before
    after = visit(None) if changed else before
    if (enabled is not None and after != enabled or ui.editor(st, pid) != state
            or draft.summarize(draft.load(pid)[1]) != old or locate() != area):
        raise gui.StudioError("Cannot verify Studio's favorite state. Check the media library.")
    return {"status": "verified", "tile": filename, "favorite": after, "changed": changed}
