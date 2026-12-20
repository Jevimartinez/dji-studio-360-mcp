import pytest
from PIL import Image

from dji360 import gui, shortcuts as keys


@pytest.mark.parametrize("index", range(3))
def test_active_page_uses_tab_highlight_and_dialog_height(index):
    image = Image.new("RGB", (1000, 800))
    x, y = 228, 400-keys.HEIGHTS[index]//2+64
    items = [dict(role="TabItem", enabled=True, selected=False, box=(x+i*72, y, x+i*72+72, y+24))
             for i in range(3)]
    items.append(dict(role="ComboBox", enabled=True, name="1", box=(x+416, y, x+544, y+24)))
    with pytest.raises(gui.StudioError):
        keys.layout(items, image)
    image.putpixel((x+5+index*72, y+12), (69, 70, 73))
    assert keys.layout(items, image) == (x, y, keys.PAGES[index], "final_cut_pro")
    items[-1]["name"] = "4"
    with pytest.raises(gui.StudioError):
        keys.layout(items, image)


def test_menu_needs_all_four_rows_in_order():
    box = (100, 100, 228, 232)
    labels = ["PremierePro", "FinalCutPro", "Custom1", "Custom2"]
    lines = [(label, (133, 112+32*i, 200, 122+32*i)) for i, label in enumerate(labels)]
    assert keys.option(box, lines, "custom_2") == (174, 213)
    with pytest.raises(gui.StudioError):
        keys.option(box, lines[:-1], "custom_1")
    lines[2] = ("Custom2", lines[2][1])
    with pytest.raises(gui.StudioError):
        keys.option(box, lines, "premiere_pro")


@pytest.mark.parametrize("profile,expected", [("custom_1", None), (None, "custom_1"), ("x", "custom_1")])
def test_profile_change_requires_explicit_prior_profile(profile, expected):
    with pytest.raises(ValueError):
        keys.show(None, 1, "edit", profile, expected)


def test_unknown_saved_profile_is_not_a_default(monkeypatch, tmp_path):
    monkeypatch.setattr(keys.draft, "DJI_ROOT", tmp_path)
    file = tmp_path / "setting.ini"
    file.write_text("[General]\nShortcutConfigTypeKey=2\n", encoding="utf-8")
    assert keys.saved() == "custom_1"
    file.write_text("[General]\nShortcutConfigTypeKey=-1\n", encoding="utf-8")
    with pytest.raises(gui.StudioError):
        keys.saved()
