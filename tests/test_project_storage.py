import json
from pathlib import Path
import sqlite3

import pytest

from dji360 import dashboard_activities, draft, gui, luts


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(draft, "DATA_DB", tmp_path / "catalog.db")
    monkeypatch.setattr(draft, "BACKUPS", tmp_path / "backup")
    monkeypatch.setattr(draft, "PROJECTS", tmp_path / "default")
    monkeypatch.setattr(draft, "studio_running", lambda: False)
    db = sqlite3.connect(draft.DATA_DB)
    db.execute("""create table project_draft_v2 (
        id integer, name text default 'Test', suffixNumber integer default 0,
        duration integer, modifyTime integer, createTime integer, projectPath text, is_deleted integer default 0)""")

    def add(pid, folder, deleted=False):
        db.execute("insert into project_draft_v2 (id, projectPath, is_deleted) values (?,?,?)",
                   (pid, str(folder) if folder is not None else None, deleted))
        db.commit()

    yield add
    db.close()


def create(root, label):
    path = root / "1/nova/draft.proj/1/draft.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"label": label, "data": {"nodes": []}}))
    return path


def test_catalog_wins_over_stale_default_for_listing_read_and_backup(tmp_path, catalog):
    custom = tmp_path / "Vídeo 360"
    old = create(draft.PROJECTS, "old")
    new = create(custom, "new")
    catalog(1, custom)
    project, = draft.list_projects()
    assert project.format == "nova" and Path(project.path) == custom / "1"
    assert draft.load(1) == (new, {"label": "new", "data": {"nodes": []}})
    backup = draft.backup(1) / "draft.proj/1/draft.json"
    assert backup.read_bytes() == new.read_bytes() != old.read_bytes()


@pytest.mark.parametrize("folder", [None, ""])
def test_empty_storage_uses_default_and_recycled_drafts_remain_addressable(catalog, folder):
    catalog(1, folder, True)
    assert draft.list_projects() == []
    assert draft.project_dir(1) == draft.PROJECTS / "1"


def test_missing_or_duplicate_entry_never_reads_old_default(catalog):
    create(draft.PROJECTS, "old")
    with pytest.raises(FileNotFoundError):
        draft.project_dir(1)
    catalog(1, None)
    catalog(1, None)
    with pytest.raises(FileNotFoundError):
        draft.project_dir(1)


@pytest.mark.parametrize("folder", [r"\\server\share", "relative", r"C:\temp\..\private", "C:temp", "C:/file:stream"])
def test_bad_root_does_not_hide_other_projects_or_allow_reference_checks(catalog, folder):
    create(draft.PROJECTS, "local")
    catalog(1, None)
    catalog(2, folder)
    assert {p.id: p.format for p in draft.list_projects()} == {1: "nova", 2: "unavailable"}
    with pytest.raises(ValueError):
        draft.project_dir(2)
    for check in (luts.references, dashboard_activities.references):
        with pytest.raises(gui.StudioError, match="unavailable"):
            check("unused")


@pytest.mark.parametrize("pid", [0, -1, True, 1.0, "1", 2**64])
def test_bad_id_never_reaches_catalog(pid):
    with pytest.raises(ValueError):
        draft.project_dir(pid)


@pytest.mark.parametrize("depth", [0, 1, 2, 4])
def test_redirected_project_and_generation_are_rejected(monkeypatch, catalog, depth):
    from types import SimpleNamespace
    import stat

    leaf = create(draft.PROJECTS, "local")
    catalog(1, None)
    redirected = leaf.parents[depth]
    original = Path.lstat

    def inspect(path):
        if path == redirected:
            return SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return original(path)

    monkeypatch.setattr(Path, "lstat", inspect)
    with pytest.raises(RuntimeError, match="redirected"):
        draft.load(1)
