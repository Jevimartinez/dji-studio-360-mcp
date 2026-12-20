import pytest
from PIL import Image, ImageDraw

from dji360 import gui, guides


def test_read_retained_guides_while_master_is_disabled():
    image = Image.new("RGB", (240, 200), "#141414")
    items = {}
    for i, guide in enumerate(guides.GUIDES):
        y = 16+i*34
        items[guide] = ({"box": (8, y-15, 225, y+15)}, None)
        if guide in ("grid", "diagonals"):
            ImageDraw.Draw(image).line([(24, y), (28, y+4), (32, y-4)], fill="#5e5e5e", width=2)
    assert guides.read(image, items, 1) == {
        "master": False, "grid": True, "center": False, "cross": False, "diagonals": True}


def test_spanish_composition_menu():
    labels = ["Habilitar guías de composición", "Cuadrícula", "Punto central", "Líneas cruzadas", "Diagonales"]
    assert all(gui.matches("guide "+name, text) for name, text in zip(guides.GUIDES, labels))


@pytest.mark.parametrize("name,value", [(None, False), ("grid", None)])
def test_partial_commands_do_not_open_the_menu(name, value):
    with pytest.raises(ValueError):
        guides.change(None, 1, name, value)
