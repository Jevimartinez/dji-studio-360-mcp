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


def test_duplicate_basenames_rejected_before_receiving_pixels(monkeypatch):
    header = {"role": "TabItem", "selected": True, "panel": "media"}
    items = [{"role": "Button", "id": f"delegateItem{i}", "name": name}
             for i, name in enumerate(("clip.osv", "clip.OSV"))]
    monkeypatch.setattr(library.ui, "controls", lambda st: [(i, None) for i in [header, *items]])
    with pytest.raises(gui.StudioError, match="unique"):
        library.tile(SimpleNamespace(), "CLIP.OSV", 1)
