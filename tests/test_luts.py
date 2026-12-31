import json
from pathlib import Path

import pytest

from dji360 import gui, luts

GRID = b'LUT_3D_SIZE 2\n' + b'0.1 0 1\n' * 8
KEY = "11111111-2222-3333-4444-555555555555"


def test_header_and_output_values():
    assert luts.validate(b'TITLE "Warm"\n# test\nDOMAIN_MIN -1 0 0\nDOMAIN_MAX 1 1 1\n' + GRID) == 2


@pytest.mark.parametrize("data", [
    b"", GRID[:-4], GRID + b'1 1 1\n', b'LUT_1D_SIZE 2\n' + GRID,
    b'DOMAIN_MIN 1 0 0\n' + GRID, b'LUT_3D_SIZE 2\n' + GRID,
    GRID.replace(b'0.1', b'nan'), GRID.replace(b'0.1', b'inf'),
    GRID.replace(b'0.1', b'1e40'), GRID.replace(b'0.1', b'1.2 0'),
    GRID.replace(b'SIZE 2', b'SIZE 66'), GRID.replace(b'SIZE 2', b'SIZE 1'),
    GRID + b'TITLE "Late"\n', b'\0' + GRID,
])
def test_bad_cube_is_rejected(data):
    with pytest.raises(ValueError):
        luts.validate(data)


def test_scoped_catalog_and_duplicate_imports(tmp_path, monkeypatch):
    monkeypatch.setattr(luts.draft, "DJI_ROOT", tmp_path)
    assert luts.catalog() == {}
    folder = tmp_path / "local_filter"
    (folder / KEY).mkdir(parents=True)
    (folder / KEY / "filter.cube").write_bytes(GRID)
    row = {"slug": KEY, "type": "filter", "name": "sky.cube"}
    index = folder / "data.json"
    index.write_text(json.dumps({"custom_filter": [row]}))
    entries = luts.catalog()
    assert entries == {KEY: "sky.cube"}
    assert luts.existing(entries, Path("new.cube"), GRID) == KEY
    with pytest.raises(ValueError, match="different LUT"):
        luts.existing(entries, Path("Sky.cube"), GRID.replace(b"0.1", b"0.2"))
    assert not luts.existing(entries, Path("other.cube"), GRID.replace(b"0.1", b"0.2"))
    index.write_text(json.dumps({"custom_filter": [row, row]}))
    with pytest.raises(gui.StudioError):
        luts.catalog()
    with pytest.raises(ValueError):
        luts.content("../other")
    monkeypatch.setattr(luts, "LIMIT", 4)
    with pytest.raises(ValueError):
        luts.content(KEY)


@pytest.mark.parametrize("action,args", [
    ("list", {"file": "sky.cube"}), ("list", {"filter_id": "id"}), ("import", {}),
    ("apply", {"clip_id": "clip"}), ("apply", {"lut_id": KEY}), ("delete", {}),
])
def test_invalid_action_stops_before_touching_studio(action, args):
    with pytest.raises(ValueError):
        luts.change(None, 22, action, **args)


def test_only_select_unique_visible_lut_caption():
    class View:
        def shot(self):
            return self

        height = 1280

        def rel(self, control):
            return 0, 0, 1978, 774

        def by_id(self, name):
            return None

        def ocr(self, area, scale, image):
            return [("MCPFlat.cube", (141, 222, 218, 237))] if area[0] == 138 else []

    assert luts.locate(View(), {KEY: "MCPFlat.cube"}, KEY) == (181, 177)
    with pytest.raises(gui.StudioError):
        luts.locate(View(), {KEY: "MCPFlat.cube", "second": "MCP Flat.cube"}, KEY)
    with pytest.raises(gui.StudioError):
        luts.locate(View(), {KEY: "Other.cube"}, KEY)


def test_shortened_filename_requires_a_unique_long_match():
    names = {KEY: "MCPCool.cube", "other": "MCPFlat.cube"}
    assert luts.caption("MCPC...cube", names, KEY)
    assert luts.caption("MCPC\u2026cube", names, KEY)
    assert not luts.caption("MCP...cube", names, KEY)
    assert not luts.caption("MCPC...ube", names, KEY)
    assert not luts.caption("MCPC...cube", names, "other")
    names["another"] = "MCPColor.cube"
    assert not luts.caption("MCPC...cube", names, KEY)


def test_lut_names_must_remain_distinct_after_ocr():
    names = {KEY: "Cool2.cube"}
    assert luts.caption("C0012.cube", names, KEY)
    names["other"] = "C0012.cube"
    for text in names.values():
        assert not luts.caption(text, names, KEY)
        assert not luts.caption(text, names, "other")
    with pytest.raises(gui.StudioError, match="Ambiguous"):
        luts.locate(None, names, KEY)


@pytest.mark.parametrize("name", ["", ".cube", "NUL.cube", "LPT2.cube", "A .cube", "../a.cube", "a:b.cube",
                                  "a/b.cube", "a.txt", "a.cube.cube", "a"*49+".cube", "C0012.cube"])
def test_invalid_lut_rename(name):
    with pytest.raises(ValueError):
        luts.rename_target({KEY: "Sky.cube", "other": "Cool2.cube"}, KEY, "Sky.cube", name)


def test_lut_rename_confirms_existing_name():
    entries = {KEY: "Sky.cube"}
    luts.rename_target(entries, KEY, "Sky.cube", "Cool Sky-2.cube")
    with pytest.raises(ValueError):
        luts.rename_target(entries, KEY, "sky.cube", "Cool.cube")
    with pytest.raises(ValueError):
        luts.rename_target(entries, "other", "Sky.cube", "Cool.cube")
    with pytest.raises(ValueError):
        luts.change(None, 1, "list", name="Sky.cube")
    with pytest.raises(ValueError):
        luts.change(None, 1, "rename", lut_id=KEY, name="Sky.cube")


def test_lut_menu_checks_both_actions_in_order():
    box = (181, 179, 267, 247)
    rows = [("Renombrar", (193, 192, 251, 203)), ("Eliminar", (194, 224, 236, 235))]
    assert luts.menu_rows(rows, box) == [(222, 197), (215, 229)]
    for bad in (rows[::-1], rows[:1], rows*2, [rows[0], ("Other", rows[1][1])],
                [(rows[0][0], rows[1][1]), rows[1]]):
        with pytest.raises(gui.StudioError):
            luts.menu_rows(bad, box)


def test_lut_selected_name_requires_light_band_in_focused_field():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (80, 20), (15, 16, 16))
    assert not luts.selected_text(image)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 4, 61, 19), fill=(119, 119, 119))
    assert luts.selected_text(image)
    assert not luts.selected_text(image.crop((0, 0, 60, 20)))
    draw.rectangle((0, 0, 79, 19), fill=(119, 119, 119))
    assert not luts.selected_text(image)


def test_custom_lut_references_are_checked_in_each_local_nova_draft(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(luts.draft, "_db_rows", lambda sql, params: [(None,)])
    projects = [SimpleNamespace(id=n, path=str(luts.draft.project_dir(n)), format="nova") for n in (1, 2)]
    monkeypatch.setattr(luts.draft, "list_projects", lambda: projects)
    key = "abcdefab-2222-3333-4444-555555555555"
    docs = {1: {"data": {"nodes": []}}, 2: {"data": {"nodes": [{"locator": key.upper()}]}}}
    monkeypatch.setattr(luts.draft, "load", lambda n: (None, docs[n]))
    assert luts.references(key) == (1, 2)
    assert luts.references(KEY) == (0, 2)
    projects[0].path = "elsewhere"
    with pytest.raises(gui.StudioError, match="relocated"):
        luts.references(key)


def test_lut_backup_never_overwrites_a_previous_table(tmp_path, monkeypatch):
    monkeypatch.setattr(luts.draft, "BACKUPS", tmp_path)
    a = luts.backup_table(GRID)
    b = luts.backup_table(GRID)
    assert a != b and a.is_relative_to(tmp_path) and b.is_relative_to(tmp_path)
    assert a.read_bytes() == b.read_bytes() == GRID


@pytest.mark.parametrize("confirm,used", [(False, 1), (False, 0), (True, 1)])
def test_preview_and_referenced_lut_cannot_open_delete_menu(monkeypatch, confirm, used):
    from unittest.mock import Mock

    st, player = Mock(), Mock()
    entries = {KEY: "Sky.cube"}
    monkeypatch.setattr(luts, "references", lambda key: (used, 2))
    monkeypatch.setattr(luts, "catalog", lambda: entries)
    monkeypatch.setattr(luts, "content", lambda key: GRID)
    monkeypatch.setattr(luts, "locate", Mock())
    monkeypatch.setattr(luts.library, "check", Mock())
    monkeypatch.setattr(luts, "context_menu", Mock())
    monkeypatch.setattr(luts, "backup_table", Mock())
    if confirm:
        with pytest.raises(gui.StudioError, match="referenced"):
            luts.delete(st, player, {}, entries, KEY, GRID, True)
    else:
        info = luts.delete(st, player, {}, entries, KEY, GRID, False)
        assert info["status"] == "preview" and info["referencing_projects"] == used and info["shared_library"]
    luts.context_menu.assert_not_called()
    luts.backup_table.assert_not_called()
    st._send.assert_not_called()


@pytest.mark.parametrize("extra", [{"name": "other.cube"}, {"file": "other.cube"}, {"clip_id": "clip"},
                                    {"filter_id": "filter"}])
def test_delete_rejects_mixed_arguments(extra):
    with pytest.raises(ValueError):
        luts.change(None, 1, "delete", lut_id=KEY, expected_name="Sky.cube", confirm=True, **extra)


def test_identity_lut_requires_every_lattice_point_and_default_domain():
    rows = [f"{r} {g} {b}" for b in (0, 1) for g in (0, 1) for r in (0, 1)]
    data = ("LUT_3D_SIZE 2\n"+"\n".join(rows)).encode()
    assert luts.describe(data) == (2, True)
    assert luts.describe(data.replace(b"1 0 1", b"1 0.1 1")) == (2, False)
    assert luts.describe(b"DOMAIN_MAX 2 2 2\n"+data) == (2, False)
    assert luts.describe(GRID) == (2, False)


def test_lut_preview_refuses_invisible_or_changed_table(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(luts, "catalog", lambda: {KEY: "Cool.cube"})
    with pytest.raises(ValueError):
        luts.preview(None, 1, "missing")
    player = Mock(scale=1)
    player.running.return_value = False
    monkeypatch.setattr(luts, "Player", lambda *a: player)
    monkeypatch.setattr(luts.filters, "read", lambda pid: {})
    monkeypatch.setattr(luts.library, "check", Mock())
    monkeypatch.setattr(luts.library, "browse", Mock())
    monkeypatch.setattr(luts.library, "preview_tile", Mock())
    monkeypatch.setattr(luts, "locate", Mock(return_value=(181, 179)))
    monkeypatch.setattr(luts, "content", Mock(side_effect=[GRID, GRID+b" "]))
    with pytest.raises(gui.StudioError):
        luts.preview(None, 1, KEY)
    luts.library.preview_tile.assert_not_called()


def test_missing_lut_focus_retries_only_before_typing(monkeypatch):
    from contextlib import nullcontext
    from unittest.mock import Mock

    st, player = Mock(), Mock()
    st.rel.return_value = (141, 217, 221, 237)
    rows = [(222, 197), (215, 229)]
    monkeypatch.setattr(luts, "locate", Mock(return_value=(181, 179)))
    monkeypatch.setattr(luts, "context_menu", lambda *args: nullcontext((42, rows)))
    monkeypatch.setattr(luts, "popup", Mock(return_value=Mock(HasKeyboardFocus=False, IsEnabled=True)))
    monkeypatch.setattr(luts, "selected_text", Mock(return_value=True))
    monkeypatch.setattr(luts, "dismiss_unfocused", Mock())
    monkeypatch.setattr(luts.filters, "read", lambda pid: {})
    monkeypatch.setattr(luts.time, "sleep", Mock())
    monkeypatch.setattr(luts.gui, "_user32", Mock())
    with pytest.raises(gui.StudioError, match="did not focus"):
        luts.rename(st, player, {}, {KEY: "MCP.cube"}, KEY, GRID, "Sample.cube")
    assert luts.dismiss_unfocused.call_count == 2 and st._send.call_count == 2
    luts.gui._user32.PostMessageW.assert_not_called()
