import pytest

from dji360 import gui, preferences as prefs


def test_ini_read_is_scoped_to_one_boolean(tmp_path):
    p = tmp_path / "setting.ini"
    key = "log_add_to_track"
    p.write_text("[Other]\nauto_log_restore_add_track=true\n", encoding="utf-8")
    assert prefs.persisted(p, key) is None
    p.write_text("[General]\nauto_log_restore_add_track=false\n[Other]\nauto_log_restore_add_track=true\n",
                 encoding="utf-8-sig")
    assert prefs.persisted(p, key) is False
    for extra in ("bad", "true\nauto_log_restore_add_track=false"):
        p.write_text("[General]\nauto_log_restore_add_track="+extra, encoding="utf-8")
        with pytest.raises(gui.StudioError):
            prefs.persisted(p, key)


@pytest.mark.parametrize("section,setting,enabled", [
    ("advanced", "usage_data", True), ("advanced", "quicklook", False),
    ("media", "hardware_encode", False), ("media", "log_preview", None),
    ("codecs", None, True), ("cache", "clear", True), ("bad", None, None),
])
def test_bad_request_stops_before_opening(section, setting, enabled):
    with pytest.raises(ValueError):
        prefs.change(None, 1, section, setting, enabled)


def test_log_switches_are_independent():
    rows = [{"role": "CheckBox", "enabled": True, "checked": y == 87, "box": (137, y, 169, y+28)}
            for y in (183, 115, 87)]
    current = prefs.checkboxes("media", rows)
    assert current["log_preview"] == {"enabled": True, "writable": True}
    assert current["log_add_to_track"] == {"enabled": False, "writable": True}
    with pytest.raises(gui.StudioError):
        prefs.checkboxes("media", rows[1:])
    rows[1]["box"] = (137, 116, 169, 144)
    with pytest.raises(gui.StudioError):
        prefs.checkboxes("media", rows)


def test_all_writable_keys_are_local_to_media_or_codecs():
    assert set(prefs.KEYS) == set(prefs.get_args(prefs.Setting))
    for section in ("media", "codecs"):
        for setting, _ in prefs.ROWS[section]:
            prefs.validate(section, setting, False)


def test_cache_menus_require_exact_enabled_controls():
    controls = [{"role": "ComboBox", "box": (215, y, 439, y+28), "enabled": True, "name": name}
                for y, name in [(93, "Off"), (236, "By size")]]
    assert prefs.cache_controls(controls[::-1]) == controls
    controls[1]["enabled"] = False
    with pytest.raises(gui.StudioError):
        prefs.cache_controls(controls)


@pytest.mark.parametrize("top", [93, 236])
def test_cache_report_matches_the_checkmark_and_visible_rows(top):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (468, 444), (70, 70, 70))
    draw = ImageDraw.Draw(image)
    rows = [top+36+32*i for i in range(3)]
    choices = [{"role": "ListItem", "box": (219, y, 435, y+28), "enabled": True} for y in rows]
    lines = [(label, (248, y+8, 320, y+20)) for y, label in zip(rows, ["Off", "Bysize", "Bytime"])]
    draw.line((230, rows[1]+13, 238, rows[1]+13), fill="white")
    assert prefs.cache_choices(choices[::-1], lines, image, top, "By size") == ["Off", "By size", "Bytime"]
    for items, texts, current in [(choices[:2], lines, "By size"), (choices, lines[:2], "By size"),
                                  (choices, lines, "Off")]:
        with pytest.raises(gui.StudioError):
            prefs.cache_choices(items, texts, image, top, current)
    draw.line((230, rows[0]+13, 238, rows[0]+13), fill="white")
    with pytest.raises(gui.StudioError):
        prefs.cache_choices(choices, lines, image, top, "By size")


@pytest.mark.parametrize("reads,expected", [
    (["1.2MB", "7.2MB", "7,2MB"], "7.2MB"),
    (["1.2MB", "12MB", "7.2MB"], None),
    (["12.2MBO"]*3, None), (["0B"]*3, "0B"),
])
def test_cache_size_requires_matching_reads(reads, expected):
    from unittest.mock import Mock

    view = Mock()
    view.ocr.side_effect = [[(s, ())] for s in reads]
    assert prefs.usage(view, None, 149) == expected
