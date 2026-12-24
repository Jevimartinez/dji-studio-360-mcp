from unittest.mock import Mock

import pytest

from dji360 import gui, home, home_card as card


def labels():
    return [(t, (310, 371+32*i, 368, 381+32*i)) for i, t in enumerate(
        ["Renombrar", "Copiarborrador", "Eliminar", "Directoriodeborradores"])]


def test_card_commands_require_all_four_rows_and_an_anchored_popup():
    rows = labels()
    area = (294, 358, 450, 490)
    point = area[:2]
    choices = card.rows(rows, area, point)
    assert list(choices) == ["rename", "duplicate", "recycle", "directory"]
    assert choices["directory"] == (339, 472)
    for wrong in [rows[:-1], rows[::-1], rows[:2]+[rows[-1]]*2,
                  rows[:3]+[("Directoriodeborradores", rows[2][1])]]:
        with pytest.raises(gui.StudioError):
            card.rows(wrong, area, point)
    with pytest.raises(gui.StudioError):
        card.rows(rows, area, (300, 358))


@pytest.mark.parametrize("kwargs", [
    {}, {"project_id": 1}, {"expected_name": "A"}, {"project_id": 1, "expected_name": "A", "name": "B"},
    {"project_id": 1, "expected_name": "A", "project_ids": [1]}])
def test_invalid_card_requests_never_open_a_menu(kwargs):
    st = Mock()
    for action in ("card_menu", "directory"):
        with pytest.raises(ValueError):
            home.home(st, action, **kwargs)
    st.right_click.assert_not_called()


def test_card_disallows_unrecognized_commands_and_stale_identity(monkeypatch):
    st = Mock()
    with pytest.raises(ValueError):
        card.inspect(st, 1, "A", "recycle")
    checked = ("state", {1: "A"}, "draft", (296, 358))
    monkeypatch.setattr(card, "card", lambda *_: (*checked[:2], "other draft", checked[-1]))
    with pytest.raises(gui.StudioError):
        card.show_menu(st, 1, checked)
    st.right_click.assert_not_called()
