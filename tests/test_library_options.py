import pytest
from PIL import Image, ImageDraw

from dji360 import gui, library_options as options


def test_layout_without_visible_tiles():
    im = Image.new("RGB", (20, 20))
    draw = ImageDraw.Draw(im)
    with pytest.raises(gui.StudioError, match="layout"):
        options.layout(im, 10, 10, 1)
    for y in (4, 11):
        draw.rectangle((4, y, 15, y+5), outline="white")
    assert options.layout(im, 10, 10, 1) == "list"
    draw.rectangle((9, 4, 10, 16), fill="white")
    assert options.layout(im, 10, 10, 1) == "grid"


def test_identify_both_sort_checkmarks_and_reject_a_third():
    im = Image.new("RGB", (200, 264))
    draw = ImageDraw.Draw(im)
    lines = [(label, (35, 10+i*32, 155, 22+i*32)) for i, label in enumerate(
        ["Horadeimportación", "Horadecreación", "Horadeedición", "Tipodearchivo", "Tamañodelarchivo",
         "Nombredearchivo", "Ascendente", "Descendente"])]
    def read():
        return options.entries(lines, (options.SORTS, options.ORDERS), (0, 0, *im.size), im, 1)
    with pytest.raises(gui.StudioError, match="check marks"):
        read()
    for i in [3, 7]:
        draw.rectangle((17, 15+i*32, 21, 17+i*32), fill="white")
    assert read()[0] == ("type", "descending")
    draw.rectangle((17, 15, 21, 17), fill="white")
    with pytest.raises(gui.StudioError, match="check marks"):
        read()
    lines.reverse()
    with pytest.raises(gui.StudioError, match="choices"):
        read()


def test_refuse_unknown_layout_or_direction():
    for value in [("music", None, None, None), (None, "path", None, None),
                  (None, None, "reverse", None), (None, None, None, "table")]:
        with pytest.raises(ValueError):
            options.change(None, 1, *value)
