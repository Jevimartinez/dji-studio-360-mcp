import pytest
from PIL import Image

from dji360 import export_queue, gui


def panel():
    image = Image.new("RGB", (380, 450), "#333333")
    tabs = [{"enabled": True, "box": (20, 20, 90, 40)},
            {"enabled": True, "box": (110, 20, 260, 40), "id": "globalExportButtonEntrance"}]
    return image, tabs


@pytest.mark.parametrize("luma,expected", [((237, 153), "active"), ((153, 237), "history")])
def test_export_tabs_use_visible_highlight(luma, expected):
    image, tabs = panel()
    for i, t in zip(luma, tabs):
        image.paste((i, i, i), t["box"])
    assert export_queue.active_tab(image, tabs, (0, 0, *image.size)) == expected


def test_reject_ambiguous_or_moved_tab():
    image, tabs = panel()
    with pytest.raises(gui.StudioError, match="highlight"):
        export_queue.active_tab(image, tabs, (0, 0, *image.size))
    tabs[1]["box"] = (110, 410, 260, 430)
    with pytest.raises(gui.StudioError, match="header"):
        export_queue.active_tab(image, tabs, (0, 0, *image.size))
    tabs[1]["id"] = "different"
    with pytest.raises(gui.StudioError, match="two export"):
        export_queue.active_tab(image, tabs, (0, 0, *image.size))


@pytest.mark.parametrize("tab,step", [("clear", 0), ("close", 1), ("history", -9)])
def test_bad_commands_fail_before_interaction(tab, step):
    with pytest.raises(ValueError):
        export_queue.show(None, 1, tab, step)


def progress_image():
    image = Image.new("RGB", (345, 422), (33, 33, 33))
    image.paste((102, 102, 102), (92, 107, 317, 109))
    image.paste((242, 36, 67), (92, 107, 212, 109))
    image.paste((108, 99, 101), (212, 107, 213, 109))
    return image


def test_progress_checks_both_rows_and_rejects_mismatched_labels():
    image = progress_image()
    for caption in ("Exportando...53%", "Exporting53%"):
        assert export_queue.bar_percent(image, 107, caption) == 53
    for caption in ("53", "54", "110%", "50%", "53% complete"):
        assert export_queue.bar_percent(image, 107, caption) is None
    image.putpixel((105, 108), (102, 102, 102))
    assert export_queue.bar_percent(image, 107, "53%") is None


def test_progress_matches_normalized_filename_only_when_unique(monkeypatch):
    from types import SimpleNamespace

    bar = ({"role": "ProgressBar", "box": (1774, 139, 1999, 141)}, SimpleNamespace(ClassName="ProgressBar_QML"))
    monkeypatch.setattr(export_queue.ui, "controls", lambda st: [bar])
    jobs = [{"status": "exporting", "output": "Example 1.mp4", "job": 5}]
    monkeypatch.setattr(gui, "export_jobs", lambda limit: jobs)
    lines = [("Example1.mp4", (92, 80, 233, 93)), ("Exporting53%", (92, 123, 187, 135))]
    st = SimpleNamespace(s=.4, ocr=lambda *a, **k: lines)
    box = (1682, 32, 2027, 454)
    image = progress_image()
    assert export_queue.progress(st, box, image) == [
        {"label": "Example1.mp4", "job": 5, "progress_percent": 53, "row": 107}]
    jobs.append({"status": "exporting", "output": "Example1.mp4", "job": 6})
    assert "job" not in export_queue.progress(st, box, image)[0]
    jobs[0]["status"] = "done"
    assert export_queue.progress(st, box, image)[0]["job"] == 6
    jobs[1].update(output_folder="Sample", fragment_count=1)
    lines[0] = ("Sample(1clips)", (92, 80, 233, 93))
    assert export_queue.progress(st, box, image)[0]["job"] == 6
    lines.append(lines[0])
    assert not export_queue.progress(st, box, image)


def test_cancel_requires_single_active_job_exact_output_and_project_source(monkeypatch):
    item = {"job": 12, "status": "exporting", "output": "test.mp4"}
    jobs = [(12, "source.osv")]
    monkeypatch.setattr(gui, "export_jobs", lambda job: [item])
    monkeypatch.setattr(gui.draft, "_db_rows", lambda query: jobs)
    monkeypatch.setattr(gui.draft, "load", lambda pid: (None, None))
    monkeypatch.setattr(gui.draft, "summarize", lambda doc: {"tracks": [{"clips": [{"file": "source.osv"}]}]})
    assert export_queue.checked_job(1, 12, "test.mp4") == item
    for job in (-1, True, None, 2**65):
        with pytest.raises(ValueError):
            export_queue.checked_job(1, job, "test.mp4")
    with pytest.raises(gui.StudioError):
        export_queue.checked_job(1, 12, "another.mp4")
    with pytest.raises(gui.StudioError):
        export_queue.checked_job(1, 13, "test.mp4")
    jobs.append((2, "source.osv"))
    with pytest.raises(gui.StudioError):
        export_queue.checked_job(1, 12, "test.mp4")
    jobs[:] = [(12, "different.osv")]
    with pytest.raises(gui.StudioError):
        export_queue.checked_job(1, 12, "test.mp4")
    jobs[:] = [(12, "source.osv")]
    item.update(status="done")
    with pytest.raises(gui.StudioError):
        export_queue.checked_job(1, 12, "test.mp4")


def test_trash_icon_requires_the_entire_outline():
    image = progress_image()
    assert not export_queue.trash_icon(image, 107)
    for box in [(300, 121, 314, 122), (302, 126, 303, 134), (311, 126, 312, 134), (302, 133, 312, 134)]:
        image.paste("white", box)
    assert export_queue.trash_icon(image, 107)
    image.paste("white", (302, 126, 311, 134))
    assert not export_queue.trash_icon(image, 107)


@pytest.mark.parametrize("confirm,jobs,result", [
    (True, [], "cancelled"),
    (False, [], None),
    (True, [{"status": "done", "output": "test.mp4"}], "finished_during_confirmation"),
    (False, [{"status": "exporting", "output": "test.mp4"}], "preview"),
    (True, [{"status": "exporting", "output": "test.mp4"}], None),
    (False, [{"status": "exporting", "output": "new.mp4"}], None),
])
def test_cancel_result_requires_a_verified_transition(monkeypatch, confirm, jobs, result):
    state = (10, 20, 30, (8,), (0, 0, 1000, 800), ((10, 10, 50, 50),))
    monkeypatch.setattr(export_queue.ui, "identity", lambda st: state)
    monkeypatch.setattr(export_queue.time, "sleep", lambda _: None)
    monkeypatch.setattr(gui, "export_jobs", lambda job: jobs)
    monkeypatch.setattr(gui, "_output_size", lambda path: None)
    if result:
        assert export_queue.check_cancel(None, 8, state, 12, "test.mp4", confirm)["status"] == result
    else:
        with pytest.raises(gui.StudioError, match="unconfirmed"):
            export_queue.check_cancel(None, 8, state, 12, "test.mp4", confirm)


def test_wrong_or_ambiguous_request_never_opens_a_prompt(monkeypatch):
    from unittest.mock import Mock

    st = Mock()
    monkeypatch.setattr(export_queue, "checked_job", lambda *args: {"output": "Example.mp4"})
    report = {"box": (20, 10, 365, 432)}
    monkeypatch.setattr(export_queue, "show", lambda *args: (report, None))
    monkeypatch.setattr(export_queue, "inspect", lambda *args: ((), report["box"], [], "active", None))
    with pytest.raises(ValueError):
        export_queue.cancel(st, 1, 2, "Example.mp4", "yes")
    for rows in ([], [{"job": 5}], [{"job": 2}, {"job": 3}], [{"job": 2, "row": 201}]):
        monkeypatch.setattr(export_queue, "progress", lambda *args: rows)
        with pytest.raises(gui.StudioError):
            export_queue.cancel(st, 1, 2, "Example.mp4", True)
    st._send.assert_not_called()


def batch(tmp_path):
    folder = tmp_path / "Batch"
    files = [str(folder / f"Batch_clip{i}.mp4") for i in (1, 2, 3)]
    return dict(job=7, status="exporting", output=str(folder), output_folder=str(folder),
                started=1234, fragment_count=len(files), outputs=files)


@pytest.mark.parametrize("reason", ["absent", "partial", "extra", "order", "wrong", "both", "count", "folder"])
def test_batch_requires_all_numbered_paths_in_order(tmp_path, reason):
    item = batch(tmp_path)
    paths = list(item["outputs"])
    if reason == "absent":
        paths = None
    elif reason == "partial":
        paths.pop()
    elif reason == "extra":
        paths.append(paths[0])
    elif reason == "order":
        paths.reverse()
    elif reason == "wrong":
        paths[1] = paths[0]
    elif reason == "both":
        paths[2] = item["outputs"][2] = str(tmp_path / "outside.mp4")
    elif reason == "count":
        item["fragment_count"] = True
    else:
        item["output_folder"] = str(tmp_path)
    with pytest.raises(gui.StudioError):
        export_queue.check_outputs(item, paths)


def test_no_batch_consent_for_single_file():
    with pytest.raises(ValueError):
        export_queue.check_outputs({"output": "test.mp4"}, ["test.mp4"])


@pytest.mark.parametrize("confirm,done", [(True, False), (False, False), (True, True)])
def test_batch_result_checks_numbered_files_without_removing_them(monkeypatch, tmp_path, confirm, done):
    from pathlib import Path

    item = batch(tmp_path)
    paths = item["outputs"]
    folder = Path(item["output"])
    folder.mkdir()
    Path(paths[0]).write_bytes(b"already present")
    other = folder / "unrelated.txt"
    other.touch()
    state = (10, 20, 30, (8,), (0, 0, 1000, 800), ((10, 10, 50, 50),))
    monkeypatch.setattr(export_queue.ui, "identity", lambda st: state)
    monkeypatch.setattr(export_queue.time, "sleep", lambda _: None)
    if done:
        item["status"] = "done"
    monkeypatch.setattr(gui, "export_jobs", lambda job: [item] if done or not confirm else [])
    result = export_queue.check_cancel(None, 8, state, 7, str(folder), confirm, paths)
    assert result["outputs"] == paths and result["fragment_count"] == 3
    if done:
        assert result["status"] == "finished_during_confirmation"
    elif confirm:
        assert result["status"] == "cancelled" and not result["local_file_available"]
        assert result["remaining_outputs"] == paths[:1]
    else:
        assert result["status"] == "preview"
    assert other.exists() and Path(paths[0]).read_bytes() == b"already present"


def test_changed_job_before_confirmation_never_clicks_confirm(tmp_path, monkeypatch):
    from unittest.mock import Mock

    item = batch(tmp_path)
    st = Mock()
    state = (1, 2, 3)
    box = (20, 10, 365, 432)
    report = {"box": box}
    row = dict(job=7, label="Batch(3clips)", row=107)
    calls = iter([item, item, dict(item, started=999)])
    monkeypatch.setattr(export_queue, "checked_job", lambda *args: next(calls))
    monkeypatch.setattr(export_queue, "show", lambda *args: (report, None))
    monkeypatch.setattr(export_queue, "inspect", lambda *args: (state, box, [], "active", None))
    monkeypatch.setattr(export_queue, "progress", lambda *args: [row])
    monkeypatch.setattr(export_queue, "trash_icon", lambda *args: True)
    monkeypatch.setattr(export_queue.ui, "identity", lambda st: state)
    monkeypatch.setattr(export_queue.time, "sleep", lambda _: None)
    monkeypatch.setattr(export_queue, "remove_prompt", lambda *args: (state, []))
    with pytest.raises(gui.StudioError, match="job changed"):
        export_queue.cancel(st, 1, 7, item["output"], True, item["outputs"])
    st._send.assert_called_once_with(3, 327, 137)
