import json
from pathlib import Path

import pytest

from dji360 import draft, media, projection, telemetry


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(draft, "_db_rows", lambda sql, params: [(None,)])
    monkeypatch.setattr(draft, "PROJECTS", tmp_path / "project")
    monkeypatch.setattr(draft, "BACKUPS", tmp_path / "backup")
    monkeypatch.setattr(draft, "OPEN_JSON", tmp_path / "state.json")
    monkeypatch.setattr(draft, "studio_running", lambda: False)
    monkeypatch.setattr(draft.install, "version_warning", lambda: None)
    data = {"nodes": [
        {"id": "d", "__type__": "Draft", "tracks": ["t"], "draft_settings": "s"},
        {"id": "t", "__type__": "Track", "type": 1, "clips": []},
        {"id": "s", "__type__": "DraftSettings", "fps": [30, 1], "ratio": [16, 9]},
    ]}
    path = draft.draft_dir(1) / "1" / "draft.json"
    path.parent.mkdir(parents=True)
    path.write_text(draft.dump_signed(data), encoding="utf-8")
    return path


def test_write_and_replace_are_independent_and_backed_up(project, monkeypatch):
    info = media.OsvInfo("C:/clip.mp4", 3, 30, 1280, 1, None, None, None, None, 1, 720)
    monkeypatch.setattr(media, "probe", lambda path: info)
    clips = [draft.ClipSpec(info.path, 0.5, 1.5, []), draft.ClipSpec(info.path, 2, 2.5, [])]
    original = project.read_bytes()
    dry = draft.write_timeline(1, clips, dry_run=True)
    assert dry["duration"] == 1.5 and project.read_bytes() == original
    assert not draft.BACKUPS.exists()
    first = draft.write_timeline(1, clips)
    assert (Path(first["backup"]) / "draft.proj/1/draft.json").read_bytes() == original
    summary = draft.summarize(draft.load_for_write(1)[1])
    assert [c["timeline"] for c in summary["tracks"][0]["clips"]] == [[0, 1], [1, 1.5]]
    assert summary["tracks"][0]["clips"][0]["type"] == "VideoClip"
    with pytest.raises(ValueError, match="replace_existing"):
        draft.write_timeline(1, clips)
    second = draft.write_timeline(1, clips, replace_existing=True)
    assert first["backup"] != second["backup"] and second["replaces_clips"] == 2


def test_missing_or_damaged_tab_state_blocks_writes(project, monkeypatch):
    monkeypatch.setattr(draft, "studio_running", lambda: True)
    for state in ["{", "{}", '{"openedProject":null}', '{"openedProject":[1]}']:
        draft.OPEN_JSON.write_text(state)
        with pytest.raises(RuntimeError):
            draft.load_for_write(1)


def test_changes_during_edit_block_swap(project):
    path, doc = draft.load_for_write(1)
    data = json.loads(project.read_bytes())["data"]
    data["changed"] = True
    project.write_text(draft.dump_signed(data))
    with pytest.raises(RuntimeError, match="changed"):
        draft.save(1, path, doc)
    assert json.loads(project.read_bytes())["data"]["changed"]


@pytest.mark.parametrize("path", ["https://example.org/a.OSV", r"\\server\share\a.OSV",
                                  "-input.OSV", "C:/file.mp4:stream.mp4", "file:test.OSV"])
def test_absolute_local_paths_only(path):
    with pytest.raises(ValueError):
        media.local_path(path)


@pytest.mark.parametrize("aspect", ["0:0", "-1:2", "1:100000", "nan:1", "1:1:1"])
def test_invalid_aspect(aspect):
    with pytest.raises(ValueError):
        projection.parse_aspect(aspect)


def test_bad_metadata_integer():
    with pytest.raises(ValueError):
        telemetry._varint(b"\x80" * 100, 0)


def test_fresh_home_state_allows_opening_but_blocks_direct_writes(project, monkeypatch):
    monkeypatch.setattr(draft, "studio_running", lambda: True)
    draft.OPEN_JSON.write_text('{"isNormalClosed": false}')
    assert draft.open_project_ids() == []
    with pytest.raises(RuntimeError, match="open tabs"):
        draft.load_for_write(1)
    for data in ({}, {"isNormalClosed": 0}, {"isNormalClosed": True}, {"isNormalClosed": False, "other": 1},
                 {"isNormalClosed": False, "openedProject": None}):
        draft.OPEN_JSON.write_text(json.dumps(data))
        with pytest.raises(RuntimeError):
            draft.open_project_ids()
    draft.OPEN_JSON.write_text('{"isNormalClosed": false, "openedProject": [5]}')
    assert draft.open_project_ids(require_explicit=True) == [5]
