import pytest
from PIL import Image, ImageDraw

from dji360 import gui, playback


def test_timeline_edges_use_all_tracks_and_rational_fps():
    fps, edges = playback.timing({"fps": [30000, 1001], "tracks": [
        {"clips": [{"timeline": [0, 3.003]}, {"timeline": [3.003, 9.009]}]},
        {"clips": [{"timeline": [1.001, 3.003]}]}]})
    assert edges == [0, 30, 90, 270]
    assert playback.target("next_cut", None, None, 30, fps, edges) == 90
    assert playback.target("previous_cut", None, None, 90, fps, edges) == 30
    assert playback.target("seek", None, 9.009, 0, fps, edges) == 270
    assert playback.target("step", -10, None, 270, fps, edges) == 260


@pytest.mark.parametrize("command,frame,seconds", [
    ("seek", None, None), ("seek", 5, 1), ("seek", 271, None), ("step", -1, None),
    ("pause", 1, None), ("play", None, 0), ("seek", None, float("nan")), ("unknown", None, None)])
def test_invalid_motion(command, frame, seconds):
    with pytest.raises(ValueError):
        playback.target(command, frame, seconds, 0, 30, [0, 270])


def test_button_identification():
    im = Image.new("L", (24, 24), 30)
    draw = ImageDraw.Draw(im)
    with pytest.raises(gui.StudioError):
        playback.playing(im, (12, 12), 1)
    draw.rectangle((6, 4, 9, 20), fill=240)
    draw.rectangle((14, 4, 17, 20), fill=240)
    assert playback.playing(im, (12, 12), 1)
    draw.polygon([(5, 3), (20, 12), (5, 21)], fill=240)
    assert not playback.playing(im, (12, 12), 1)
