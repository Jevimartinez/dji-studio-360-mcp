from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import device, gui, home


def fixture(active):
    image = Image.new("RGB", (240, 260), (31, 32, 33))
    rows = []
    labels = {}
    for y, title in [(82, "Inicio"), (138, "Conexiónd...")]:
        box = (29, y, 189, y+44)
        rows.append(({"role": "Button", "enabled": True, "box": box},
                     SimpleNamespace(ClassName="IconTextButton_QML")))
        if y in active:
            image.paste((47, 48, 50), box)
            image.paste((242, 36, 67), (47, y+10, 59, y+23))
        labels[(73, y, 189, y+44)] = [(title, box)]
    return rows, image, lambda box, *a, **k: labels[box]


@pytest.mark.parametrize("top,name", [(82, "projects"), (138, "device")])
def test_sidebar_uses_two_named_buttons_with_one_active_icon(top, name):
    rows, im, ocr = fixture([top])
    page, boxes = device.sidebar(rows, im, ocr)
    assert page == name and boxes[name][1] == top
    with pytest.raises(gui.StudioError):
        device.sidebar(rows, im, lambda *a, **kw: [("Other", None)])
    with pytest.raises(gui.StudioError):
        device.sidebar(rows[:-1], im, ocr)
    im.putpixel((34, top+12), (31, 32, 33))
    with pytest.raises(gui.StudioError):
        device.sidebar(rows, im, ocr)


@pytest.mark.parametrize("active", [[], [82, 138]])
def test_ambiguous_navigation_is_not_clickable(active):
    with pytest.raises(gui.StudioError):
        device.sidebar(*fixture(active))


def test_unrecognized_device_page_never_implies_camera_presence():
    lines = [(s, None) for s in ("Enciendalacámarayconéctelaporcable", "Conectelacámaraalordenador",
                                 "Asegúresedequelacámaraestéencendida", "Seleccione«Transferenciadearchivos:USB»")]
    assert device.connection(lines) == "waiting_for_usb"
    for i in range(len(lines)):
        assert device.connection(lines[:i]+lines[i+1:]) == "unrecognized"
    assert device.connection([]) == "unrecognized"


@pytest.mark.parametrize("action", ["device_check", "device", "projects"])
def test_navigation_rejects_all_unrelated_project_arguments(action):
    st = Mock()
    for bad in [{"name": "A"}, {"project_id": 1}, {"project_ids": [2]}, {"expected_total": 1}]:
        with pytest.raises(ValueError):
            home.home(st, action, **bad)
    st.click.assert_not_called()
