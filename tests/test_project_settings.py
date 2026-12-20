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
