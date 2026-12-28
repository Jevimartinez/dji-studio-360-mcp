from copy import deepcopy
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import gui, speed_menu as menu


@pytest.mark.parametrize("title,rate", [
    ("Lento 0.1x", .1), ("Lento 0,2×", .2), ("Slow 0.5x", .5),
    ("Normal1x", 1), ("Rápido1.5x", 1.5), ("Fast2x", 2), ("Rápido10x", 10),
])
def test_localized_rate(title, rate):
    assert [r for r in menu.RATES if menu.row_matches(title, r)] == [rate]


@pytest.mark.parametrize("title", ["Fast15x", "Rápido15x", "Normal1.0x", "1.5x", "Fast 1.5", "Slow 1.5x"])
def test_require_both_label_and_decimal_point(title):
    assert not menu.row_matches(title, 1.5)


def popup(*, marks=(2,), shift=0, override=None):
    st = Mock()
    image = Image.new("RGB", (1920, 1032))
    draw = ImageDraw.Draw(image)
    for i in marks:
        cy = 750+i*32
        draw.rectangle((525, cy-2, 528, cy+2), fill="white")
    st.shot.return_value = image
    names = ["Lento0.1x", "Lento0.2x", "Lento0.5x", "Normal1x", "Rápido1.5x", "Rápido2x", "Rápido10x"]
    if override is not None:
        names[1] = override

    def ocr(box, scale, image):
        i = (box[1]-736)//32
        cy = 750+i*32
        return [(names[i], (546+shift, cy-6, 599+shift, cy+5))]

    st.ocr.side_effect = ocr
    return st


BOX = (426, 839, 514, 853)


def test_all_seven_rows_before_selecting_one():
    points = menu.choices(popup(), BOX, .5)
    assert list(points) == list(menu.RATES)
    assert points[1.5] == (572, 877)


@pytest.mark.parametrize("args", [dict(marks=()), dict(marks=(3,)), dict(marks=(1, 2)), dict(shift=9),
                                  dict(override="Lento02x"), dict(override="Lento0.1x")])
def test_mismatched_popup(args):
    with pytest.raises(gui.StudioError):
        menu.choices(popup(**args), BOX, .5)


def test_rate_outside_menu_rejected_before_ui():
    with pytest.raises(ValueError):
        menu.menu(None, 1, "clip", 3.5)


def fixture(monkeypatch, rate=2):
    rows = [dict(id="shot", e=16000000), dict(id="other", s=16000000, e=20000000)]
    clips = [dict(clip_id="shot", speed=.5, speed_type=1, timeline=[0, 16]),
             dict(clip_id="other", speed=1, timeline=[16, 20])]
    nodes = [
        dict(id="track", __type__="Track", clips=rows),
        dict(id="shot", __type__="PanoramaVideo", parent_id="track", time_range=[0, 16000000],
             filters=[dict(k="SourceRangeFilter", v="speed")]),
        dict(id="other", __type__="VideoClip", parent_id="track", time_range=[16000000, 20000000]),
        dict(id="speed", __type__="SourceRangeFilter", parent_id="shot", speed_type=1, speed=.5,
             source_range=[16000000, 24000000]),
        dict(id="audio", __type__="AudioBasicFilter", parent_id="shot", disable=True),
        dict(id="path", __type__="PanoramaKeyframeGroup", pose=.12345),
    ]
    doc = dict(data=dict(nodes=nodes))
    saved = deepcopy(doc)
    now = saved["data"]["nodes"]
    end = int(8000000/rate)
    now[0]["clips"] = [dict(id="shot", e=end), dict(id="other", s=end, e=end+4000000)]
    now[1]["time_range"] = [0, end]
    now[2]["time_range"] = [end, end+4000000]
    now[3]["speed"] = rate
    if rate == 1:
        now[4].pop("disable")
    result = deepcopy(clips)
    result[0].update(speed=rate, timeline=[0, end/1e6])
    result[1].update(timeline=[end/1e6, end/1e6+4])
    monkeypatch.setattr(menu.draft, "summarize", lambda _: dict(tracks=[dict(clips=result)]))
    return doc, saved, clips, 0, rate, 30


@pytest.mark.parametrize("rate", menu.RATES)
def test_preserve_other_clip_and_allow_only_the_expected_rate_and_audio_flag(monkeypatch, rate):
    assert menu.verified(*fixture(monkeypatch, rate))


@pytest.mark.parametrize("index,change", [
    (0, {"extra": True}), (1, {"time_range": [0, 3900000]}), (2, {"extra": True}),
    (3, {"speed": 2.001}), (3, {"source_range": [16000000, 24000001]}),
    (4, {"disable": False}), (5, {"pose": .123451}),
])
def test_hidden_changes_cannot_pass_even_when_summary_is_expected(monkeypatch, index, change):
    args = fixture(monkeypatch)
    args[1]["data"]["nodes"][index].update(change)
    assert not menu.verified(*args)
