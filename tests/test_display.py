import pytest
from PIL import Image, ImageDraw

from dji360 import display, gui


def test_native_player_ratio_captions_can_lose_punctuation():
    lines = [(text, (10, 32*i, 30, 32*i+10)) for i, text in enumerate(("169", "916", "1:1", "43", "34"))]
    assert display.parse(lines, display.RATIOS, 1)["9:16"] == (20, 37)
    for malformed in (lines[1:], lines+lines, lines[:-1]+[("34", (10, 78, 30, 88))]):
        with pytest.raises(gui.StudioError):
            display.parse(malformed, display.RATIOS, 1)


def test_require_one_check_mark():
    im = Image.new("RGB", (200, 200), "#181818")
    marks = {"UHD": (20, 30), "HD": (20, 76), "SD": (20, 122)}
    with pytest.raises(gui.StudioError):
        display.checked(im, marks, 1)
    ImageDraw.Draw(im).line([(16, 75), (20, 79), (24, 73)], fill="white", width=2)
    assert display.checked(im, marks, 1) == "HD"
    ImageDraw.Draw(im).line([(16, 121), (20, 125), (24, 119)], fill="white", width=2)
    with pytest.raises(gui.StudioError):
        display.checked(im, marks, 1)


def test_do_not_mix_project_edits_and_preview_quality():
    with pytest.raises(ValueError):
        display.display(None, 1, "HD", "1:1")


def test_retry_only_the_initial_player_read(monkeypatch):
    attempts = []

    class LostSubscriber(Exception):
        pass

    def player(*args):
        attempts.append("read")
        if len(attempts) == 1:
            raise LostSubscriber
        return type("Paused", (), {"running": lambda self: False})()

    def menu(*args):
        attempts.append("menu")
        raise LostSubscriber

    monkeypatch.setattr(display, "COMError", LostSubscriber)
    monkeypatch.setattr(display, "Player", player)
    monkeypatch.setattr(display.time, "sleep", lambda _: None)
    monkeypatch.setattr(display.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(display.draft, "summarize", lambda _: {})
    monkeypatch.setattr(display, "menu", menu)
    with pytest.raises(LostSubscriber):
        display.display(None, 1, "HD", None)
    assert attempts == ["read", "read", "menu"]


@pytest.mark.parametrize("separator", [":", "-", ".", "•", ""])
def test_compact_ratio_menu_has_five_distinct_labels(separator):
    lines = [(text.replace(":", separator), (1292, 627+32*i, 1314, 637+32*i))
             for i, text in enumerate(display.RATIOS)]
    assert display.parse(lines, display.RATIOS, 1)["3:4"] == (1303, 760)


@pytest.mark.parametrize("bad", ["10", "189", "1:69", "16::9", "16.90", "16/9", "9:16"])
def test_compact_ratio_menu_never_guesses_digits_or_accepts_duplicate_choices(bad):
    lines = [(text, (10, 32*i, 30, 32*i+10)) for i, text in enumerate((bad, "916", "1:1", "43", "34"))]
    with pytest.raises(gui.StudioError):
        display.parse(lines, display.RATIOS, 1)
    assert not display.caption("H-D", "HD")


def test_report_reflow_ids_and_reject_unrelated_changes():
    prior = {"id": ({"timer": (464.76, 420.88, 340.8, 105.6, 0)}, "private")}
    reset = {"id": ({"timer": (0, 0, 426, 132, 0)}, "private")}
    assert display.dashboard_changes(prior, prior) == []
    assert display.dashboard_changes(prior, reset) == ["id"]
    for changed in ({}, {"id": ({}, "private")}, {"id": (prior["id"][0], "other")},
                    {"id": ({"timer": (0, 0, 426, 132, 1)}, "private")}):
        with pytest.raises(gui.StudioError, match="Dashboard") as error:
            display.dashboard_changes(prior, changed)
        assert "private" not in str(error.value)


def test_ratio_edit_reports_reset_after_reading_menu_again(monkeypatch):
    docs = iter([(1, {"ratio": [1, 1]}), (1, {"ratio": [4, 3]}), (1, {"ratio": [4, 3]})])
    player = type("Paused", (), {"running": lambda self: False})()
    monkeypatch.setattr(display, "Player", lambda *args: player)
    monkeypatch.setattr(display, "menu", lambda st, p, choices, want=None: "1:1" if want else "4:3")
    monkeypatch.setattr(display.time, "sleep", lambda _: None)
    monkeypatch.setattr(display.draft, "load", lambda _: next(docs))
    monkeypatch.setattr(display.draft, "summarize", dict)
    monkeypatch.setattr(display.draft, "backup", lambda _: "copy")
    monkeypatch.setattr(display.draft, "dashboard_controls", lambda doc, **kw: {
        "id": ({"date": (doc["ratio"][0], 38, 220, 92, 0)}, "private")})
    result = display.display(None, 1, None, "4:3")
    assert result["changed_dashboard_ids"] == ["id"] and "Undo" in result["warning"]
    assert result["status"] == "verified" and "private" not in str(result)
