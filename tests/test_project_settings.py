import pytest

from dji360 import project_settings as settings


def test_name_check_matches_only_requested_project():
    names = {3: "A", 4: "B"}
    settings.validate(names, 3, None, None)
    settings.validate(names, 3, "A", "A")
    settings.validate(names, 3, "A", "Café de tarde")
    for args in ((5, None, None), (3, None, "C"), (3, "B", "C"), (3, "A", "b")):
        with pytest.raises(ValueError):
            settings.validate(names, *args)


@pytest.mark.parametrize("name", ["", " C", "C ", "C.", "A/B", "A\\B", "C:Name", "A\nB", "A"*65, "\U0001f600"])
def test_name_rejected_before_typed_input(name):
    with pytest.raises(ValueError):
        settings.validate({1: "A"}, 1, "A", name)


def test_ratio_ocr_variants_do_not_match_wrong_numbers():
    assert all(settings.matches_ratio(x, "9:16") for x in ("9:16", "9.16", "9-16", "916"))
    assert not settings.matches_ratio("18:9", "16:9")
    assert not settings.matches_ratio("3:4", "4:3")
    assert not settings.matches_ratio("16:9", "9:16")


def test_new_project_requires_new_unique_name():
    settings.validate_name({}, "New")
    with pytest.raises(ValueError):
        settings.validate_name({1: "NEW"}, "new")


def test_first_empty_video_track_is_accepted_only_on_initial_save():
    before = {"tracks": [], "markers": [], "ratio": [9, 16]}
    track = {"track": 0, "id": "new", "type": 1, "muted": False, "volume": 1, "clips": []}
    after = dict(before, tracks=[track])
    assert settings.settings_match(before, before)
    assert settings.settings_match(before, after)
    assert not settings.settings_match(after, before)
    assert not settings.settings_match(before, dict(after, ratio=[16, 9]))
    assert not settings.settings_match(before, dict(after, markers=[1]))
    for changes in ({"clips": [1]}, {"muted": True}, {"type": 2}, {"volume": .5}, {"id": ""}):
        assert not settings.settings_match(before, dict(before, tracks=[dict(track, **changes)]))


def test_create_button_is_unique_and_on_the_home_header():
    words = [("a", (1159, 123, 1179, 143)), ("Crear", (1193, 125, 1244, 141)),
             ("proyecto", (1251, 127, 1335, 146))]
    assert settings.create_point(words, 2275) == (1264, 135)
    for found in (words[:2], words+words, words[:2]+[("proyecto", (1251, 203, 1335, 225))]):
        with pytest.raises(settings.gui.StudioError):
            settings.create_point(found, 2275)
    with pytest.raises(settings.gui.StudioError):
        settings.create_point(words, 1600)


def test_one_new_tab_must_match_the_only_new_project():
    original = {3: "A"}
    current = {3: "A", 4: "B"}
    assert settings.created(original, current, [4]) == 4
    assert settings.created(original, current, [5]) is None
    assert settings.created(original, current, []) is None
    assert settings.created(original, original, [4]) is None
    for new, ids in [({4: "B"}, [4]), ({**current, 5: "C"}, [4]), (current, [3]),
                     (current, [4, 5]), ({3: "C", 4: "B"}, [4])]:
        with pytest.raises(settings.gui.StudioError):
            settings.created(original, new, ids)
