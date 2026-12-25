from copy import deepcopy
from unittest.mock import Mock, call

import pytest

from dji360 import export_runs as runs, gui


def fixture():
    clips = [{"type": "PanoramaVideo" if i == 2 else "VideoClip", "clip_id": k, "timeline": [i, i+1]}
             for i, k in enumerate("abcdef")]
    return {"tracks": [{"clips": clips}], "markers": []}


@pytest.mark.parametrize("ids", [[], ["a"], ["b", "a"], ["a", "a"], ["a", "g"], ["d", "f", "b"], ["a"]*101])
def test_bad_lists_stop_before_ui(monkeypatch, ids):
    monkeypatch.setattr(runs, "current", lambda _: fixture())
    with pytest.raises(ValueError):
        runs.separate(None, 1, ids, {})


@pytest.mark.parametrize("options", [dict(clip_id="a"), dict(individual_clips=True), dict(watermark=True),
                                     dict(panorama=True)])
def test_no_mixed_modes(options):
    with pytest.raises(ValueError):
        runs.separate(None, 1, ["a", "c"], options, submit=True)


def test_limit_is_on_selected_shots():
    doc = fixture()
    doc["tracks"][0]["clips"] = [{"type": "VideoClip", "clip_id": str(i), "timeline": [i, i+1]}
                                for i in range(101)]
    assert len(runs.groups(doc, ["0", "100"])) == 2
    with pytest.raises(gui.StudioError):
        runs.export_controls.batch_plan(doc)


def test_runs_split_at_skipped_shots_only():
    doc = fixture()
    doc["tracks"][0]["clips"][-1]["timeline"] = [9, 10.1]
    result = runs.groups(doc, list("acdef"))
    assert [[v["clip_id"] for v in group] for group in result] == [["a"], list("cdef")]
    assert result[1][-1]["expected_seconds"] == 1.1


@pytest.fixture
def editor(monkeypatch):
    st = Mock()
    player = Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 10
    monkeypatch.setattr(runs, "Player", lambda *args: player)
    monkeypatch.setattr(runs, "current", lambda _: fixture())
    monkeypatch.setattr(gui, "_wait_export_ready", Mock())
    monkeypatch.setattr(gui, "export_folder", lambda: "D:/folder")
    monkeypatch.setattr(gui, "start_export", Mock())
    monkeypatch.setattr(runs.export_controls, "inspect", Mock())
    return st, player


def test_single_scope_stays_on_original_path(editor):
    st, _ = editor
    for ids in (None, ["b", "c"]):
        assert runs.separate(st, 1, ids, {}, submit=True) is None
        assert runs.separate(st, 1, ids, {}) is None
    gui.start_export.assert_not_called()
    runs.export_controls.inspect.assert_not_called()


def test_preview_only_selected_clips_and_no_submission(editor):
    st, _ = editor
    inspect = runs.export_controls.inspect
    inspect.side_effect = [dict(timeline_seconds=v, method="individual_clips", panorama=False) for v in (1, 2)]
    result = runs.separate(st, 1, ["a", "c", "d"], dict(fps=30))
    assert result["status"] == "preview" and result["timeline_seconds"] == 3
    assert inspect.call_args_list == [call(st, 1, fps=30, clip_id="a", clip_ids=None),
                                     call(st, 1, fps=30, clip_id=None, clip_ids=["c", "d"])]
    gui.start_export.assert_not_called()


def test_submission_keeps_exact_groups_and_checks_the_same_project(editor):
    st, _ = editor
    gui.start_export.side_effect = [{"job": 10}, {"job": 11}]
    result = runs.separate(st, 1, list("abef"), dict(name="Test.mp4"), submit=True)
    assert result["jobs"] == [dict(job=10, clip_ids=["a", "b"]), dict(job=11, clip_ids=["e", "f"])]
    for i, args in enumerate(gui.start_export.call_args_list):
        assert args.kwargs["expected_project"] == fixture() and args.kwargs["name"] == f"Test_{i+1:02d}"
        assert args.kwargs["clip_ids"] == result["jobs"][i]["clip_ids"]


def test_changed_folder_is_guarded_across_separate_runs(editor):
    st, _ = editor
    gui.start_export.side_effect = [{"job": 10}, {"job": 11}]
    options = dict(name="Test", expected_folder="D:/prior", output_folder="D:/output")
    result = runs.separate(st, 1, list("ac"), options, submit=True)
    assert result["status"] == "submitted"
    first, second = gui.start_export.call_args_list
    assert first.kwargs["expected_folder"] == "D:/prior"
    assert first.kwargs["output_folder"] == second.kwargs["expected_folder"] == "D:/output"
    assert options["expected_folder"] == "D:/prior"


def test_unconfirmed_job_is_never_retried(editor):
    st, _ = editor
    gui.start_export.side_effect = [{"job": 10}, gui.StudioError("missing row")]
    result = runs.separate(st, 1, list("ace"), dict(name="Test"), submit=True)
    assert result["status"] == "unconfirmed" and result["jobs"] == [dict(job=10, clip_ids=["a"])]
    assert result["check_clip_ids"] == ["c"] and result["not_attempted"] == ["e"]
    assert gui.start_export.call_count == 2


def test_stop_after_a_project_change(editor, monkeypatch):
    st, _ = editor
    doc = fixture()
    monkeypatch.setattr(runs, "current", lambda _: deepcopy(doc))

    def submit(*a, **kw):
        doc["markers"].append({"seconds": 2})
        return {"job": 10}

    gui.start_export.side_effect = submit
    result = runs.separate(st, 1, list("ace"), dict(name="Test"), submit=True)
    assert result["status"] == "unconfirmed" and result["not_attempted"] == ["c", "e"]
    gui.start_export.assert_called_once()


def test_wait_budget_shared_and_completed_streams_checked(monkeypatch):
    monkeypatch.setattr(runs, "time", Mock(monotonic=Mock(side_effect=[0, 1, 11])))
    wait = Mock(side_effect=[dict(status="done"), dict(status="exporting")])
    monkeypatch.setattr(gui, "wait_export", wait)
    verify = Mock(return_value={"issues": []})
    monkeypatch.setattr(runs.diagnostics, "verify_job", verify)
    result = runs.finish_runs(dict(status="submitted", jobs=[{"job": 10}, {"job": 11}]), 10, True)
    assert wait.call_args_list == [call(10, 9), call(11, 0)]
    assert result["status"] == "exporting" and not result["jobs"][0]["verification"]["issues"]
    assert "verification" not in result["jobs"][1]
    verify.assert_called_once()
