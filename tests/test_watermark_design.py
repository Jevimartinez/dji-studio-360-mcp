from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from dji360 import gui, watermark, watermark_design as designs


def test_catalog_is_partitioned_by_series():
    assert len(set(designs.DESIGNS)) == len(designs.DESIGNS) == 27
    assert {family: sum(designs.family(n) == family for n in designs.DESIGNS)
            for family in designs.SERIES} == {
                "dji": 1, "avata": 2, "360": 4, "nano": 2, "action": 11, "pocket": 7}


@pytest.mark.parametrize("name", designs.DESIGNS)
def test_all_designs_target_the_project_without_moving_it(name):
    old = {"linked": True, "enabled": True, "design": "avata_360_1", "position": "top_left"}
    watermark.validate("design", None, name)
    expected = watermark.target(old, "design", None, name)
    assert expected == {"design": name, "position": "top_left", "enabled": True}
    assert watermark.matches({**old, "design": name}, expected)
    with pytest.raises(ValueError):
        watermark.target({**old, "enabled": False}, "design", None, name)


@pytest.mark.parametrize("action,position,design", [
    ("design", None, "../private"), ("design", "top", "dji"), ("disable", None, "dji"),
    ("position", "top", "dji"), ("status", None, "dji"), ("design", None, None),
])
def test_bad_request_precedes_ui(action, position, design):
    with pytest.raises(ValueError):
        watermark.change(None, 1, "c", action, position, True, design)


def test_empty_project_mark():
    assert watermark.target(None, "enable", None) == {"enabled": True}
    assert watermark.matches(None, watermark.target(None, "disable", None))
    assert not watermark.matches(None, watermark.target(None, "enable", None))
    with pytest.raises(ValueError):
        watermark.target(None, "design", None, "dji")


def test_recognize_series_by_text_and_order():
    names = ["Logotipo de DJI", "Serie Action", "Serie Pocket", "Serie 360", "Serie Nano", "Serie Avata"]
    lines = [(name, (12, 45+32*i, 94, 55+32*i)) for i, name in enumerate(names)]
    assert designs.series_row(lines, "osmo_action5_3") == (53, 82)
    for invalid in [lines[:-1], lines[1:]+lines[:1], lines[::-1], lines[:1]*6]:
        with pytest.raises(gui.StudioError):
            designs.series_row(invalid, "avata_360_1")


def test_icon_match_rejects_longer_wordmark_and_duplicate_rows():
    template = np.zeros((16, 44), np.uint8)
    template[4:12, ::3] = 255
    im = np.full((276, 268), 22, np.uint8)
    im[70:86, 152:196] = template
    im[70:86, 201:205] = 255
    assert designs.match(Image.fromarray(im), template) is None
    im[102:118, 152:196] = template
    assert designs.match(Image.fromarray(im), template) == (174, 110)
    im[134:150, 152:196] = template
    with pytest.raises(gui.StudioError, match="Ambiguous"):
        designs.match(Image.fromarray(im), template)


def test_preview_only_uses_installed_icon_and_truncates_odd_width(monkeypatch, tmp_path):
    exe = tmp_path / "DJI Studio.exe"
    st = SimpleNamespace(root=lambda: SimpleNamespace(ProcessId=45))
    monkeypatch.setattr(designs.psutil, "Process", lambda _: SimpleNamespace(exe=lambda: str(exe)))
    path = tmp_path / "resource" / "watermark" / "dji"
    path.mkdir(parents=True)
    file = path / "icon_dji.png"
    with pytest.raises(gui.StudioError):
        designs.icon(st, "dji")
    Image.new("RGBA", (39, 32), (0, 0, 0, 120)).save(file)
    assert designs.icon(st, "dji").shape == (16, 19)
    Image.new("RGB", (39, 32)).save(file)
    with pytest.raises(gui.StudioError):
        designs.icon(st, "dji")


def test_project_change_during_navigation_stops_before_backup(monkeypatch):
    player = SimpleNamespace(scale=1)
    monkeypatch.setattr(watermark.image_controls, "image_panel", lambda *a, allow_flat: (player, {"tracks": []}, [], 0))
    monkeypatch.setattr(watermark.curves, "tab", lambda *a: None)
    monkeypatch.setattr(watermark.image_controls, "scroll_image", lambda *a, **k: None)
    monkeypatch.setattr(watermark, "panel", lambda _: ((20, 200), True, "top"))
    monkeypatch.setattr(watermark.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(watermark.draft, "summarize", lambda _: {"tracks": ["changed"]})
    monkeypatch.setattr(watermark.draft, "backup", lambda _: pytest.fail("unexpected backup"))
    with pytest.raises(gui.StudioError, match=".+"):
        watermark.change(None, 1, "c", "design", None, True, "dji")
