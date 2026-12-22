from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, library

RED = (242, 36, 67)


def test_require_full_selection_outline():
    image = Image.new("RGB", (148, 104))
    box = (0, 0, 140, 102)
    draw = ImageDraw.Draw(image)
    draw.rectangle((6, 0, 133, 71), outline=RED, width=2)
    assert library.outlined(image, box, 1)
    draw.line((6, 0, 133, 0), fill="white")
    assert not library.outlined(image, box, 1)
    draw.rectangle((6, 0, 133, 71), fill=RED)
    assert not library.outlined(image, box, 1)


def test_white_preview_cursor_over_selected_right_edge():
    image = Image.new("RGB", (148, 104))
    box = (0, 0, 140, 102)
    draw = ImageDraw.Draw(image)
    draw.rectangle((6, 0, 133, 71), outline=RED, width=2)
    draw.line((133, 8, 133, 63), fill="white")
    assert not library.outlined(image, box, 1)
    draw.line((134, 8, 134, 35), fill=RED)
    assert library.outlined(image, box, 1)
    draw.line((132, 8, 132, 63), fill="white")
    assert not library.outlined(image, box, 1)


def test_duplicate_basenames_rejected_before_receiving_pixels(monkeypatch):
    header = {"role": "TabItem", "selected": True, "panel": "media"}
    items = [{"role": "Button", "id": f"delegateItem{i}", "name": name}
             for i, name in enumerate(("clip.osv", "clip.OSV"))]
    monkeypatch.setattr(library.ui, "controls", lambda st: [(i, None) for i in [header, *items]])
    with pytest.raises(gui.StudioError, match="unique"):
        library.tile(SimpleNamespace(), "CLIP.OSV", 1)


def test_favorite_action_only_in_the_middle_row():
    box = (205, 270, 345, 370)
    rows = [("Abrirencarpeta", (216, 283, 301, 295)),
            ("Favoritos", (217, 315, 265, 325)),
            ("Eliminardelalista", (217, 347, 311, 357))]
    assert library.favorite_row(rows, box, 1) == (False, (241, 320))
    rows[1] = ("Quitardefavoritos", rows[1][1])
    assert library.favorite_row(rows, box, 1) == (True, (241, 320))
    rows[1] = ("Quitardefavoritos", rows[2][1])
    with pytest.raises(gui.StudioError, match="geometry"):
        library.favorite_row(rows, box, 1)


@pytest.mark.parametrize("names", [
    ["Open in folder", "Favorites"], ["Open in folder", "Remove from list", "Favorites"],
    ["Open in folder", "Delete", "Remove from list"], ["Favorites", "Favorites", "Remove from list"],
])
def test_refuse_short_reordered_and_unknown_menus(names):
    lines = [(text, (10, 10+32*i, 130, 23+32*i)) for i, text in enumerate(names)]
    with pytest.raises(gui.StudioError):
        library.favorite_row(lines, (0, 0, 140, 100), 1)
