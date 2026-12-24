"""Navigation between Studio's Spanish project grid and device connection tab."""
import time

from . import draft, gui, home, project_settings, studio_ui as ui


def sidebar(items, image, ocr):
    rows = [(29, y, 189, y+44) for y in (82, 138)]
    controls = sorted(i["box"] for i, c in items if i["role"] == "Button" and i["enabled"]
                      and c.ClassName.startswith("IconTextButton_") and i["box"][0] == 29)
    if controls != rows:
        raise gui.StudioError("Cannot verify both navigation buttons")
    active = []
    for row, name in zip(rows, ("Inicio", "Conexiónd...")):
        x, y, right, bottom = row
        if [t for t, _ in ocr((73, y, right, bottom), 3, image=image)] != [name]:
            raise gui.StudioError("Cannot read the Spanish navigation labels")
        def red_pixel(u, v):
            r, g, b = image.getpixel((u, v))[:3]
            return r > 220 and g < 75 and b < 100

        red = sum(red_pixel(u, v) for u in range(40, 70) for v in range(y+8, y+36))
        color = image.getpixel((x+5, y+12))[:3]
        if red >= 80 and color == (47, 48, 50):
            active.append(row)
        elif red != 0 or color != (31, 32, 33):
            raise gui.StudioError("Unknown navigation indicator")
    if len(active) != 1:
        raise gui.StudioError("Expected one active navigation tab")
    return "projects" if active[0] == rows[0] else "device", dict(zip(("projects", "device"), rows))


def connection(lines):
    words = [text for text, _ in lines]
    steps = ("Enciendalacámarayconéctelaporcable", "Conectelacámaraalordenador",
             "Asegúresedequelacámaraestéencendida")
    if (all(words.count(label) == 1 for label in steps)
            and any(t.startswith("Seleccione«Transferenciadearchivos:USB»") for t in words)):
        return "waiting_for_usb"
    return "unrecognized"


def navigate(st, action):
    state = ui.identity(st)
    if (action not in ("device_check", "device", "projects") or st.s != .4 or state[2] or state[3]
            or state[-1] or draft.open_project_ids() or st.by_id("appBar_exportRectangle") is not None):
        raise gui.StudioError("Use Spanish Home at 100% scaling with no open project or dialog")
    names = project_settings.names()

    def read():
        image = st.shot()
        page, boxes = sidebar(ui.controls(st), image, st.ocr)
        if page == "projects" and home.header(st, image, len(names))[0] is not None:
            raise gui.StudioError("Exit project selection mode first")
        if ui.identity(st) != state or project_settings.names() != names:
            raise gui.StudioError(ui.STALE)
        return page, boxes

    def go(current, page):
        if current[0] == page:
            return current
        if read() != current:
            raise gui.StudioError(ui.STALE)
        st.click(*ui.center(current[1][page]))
        time.sleep(.8)
        updated = read()
        if updated != (page, current[1]):
            raise gui.StudioError("Cannot verify the requested Studio navigation tab")
        return updated

    first = read()
    page = go(first, "projects" if action == "projects" else "device")
    info = {"previous_page": first[0]}
    if page[0] == "device":
        image = st.shot()
        lines = st.ocr((221, 35, image.width-12, image.height-20), 1.5, image=image)
        info["connection"] = connection(lines)
        if action == "device_check":
            page = go(page, first[0])
    if read() != page:
        raise gui.StudioError(ui.STALE)
    return {**info, "page": page[0], "status": "verified" if info.get("connection") != "unrecognized" else "unverified"}
