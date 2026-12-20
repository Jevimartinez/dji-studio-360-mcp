import pytest
from PIL import Image, ImageDraw

from dji360 import music_library as music


@pytest.mark.parametrize("library,category,query", [
    ("music", "nature", None), ("effects", "travel", None), ("local", None, "test"),
    ("effects", "nature", "wild"), ("music", None, "x"*81), ("music", None, "a\nb"),
    ("unknown", None, None), ("music", None, ""),
])
def test_reject_invalid_library_requests_before_ui(library, category, query):
    with pytest.raises(ValueError):
        music.browse(None, 1, library, category, query)


def test_audio_families_are_separate():
    assert len(music.CATEGORIES["music"]) == 8
    assert len(music.CATEGORIES["effects"]) == 7
    assert not music.CATEGORIES["local"]
    for group, categories in music.CATEGORIES.items():
        for category in categories:
            music.validate(group, category, None)


def test_visible_titles_and_times_follow_screen_rows():
    words = [("Rain", (235, 222, 259, 232)), ("Forest", (205, 223, 232, 234)),
             ("00:50", (205, 170, 233, 181)), ("Forest", (205, 148, 232, 159)),
             ("00:36", (205, 243, 233, 254)), ("Sound", (205, 294, 236, 304))]
    assert music.visible(words) == [{"title": "Forest", "duration": "00:50"},
                                    {"title": "Forest Rain", "duration": "00:36"},
                                    {"title": "Sound"}]


def test_category_highlight_does_not_count_an_adjacent_row():
    im = Image.new("RGB", (435, 600))
    ImageDraw.Draw(im).rectangle((35, 183, 41, 195), fill=(242, 36, 67))
    assert music.red(im, 190)
    assert not music.red(im, 226)
