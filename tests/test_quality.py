import cv2
import numpy as np
import pytest

from dji360.quality import screen


def frames(jump=0, zoom=0, stretch=0):
    texture = np.random.default_rng(42).integers(0, 256, (360, 640), dtype=np.uint8)
    for i in range(14):
        scale = 1 + i * zoom
        horizontal = scale + i * stretch
        x = i + (jump if i >= 7 else 0)
        matrix = np.float32([[horizontal, 0, x + 320*(1-horizontal)], [0, scale, 180*(1-scale)]])
        yield cv2.warpAffine(texture, matrix, (640, 360))


def test_jump_and_cut():
    result = screen(frames(jump=5), 30, 2)
    assert result["review"][0]["kind"] == "jerk"
    assert result["review"][0]["t"] == 2.233
    result = screen(frames(jump=5), 30, 2, [2.233])
    assert not result["review"]
    assert result["excluded_cuts"] == [2.233]
    assert not result["unmeasured_pairs"]


def test_stretch_vs_zoom():
    assert not screen(frames(zoom=0.003), 30)["review"]
    assert screen(frames(stretch=0.004), 30)["event_counts"]["uneven_scale"] > 0


def test_no_texture_is_not_a_pass():
    blank = np.zeros((200, 320), np.uint8)
    assert screen([blank]*8, 30)["unmeasured_pairs"] == 7
    with pytest.raises(ValueError):
        screen([blank], 30)
