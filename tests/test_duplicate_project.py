from copy import deepcopy
from types import SimpleNamespace

import pytest

from dji360 import gui, project_settings as projects


@pytest.fixture
def home(monkeypatch):
    labels = {1: "Source", 2: "Other"}
    data = {1: {"nodes": [{"id": "test", "clips": ["keep"]}]}}

    def duplicate(st, pid):
        labels[3] = labels[pid] + " copy"
        data[3] = deepcopy(data[pid])
        return 3

    monkeypatch.setattr(projects, "names", lambda: labels.copy())
    monkeypatch.setattr(projects.draft, "load_for_write", lambda pid: (None, {"data": deepcopy(data[pid])}))
    monkeypatch.setattr(projects.draft, "open_project_ids", lambda require_explicit: [])
    monkeypatch.setattr(gui, "duplicate_project", duplicate)
    monkeypatch.setattr(gui, "rename_project", lambda st, pid, name: labels.update({pid: name}))
    return SimpleNamespace(tabs=lambda: [], names=labels, data=data)


def test_duplicate_is_a_complete_independent_draft(home):
    report = projects.duplicate(home, 1, "Source", "New")
    assert report == {"status": "verified", "project_id": 3, "name": "New", "source_project_id": 1}
    assert home.names == {1: "Source", 2: "Other", 3: "New"}
    assert home.data[1] == home.data[3] and home.data[1] is not home.data[3]


@pytest.mark.parametrize("old,new", [("Source", "source"), ("Source", "OTHER"), ("Wrong", "New"),
                                     ("Source", "../New"), ("Source", "")])
def test_duplicate_rejects_bad_names_before_clicking(home, old, new):
    with pytest.raises(ValueError):
        projects.duplicate(home, 1, old, new)
    assert len(home.names) == 2


def test_duplicate_stops_on_open_tabs(home):
    home.tabs = lambda: [1]
    with pytest.raises(gui.StudioError, match="Close project tabs"):
        projects.duplicate(home, 1, "Source", "New")
    assert len(home.names) == 2


def test_duplicate_reports_partial_result_after_rename_failure(home, monkeypatch):
    monkeypatch.setattr(gui, "rename_project", lambda *args: None)
    with pytest.raises(gui.StudioError, match="created project 3"):
        projects.duplicate(home, 1, "Source", "New")
    assert home.names[1] == "Source" and home.data[1] == home.data[3]
