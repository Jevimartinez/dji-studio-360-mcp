"""Cross-track marquee geometry must exclude neighbouring clips on both rows."""
import pytest
from PIL import Image, ImageDraw

from dji360 import framing as f, gui


def row(keys, times):
    return [{"clip_id": k, "type": "VideoClip" if k.isupper() else "AudioClip",
             "timeline": [a, b]} for k, (a, b) in zip(keys, times)]


def test_independent_contiguous_ranges():
    tracks = [row("ABC", [(0, 1), (1, 2), (2, 3)]), row("abc", [(0, 1), (1, 2), (2, 3)])]
    assert f.paired_indices(*tracks, list("ABab")) == [0, 1, 3, 4]
    assert f.paired_indices(*tracks, list("bc")) == [4, 5]
    assert f.paired_indices(*tracks, []) == []
    for bad in ["AaB", "aA", "Aac", "Abba", "ACb", "ABca", "ABA", "X", "Ax"]:
        with pytest.raises(ValueError):
            f.paired_indices(*tracks, list(bad))
    with pytest.raises(gui.StudioError):
        f.paired_indices(tracks[0], tracks[0], ["A"])
    with pytest.raises(ValueError):
        f.selection_indices(tracks[0], ["A", "C"])


@pytest.fixture
def scene():
    image = Image.new("RGB", (640, 380), (32, 32, 32))
    ImageDraw.Draw(image).rectangle((184, 231, 349, 286), fill=(46, 39, 109))
    boxes = [(92, 150, 104, 164), (242, 150, 254, 164)]
    tracks = [row("AB", [(0, 4.5), (4.5, 8.5)]), row("ab", [(3, 5), (5, 8)])]
    return image, boxes, tracks


@pytest.mark.parametrize("desired", [[0, 2], [1, 3], [0, 1, 2], [1, 2, 3], [0, 1, 2, 3], [2, 3], [3]])
@pytest.mark.parametrize("selected", [False, True])
def test_rectangle_hits_only_requested_clips(scene, desired, selected):
    image, boxes, rows = scene
    if selected:
        ImageDraw.Draw(image).rectangle((184, 231, 349, 286), outline="white", width=2)
    (x, y), (end, bottom) = f.paired_marquee(image, boxes, rows, desired)
    assert end > x and bottom == 259
    hits = [i for i, c in enumerate(rows[0]+rows[1])
            if (i >= 2 or y < 150) and x < 84+c["timeline"][1]*100/3 and end > 84+c["timeline"][0]*100/3]
    assert hits == desired


def test_unreachable_and_obscured_selections(scene):
    image, boxes, rows = scene
    with pytest.raises(gui.StudioError, match="rectangle"):
        f.paired_marquee(image, boxes, rows, [0, 3])
    draw = ImageDraw.Draw(image)
    draw.line((92, 20, 92, 220), fill="white")
    assert f.paired_marquee(*scene, [0, 2])[0][0] > 95
    draw.rectangle((0, 100, 639, 130), fill="white")
    with pytest.raises(gui.StudioError, match="rectangle"):
        f.paired_marquee(*scene, [0, 2])
    with pytest.raises(gui.StudioError, match="rectangle"):
        f.paired_marquee(image.crop((0, 0, 640, 300)), boxes, rows, [2, 3])


def test_one_panorama_and_audio_segments_with_a_gap(scene):
    image, _, _ = scene
    video = [{"clip_id": "p", "type": "PanoramaVideo", "timeline": [0, 9]}]
    audio = row("abc", [(3, 4.5), (5, 6.5), (6.5, 8)])
    ImageDraw.Draw(image).rectangle((234, 231, 250, 286), fill=(25, 25, 26))
    boxes = [(106, 150, 118, 164)]
    (x, y), (end, _) = f.paired_marquee(image, boxes, [video, audio], [0, 2])
    assert 234 < x < 298 and 251 < end < 300 and y < 150
    (x, y), (end, _) = f.paired_marquee(image, boxes, [video, audio], [1, 2])
    assert x < 234 and 251 < end < 300 and y > 286


def test_two_white_edges_at_a_cut_are_not_a_gap(scene):
    image, _, rows = scene
    draw = ImageDraw.Draw(image)
    draw.rectangle((184, 231, 349, 286), fill=(25, 25, 26))
    for lo, hi in [(184, 249), (251, 349)]:
        draw.rounded_rectangle((lo, 231, hi, 286), radius=4, fill=(46, 39, 109), outline="white", width=2)
    draw.line((250, 222, 250, 296), fill="white")
    assert [active for _, active in f.audio_bands(image, 231, rows[1])] == [True, True]
    draw.rectangle((248, 231, 252, 286), fill=(25, 25, 26))
    with pytest.raises(gui.StudioError, match="gap"):
        f.audio_bands(image, 231, rows[1])


def test_shifted_audio_is_not_a_match(scene):
    image, boxes, rows = scene
    rows[1][0]["timeline"][0] += .5
    with pytest.raises(gui.StudioError, match="position"):
        f.paired_marquee(image, boxes, rows, [0, 2])
