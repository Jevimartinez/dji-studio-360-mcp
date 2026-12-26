from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw

from dji360 import dashboard_activities as activities, gui


PATH = Path("private/ride.fit")
ROWS = [(str(PATH), PATH.name, "private time", "private identifier")]


def test_catalog_redacts_paths_and_metadata_and_reports_unlisted_source():
    result = activities.describe(ROWS, str(PATH), False)
    assert "private" not in str(result) and "ride" not in str(result)
    assert result["count"] == 1 and result["source_listed"]
    assert result["activities"] == [{"selected": True}]
    named = activities.describe(ROWS, "videoSource", True)
    assert named["activities"] == [{"selected": False, "filename": "ride.fit"}]
    assert "private" not in str(named) and named["source"] == "video"
    missing = activities.describe([], str(PATH), True)
    assert missing["source"] == "activity" and not missing["source_listed"]


@pytest.mark.parametrize("args", [
    {"action": "delete"}, {"file": "ride.fit"}, {"confirm": True}, {"expected_preview": "id"},
    {"action": "remove"}, {"action": "remove", "file": "ride.fit", "include_filenames": True},
    {"action": "remove", "file": "ride.fit", "confirm": True},
    {"action": "remove", "file": "ride.fit", "expected_preview": "id"}])
def test_ambiguous_request_fails_before_accessing_studio(args):
    with pytest.raises(ValueError):
        activities.change(None, 1, "clip", "panel", **args)


def test_preview_tracks_file_contents_location_catalog_project_and_references():
    args = [1, "clip", "panel", 5, ROWS, PATH, b"private", (0, 3)]
    preview = activities.token(*args)
    assert "private" not in preview
    for i, change in enumerate([2, "other", "other", 6, [], Path("other.fit"), b"new", (1, 3)]):
        different = args.copy()
        different[i] = change
        assert activities.token(*different) != preview


def test_references_count_projects_once_and_refuse_unknown_paths(monkeypatch):
    projects = [SimpleNamespace(id=n, format="nova", path=str(n)) for n in (1, 2)]
    node = {"__type__": "CustomRenderFilter", "custom_data": '{"fitDataPath":"private/ride.fit"}'}
    monkeypatch.setattr(activities.draft, "project_dir", lambda pid: Path(str(pid)))
    monkeypatch.setattr(activities.draft, "list_projects", lambda: projects)
    monkeypatch.setattr(activities.draft, "load", lambda pid: (None, {"data": {"nodes": [node]*2 if pid == 1 else []}}))
    assert activities.references(PATH) == (1, 2)
    assert activities.references(Path("other.fit")) == (0, 2)
    projects[0].path = "elsewhere"
    with pytest.raises(gui.StudioError):
        activities.references(PATH)


def test_require_inactive_radio_before_pressing_trash(monkeypatch):
    image = Image.new("RGB", (370, 600), "#454649")
    view = SimpleNamespace(shot=lambda: image)
    monkeypatch.setattr(activities.source, "row_button", lambda st, right, y: (304, 553))
    lines = [("ride.fit", (73, 558, 182, 567))]
    with pytest.raises(gui.StudioError, match="trash icon"):
        activities.remove_point(view, lines, 236, PATH)
    draw = ImageDraw.Draw(image)
    draw.rectangle((300, 548, 307, 557), outline="white")
    draw.line((298, 547, 309, 547), fill="white")
    assert activities.remove_point(view, lines, 236, PATH) == (304, 553)
    image.putpixel((52, 553), (242, 36, 67))
    with pytest.raises(gui.StudioError):
        activities.remove_point(view, lines, 236, PATH)


@pytest.mark.parametrize("used,checked,external,stale", [
    (1, 9, False, False), (0, 0, False, False), (0, 9, True, False), (0, 9, False, True)])
def test_refuse_removal_before_opening_dialog(monkeypatch, used, checked, external, stale):
    player = SimpleNamespace(frame=lambda: 0)
    src = activities.source
    monkeypatch.setattr(src, "source", lambda path: (PATH, b"data"))
    monkeypatch.setattr(src, "catalog", lambda: ROWS)
    monkeypatch.setattr(src, "prepare", lambda *a: (player, {}, 0, {"external_data": external}, 0))
    monkeypatch.setattr(src, "saved_source", lambda *a: "videoSource")
    monkeypatch.setattr(activities.draft, "load", lambda pid: (None, {}))
    monkeypatch.setattr(activities, "references", lambda path: (used, checked))
    open_button = Mock()
    monkeypatch.setattr(src, "open_button", open_button)
    preview = activities.token(1, "clip", "id", 0, ROWS, PATH, b"data", (used, checked))
    with pytest.raises((gui.StudioError, ValueError)):
        activities.change(None, 1, "clip", "id", "remove", str(PATH), False, True, "other" if stale else preview)
    open_button.assert_not_called()
