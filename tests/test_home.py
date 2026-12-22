from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import gui, home


@pytest.fixture
def screen(monkeypatch):
    labels = {1: "Lake", 2: "Other"}
    st = Mock(s=.4, names=labels)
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
