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


@pytest.mark.parametrize("transparent,narrow,click", [(False, False, False), (True, False, True), (True, True, False)])
def test_menu_dismissal_checks_for_safe_header_space(monkeypatch, transparent, narrow, click):
    from types import SimpleNamespace
    from contextlib import nullcontext

    posted, clicks = [], []
    identity = (55, 66, 77)
    player = SimpleNamespace(scale=1, button=(1210, 806))
    st = SimpleNamespace(hwnd=55, overlay=lambda: 77 if transparent and not clicks else None,
                         _send=lambda h, x, y, hover: clicks.append((h, x, y)))
    monkeypatch.setattr(guides.ui, "identity", lambda st: identity)
    monkeypatch.setattr(guides.ui, "_header", lambda st: (1350 if narrow else 1986, 36, 2274, 79))
    monkeypatch.setattr(guides, "inspect", lambda st, player: (identity, {}, {}))
    monkeypatch.setattr(guides.time, "sleep", lambda delay: None)
    monkeypatch.setattr(gui._user32, "PostMessageW", lambda *args: posted.append(args))
    monkeypatch.setattr(gui._user32, "GetWindowLongW", lambda h, index: 32)
    with pytest.raises(gui.StudioError) if narrow else nullcontext():
        guides.dismiss(st, identity, player)
    assert [event[:3] for event in posted] == [(77, 256, 27), (77, 257, 27)]
    assert clicks == ([(55, 1826, 57)] if click else [])
