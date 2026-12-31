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
