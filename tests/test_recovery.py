from types import SimpleNamespace as Obj

import pytest

from dji360 import gui, recovery

BOXES = [(100, 120, 180, 150), (200, 120, 280, 150)]
MESSAGE = "El problema puede haberse producido durante la última edición. ¿Quiere restaurarlo?"


def words(message=MESSAGE, left="Cancelar", right="Restaurar"):
    return [(word, (90, 45, 122, 60)) for word in message.split()] + [(left, BOXES[0]), (right, BOXES[1])]


def test_identify_restore_from_visible_labels_even_when_uia_order_is_reversed():
    assert recovery.target(words(), BOXES[::-1]) == (240, 135)
    assert recovery.target(words("EI"+MESSAGE[2:]), BOXES) == (240, 135)


@pytest.mark.parametrize("data", [
    words(left="Restaurar", right="Cancelar"), words(right="Eliminar"), words("¿Quiere restaurarlo?"),
    words()+[("Restaurar", BOXES[1])], words()[:-1],
])
def test_unrecognized_home_prompts_are_untouched(data):
    with pytest.raises(gui.StudioError):
        recovery.target(data, BOXES)


def test_preview_is_read_only_and_recheck_rejects_changed_project(monkeypatch):
    state = (123, (0, 0, 800, 600), (240, 135), "Bench")
    monkeypatch.setattr(recovery, "prompt", lambda *_: state)
    calls = []
    monkeypatch.setattr(recovery.draft, "backup", calls.append)
    docs = iter([(1, {}), (2, {})])
    monkeypatch.setattr(recovery.draft, "load", lambda _: next(docs))
    assert recovery.recover(None, 3) == {"status": "pending", "project_id": 3, "name": "Bench"}
    with pytest.raises(ValueError):
        recovery.recover(None, 3, "restore", "other")
    assert not calls
    with pytest.raises(gui.StudioError):
        recovery.recover(None, 3, "restore", "Bench")
    assert calls == [3]


def test_only_postpone_can_be_invoked(monkeypatch):
    calls = []

    def button(key, label):
        return Obj(AutomationId=key, Name=label, ControlTypeName="ButtonControl", ProcessId=7,
                   IsEnabled=True, IsOffscreen=False, GetInvokePattern=lambda: Obj(Invoke=lambda: calls.append(key)))

    buttons = [button("100", "Omitir esta versión"), button("101", "Recordármelo más tarde"),
               button("102", "Instalar actualización")]
    message = Obj(ControlTypeName="TextControl", Name="DJI Studio 1.2 ya está disponible")
    dialog = Obj(Name="Actualización de software", ProcessId=7, NativeWindowHandle=123,
                 GetChildren=lambda: buttons+[message])
    monkeypatch.setattr(recovery.ui, "file_dialog", lambda _: None if calls else dialog)
    st = Obj(root=lambda: Obj(ProcessId=7))
    assert recovery.update_prompt(st)["status"] == "pending"
    assert not calls
    buttons[1].Name, buttons[2].Name = buttons[2].Name, buttons[1].Name
    with pytest.raises(gui.StudioError):
        recovery.update_prompt(st, True)
    assert not calls
    buttons[1].Name, buttons[2].Name = buttons[2].Name, buttons[1].Name
    assert recovery.update_prompt(st, True)["status"] == "postponed"
    assert calls == ["101"]


def test_unregistered_tab_is_not_reported_closed(monkeypatch):
    monkeypatch.setattr(recovery.draft, "open_project_ids", lambda: [])
    with pytest.raises(gui.StudioError, match="dji_recovery"):
        gui.close_project(Obj(dialogs=lambda: [], tabs=lambda: [1]), 3)


@pytest.mark.parametrize("actual", ["/projects/30", "/other/3", "/projects/3"])
def test_verify_whole_recovered_path(monkeypatch, actual):
    monkeypatch.setattr(recovery.draft, "open_project_ids", lambda: [])
    monkeypatch.setattr(recovery.draft, "project_dir", lambda pid: Obj(as_posix=lambda: "/projects/3"))
    monkeypatch.setattr(recovery.gui, "project_name", lambda pid: "Bench")
    monkeypatch.setattr(recovery.ui, "file_dialog", lambda _: None)
    tab = (160, 4, 340, 30)
    st = Obj(s=.4, tabs=lambda: [1], overlay=lambda: None, dialogs=lambda: [], by_id=lambda _: True,
             rel=lambda _: tab, shot=lambda: Obj(width=1500), rect=lambda: (),
             ocr=lambda box, *a, **k: [("Bench", ())] + ([] if box == tab else [(actual, ())]))
    if actual == "/projects/3":
        assert recovery.recovered_tab(st, 3) == ((), tab, "Bench")
    else:
        with pytest.raises(gui.StudioError):
            recovery.recovered_tab(st, 3)
