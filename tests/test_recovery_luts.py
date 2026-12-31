from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from dji360 import draft, gui, recovery_luts as lut, recovery_tables as tables


CUBE = b"LUT_3D_SIZE 2\n" + b"0.1 0 1\n"*8
GRID = b"# neutral test\n0 1023\n" + b"0 255 4095\n"*8


def installed(tmp_path, monkeypatch, name="Sky.cube"):
    monkeypatch.setattr(draft, "DJI_ROOT", tmp_path)
    root = tables.root()
    folder = root / name
    folder.mkdir(parents=True)
    (root / "_order.json").write_text(json.dumps([name]))
    file = "filter"+folder.suffix
    (folder / file).write_bytes(CUBE if name.endswith(".cube") else GRID)
    (folder / "config.json").write_text(json.dumps({"filter": {
        "slug": "LOG_CUSTOM/"+name, "service": "mika.style_json", "input": "filter.json"}}))
    (folder / "filter.json").write_text(json.dumps({"filter": [{"service": "mika.lut2", "input": file}]}))
    return folder


@pytest.mark.parametrize("name", ["../test.cube", "D:/a.cube", "a\\b.3dl", "NUL.cube", "com1.cube", ".cube",
                                  "a.cube:table", "name\x00.cube", "a.png", "x\n.3dl", ".x.cube", 123, ""])
def test_untrusted_catalog_names_never_become_paths(name):
    with pytest.raises(ValueError):
        tables.content(name)


@pytest.mark.parametrize("name,data", [("Sky.cube", CUBE), ("Peak.3dl", GRID)])
def test_separate_library_and_manifest_links(tmp_path, monkeypatch, name, data):
    folder = installed(tmp_path, monkeypatch, name)
    assert tables.catalog() == (name,)
    assert tables.content(name) == data
    assert tables.describe(name, data)["size"] == 2
    assert tables.import_status(name, data, (name,)) == "already listed"
    with pytest.raises(ValueError):
        tables.import_status(name, data+b"\n", (name,))
    assert tables.import_status("New.cube", CUBE, (name,)) == "preview"
    (folder / "filter.json").write_text(json.dumps({"filter": [{"service": "mika.lut2", "input": "../file"}]}))
    with pytest.raises(gui.StudioError):
        tables.content(name)


@pytest.mark.parametrize("entries", [["Sky.cube", "sky.CUBE"], [None], ["../a.cube"], {}, "Sky.cube"])
def test_catalog_is_ordered_unique_and_local(tmp_path, monkeypatch, entries):
    folder = installed(tmp_path, monkeypatch)
    (folder.parent / "_order.json").write_text(json.dumps(entries))
    with pytest.raises((gui.StudioError, ValueError)):
        tables.catalog()


@pytest.mark.parametrize("data", [b"", b"0 1", GRID[:-5], GRID+b"0 0 0\n", GRID.replace(b"0 1023", b"0 0"),
                                  GRID.replace(b"255", b"65536"), GRID.replace(b"255", b"-1"),
                                  GRID.replace(b"255", b"0.5"), b"0 1\0\n", b"a"*1025])
def test_bad_integer_grids(data):
    with pytest.raises(ValueError):
        tables.grid_size(data)


def test_log_caption_needs_unique_visible_match():
    names = ("LogTest.cube", "GridTest.3dl")
    assert lut.caption("LogTest.cu...", names) == names[0]
    assert lut.caption("GridTest.3dl", names) == names[1]
    assert lut.caption("LogTest…", (*names, "LogTest2.cube")) is None
    assert lut.caption("L...", names) is None
    assert lut.caption("Sky", names) is None
    assert lut.caption("Cool.cube", ("Cool.cube", "C001.cube")) is None


def test_recovery_filter_identity_distinguishes_tables_without_paths():
    nodes = [
        {"id": "p", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "type": 1, "clips": [{"id": "c", "e": 1000000}]},
        {"id": "c", "__type__": "PanoramaVideo", "metadata_id": "m",
         "filters": [{"k": "LutRecoveryFilter", "v": "f"}]},
        {"id": "m", "__type__": "Metadata", "entries": {"clip.colorRestoreManual": True}},
        {"id": "f", "__type__": "LutRecoveryFilter", "parent_id": "c", "resource_asset": "l",
         "factor": 1.0, "recovery_type": 3},
        {"id": "l", "__type__": "Asset", "type": 17, "scheme": 3,
         "locator": "LOG_CUSTOM/Sky.cube", "ref_nodes": ["f"]},
    ]
    doc = {"data": {"nodes": nodes}}
    old = draft.summarize(doc)
    assert "Sky.cube" not in repr(old)
    nodes[-1]["locator"] = "LOG_CUSTOM/Peak.3dl"
    new = draft.summarize(doc)
    code = tables.describe("Peak.3dl", GRID)["custom_id"]
    assert old != new and lut.verified(old, new, 0, code)
    assert not lut.verified(old, new, 0, tables.describe("Sky.cube", CUBE)["custom_id"])
    changed = deepcopy(new)
    changed["tracks"][0]["clips"][0]["basic"]["contrast"] = 1
    assert not lut.verified(old, changed, 0, code)
    for index, key, wrong in [(-1, "scheme", 5), (-1, "ref_nodes", []), (-2, "recovery_type", 1),
                              (-1, "locator", "LOG_CUSTOM/../Peak.3dl"), (-1, "locator", "C:/private/Peak.3dl")]:
        bad = deepcopy(doc)
        bad["data"]["nodes"][index][key] = wrong
        assert not lut.verified(old, draft.summarize(bad), 0, code)


@pytest.mark.parametrize("action,params", [
    ("list", {"name": "Sky.cube"}), ("list", {"confirm": True}), ("import", {"clip_id": "c"}),
    ("apply", {"file": "a", "clip_id": "c"}), ("apply", {"name": "Sky.cube"}),
    ("apply", {"name": "Sky.cube", "route": "menu", "clip_id": "c"}),
    ("import", {"file": "a", "route": "unknown", "clip_id": "c"}), ("rename", {}),
])
def test_invalid_requests_precede_editor_access(action, params):
    with pytest.raises(ValueError):
        lut.change(None, 1, action, **params)


@pytest.mark.parametrize("role", ["ButtonControl", "SplitButtonControl"])
def test_picker_requires_the_right_studio_control_and_lut_extension_list(role):
    st = SimpleNamespace(root=lambda: SimpleNamespace(ProcessId=21))
    edit = SimpleNamespace(Exists=lambda _: True, IsEnabled=True, IsPassword=False, GetValuePattern=lambda: "field")
    button = SimpleNamespace(ControlTypeName=role, AutomationId="1", IsEnabled=True, Name="Abrir")
    pattern = SimpleNamespace(Value="LUT files (*.cube *.3dl)")
    types = SimpleNamespace(ControlTypeName="ComboBoxControl", AutomationId="1136", GetValuePattern=lambda: pattern)
    children = [button, types]
    dlg = SimpleNamespace(ProcessId=21, Name="Abrir", Exists=lambda _: True, GetChildren=lambda: children,
                          EditControl=lambda **kwargs: edit)
    assert lut.picker_controls(st, dlg) == ("field", button)
    for obj, key, value in [(dlg, "ProcessId", 45), (dlg, "Name", "Guardar"), (edit, "IsPassword", True),
                            (button, "IsEnabled", False), (pattern, "Value", "All files (*.*)")]:
        old = getattr(obj, key)
        setattr(obj, key, value)
        with pytest.raises(gui.StudioError):
            lut.picker_controls(st, dlg)
        setattr(obj, key, old)
    children.append(button)
    with pytest.raises(gui.StudioError):
        lut.picker_controls(st, dlg)


def test_custom_recovery_enable_needs_catalog_mode_and_matching_resource(tmp_path, monkeypatch):
    folder = installed(tmp_path, monkeypatch)
    saved = {"manual": True, "profile": None, "custom_id": draft.recovery_id("LOG_CUSTOM/Sky.cube")}
    assert tables.active(saved, "skycube")
    assert not tables.active(saved, "dlogm")
    assert not tables.active(dict(saved, manual=False), "skycube")
    assert not tables.active(dict(saved, custom_id="stale"), "skycube")
    assert not tables.matches_mode("Sunset.cube", ("Sunset.cube", "Sunset2.cube"), "sunset")
    (folder / "filter.cube").write_bytes(b"malformed")
    with pytest.raises(ValueError):
        tables.active(saved, "skycube")


@pytest.mark.parametrize("confirm,used,checked,changed", [
    (False, 1, 2, False), (False, 0, 2, False), (True, 1, 2, False),
    (True, 0, 0, False), (True, 0, 2, True),
])
def test_delete_guard_precedes_backup_and_menu(monkeypatch, confirm, used, checked, changed):
    from unittest.mock import Mock

    monkeypatch.setattr(lut.ui, "editor", Mock())
    monkeypatch.setattr(tables, "catalog", lambda: ("Sky.cube",))
    monkeypatch.setattr(tables, "content", lambda _: CUBE)
    monkeypatch.setattr(tables, "references", lambda _: (used, checked))
    monkeypatch.setattr(lut, "Panel", Mock())
    monkeypatch.setattr(lut.luts, "backup_table", Mock())
    if not confirm:
        result = lut.change(None, 1, "delete", "clip", name="Sky.cube")
        assert result["status"] == "preview"
        assert result["referencing_projects"] == used and result["checked_projects"] == checked
        assert result["sha256"] == tables.describe("Sky.cube", CUBE)["sha256"]
    else:
        expected = "0"*64 if changed else tables.describe("Sky.cube", CUBE)["sha256"]
        with pytest.raises(gui.StudioError):
            lut.change(None, 1, "delete", "clip", name="Sky.cube", confirm=True, expected_sha256=expected)
    lut.Panel.return_value.delete.assert_not_called()
    lut.luts.backup_table.assert_not_called()


@pytest.mark.parametrize("digest", ["wrong", "", None, 42, "a"*65])
def test_delete_needs_preview_digest(digest):
    with pytest.raises(ValueError):
        lut.change(None, 1, "delete", "clip", name="Sky.cube", confirm=True, expected_sha256=digest)


def test_delete_checks_unicode_names_and_unexpected_files(tmp_path, monkeypatch):
    folder = installed(tmp_path, monkeypatch, "Día.cube")
    monkeypatch.setattr(draft, "_db_rows", lambda sql, params: [(None,)])
    project = SimpleNamespace(id=1, path=str(draft.project_dir(1)), format="nova")
    monkeypatch.setattr(draft, "list_projects", lambda: [project])
    doc = {"data": {"nodes": [{"locator": "LOG_CUSTOM/DÍA.cube"}]}}
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    assert tables.references("Día.cube") == (1, 1)
    (folder / "notes.txt").write_text("More than a LUT")
    with pytest.raises(gui.StudioError, match="Unexpected recovery LUT files"):
        tables.references("Día.cube")


def test_grid_backup_preserves_extension(tmp_path, monkeypatch):
    monkeypatch.setattr(draft, "BACKUPS", tmp_path)
    backup = lut.luts.backup_table(GRID, ".3dl")
    assert backup.is_relative_to(tmp_path) and backup.suffix == ".3dl" and backup.read_bytes() == GRID
    with pytest.raises(ValueError):
        lut.luts.backup_table(GRID, "/../file")


@pytest.mark.parametrize("event", ["new_reference", "new_filename", "different_row", "stale_backup"])
def test_delete_rechecks_after_opening_menu(tmp_path, monkeypatch, event):
    from contextlib import nullcontext
    from unittest.mock import Mock

    installed(tmp_path, monkeypatch)
    panel = object.__new__(lut.Panel)
    clicks = []
    position = (174, 87)
    backup = tmp_path / "copy.cube"
    backup.write_bytes(CUBE)

    def send(hwnd, x, y, **kwargs):
        clicks.append((x, y))
        if event == "stale_backup":
            backup.write_bytes(b"changed")

    def ocr(area, zoom):
        if not clicks:
            return []
        return [("Delete", (190, 110, 224, 124))]

    panel.st = SimpleNamespace(hwnd=77, _send=send, ocr=ocr)
    panel.names = ("Sky.cube",)
    panel.area = (0, 0, 256, 276)
    panel.guard = Mock()
    panel.menu = Mock()
    panel.custom = nullcontext
    panel.locate = lambda _: position
    monkeypatch.setattr(lut.time, "sleep", lambda _: None)
    monkeypatch.setattr(tables, "references", lambda _: (int(event == "new_reference"), 1))
    monkeypatch.setattr(lut, "row_point", lambda *args: (
        (174, 119) if clicks and event == "different_row" else
        None if clicks and event == "new_filename" else position))
    with pytest.raises(gui.StudioError):
        panel.delete("Sky.cube", CUBE, 1, backup)
    assert clicks == [(227, 87)]


@pytest.mark.parametrize("event", ["immediate", "late", "unrelated", "picker", "same_menu_changed_clip"])
def test_finish_import_waits_for_a_stable_editor_and_only_closes_its_own_popup(monkeypatch, event):
    from unittest.mock import Mock, call

    panel = object.__new__(lut.Panel)
    state = (21, 22, None, (1,), (0, 0, 1706, 960), ())
    panel.player = SimpleNamespace(state=state)
    panel.st = Mock()
    panel.popup = (*state[:-1], ((1430, 191, 1686, 467),))
    panel.names = ("Previous.3dl",)
    panel.guard = Mock()
    panel.close = Mock()
    states = [state] * 12
    if event == "late":
        states[2] = panel.popup
    if event == "unrelated":
        states[1] = (*state[:-1], ((1410, 191, 1686, 467),))
    if event == "same_menu_changed_clip":
        states[0] = panel.popup
        panel.guard.side_effect = gui.StudioError("Selection changed")
    monkeypatch.setattr(lut.ui, "identity", Mock(side_effect=states))
    monkeypatch.setattr(lut.ui, "file_dialog", lambda _: event == "picker")
    monkeypatch.setattr(lut.time, "sleep", lambda _: None)
    if event in ("immediate", "late"):
        panel.finish_import("Sky.cube")
        expected = ("Previous.3dl", "Sky.cube")
        if event == "late":
            panel.close.assert_called_once_with()
            assert panel.guard.call_args_list == [call(True, names=expected), call(names=expected)]
            assert lut.ui.identity.call_count == 7
        else:
            panel.close.assert_not_called()
            panel.guard.assert_called_once_with(names=expected)
    else:
        with pytest.raises(gui.StudioError):
            panel.finish_import("Sky.cube")
        panel.close.assert_not_called()


@pytest.mark.parametrize("offset,accepted", [((3, -1), True), ((4, 0), False), ((0, 2), False), ((0, 32), False)])
def test_delete_rechecks_the_named_row_after_menu_contrast_changes(tmp_path, monkeypatch, offset, accepted):
    from contextlib import nullcontext
    from unittest.mock import Mock

    installed(tmp_path, monkeypatch)
    panel = object.__new__(lut.Panel)
    backup = tmp_path / "neutral.cube"
    backup.write_bytes(CUBE)
    clicks = []
    panel.st = SimpleNamespace(hwnd=77, _send=lambda hwnd, x, y, **kw: clicks.append((x, y)),
                               ocr=lambda *args: [("Delete", (190, 110, 224, 124))] if clicks else [])
    panel.names = ("Sky.cube",)
    panel.area = (0, 0, 256, 276)
    panel.guard = Mock()
    panel.menu = Mock()
    panel.custom = nullcontext
    panel.locate = lambda _: (178, 87)
    monkeypatch.setattr(lut.time, "sleep", lambda _: None)
    monkeypatch.setattr(tables, "references", lambda _: (0, 1))
    monkeypatch.setattr(lut, "row_point", lambda *args: (
        (178+offset[0], 87+offset[1]) if clicks else (178, 87)))
    # The mock never deletes a file, so a valid click must still fail post-verification.
    with pytest.raises(gui.StudioError, match="Unconfirmed" if accepted else "Studio changed"):
        panel.delete("Sky.cube", CUBE, 1, backup)
    assert clicks == ([(227, 87), (207, 117)] if accepted else [(227, 87)])
