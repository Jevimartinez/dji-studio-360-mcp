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
