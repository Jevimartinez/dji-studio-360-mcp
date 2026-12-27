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


@pytest.mark.parametrize("page,counts", [("player", (6, 6)), ("edit", (10, 10)), ("basic", (7, 6))])
def test_rows_bind_captions_to_fields_in_both_columns(page, counts):
    from unittest.mock import Mock

    card = Image.new("RGB", (600, keys.HEIGHTS[keys.PAGES.index(page)]), (47, 48, 50))
    st = Mock()
    columns = [[(f"label-{x}-{r}", (x, 110+r*32, x+110, 122+r*32)) for r in range(count)]
               for x, count in zip((28, 327), counts)]
    st.ocr.side_effect = [col[::-1] for col in columns]
    card.putpixel((260, 116), (240,)*3)
    card.putpixel((555, 116+32*(counts[1]-1)), (155,)*3)
    rows = keys.rows(st, page, card)
    assert len(rows) == sum(counts)
    assert rows[0] == dict(slot="left_1", label_ocr="label-28-0", assigned=True)
    assert rows[-1]["slot"] == f"right_{counts[1]}" and rows[-1]["assigned"]
    assert not any(row["assigned"] for row in rows[1:-1])
    for bad in [columns[0][1:], columns[0][:-1]+columns[0][:1], [("", (28, 110, 138, 122))]+columns[0][1:]]:
        st.ocr.side_effect = [bad, columns[1]]
        assert keys.rows(st, page, card) == []


def test_binding_cell_ignores_only_the_focus_border_and_clear_button():
    card = Image.new("RGB", (600, 380), (47, 48, 50))
    left = dict(keys.slots("player"))["left_1"]
    for x in (174, 269, 280):
        card.putpixel((x, 116), (250,)*3)
    assert not keys.assigned(keys.key_image(card, left))
    card.putpixel((256, 116), (250,)*3)
    assert keys.assigned(keys.key_image(card, left))


def test_shortcuts_center_on_displaced_overlay_and_reject_clipped_card():
    image = Image.new("RGB", (1920, 1032))
    x, y = 865, 514
    items = [dict(role="TabItem", enabled=True, box=(x+i*72, y, x+i*72+72, y+24)) for i in range(3)]
    items.append(dict(role="ComboBox", enabled=True, name="0", box=(x+416, y, x+544, y+24)))
    image.putpixel((x+5, y+12), (69, 70, 73))
    overlay = (177, 124, 2097, 1156)
    assert keys.layout(items, image, overlay) == (x, y, "player", "premiere_pro")
    with pytest.raises(gui.StudioError):
        keys.layout(items, image)
    with pytest.raises(gui.StudioError):
        keys.layout(items, image.crop((0, 0, 1300, 1032)), overlay)
