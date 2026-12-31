from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from dji360 import animation_grid as grid, gui


def panel(*, origin=(40, -10), marks=(1,), label="Animación de fotogramas clave Aplicar a todo", shift=0):
    image = Image.new("RGB", (380, 970), "#202020")
    draw = ImageDraw.Draw(image)
    for index in marks:
        a, b = grid.point(origin, 1, index)
        draw.line((a-5, b-2, a+5, b+2), fill="#ff2040", width=2)
    x, y = origin
    title = (x, y+456+shift, x+256, y+470+shift)
    return SimpleNamespace(shot=lambda: image, ocr=lambda *args, **kwargs: [(label, title)])


@pytest.mark.parametrize("index", range(7))
@pytest.mark.parametrize("short", [True, False])
def test_curve_position_and_unique_highlight(index, short):
    start = (40, 186)
    origin = (40, -10) if short else start
    st = panel(origin=origin, marks=(index,))
    assert grid.locate(st, start, 1, 627 if short else 920, scrolled=short) == (origin, index)


@pytest.mark.parametrize("options", [{"marks": ()}, {"marks": (1, 5)}, {"label": "Keyframes"}, {"shift": -7}])
def test_reject_unrecognized_grid(options):
    with pytest.raises(gui.StudioError):
        grid.locate(panel(**options), (40, 186), 1, 627, scrolled=True)


@pytest.mark.parametrize("same", [True, False])
def test_restore_short_panel_after_failure_only_in_same_editor(monkeypatch, same):
    st = panel(marks=())
    player = SimpleNamespace(scale=1, pid=3, state="editor")
    events = []
    monkeypatch.setattr(grid.ui, "controls", lambda st: [])
    monkeypatch.setattr(grid.timeline, "button", lambda *args: (320, 647))
    monkeypatch.setattr(grid.ui, "editor", lambda *args: "editor" if same else "other")
    monkeypatch.setattr(grid.image_controls, "scroll_image", lambda st, player, bottom: events.append(bottom))
    with pytest.raises(gui.StudioError):
        with grid.reveal(st, player, (40, 186), lambda: events.append("check")) as read:
            read()
    assert events == (["check", True, False] if same else ["check", True])


def test_apply_all_includes_last_spanish_letter():
    st = panel()
    def ocr(area, factor):
        assert area == (223, 435, 310, 469) and factor == 3
        return [("Aplicaratodo", (223, 447, 297, 460))]

    st.ocr = ocr
    assert grid.apply_all_point(st, (40, -10), 1) == (262, 452)


@pytest.mark.parametrize("text,shift,count", [("Aplicaratod", 0, 1), ("Apply to all", 15, 1),
                                             ("Apply to all", 0, 2)])
def test_apply_all_rejects_clipped_displaced_and_ambiguous_labels(text, shift, count):
    st = panel()
    st.ocr = lambda *_: [(text, (223+shift, 447, 297+shift, 460))] * count
    with pytest.raises(gui.StudioError, match="Apply to all"):
        grid.apply_all_point(st, (40, -10), 1)
