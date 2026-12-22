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
