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
