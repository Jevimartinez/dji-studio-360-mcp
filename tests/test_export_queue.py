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
