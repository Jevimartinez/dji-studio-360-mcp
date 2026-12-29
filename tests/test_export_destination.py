from unittest.mock import Mock

import pytest

from dji360 import export_destination as dest, gui


def test_only_existing_local_directories(tmp_path, monkeypatch):
    folder = tmp_path / "Vídeo 360"
    folder.mkdir()
    assert dest.local_folder(str(folder)) == folder
    file = folder / "test.mp4"
    file.touch()
    for path in [tmp_path / "missing", folder / "..", file, "relative", r"\\server\share", "C:relative"]:
        with pytest.raises(ValueError):
            dest.local_folder(path)
    monkeypatch.setattr(dest.win32file, "GetDriveType", lambda _: 4)
    with pytest.raises(ValueError, match="local drive"):
        dest.local_folder(folder)


@pytest.fixture
def player(tmp_path, monkeypatch):
    player = Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 10
    monkeypatch.setattr(dest, "Player", lambda *_: player)
    monkeypatch.setattr(dest.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(dest.draft, "summarize", lambda _: {})
    folders = [tmp_path / name for name in ("Regular", "Panorama")]
    for item in folders:
        item.mkdir()
    monkeypatch.setattr(dest, "preferences", lambda: tuple(folders))
    monkeypatch.setattr(dest, "choose", Mock())
    return folders


@pytest.mark.parametrize("pano", [False, True])
def test_read_preview_confirm_and_no_op_preserve_the_other_kind(tmp_path, player, pano):
    current = player[int(pano)]
    other = player[int(not pano)]
    assert dest.change(None, 1, pano)["configured_folder"] == str(current)
    plan = dest.change(None, 1, pano, str(tmp_path))
    assert plan["status"] == "preview" and plan["expected_folder"] == str(current)
    assert plan["persistent"] and plan["folder"] == str(tmp_path)
    for expected in [None, str(other)]:
        with pytest.raises((gui.StudioError, ValueError)):
            dest.change(None, 1, pano, str(tmp_path), expected, True)
    dest.choose.assert_not_called()
    assert plan["requires_export"] is pano
    if pano:
        assert plan["apply_with"] == "dji_export"
        with pytest.raises(ValueError, match="requires dji_export"):
            dest.change(None, 1, pano, str(tmp_path), str(current), True)
        dest.choose.assert_not_called()
        return
    dest.choose.side_effect = lambda *a: player.__setitem__(int(pano), tmp_path)
    done = dest.change(None, 1, pano, str(tmp_path), str(current), True)
    assert done["previous_folder"] == str(current) and done["configured_folder"] == str(tmp_path)
    assert done["status"] == "verified" and player[int(not pano)] == other
    assert dest.change(None, 1, pano, str(tmp_path))["status"] == "unchanged"
    dest.choose.assert_called_once()


def test_refuse_when_both_preferences_change(tmp_path, player):
    dest.choose.side_effect = lambda *a: player.__setitem__(slice(None), [tmp_path, tmp_path])
    with pytest.raises(gui.StudioError, match="both destinations"):
        dest.change(None, 1, False, str(tmp_path), str(player[0]), True)
    dest.choose.assert_called_once()


def test_folder_mismatch_stops_before_opening_the_export_dialog(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "export_folder", lambda **_: tmp_path / "elsewhere")
    monkeypatch.setattr(gui, "_wait_export_ready", Mock())
    with pytest.raises(gui.StudioError, match="folder changed"):
        gui.start_export(None, 1, None, False, None, None, None, expected_folder=str(tmp_path))
    gui._wait_export_ready.assert_not_called()


def test_match_the_exact_folder_and_extension(tmp_path):
    output = tmp_path / "Example.mp4"
    assert dest.job_matches({"output": str(output)}, tmp_path, "Example", {})
    for path in [output.with_suffix(".avi"), tmp_path.parent / output.name, tmp_path / "Example (2).mp4"]:
        assert not dest.job_matches({"output": str(path)}, tmp_path, "Example", {})
    selected = {"clips": [{}, {}]}
    batch = {"output_folder": str(tmp_path / "Example"), "fragment_count": 2}
    assert dest.job_matches(batch, tmp_path, "Example", selected)
    assert not dest.job_matches(batch, tmp_path.parent, "Example", selected)
    assert not dest.job_matches(batch, tmp_path, "Example", {"clip_id": "first"})
    assert not dest.job_matches(batch, tmp_path, "Example", {})


def test_wrong_label_or_kind_cannot_open_another_control(monkeypatch):
    st = Mock(s=.4)
    st.rel.side_effect = lambda item: (100, 50, 345, 80) if item == "edit" else (10, 5, 400, 500)
    monkeypatch.setattr(gui, "_export_surface", lambda _: None)
    monkeypatch.setattr(gui, "_form", lambda _: ("pane", {"EditControl": "edit"}))
    monkeypatch.setattr(dest.export_controls, "switches", lambda _: ([], [1, 0]))
    st.ocr.return_value = [("Cambiar", (290, 98, 342, 110))]
    assert dest.button(st, False) == (316, 104)
    with pytest.raises(gui.StudioError):
        dest.button(st, True)
    st.ocr.return_value = [("Export", (290, 98, 342, 110))]
    with pytest.raises(gui.StudioError):
        dest.button(st, False)


@pytest.mark.parametrize("pano,expected", [(True, "temporary"), (True, "direct"), (False, "direct")])
def test_picker_verifies_native_preference_write(tmp_path, player, monkeypatch, pano, expected):
    before = tuple(player)
    monkeypatch.setattr(dest.ui, "identity", lambda _: (0, 0, 0, (1,)))
    monkeypatch.setattr(dest, "button", lambda *_: (50, 20))
    monkeypatch.setattr(dest.export_controls, "switches", lambda _: ([], [int(not pano), int(pano)]))
    index = 0 if expected == "temporary" else int(pano)
    picker = Mock(side_effect=lambda *a: player.__setitem__(index, tmp_path))
    monkeypatch.setattr(dest.ui, "choose_folder", picker)
    assert dest.pick(None, 1, pano, tmp_path, before, {}) == tuple(player)
    assert player[index] == tmp_path
    with pytest.raises(gui.StudioError):
        dest.pick(None, 1, pano, tmp_path, before, {})
    picker.assert_called_once()


def test_picker_rejects_an_unrelated_preference_change(tmp_path, player, monkeypatch):
    before = tuple(player)
    monkeypatch.setattr(dest.ui, "identity", lambda _: (0, 0, 0, (1,)))
    monkeypatch.setattr(dest, "button", lambda *_: (50, 20))
    monkeypatch.setattr(dest.time, "sleep", lambda _: None)
    picker = Mock(side_effect=lambda *a: player.__setitem__(slice(None), [tmp_path, tmp_path]))
    monkeypatch.setattr(dest.ui, "choose_folder", picker)
    with pytest.raises(gui.StudioError, match="Unconfirmed"):
        dest.pick(None, 1, True, tmp_path, before, {})
    picker.assert_called_once()


@pytest.fixture
def form(tmp_path, monkeypatch):
    folders = [tmp_path / "regular", tmp_path / "pano"]
    for folder in folders:
        folder.mkdir()
    events = []
    st = Mock()
    st.rel.return_value = (10, 10, 40, 40)
    monkeypatch.setattr(gui, "export_folder", lambda *, panorama=False: folders[int(panorama)])
    monkeypatch.setattr(gui, "_wait_export_ready", Mock())
    monkeypatch.setattr(gui, "open_project", Mock())
    monkeypatch.setattr(dest.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(dest.draft, "summarize", lambda _: {})
    monkeypatch.setattr(dest.draft, "open_project_ids", lambda: [1])
    monkeypatch.setattr(dest.ui, "file_dialog", lambda _: None)
    for name in ("_activate_export", "set_kind", "_dismiss_queue", "check_export_type", "set_name"):
        monkeypatch.setattr(gui, name, Mock())
    for name in ("method", "set_format", "check_format", "_scroll"):
        monkeypatch.setattr(dest.export_controls, name, Mock())
    monkeypatch.setattr(dest.export_controls, "advanced", lambda *_: {})
    monkeypatch.setattr(dest.export_controls, "open_scope", lambda *_: events.append("open") or {})
    monkeypatch.setattr(gui, "_row_value", lambda *_: "value")
    monkeypatch.setattr(gui, "cancel_export_dialog", lambda _: events.append("cancel"))
    monkeypatch.setattr(gui.time, "sleep", lambda _: None)
    pane, edit = Mock(), Mock()
    edit.GetValuePattern.return_value.Value = "test"
    checks = []
    for label in ("video", "Panoramic video"):
        item = Mock(Name=label, ControlTypeName="CheckBoxControl")
        item.GetTogglePattern.return_value.ToggleState = int(label == "video")
        checks.append(item)
    pane.GetChildren.return_value = checks
    monkeypatch.setattr(gui, "_form", lambda _: (pane, {"EditControl": edit}))
    monkeypatch.setattr(gui, "export_jobs", lambda _: [] if "send" not in events else [
        {"job": 5, "output": str(tmp_path.parent / "test.mp4")}, {"job": 6, "output": str(tmp_path / "test.mp4")}])
    monkeypatch.setattr(gui, "_submit_export", lambda _: events.append("send"))
    return st, folders, events


def test_regular_preference_saved_before_reopening_form(form, monkeypatch, tmp_path):
    st, folders, events = form

    def choose(*_):
        events.append("choose")
        folders[0] = tmp_path

    monkeypatch.setattr(dest, "change", choose)
    job = gui.start_export(st, 1, "test", False, None, None, None, output_folder=str(tmp_path))
    assert events == ["choose", "open", "send"]
    assert job["job"] == 6 and job["folder_change"]["preferences_verified"]


def test_pano_form_change_happens_before_submit_and_restores_regular(form, tmp_path, monkeypatch):
    st, folders, events = form
    regular, pano = folders

    def pick(*_):
        events.append("pick")
        folders[0] = tmp_path
        return tuple(folders)

    def send(_):
        events.append("send")
        folders[:] = [regular, tmp_path]

    monkeypatch.setattr(dest, "pick", pick)
    monkeypatch.setattr(gui, "_submit_export", send)
    job = gui.start_export(st, 1, "test", True, None, None, None, output_folder=str(tmp_path))
    assert events == ["open", "pick", "send"]
    assert job["job"] == 6 and job["folder_change"]["preferences_verified"]
    assert job["folder_change"]["previous"] == str(pano)


def test_refuse_a_different_folder_between_setup_and_submit(form, tmp_path, monkeypatch):
    st, folders, events = form
    monkeypatch.setattr(gui, "set_name", lambda *_: folders.__setitem__(0, tmp_path))
    with pytest.raises(gui.StudioError, match="destination changed"):
        gui.start_export(st, 1, "test", False, None, None, None)
    assert events == ["open", "cancel"]


@pytest.mark.parametrize("reason", ["ignored", "later_dialog", "changed_point", "unconfirmed"])
def test_change_button_retry_is_scoped_to_an_unopened_picker(tmp_path, player, monkeypatch, reason):
    before = tuple(player)
    monkeypatch.setattr(dest.ui, "identity", lambda _: (0, 0, 0, (1,)))
    monkeypatch.setattr(dest.ui, "file_dialog", lambda _: reason == "later_dialog")
    monkeypatch.setattr(gui, "_activate_export", Mock())
    points = [(50, 20)] * 2 + [(51 if reason == "changed_point" else 50, 20)]
    monkeypatch.setattr(dest, "button", Mock(side_effect=points))
    monkeypatch.setattr(dest.export_controls, "switches", lambda _: ([], [1, 0]))

    def open_dialog(*_):
        if picker.call_count == 1:
            if reason == "unconfirmed":
                raise gui.StudioError("confirmation missing")
            raise dest.ui.FolderPickerNotOpened("no window")
        player[0] = tmp_path

    picker = Mock(side_effect=open_dialog)
    monkeypatch.setattr(dest.ui, "choose_folder", picker)
    if reason == "ignored":
        assert dest.pick(None, 1, False, tmp_path, before, {}) == (tmp_path, before[1])
        assert picker.call_count == 2
    else:
        with pytest.raises(gui.StudioError):
            dest.pick(None, 1, False, tmp_path, before, {})
        picker.assert_called_once()


def test_changed_frame_reports_already_applied_destination(tmp_path, player):
    dest.Player().frame.side_effect = [10, 11]
    dest.choose.side_effect = lambda *a: player.__setitem__(0, tmp_path)
    with pytest.raises(gui.StudioError, match="saved the folder"):
        dest.change(None, 1, False, str(tmp_path), str(player[0]), True)
    dest.choose.assert_called_once()


@pytest.mark.parametrize("fail", [False, True])
def test_export_watermark_backed_up_before_submission(form, monkeypatch, tmp_path, fail):
    from dji360 import export_mark

    st, folders, events = form
    folders[0] = tmp_path
    controls = dest.export_controls
    monkeypatch.setattr(controls, "configure", Mock())
    choices = {"watermark_design": "dji", "watermark_position": "top_right"}
    monkeypatch.setattr(controls, "advanced", lambda *_: choices)
    monkeypatch.setattr(controls, "read_choices", lambda *_: choices)
    monkeypatch.setattr(controls, "read", lambda *args, **kw: {
        "name": "test", "panorama": False, "ten_bit": False, "watermark": True,
        "noise_reduction": True, "resolution": "value", "frame rate": "value", "bitrate": "value",
    })

    def protect(pid, settings):
        assert pid == 1 and settings["watermark_design"] == "dji"
        events.append("copy")
        if fail:
            raise OSError("Backup failed")
        return {}, "copy"

    def report(pid, settings, protection):
        assert protection == ({}, "copy") and settings["watermark_position"] == "top_right"
        events.append("report")
        return {"status": "unconfirmed", "backup": "copy"}

    monkeypatch.setattr(export_mark, "protect", protect)
    monkeypatch.setattr(export_mark, "report", report)
    if fail:
        with pytest.raises(OSError, match="Backup failed"):
            gui.start_export(st, 1, "test", False, None, None, None, watermark=True, **choices)
        assert events == ["open", "copy", "cancel"]
    else:
        job = gui.start_export(st, 1, "test", False, None, None, None, watermark=True, **choices)
        assert events == ["open", "copy", "send", "report"]
        assert job["job"] == 6 and job["project_watermark"]["status"] == "unconfirmed"
