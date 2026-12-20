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
