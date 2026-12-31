from PIL import Image, ImageDraw
import pytest

from dji360 import audio_layers as layers, gui


def tracks():
    def clip(key, a, b):
        return dict(clip_id=key, timeline=[a, b], type="VideoClip" if key.isdigit() else "AudioClip")

    return [[clip("1", 0, 4), clip("2", 4, 25)],
            [clip("a", 1, 6), clip("b", 7, 12), clip("c", 16, 21)],
            [clip("d", 10, 15)], [clip("e", 11, 16)]]


@pytest.mark.parametrize("names", ["aa", "ca", "ec", "ac", "d2", "z"])
def test_layer_ids_must_be_ordered_and_consecutive_per_track(names):
    with pytest.raises(ValueError):
        layers.indices(tracks(), list(names))


@pytest.mark.parametrize("names", ["de", "bd", "bde", "2bde", "ab", "e", "cde"])
def test_rectangle_hits_only_requested_rows_and_clips(names):
    rows = tracks()
    top = 120
    image = Image.new("RGB", (880, 500), "#19191a")
    desired = layers.indices(rows, list(names))
    (x, y), (r, b) = layers.marquee(image, top, rows, desired, 30)
    assert r >= x+12 and b > y
    hits = []
    for i, row in enumerate(rows):
        start = top-3 if not i else top+81+68*(i-1)
        if b < start or y > start+(72 if not i else 56):
            continue
        for c in row:
            left, right = [84+t*30 for t in c["timeline"]]
            if left < r and right > x:
                hits.append(c["clip_id"])
    assert hits == list(names)


def test_refuse_rectangle_across_another_sound_or_nonempty_start():
    rows = tracks()
    image = Image.new("RGB", (880, 500), "#19191a")
    with pytest.raises(gui.StudioError, match="rectangle"):
        layers.marquee(image, 120, rows, layers.indices(rows, ["b", "e"]), 30)
    with pytest.raises(gui.StudioError, match="rectangle"):
        layers.marquee(Image.new("L", image.size, 200), 120, rows, [5, 6], 30)


def test_layer_positions_must_match_ruler_and_saved_times(monkeypatch):
    im = Image.new("RGB", (880, 500), "#19191a")
    draw = ImageDraw.Draw(im)
    rows = tracks()
    for i, row in enumerate(rows[1:]):
        y = 201+68*i
        for clip in row:
            a, b = [84+t*30 for t in clip["timeline"]]
            draw.rounded_rectangle((a, y, b-1, y+55), radius=4, fill=(46, 39, 109))
    data = [dict(clips=row) for row in rows]
    points = [(56, 153), (56, 229), (56, 297), (56, 365)]
    monkeypatch.setattr(layers.timeline, "layer_speakers", lambda *a: points)
    boxes = [(92, 120, 104, 134), (212, 120, 224, 134)]
    bands, density = layers.inspect(im, boxes, data, 1)
    assert len(bands) == 5 and abs(density-30) < .1
    data[2]["clips"][0]["timeline"] = [9, 14]
    with pytest.raises(gui.StudioError, match="timeline"):
        layers.inspect(im, boxes, data, 1)


@pytest.mark.parametrize("start,end", [(True, False), (False, True), (True, True)])
def test_fades_do_not_shorten_visible_audio_bands(start, end):
    from dji360 import framing

    im = Image.new("RGB", (880, 400), "#19191a")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((429, 154, 600, 209), radius=3, fill=(46, 39, 109), outline="white", width=2)
    if start:
        d.polygon([(431, 175), (497, 175), (431, 204)], fill=(12, 12, 22))
    if end:
        d.polygon([(598, 175), (532, 175), (598, 204)], fill=(12, 12, 22))
    (x, y), active = framing.soundtrack_band(im, 154)
    assert active and abs(x-514) <= 1 and y == 182
