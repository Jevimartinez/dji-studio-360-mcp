"""Seek in Studio's variable-speed graph and read its native source cursor."""
from __future__ import annotations

import time

from . import draft, gui, speed_graph as graph, studio_ui as ui


def cursor_pixel(image, origin):
    """The graph's vertical cursor spans one or two adjacent physical pixels."""
    x, y = origin
    area = image.crop((x, y-48, x+256, y+48)).convert("L")
    pixels = area.load()
    hits = [i for i in range(256) if sum(pixels[i, j] > 90 for j in range(0, 96, 4)) >= 18]
    if not hits or hits[-1]-hits[0] > 1:
        return None
    return (hits[0]+hits[-1]+1)/2


def position(image, origin, zoom, duration):
    """Return a pixel estimate. At high zoom the thumb also introduces rounding."""
    px = cursor_pixel(image, origin)
    if px is None:
        return None
    width = 256*graph.magnification(zoom)
    offset = 0
    error = 1/width
    if zoom:
        left, _ = graph.thumb(image, origin, zoom)
        offset = min(width-256, max(0, (left-4)*width/248))
        error += 1/248
    return {"source_seconds": round((px+offset)*duration/width, 6),
            "pixel_tolerance_seconds": round(error*duration, 6)}


def location(origin, points, index, seconds, zoom, offset):
    """Keep arbitrary seeks clear of handles. Select a handle only on explicit request."""
    duration = points[-1]["t"]
    factor = graph.magnification(zoom)
    x, y = origin
    actual = graph.point(origin, 1, duration, seconds, points[index]["rate"] if index is not None else 1,
                         factor, offset)
    dx = actual[0]-x
    if not 0 <= dx <= 256:
        raise gui.StudioError("The speed cursor would fall outside the visible graph")
    click_x = x+min(255, max(1, dx))
    if index is not None:
        return (click_x, actual[1]), actual
    handles = [graph.point(origin, 1, duration, p["t"], p["rate"], factor, offset) for p in points]
    for dy in (0, -32, 32, -45, 45, -16, 16):
        if all(abs(click_x-u) >= 10 or abs(y+dy-v) >= 10 for u, v in handles):
            return (click_x, y+dy), actual
    raise gui.StudioError("Zoom in to seek between crowded speed handles")


def navigate(target, labels, result, origin, zoom, index, seconds, *, before_seek=None):
    st, pid = target.st, target.pid
    preset, points = result["preset"], result["points"]
    duration = points[-1]["t"]
    original = draft.load(pid)[1]

    def guard():
        target.check()
        if (graph.graph(st, 1)[:2] != (origin, zoom) or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)
        return graph.highlighted_preset(st.shot(), labels, preset, st.s)

    guard()
    edge = index in (0, len(points)-1)
    if seconds == 0:
        index, edge = 0, True
    elif seconds == duration:
        index, edge = len(points)-1, True
    offset, bar = graph.pan(st, origin, zoom, duration, seconds, guard) if zoom else (0, None)
    point, at = location(origin, points, index, seconds, zoom, offset)
    guard()
    image = st.shot()
    if zoom and graph.thumb(image, origin, zoom) != bar:
        raise gui.StudioError(ui.STALE)
    if index is not None and not graph.visible_handle(image, at, edge):
        raise gui.StudioError("Cannot identify the requested speed handle")
    if before_seek is not None:
        before_seek()
    previous = target.player.frame()
    st.click(*point)
    time.sleep(.65)
    highlighted = guard()
    image = st.shot()
    px = cursor_pixel(image, origin)
    centered = graph.centered_offset(zoom, duration, seconds)
    current = offset
    if zoom and graph.thumb(image, origin, zoom) != bar:
        left, _ = graph.thumb(image, origin, zoom)
        if abs(left-4-centered*248/(256*graph.magnification(zoom))) > 1:
            raise gui.StudioError("Unexpected graph scroll after seeking")
        current = centered
    _, expected = location(origin, points, index, seconds, zoom, current)
    if px is None or abs(px-(expected[0]-origin[0])) > 2:
        raise gui.StudioError("Cannot confirm the native speed cursor at the requested position")
    if index is not None and not graph.selected_point(image, expected, edge, 1):
        raise gui.StudioError("Cannot verify the selected speed point")
    first, last = (round(t*target.player.fps) for t in result["timeline"])
    frame = target.player.frame()
    if (not first <= frame <= last or guard() != highlighted or target.player.frame() != frame):
        raise gui.StudioError(ui.STALE)
    return dict(result, status="verified", highlighted_preset=highlighted, previous_frame=previous,
                frame=frame, at_clip_end=frame == last, requested_seconds=seconds, index=index,
                cursor=position(image, origin, zoom, duration))
