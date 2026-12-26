"""Never press Save after a changed preview or retry an uncertain native save."""
from unittest.mock import Mock

from PIL import Image
import pytest

from dji360 import export_save as save, gui

ROW = dict(id="old", mode=0, name="Test HD", colorDepth=8, waterMark={"enabled": False})
SETTINGS = dict(panorama=False, ten_bit=False, watermark=False)
NEW = dict(ROW, id="new", name="Fast")


@pytest.mark.parametrize("name", ["", "TestHD", "test hd", "Custom", "Personalizado", "1080p_high",
                                  "../abc", "A" * 15, "Test ", "A\n", "A\tB", "A/B", " A"])
def test_name(name):
    with pytest.raises(ValueError):
        save.validate(name, [ROW], False, None)


@pytest.mark.parametrize("confirm, expected", [(True, None), (False, "1" * 64), (True, "wrong")])
def test_confirmation(confirm, expected):
    with pytest.raises(ValueError):
        save.validate("Fast", [ROW], confirm, expected)


def test_one_exact_addition_only():
    save.validate("Fast", [ROW], True, "a" * 64)
    assert save.saved([ROW], [NEW, ROW], "Fast", SETTINGS)["name"] == "Fast"
    for after in ([ROW], [NEW], [dict(ROW, name="Old"), NEW], [ROW, NEW, dict(NEW, id="extra")],
                  [ROW, dict(NEW, mode=1)], [ROW, dict(NEW, colorDepth=10)],
                  [ROW, dict(NEW, name="Other")], [ROW, dict(NEW, waterMark={"enabled": True})]):
        with pytest.raises(gui.StudioError):
            save.saved([ROW], after, "Fast", SETTINGS)


@pytest.fixture
def form(monkeypatch):
    st = Mock()
    st.overlay.return_value = 10
    field = Mock()
    value = field.GetValuePattern.return_value
    value.Value = ""
    value.SetValue.side_effect = lambda text: setattr(value, "Value", text)
    image = Image.new("RGB", (360, 370), (242, 36, 67))
    popup = ((0, 0, 360, 370), field, (190, 332), (288, 332), image)
    monkeypatch.setattr(save, "_popup", lambda *_: popup)
    monkeypatch.setattr(save.ui, "identity", lambda _: (None, None, None, (1,)))
    monkeypatch.setattr(gui, "_export_dialogs", lambda _: [1, 2])
    monkeypatch.setattr(save.catalog, "read", lambda: [ROW])
    monkeypatch.setattr(save.time, "sleep", lambda _: None)
    return st, value, image


def fill(st, expected=None, settings=SETTINGS):
    return save._fill(st, 10, "Fast", 1, [ROW], expected, settings)


def test_preview_only_cancels_then_confirm_once(form):
    st, value, _ = form
    key = fill(st)
    st._send.assert_called_once_with(10, 190, 332)
    st._send.reset_mock()
    value.Value = ""
    assert fill(st, key) == key
    st._send.assert_called_once_with(10, 288, 332)


@pytest.mark.parametrize("problem", ["name", "summary", "settings", "catalog", "disabled"])
def test_mismatch_never_saves(form, monkeypatch, problem):
    st, value, image = form
    key = fill(st)
    value.Value = ""
    st._send.reset_mock()
    if problem == "summary":
        image.putpixel((42, 144), (11, 12, 13))
    if problem == "name":
        value.SetValue.side_effect = lambda _: None
    if problem == "catalog":
        monkeypatch.setattr(save.catalog, "read", lambda: [ROW, NEW])
    if problem == "disabled":
        image.putpixel((322, 330), (86, 45, 53))
    with pytest.raises(gui.StudioError):
        fill(st, key, dict(SETTINGS, ten_bit=problem == "settings"))
    st._send.assert_called_once_with(10, 190, 332)


def test_lost_response_never_retries_or_clicks_again(form):
    st, value, _ = form
    key = fill(st)
    value.Value = ""
    st._send.reset_mock()
    st._send.side_effect = gui.StudioError("lost")
    with pytest.raises(gui.StudioError, match="lost"):
        fill(st, key)
    st._send.assert_called_once_with(10, 288, 332)
