from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import gui, recycle_bin as rb


def test_preview_is_bound_to_draft_id_name_content_and_deletion_time(tmp_path):
    path = tmp_path / "draft.json"
    path.write_text("before")
    snapshot = path, {}
    token = rb.check_revision(snapshot, None, False, 8, "Trail")
    assert rb.check_revision(snapshot, token, True, 8, "Trail") == token
    for pid, name, stamp in [(8, "Trip", 0), (7, "Trail", 0), (8, "Trail", 1)]:
        with pytest.raises(ValueError):
            rb.check_revision(snapshot, token, True, pid, name, stamp)
    with pytest.raises(ValueError):
        rb.check_revision(snapshot, None, True, 8, "Trail")
    path.write_text("other")
    with pytest.raises(ValueError):
        rb.check_revision(snapshot, token, True, 8, "Trail")


def test_catalog_names_include_native_suffix(monkeypatch):
    monkeypatch.setattr(rb.draft, "_db_rows", lambda sql: [(1, "Tree", 3, 5), (2, "River", 0, 7)])
    assert rb.deleted() == {1: ("Tree (3)", 5), 2: ("River", 7)}


@pytest.mark.parametrize("names,prior", [
    ({}, {}), ({8: "Active"}, {8: ("Trail", 1)}), ({1: "Tra il"}, {8: ("Trail", 1)}),
    ({}, {8: ("Trail", 0)}), ({}, {8: ("Other", 1)}), ({}, {8: ("Trail", 1), 7: ("TRAIL", 2)})])
def test_restore_refuses_ambiguous_names_and_stale_ids(names, prior):
    with pytest.raises(ValueError):
        rb.restore_target(names, prior, 8, "Trail")


def test_restore_chooses_only_the_verified_first_row():
    lines = [("Recuperar", (312, 183, 366, 195)), ("Eliminardeformape", (312, 215, 420, 227))]
    args = (300, 170, 423, 238), (300, 170)
    assert rb.recover_point(lines, *args) == (339, 189)
    for wrong in [lines[:1], lines[::-1], [lines[0], lines[0]], [("Recuperar", lines[1][1]), lines[1]]]:
        with pytest.raises(gui.StudioError):
            rb.recover_point(wrong, *args)
    with pytest.raises(gui.StudioError):
        rb.recover_point(lines, args[0], (330, 170))


@pytest.mark.parametrize("days,valid", [("30días", True), ("5días", True), ("0días", False),
                                         ("31días", False), ("30", False)])
def test_card_requires_exact_name_and_unexpired_notice(days, valid):
    st = Mock()
    st.shot.return_value = SimpleNamespace(width=1800, height=960)
    title = ("Trail", (258, 251, 300, 266))
    st.ocr.side_effect = [[title], [title, ("41KB00:38", None), (days, None)]]
    if valid:
        assert rb.find_card(st, "Trail", 30) == ((300, 171), int(days[:-4]))
    else:
        with pytest.raises(gui.StudioError):
            rb.find_card(st, "Trail", 30)


def test_dialog_requires_exactly_one_draft_and_both_labeled_buttons(monkeypatch):
    st = Mock()
    image = Image.new("RGB", (2275, 1280))
    left, right = (1042, 695, 1130, 723), (1146, 695, 1234, 723)
    image.paste((104, 105, 109), left)
    image.paste((242, 36, 67), right)
    st.shot.return_value = image
    words = ("¿MoveraEliminadosrecientemente?Mover1borradoresaEliminados"
             "recientemente.Losborradoressepuedenrecuperarenunplazode30días")
    labels = {left: "Cancelar", right: "Eliminar", (1008, 550, 1268, 685): words}
    st.ocr.side_effect = lambda box, *a, **k: [(labels[box], box)]
    monkeypatch.setattr(rb, "dialog", lambda *_: ("state", 1138, 640))
    monkeypatch.setattr(rb.ui, "controls", lambda _: [
        ({"box": b, "role": "Button", "enabled": True}, SimpleNamespace(ClassName="IconTextButton_QML"))
        for b in (left, right)])
    assert rb.prompt(st, None) == ("state", [(1086, 709), (1190, 709)])
    for key, wrong in [(left, "Eliminar"), (right, "Cancelar"), ((1008, 550, 1268, 685), words.replace("1", "2"))]:
        old = labels[key]
        labels[key] = wrong
        with pytest.raises(gui.StudioError):
            rb.prompt(st, None)
        labels[key] = old
    image.paste((242, 36, 67), left)
    with pytest.raises(gui.StudioError):
        rb.prompt(st, None)
    st.click.assert_not_called()


def test_recycle_preview_only_cancels_and_rechecks_snapshot(monkeypatch, tmp_path):
    path = tmp_path / "draft.json"
    path.write_text("before")
    snapshot, names = (path, {}), {1: "Lake"}
    st = Mock()
    st.dialogs.return_value = []
    st.overlay.return_value = None
    checked = ("state", names, snapshot, (42, 42))
    monkeypatch.setattr(rb.home_card, "card", lambda *_: checked)
    menu = Mock(return_value={"recycle": (40, 50)})
    monkeypatch.setattr(rb.home_card, "show_menu", menu)
    monkeypatch.setattr(rb, "prompt", lambda *_: ("overlay", [(10, 10), (110, 10)]))
    monkeypatch.setattr(rb, "deleted", lambda: {})
    monkeypatch.setattr(rb.project_settings, "names", lambda: names)
    monkeypatch.setattr(rb.home, "ready", lambda _: "state")
    monkeypatch.setattr(rb.time, "sleep", lambda _: None)
    monkeypatch.setattr(rb.draft, "load_for_write", lambda _: snapshot)
    backup = Mock()
    monkeypatch.setattr(rb.draft, "backup", backup)
    with pytest.raises(ValueError):
        rb.recycle(st, 1, "Lake", "stale", True)
    menu.assert_not_called()
    report = rb.recycle(st, 1, "Lake")
    assert report["status"] == "preview"
    assert [c.args for c in st.click.call_args_list] == [(40, 50), (10, 10)]
    backup.assert_not_called()
    st.click.reset_mock()
    monkeypatch.setattr(rb.draft, "load_for_write", lambda _: (path, {"changed": True}))
    with pytest.raises(gui.StudioError):
        rb.recycle(st, 1, "Lake", report["expected_revision"], True)
    st.click.assert_called_once_with(40, 50)


def test_unreadable_restore_card_returns_home_without_guessing(monkeypatch, tmp_path):
    path = tmp_path / "draft.json"
    path.write_text("before")
    st = Mock()
    leave = Mock()
    monkeypatch.setattr(rb.home, "ready", lambda _: "state")
    monkeypatch.setattr(rb.project_settings, "names", lambda: {})
    monkeypatch.setattr(rb, "deleted", lambda: {8: ("Trail", 1)})
    monkeypatch.setattr(rb.draft, "load_for_write", lambda _: (path, {}))
    monkeypatch.setattr(rb, "enter", lambda *_: ({"retention_days": 30}, (264, 84)))
    monkeypatch.setattr(rb, "find_card", Mock(side_effect=gui.StudioError("unreadable")))
    monkeypatch.setattr(rb, "leave", leave)
    with pytest.raises(gui.StudioError, match="unreadable"):
        rb.restore(st, 8, "Trail")
    leave.assert_called_once_with(st, "state", {}, {8: ("Trail", 1)}, (264, 84))
    st.right_click.assert_not_called()
