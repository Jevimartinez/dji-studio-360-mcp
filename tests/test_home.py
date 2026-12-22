from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import gui, home


@pytest.fixture
def screen(monkeypatch):
    labels = {1: "Lake", 2: "Other"}
    st = Mock(s=.4, names=labels)
    monkeypatch.setattr(home.ui, "controls", lambda s: [({}, SimpleNamespace(ClassName="IconTextLocalGrayButton"))])
    st.shot.return_value = SimpleNamespace(width=1600, height=900)
    st.ocr.return_value = [("Lake", (562, 419, 632, 429))]
    monkeypatch.setattr(home, "ready", lambda st: "same")
    monkeypatch.setattr(home.project_settings, "names", lambda: labels.copy())
    monkeypatch.setattr(home.draft, "load_for_write", Mock(return_value=(None, {"data": ["before"]})))
    monkeypatch.setattr(gui, "_cards", lambda st: [(1, 598, 358)])
    monkeypatch.setattr(gui, "rename_project", Mock(side_effect=lambda st, pid, name, **kw: labels.update({pid: name})))
    return st


def test_home_skips_ambiguous_or_misread_labels(screen):
    assert home.home(screen, "list") == {"cards": [{"project_id": 1, "name": "Lake", "point": [598, 358]}],
                                          "total_projects": 2}
    screen.names[2] = "La Ke"
    assert not home.home(screen, "list")["cards"]
    screen.names[2] = "Other"
    screen.ocr.return_value = [("Lake2", (0, 0, 1, 1))]
    with pytest.raises(gui.StudioError):
        home.home(screen, "rename", 1, "Lake", "Coast")
    gui.rename_project.assert_not_called()


@pytest.mark.parametrize("args", [("list", 1), ("rename", 1), ("rename", 1, "Lake", "O ther"),
                                  ("rename", 1, "Lake", "../Other"), ("rename", 1, "Wrong", "Test"),
                                  ("delete", 1, "Lake", "Test")])
def test_home_invalid_arguments(screen, args):
    with pytest.raises(ValueError):
        home.home(screen, *args)
    gui.rename_project.assert_not_called()


def test_rename_checks_every_name_and_the_full_draft(screen):
    assert not home.home(screen, "rename", 1, "Lake", "Lake")["changed"]
    gui.rename_project.assert_not_called()
    assert home.home(screen, "rename", 1, "Lake", "Coast")["changed"]
    gui.rename_project.assert_called_once_with(screen, 1, "Coast", expected_names={1: "Lake", 2: "Other"})
    screen.ocr.return_value = [("Coast", (0, 0, 1, 1))]
    home.draft.load_for_write.side_effect = [(None, {"data": ["before"]}), (None, {"data": ["after"]})]
    with pytest.raises(gui.StudioError):
        home.home(screen, "rename", 1, "Coast", "Lake")


@pytest.mark.parametrize("focus,original", [(False, "Lake"), (True, "Wrong")])
def test_rename_requires_focused_editor_and_exact_old_label(monkeypatch, focus, original):
    st = Mock(s=.4)
    st.dialogs.return_value = [SimpleNamespace(HasKeyboardFocus=focus, ClassName="QQuickPopupItem")]
    st.rel.return_value = (562, 416, 682, 432)
    st.shot.return_value.crop.return_value = highlighted()
    st.ocr.return_value = [(original, (0, 0, 1, 1))]
    st.tabs.return_value = []
    st.overlay.return_value = None
    monkeypatch.setattr(gui, "_card_menu", lambda *a: (598, 358))
    monkeypatch.setattr(gui.draft, "list_projects", lambda: [SimpleNamespace(id=1, name="Lake")])
    monkeypatch.setattr(gui.time, "sleep", lambda _: None)
    with pytest.raises(gui.StudioError):
        gui.rename_project(st, 1, "Coast", expected_names={1: "Lake"})
    st.type_text.assert_not_called()
    st.press_enter.assert_not_called()


def highlighted():
    image = Image.new("RGB", (120, 16), (20, 20, 20))
    image.paste((238, 238, 238), (0, 0, 57, 16))
    return image


def test_selected_text_is_padded_to_preserve_the_last_letter():
    image = highlighted()
    assert gui.selected_name(image).size == (73, 32)
    image.putpixel((60, 15), (238, 238, 238))
    with pytest.raises(gui.StudioError):
        gui.selected_name(image)
    with pytest.raises(gui.StudioError):
        gui.selected_name(Image.new("RGB", (120, 16)))


@pytest.mark.parametrize("count", [None, 0, 2, 25])
def test_spanish_selection_buttons_and_count_must_agree(monkeypatch, count):
    toggle = (2138, 224, 2234, 252)
    all_button = (2034, 224, 2130, 252)
    status = (230, 204, 880, 274)
    regions = {toggle: "Selecci..." if count is None else "Anular...",
               all_button: "Anularselecci..." if count == 25 else "Seleccionarto...",
               status: "Proyectosrecientes(25)" + ("" if count is None else f"{count}borradoresseleccionados")}
    controls = [({"role": "Button", "enabled": True, "box": b}, SimpleNamespace(ClassName="IconTextLocalGrayButton"))
                for b in ([toggle] if count is None else [toggle, all_button])]
    monkeypatch.setattr(home.ui, "controls", lambda s: controls)
    st = Mock()
    st.ocr.side_effect = lambda box, *a, **k: [(regions[box], box)]
    image = SimpleNamespace(width=2275)
    assert home.header(st, image, 25) == (count, toggle, all_button if count is not None else None)
    with pytest.raises(gui.StudioError):
        home.header(st, image, 24)
    regions[toggle] = "Eliminar"
    with pytest.raises(gui.StudioError):
        home.header(st, image, 25)


@pytest.mark.parametrize("action,ids,total", [
    ("select", [], None), ("select", [1, 1], None), ("select", [2], None),
    ("select_all", None, None), ("select_all", None, 1), ("cancel", [1], None),
    ("clear", None, 2), ("selection", [1], 2)])
def test_bad_selection_never_clicks(screen, action, ids, total):
    with pytest.raises(ValueError):
        home.home(screen, action, project_ids=ids, expected_total=total)
    screen.click.assert_not_called()


def test_selection_check_requires_both_fill_and_tick():
    image = Image.new("RGB", (24, 24))
    image.paste((242, 36, 67), (5, 5, 19, 19))
    assert not home.checked(image, 12, 12)
    image.paste((250, 250, 250), (10, 10, 13, 14))
    assert home.checked(image, 12, 12)


def test_select_stops_if_the_grid_changes_after_entering_mode(screen, monkeypatch):
    monkeypatch.setattr(home.ui, "identity", lambda st: "same")
    monkeypatch.setattr(home.time, "sleep", lambda _: None)
    monkeypatch.setattr(home, "checked", lambda *a: False)
    monkeypatch.setattr(home, "visible", Mock(side_effect=[[{"project_id": 1, "point": [598, 358]}], []]))
    toggle = (2138, 224, 2234, 252)
    monkeypatch.setattr(home, "header", lambda *a: (0 if screen.click.called else None, toggle, None))
    with pytest.raises(gui.StudioError):
        home.home(screen, "select", project_ids=[1])
    screen.click.assert_called_once_with(2186, 238)


def test_bin_requires_native_icon_between_home_and_selection_controls():
    image = Image.new("L", (1600, 900), 45)
    toggle = (1463, 224, 1559, 252)
    with pytest.raises(gui.StudioError):
        home.bin_icon(image, toggle)
    x, y = 1427, 224
    for box in [(8, 8, 20, 9), (9, 20, 19, 21), (8, 10, 9, 19), (19, 10, 20, 19), (11, 12, 14, 16)]:
        a, b, c, d = box
        image.paste(200, (x+a, y+b, x+c, y+d))
    assert home.bin_icon(image, toggle) == (1441, 238)


def test_recycle_bin_checks_both_header_and_toolbar_before_return(monkeypatch):
    screen = Mock()
    notice = "Losborradoresseeliminarándeformapermanentedentrode30días"
    screen.ocr.return_value = [("<Eliminadosrecientemente(0)", None), (notice, None)]
    controls = [({"role": "Button", "box": (258, 70, 270, 98), "enabled": True},
                 SimpleNamespace(ClassName="IconTextLocalSelectionButton"))]
    controls += [({"role": "Button", "box": (x, 70, x+28, 98), "enabled": False},
                  SimpleNamespace(ClassName="IconTextLocalNormalButton")) for x in (2102, 2138)]
    monkeypatch.setattr(home.ui, "controls", lambda s: controls)
    assert home.bin_page(screen) == ({"count": 0, "retention_days": 30}, (264, 84))
    for label in ["Eliminadosrecientemente(2)", "Proyectosrecientes(0)", ""]:
        screen.ocr.return_value = [(label, None), (notice, None)]
        with pytest.raises(gui.StudioError):
            home.bin_page(screen)
    screen.click.assert_not_called()


def test_bin_cannot_open_over_selection(screen, monkeypatch):
    monkeypatch.setattr(home, "header", lambda *a: (0, (0, 0, 0, 0), None))
    with pytest.raises(gui.StudioError):
        home.home(screen, "recently_deleted")
    screen.click.assert_not_called()
