"""Identify the native Keyframe Animation grid even in short Video inspectors."""
from __future__ import annotations

from contextlib import contextmanager

from . import gui, image_controls, labels, studio_ui as ui, timeline


def point(origin, scale, index):
    return (origin[0]+round((28+67*(index % 4))*scale),
            origin[1]+round((500+67*(index//4))*scale))


def apply_all_point(st, origin, scale):
    """Keep the full Spanish label in the crop, excluding the adjacent heading."""
    x, y = origin
    area = (x+round(183*scale), y+round(445*scale),
            min(st.shot().size[0], x+round(270*scale)), y+round(479*scale))
    target = x+round(222*scale), y+round(462*scale)
    hits = [box for label, box in st.ocr(area, 3) if gui.matches("apply all", label)]
    if len(hits) != 1 or any(abs(a-b) > 8*scale for a, b in zip(ui.center(hits[0]), target)):
        raise gui.StudioError("Cannot verify the Apply to all button")
    return target


def highlighted(image, origin, scale, index):
    x, y = point(origin, scale, index)
    d = round(17*scale)
    icon = image.crop((x-d, y-d, x+d, y+d)).convert("RGB")
    colors = icon.getcolors(icon.width*icon.height)
    return sum(n for n, (r, g, _) in colors if r > 170 and g < 100) > 4


def locate(st, origin, scale, bottom, *, scrolled):
    x, y = origin
    # In a short inspector the RockSteady checkbox leaves the accessibility tree.
    # After scrolling to the end the last row sits directly above the timeline.
    if scrolled:
        y = bottom-round(637*scale)
    image = st.shot()
    area = x, y+round(437*scale), x+round(256*scale), y+round(479*scale)
    lines = st.ocr(area, 3, image=image)
    hits = [box for text, box in lines
            if labels.key(text).startswith(("animaciondefotogramasclave", "keyframeanimation"))]
    if (len(hits) != 1 or abs(hits[0][0]-x) > 5*scale
            or abs(ui.center(hits[0])[1]-y-463*scale) > 5*scale
            or area[1] < 0 or y+round(590*scale) >= bottom or area[2] > image.width):
        raise gui.StudioError("Cannot verify the Keyframe Animation grid")
    active = [i for i in range(7) if highlighted(image, (x, y), scale, i)]
    if len(active) != 1:
        raise gui.StudioError("Cannot verify a single active animation curve")
    return (x, y), active[0]


@contextmanager
def reveal(st, player, origin, guard):
    """Only scroll a verified Video inspector and return it to the top afterward."""
    scale = player.scale
    _, toolbar = timeline.button(ui.controls(st), "add_keyframe")
    bottom = toolbar-round(20*scale)
    short = origin[1]+round(590*scale) >= bottom
    guard()
    if short:
        image_controls.scroll_image(st, player, bottom=True)
    try:
        def read():
            return locate(st, origin, scale, bottom, scrolled=short)

        yield read
    finally:
        if short and ui.editor(st, player.pid) == player.state:
            image_controls.scroll_image(st, player, bottom=False)
