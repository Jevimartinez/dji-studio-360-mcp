from datetime import date
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import export_history as history, gui


def panel():
    im = Image.new("RGB", (345, 422), "#333333")
    draw = ImageDraw.Draw(im)
    for x, y in ((92, 0), (103, 0), (97, -6), (97, 5), (95, -1), (97, 1), (100, -2)):
        im.putpixel((x, 125+y), (15, 225, 146))
    draw.rectangle((303, 120, 314, 129), outline="white")
    draw.line((310, 122, 314, 122), fill="white")
    return im


@pytest.mark.parametrize("x,y", [(97, 119), (303, 127), (314, 125), (311, 122), (306, 129)])
def test_folder_requires_complete_outline_and_finished_mark(x, y):
    im = panel()
    assert [n for n in range(90, 370) if history.icons(im, n)] == [125]
    im.putpixel((x, y), (0, 0, 0))
    assert not history.icons(im, 125)


@pytest.mark.parametrize("text,valid", [
    ("Hoy09:00:12", True), ("Today09:00:12", True), ("202607030900:12", True),
    ("20260703", False), ("202607030900:13", False), ("09:00:12", False), ("Other09:00:12", False),
])
def test_timestamp_matches_full_second_and_day(text, valid):
    assert history.timestamp(text, "2026-07-03T09:00:12.123", date(2026, 7, 3)) is valid
    assert not history.timestamp("Hoy09:00:12", "2026-07-03T09:00:12", date(2026, 7, 4))


def test_history_rejects_duplicate_name_and_second(monkeypatch):
    item = dict(job=10, output="Test.mp4", status="done", started="2026-07-03T09:00:12.534",
                local_file_available=True)
    jobs = [item]
    monkeypatch.setattr(gui, "export_jobs", lambda n: jobs)
    st = Mock(s=.4)
    st.ocr.side_effect = lambda box, *args, **kw: [("Test.mp4" if box and box[0] == 90 else "202607030900:12",
                                                   (92, 80, 196, 93))]
    im = panel()
    assert history.visible(st, im) == [dict(job=10, label="Test.mp4", row=125, local_file_available=True)]
    jobs.append(dict(item, job=11))
    assert history.visible(st, im) == []
    st.s = .5
    assert history.visible(st, im) == []


@pytest.mark.parametrize("reason", ["unknown", "running", "missing", "changed", "bad_id"])
def test_invalid_job_never_opens_panel(tmp_path, monkeypatch, reason):
    path = tmp_path / "View.mp4"
    path.touch()
    item = dict(job=14, status="exporting" if reason == "running" else "done",
                output=str(path), local_file_available=reason != "missing")
    monkeypatch.setattr(gui, "export_jobs", lambda **kw: [] if reason == "unknown" else [item])
    monkeypatch.setattr(history.queue, "show", Mock())
    with pytest.raises((gui.StudioError, ValueError)):
        history.reveal(Mock(), 5, 0 if reason == "bad_id" else 14, "wrong" if reason == "changed" else str(path))
    history.queue.show.assert_not_called()


def test_moved_history_row_never_receives_click(monkeypatch):
    st = Mock()
    box = (1000, 32, 1345, 454)
    row = dict(job=7, row=125)
    monkeypatch.setattr(history, "target", lambda *args: ({}, "test.mp4"))
    monkeypatch.setattr(history.queue, "show", lambda *a: (dict(box=box, visible_history=[row]), None))
    monkeypatch.setattr(history.queue, "inspect", lambda *a: ((1, 2, 3), box, [], "history", panel()))
    monkeypatch.setattr(history, "visible", lambda *a: [dict(row, row=209)])
    with pytest.raises(gui.StudioError):
        history.reveal(st, 5, 7, "test.mp4")
    st._send.assert_not_called()


@pytest.mark.parametrize("folder", [True, False])
@pytest.mark.parametrize("mode", ["changed", "open", "new"])
def test_verify_explorer_before_and_after_click(monkeypatch, tmp_path, folder, mode):
    path = tmp_path / ("Rendered - clips" if folder else "Render.mp4")
    item = {"output_folder": str(path)} if folder else {}
    row = dict(job=7, row=125)
    st = Mock()
    box = (1000, 32, 1345, 454)
    state = (1, 2, 3)
    im = panel()
    st.shot.return_value.crop.return_value = im.copy()
    if mode == "changed":
        st.shot.return_value.crop.return_value.putpixel((303, 125), (0, 0, 0))
    monkeypatch.setattr(history, "target", lambda *args: (item, path))
    monkeypatch.setattr(history.queue, "show", lambda *a: (dict(box=box, visible_history=[row]), None))
    monkeypatch.setattr(history.queue, "inspect", lambda *a: (state, box, [], "history", im))
    monkeypatch.setattr(history.ui, "identity", lambda st: state)
    monkeypatch.setattr(history, "visible", lambda *a: [row])
    monkeypatch.setattr(history.time, "sleep", lambda _: None)
    verify = Mock(side_effect=[mode == "open", True])
    monkeypatch.setattr(history, "explorer_result", verify)
    if mode == "changed":
        with pytest.raises(gui.StudioError):
            history.reveal(st, 5, 7, str(path))
    else:
        result = history.reveal(st, 5, 7, str(path))
        assert result["opened_folder" if folder else "selected_path"] == str(path)
        assert result["status"] == ("already_visible" if mode == "open" else "verified")
    verify.assert_called_with(path, folder)
    if mode == "new":
        st._send.assert_called_once_with(3, 1309, 157, hover=.15)
        assert verify.call_count == 2
    else:
        st._send.assert_not_called()


def test_faint_time_needs_all_digits_even_on_second_read(monkeypatch):
    item = dict(job=2, output="Test.mp4", status="done", started="2026-07-03T09:00:12.100",
                local_file_available=True)
    monkeypatch.setattr(gui, "export_jobs", lambda n: [item])
    st = Mock(s=.4)
    st.ocr.side_effect = [[("Test.mp4", (92, 80, 196, 93))], [("20260703", ())], [("2026070309:00.12", ())]]
    assert history.visible(st, panel())[0]["job"] == 2
    st.ocr.side_effect = lambda box, *a, **k: [("Test.mp4" if box else "20260703", (92, 80, 196, 93))]
    assert not history.visible(st, panel())


@pytest.mark.parametrize("confirm,revision", [(True, None), (True, "wrong"), (False, "0"*64), (1, "1"*64)])
def test_bad_removal_request_never_opens_queue(monkeypatch, confirm, revision):
    monkeypatch.setattr(history, "locate", Mock())
    with pytest.raises(ValueError):
        history.remove(Mock(), 5, 7, "video.mp4", confirm, revision)
    history.locate.assert_not_called()


@pytest.mark.parametrize("reason", ["duplicate", "pending", "wrong_id", "renamed", "started"])
def test_removal_requires_unique_label_across_queue(reason):
    item = dict(job=7, output="Test.mp4", started="2026-07-03T09:00:12")
    row = (7, "Test.mp4", 2, item["started"], 0, 0)
    history.unique_record(item, [row])
    bad = [row]
    if reason == "duplicate":
        bad.append((4, "other/T est.MP4", 2, "2024-07-03T09:00:12", 0, 0))
    elif reason == "pending":
        bad.append((5, "running.mp4", 1, item["started"], 0, 0))
    elif reason == "wrong_id":
        bad = [(8, *row[1:])]
    elif reason == "renamed":
        bad = [(7, "other/Test.mp4", *row[2:])]
    else:
        bad = [(*row[:3], "old", 0, 0)]
    with pytest.raises(gui.StudioError):
        history.unique_record(item, bad)


def trash_panel():
    im = panel()
    d = ImageDraw.Draw(im)
    d.line((271, 120, 282, 120), fill="white")
    d.line((274, 119, 279, 119), fill="white")
    d.line([(273, 123), (273, 130), (280, 130), (280, 123)], fill="white")
    return im


@pytest.mark.parametrize("mode", ["removed", "row", "missing", "stale", "other_job", "timeout", "file"])
def test_history_preview_then_single_confirmed_press(monkeypatch, tmp_path, mode):
    path = tmp_path / "View.mp4"
    path.write_bytes(b"test")
    item = dict(job=14, status="done", output=str(path), started="2026-07-03T09:00:12")
    rows = [(14, str(path), 2, item["started"], 0, 0), (12, "earlier.mp4", 2, "old", 0, 0)]
    st = Mock()
    state, box, image = (1, 2, 3), (1000, 32, 1345, 454), trash_panel()
    st.shot.return_value.crop.return_value = image.copy()
    monkeypatch.setattr(history, "locate", lambda *a: (item, path, state, box, image, 125))
    monkeypatch.setattr(history, "target", lambda *a: (item, path))
    monkeypatch.setattr(history, "records", lambda: list(rows))
    monkeypatch.setattr(history.draft, "_local_storage_path", lambda p: p)
    monkeypatch.setattr(history.ui, "identity", lambda st: state)
    monkeypatch.setattr(history.time, "sleep", lambda _: None)
    if mode == "missing":
        image.putpixel((277, 120), (0, 0, 0))
        with pytest.raises(gui.StudioError):
            history.remove(st, 5, 14, str(path))
        st._send.assert_not_called()
        return
    preview = history.remove(st, 5, 14, str(path))
    assert preview["status"] == "preview"
    st._send.assert_not_called()
    if mode == "row":
        st.shot.return_value.crop.return_value.putpixel((277, 120), (0, 0, 0))
    if mode == "stale":
        rows.pop()
    if mode == "file":
        path.write_bytes(b"changed")
    if mode != "timeout":
        st._send.side_effect = lambda *a: rows.pop(1 if mode == "other_job" else 0)
    args = (st, 5, 14, str(path), True, preview["expected_revision"])
    if mode == "removed":
        result = history.remove(*args)
        assert result["status"] == "removed" and result["local_file_available"] is True
    else:
        with pytest.raises(gui.StudioError):
            history.remove(*args)
    if mode in ("row", "stale", "file"):
        st._send.assert_not_called()
    else:
        st._send.assert_called_once_with(3, 1277, 157)


@pytest.mark.parametrize("clock,valid", [("16:43:52", True), ("16:43:53", False), ("l6:43:52", False)])
def test_today_requires_separate_clock_if_first_digit_merged(monkeypatch, clock, valid):
    item = dict(job=2, output="Test.mp4", status="done", started=f"{date.today()}T16:43:52.100",
                local_file_available=True)
    monkeypatch.setattr(gui, "export_jobs", lambda n: [item])
    st = Mock(s=.4)

    def ocr(box, zoom, *, image):
        if box:
            return [("Test.mp4", (92, 80, 196, 93))]
        return [(clock if image.width == 76 else "Hoyl6:43:52", ())]

    st.ocr.side_effect = ocr
    assert bool(history.visible(st, panel())) is valid


def test_unique_batch_label_uses_folder_and_count():
    rows = [(9, "Trial", 2, "start", 1, 2)]
    item = dict(job=9, output="Trial", output_folder="Trial", fragment_count=2, started="start")
    history.unique_record(item, rows)
    with pytest.raises(gui.StudioError):
        history.unique_record(dict(item, fragment_count=1), rows)
