from pathlib import Path
from unittest.mock import Mock

import pytest

from dji360 import gui, storage


@pytest.mark.parametrize("kind", ["drafts", "downloads"])
@pytest.mark.parametrize("params", [dict(confirm=True), dict(folder="X", confirm=True),
                                     dict(expected_folder="X"), dict(folder="X", expected_folder="Y")])
def test_incomplete_confirmation_never_opens_preferences(kind, params):
    with pytest.raises(ValueError):
        storage.change(None, 1, kind, **params)


@pytest.mark.parametrize("name", ["Desktop", "Descargas2", "D:", r"\\server\share", "C:temp", ""])
def test_unresolved_address_is_never_used(name):
    with pytest.raises((ValueError, gui.StudioError)):
        storage.address("Dirección: "+name)


def test_known_folder_is_resolved_through_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(storage.shell, "SHGetKnownFolderPath", lambda *args: str(tmp_path))
    for value in ("Dirección: Descargas", "Address: Downloads", "Dirección: "+str(tmp_path)):
        assert storage.address(value) == tmp_path


def test_elided_labels_need_both_ends():
    path = Path("C:/Users/Pilot/Local/DJI Studio/project")
    assert storage.matches("C:/Users/Pilot/Local/DJIStudio/project", path)
    assert storage.matches("C:/Users...DJlStudio/project", path)
    assert storage.matches("C:/Users…DJIStudio/project", path)
    for label in ("C:/...project", "C:/Users...logs", "D:/Users...project", "C:/Users/Pilot", "..."):
        assert not storage.matches(label, path)


@pytest.fixture
def picker(tmp_path, monkeypatch):
    original = tmp_path / "Before"
    original.mkdir()
    new = tmp_path / "After"
    new.mkdir()
    d = Mock()
    d.state = (11, 22)
    d.st.overlay.return_value = None
    d.view.hwnd = 33
    w = Mock(Name="Seleccionar carpeta", ProcessId=22, NativeWindowHandle=44)
    cancel = Mock(Name="Cancelar")
    accept = Mock(Name="Seleccionar carpeta")
    w.ButtonControl.side_effect = lambda AutomationId: {"1": accept, "2": cancel}[AutomationId]
    bar = w.ToolBarControl.return_value
    bar.ClassName = "ToolbarWindow32"
    bar.Name = "Dirección: "+str(original)
    field = w.EditControl.return_value
    field.IsPassword = False
    value = field.GetValuePattern.return_value
    value.Value = ""
    value.SetValue.side_effect = lambda text: setattr(value, "Value", text)
    labels = {"drafts": str(original), "downloads": str(original)}
    monkeypatch.setattr(storage, "controls", lambda dialog: labels)
    monkeypatch.setattr(storage.gui._user32, "GetWindow", lambda hwnd, relation: 33)
    monkeypatch.setattr(storage.ui, "file_dialog", lambda st: w if w.visible else None)
    monkeypatch.setattr(storage.time, "sleep", lambda delay: None)
    w.visible = True
    for btn in (cancel, accept):
        btn.GetInvokePattern.return_value.Invoke.side_effect = lambda: setattr(w, "visible", False) or True
    return (d, "drafts", labels, Mock()), original, new, value, accept, cancel, w


@pytest.mark.parametrize("confirm", [False, True])
def test_preview_cancels_and_only_confirmation_submits(picker, confirm):
    args, original, new, value, accept, cancel, _ = picker
    assert storage.picker(*args, folder=new, expected=original if confirm else None, confirm=confirm) == original
    value.SetValue.assert_called_once_with(str(new)+"\\")
    args[0].view._send.assert_called_once_with(33, 403, 107, hover=.15)
    assert cancel.GetInvokePattern.return_value.Invoke.call_count == int(not confirm)
    assert accept.GetInvokePattern.return_value.Invoke.call_count == int(confirm)


@pytest.mark.parametrize("reason", ["stale", "field", "address", "disabled", "label"])
def test_recheck_before_accepting_folder(picker, reason):
    args, old, new, value, accept, cancel, window = picker
    if reason == "field":
        value.SetValue.side_effect = None
    if reason == "address":
        value.SetValue.side_effect = lambda text: setattr(window.ToolBarControl.return_value, "Name", "Address: "+str(new))
    if reason == "disabled":
        accept.IsEnabled = False
    if reason == "label":
        args[2]["drafts"] = str(new)
    with pytest.raises(gui.StudioError):
        storage.picker(*args, folder=new, expected=new if reason == "stale" else old, confirm=True)
    accept.GetInvokePattern.return_value.Invoke.assert_not_called()
    cancel.GetInvokePattern.return_value.Invoke.assert_called_once()


def test_picker_must_be_owned_by_global_settings(picker):
    args, old, new, value, accept, cancel, window = picker
    window.ProcessId = 99
    with pytest.raises(gui.StudioError):
        storage.picker(*args, folder=new, expected=old, confirm=True)
    value.SetValue.assert_not_called()
    accept.GetInvokePattern.return_value.Invoke.assert_not_called()


@pytest.fixture
def editor(monkeypatch, tmp_path):
    st = Mock()
    p = Mock(scale=1)
    p.running.return_value = False
    p.frame.return_value = 30
    p.state = (11, 22)
    monkeypatch.setattr(storage, "Player", lambda *args: p)
    monkeypatch.setattr(storage.draft, "load", lambda pid: ("file", {"draft": 1}))
    monkeypatch.setattr(storage.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(storage.preferences, "check_idle", Mock())
    monkeypatch.setattr(storage.preferences, "Preferences", lambda *_: st.dialog)
    monkeypatch.setattr(storage.ui, "open_settings", Mock())
    monkeypatch.setattr(storage.ui, "file_dialog", Mock(return_value=None))
    st.dialog.view.dialogs.return_value = []
    st.dialog.view.overlay.return_value = None
    st.old, st.new = tmp_path / "Before", tmp_path / "After"
    st.old.mkdir()
    st.new.mkdir()
    st.catalog.return_value = [(1, str(st.old))]
    monkeypatch.setattr(storage.draft, "_db_rows", st.catalog)
    st.labels.side_effect = [{"drafts": str(st.old), "downloads": "Downloads"},
                             {"drafts": str(st.new), "downloads": "Downloads"}]
    monkeypatch.setattr(storage, "controls", st.labels)
    st.pick.side_effect = [st.old, st.new]
    monkeypatch.setattr(storage, "picker", st.pick)
    return st


def test_confirmed_change_reopens_picker_for_readback(editor):
    result = storage.change(editor, 1, "drafts", str(editor.new), str(editor.old), True)
    assert result["status"] == "verified" and result["configured_folder"] == str(editor.new)
    assert editor.pick.call_count == 2
    assert editor.pick.call_args.kwargs == {"expected": editor.new}
    assert editor.dialog.close.call_count == 2


@pytest.mark.parametrize("reason", ["catalog", "other", "preview"])
def test_unexpected_changes_cannot_report_success(editor, reason):
    if reason == "catalog":
        editor.catalog.side_effect = [[(1, "old")], [(1, "old")], [(1, "new")]]
    if reason == "other":
        editor.labels.side_effect = [{"drafts": "old", "downloads": "Downloads"},
                                     {"drafts": "new", "downloads": "unexpected"}]
    with pytest.raises(gui.StudioError):
        if reason == "preview":
            storage.change(editor, 1, "drafts", str(editor.new))
        else:
            storage.change(editor, 1, "drafts", str(editor.new), str(editor.old), True)
    editor.dialog.close.assert_called_once()


def test_wait_for_picker_to_finish_loading_previous_address(picker):
    from unittest.mock import PropertyMock
    from itertools import chain, repeat

    args, old, new, value, accept, cancel, window = picker
    names = chain(["Address: "+str(new)]*2, repeat("Address: "+str(old)))
    type(window.ToolBarControl.return_value).Name = PropertyMock(side_effect=names)
    assert storage.picker(*args, expected=old, folder=new) == old
    accept.GetInvokePattern.return_value.Invoke.assert_not_called()
    cancel.GetInvokePattern.return_value.Invoke.assert_called_once()


def test_never_stage_a_path_when_the_picker_and_label_disagree(picker):
    args, old, new, value, accept, cancel, window = picker
    window.ToolBarControl.return_value.Name = "Address: "+str(new)
    with pytest.raises(gui.StudioError, match="disagree"):
        storage.picker(*args, folder=new, expected=old, confirm=True)
    value.SetValue.assert_not_called()
    accept.GetInvokePattern.return_value.Invoke.assert_not_called()
    cancel.GetInvokePattern.return_value.Invoke.assert_called_once()
