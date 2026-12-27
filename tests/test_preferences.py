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


def test_environment_check_matches_notice_and_both_labels():
    boxes = [(138, 279, 226, 307), (242, 279, 330, 307), (367, 169, 439, 197)]
    items = [{"box": box, "role": "Button", "enabled": True} for box in boxes]
    lines = [("DJIStudiosereiniciaráycomprobaráautomáticamenteelentornodefuncionamiento.", (140, 148, 324, 218)),
             ("EIproyectoseguardaráautomáticamente", (156, 224, 312, 255))]
    captions = [("Cancelar", (156, 287, 207, 298)), ("Reiniciar", (262, 288, 310, 298))]
    assert prefs.restart_buttons(items, lines, captions) == ((182, 293), (286, 293))
    for buttons, prompt, labels in [
        (items[1:], lines, captions), (items, lines[1:], captions), (items, lines, captions[:1]),
        (items, lines, [("Reiniciar", captions[0][1]), ("Cancelar", captions[1][1])]),
    ]:
        with pytest.raises(gui.StudioError):
            prefs.restart_buttons(buttons, prompt, labels)


@pytest.mark.parametrize("pid,processes,jobs,project", [
    (2, [10], [], {}), (1, [10, 11], [], {}), (1, [10], [(23,)], []), (1, [10], [], {"a": 1})
])
def test_environment_check_blocks_busy_or_changed_project(monkeypatch, pid, processes, jobs, project):
    from types import SimpleNamespace

    monkeypatch.setattr(prefs.draft, "open_project_ids", lambda require_explicit: [pid])
    monkeypatch.setattr(prefs.draft, "studio_processes", lambda: [SimpleNamespace(pid=p, ppid=lambda: 0) for p in processes])
    monkeypatch.setattr(prefs.draft, "_db_rows", lambda sql: jobs)
    monkeypatch.setattr(prefs.draft, "load", lambda pid: (None, project))
    monkeypatch.setattr(prefs.draft, "summarize", lambda data: data)
    with pytest.raises(gui.StudioError):
        prefs.check_idle(1, 10, {})


def test_only_the_versioned_child_and_its_own_launcher_count_as_one(monkeypatch):
    from types import SimpleNamespace

    parent = SimpleNamespace(pid=8, exe=lambda: "app/DJI Studio.exe")
    child = SimpleNamespace(pid=9, ppid=lambda: 8, exe=lambda: "app/1.2.46.36626/DJI Studio.exe")
    monkeypatch.setattr(prefs.draft, "studio_processes", lambda: [parent, child])
    assert prefs.single_instance(9)
    parent.exe = lambda: "other/DJI Studio.exe"
    assert not prefs.single_instance(9)
    parent.exe = lambda: "app/DJI Studio.exe"
    child.ppid = lambda: 7
    assert not prefs.single_instance(9)


def test_only_a_fresh_completed_diagnostic_can_report_success(tmp_path):
    ini = tmp_path / "setting.ini"
    ini.write_text("[General]\nlast_detected_date=old\ndetect_spend_time=3400\n"
                   "detect_result=success\ndetect_started=true\nstart_by_detect=true\n", encoding="utf-8")
    before = prefs.detection_snapshot(ini)
    assert prefs.detection_report(before) == {"last_result": "success"}
    assert prefs.detection_report(before, before) == {"check_result": "unverified"}
    repeat = (before[0], "3500", *before[2:])
    assert prefs.detection_report(repeat, before) == {"check_result": "success"}
    after = ("new", *before[1:])
    assert prefs.detection_report(after, before) == {"check_result": "success"}
    for i, bad in enumerate([None, "bad", "unexpected", "false", None]):
        incomplete = list(after)
        incomplete[i] = bad
        assert prefs.detection_report(incomplete, before) == {"check_result": "unverified"}


def test_environment_action_validation_precedes_ui_access():
    from dji360 import server

    for args in ({"section": "cache"}, {"section": "environment", "keep_open": True},
                 {"section": "environment", "enabled": False}):
        with pytest.raises(server.ToolError, match="Use environment_check alone"):
            server.dji_global_settings(1, environment_check="restart", **args)


@pytest.mark.parametrize("top", [93, 236])
@pytest.mark.parametrize("field,x,unit,n", [("age_days", 359, "días", 30), ("limit_gb", 366, "GB", 5)])
def test_cache_limits_require_the_native_unit_and_unique_field(top, field, x, unit, n):
    from unittest.mock import Mock

    view = Mock()
    box = (x, top+36, x+48, top+60)
    item = dict(role="Edit", box=box, value=str(n))
    view.ocr.return_value = [(unit, ())]
    assert prefs.cache_limit(view, [item], None, top) == (box, {field: n})
    for text in ("", "0.5", "-1", "3e2", "30 GB"):
        assert prefs.cache_limit(view, [dict(item, value=text)], None, top) == (box, {})
    with pytest.raises(gui.StudioError, match="Ambiguous"):
        prefs.cache_limit(view, [item, item], None, top)
    view.ocr.return_value = [("MB", ())]
    assert prefs.cache_limit(view, [item], None, top) == (box, {})
    assert prefs.cache_limit(view, [], None, top) == (None, {})


def test_usage_includes_the_last_letter_of_three_digit_megabytes():
    from unittest.mock import Mock

    view = Mock()
    view.ocr.return_value = [("123.9MB", ())]
    assert prefs.usage(view, None, 149) == "123.9MB"
    assert all(c.args[0] == (209, 136, 270, 162) for c in view.ocr.call_args_list)


@pytest.mark.parametrize("index,y", [(0, 93), (1, 236)])
@pytest.mark.parametrize("choice", [None, 0, 1, 2, "stale", "blocked"])
def test_cache_menu_only_selects_a_validated_row(monkeypatch, index, y, choice):
    from unittest.mock import Mock, call

    dialog = Mock()
    view = dialog.view
    controls = [dict(role="ComboBox", name=mode, box=(215, top, 439, top+28), enabled=True)
                for top, mode in [(93, "off"), (236, "size")]]
    view.dialogs.return_value = [Mock()]
    view.rel.return_value = (215, y+32, 439, y+132)
    view.overlay.return_value = None
    monkeypatch.setattr(prefs.ui, "controls", lambda *_: [(item, Mock()) for item in controls])
    monkeypatch.setattr(prefs.ui, "identity", lambda *_: dialog.state)
    monkeypatch.setattr(prefs.ui, "surface", lambda *_: view)
    monkeypatch.setattr(prefs.time, "sleep", lambda *_: None)
    labels = ["off", "size", "age"]
    second = labels[::-1] if choice == "stale" else labels
    monkeypatch.setattr(prefs, "cache_choices", Mock(side_effect=[labels, second]))
    guard = Mock()
    if choice == "blocked":
        guard.side_effect = gui.StudioError("project changed")
    arrow = call(view.hwnd, 423, y+14, hover=.15)
    if choice in ("blocked", "stale"):
        with pytest.raises(gui.StudioError):
            prefs.cache_menu(dialog, controls, index, select=1, guard=guard)
        assert view._send.call_args_list == [arrow, arrow]
    elif choice is None:
        assert prefs.cache_menu(dialog, controls, index) == labels
        assert view._send.call_args_list == [arrow, arrow]
    else:
        assert prefs.cache_menu(dialog, controls, index, select=choice, guard=guard) == labels
        guard.assert_called_once_with(labels)
        assert view._send.call_args_list == [arrow, call(view.hwnd, 340, y+50+32*choice, hover=.14)]
