from types import SimpleNamespace

import pytest

from dji360 import gui, image_controls as image


@pytest.mark.parametrize("setting,value", [
    ("deflicker", True), ("stitching", "default"), ("chromatic_correction", 1),
    ("composition_correction", "off"), ("spherical_correction", None), ("unknown", False)])
def test_wrong_type(setting, value):
    with pytest.raises(ValueError):
        image.validate(setting, value)


def test_image_controls_match_by_combo_and_switch_layout(monkeypatch):
    items = [({"role": "ComboBox", "box": (2071, 387, 2255, 411), "name": "Desactivado"}, None)]
    for y, checked in ((184, True), (364, True), (484, True), (517, False), (550, False), (629, True)):
        items.append(({"role": "CheckBox", "box": (2231, y-7, 2255, y+7), "checked": checked},
                      SimpleNamespace(ClassName="LightBaseSwitch_QML")))
    st = SimpleNamespace(by_id=lambda _: None, rel=lambda _: (435, 80, 1978, 774))
    monkeypatch.setattr(image.ui, "controls", lambda _: items)
    combo, toggles = image.group(st, 1)
    for setting, value in (("deflicker", "off"), ("stitching", "optical_flow"),
                           ("chromatic_correction", True), ("composition_correction", False),
                           ("spherical_correction", True)):
        image.validate(setting, value)
        assert image.matches(combo, toggles, setting, value)
    items[4][0]["checked"] = True
    with pytest.raises(gui.StudioError):
        image.group(st, 1)
    items.pop()
    with pytest.raises(gui.StudioError):
        image.group(st, 1)
