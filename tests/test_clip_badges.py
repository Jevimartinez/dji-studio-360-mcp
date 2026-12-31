from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import clip_badges as cb, gui


def scene(monkeypatch, *, flat=False, speed=.5):
    st = Mock()
    st.shot.return_value = Image.new("RGB", (1920, 1032))
    monkeypatch.setattr(cb.effects, "catalog", lambda _: [dict(name="Videotape", preset="FT_OldVhs")])
    clip = dict(type="VideoClip" if flat else "PanoramaVideo", view_mode="free view", speed_type=1,
                speed=speed, effect=dict(enabled=True, linked=True, preset="FT_OldVhs"),
                dashboard=dict(enabled=True, linked=True, template="general"))
    buttons = [dict(enabled=i != 4, box=(106+100*i, 839, 203+100*i, 853))
               for i in range(int(flat), 5)]
    return st, clip, buttons


def read(st, clip, buttons):
    return cb.locate(st, buttons, [clip], 0, [buttons[0]["box"]])


@pytest.mark.parametrize("flat", [True, False])
def test_badges_use_each_shots_own_labels(monkeypatch, flat):
    st, clip, buttons = scene(monkeypatch, flat=flat)
    words = ["Vista libre", "EfectosVideotape", "PaneldeinstrumentosGeneral", "Velocidad05x"]
    st.ocr.side_effect = [[(word, ())] for word in words[int(flat):]]
    result = read(st, clip, buttons)
    assert list(result) == ["video", "effects", "dashboard", "speed"][int(flat):]
    assert result["effects"] == (buttons[int(not flat)]["box"], False)
    assert st.ocr.call_count == len(buttons)-1


def test_do_not_guess_a_clipped_name_or_disabled_effect(monkeypatch):
    st, clip, buttons = scene(monkeypatch)
    clip["effect"]["enabled"] = False
    st.ocr.side_effect = [[(word, ())] for word in ["Free View", "Effects Videotape", "Dashboard G...", "Speed 5x"]]
    assert list(read(st, clip, buttons)) == ["video"]


def test_duplicate_labels_wrong_clip_and_missing_terminator(monkeypatch):
    st, clip, buttons = scene(monkeypatch)
    st.ocr.return_value = [("Effects Videotape", ())]
    with pytest.raises(gui.StudioError, match="Ambiguous"):
        read(st, clip, buttons)
    with pytest.raises(gui.StudioError, match="match timeline"):
        read(st, clip, buttons[:-1])
    with pytest.raises(gui.StudioError, match="match timeline"):
        cb.locate(st, buttons, [clip], 0, [buttons[1]["box"]])


def test_moved_badge_never_receives_click():
    obj = Mock()
    obj.read.side_effect = [dict(video=((106, 839, 165, 853), False)), {}]
    with pytest.raises(gui.StudioError, match="Studio changed"):
        cb.Badges.open(obj, "video")
    obj.st._send.assert_not_called()


@pytest.mark.parametrize("code,label", [
    (1, "Personalizado"), (2, "Montaje"), (3, "Momento heroico"), (4, "Tiempo bala"),
    (5, "Saltar"), (6, "Entrada rápida"), (7, "Salida rápida")
])
def test_variable_speed_badge_matches_full_preset_or_selected_handle(monkeypatch, code, label):
    st, clip, buttons = scene(monkeypatch)
    clip.update(speed_type=3, curve_type=code, curve_speeds=[dict(t=0, rate=1), dict(t=8, rate=1)])
    for name in (label, "Personalizado"):
        st.ocr.side_effect = [[], [], [], [("Velocidadvariable"+name, ())]]
        assert list(read(st, clip, buttons)) == ["speed"]
    st.ocr.side_effect = [[], [], [], [("Velocidadvariable"+label[:3]+"...", ())]]
    assert read(st, clip, buttons) == {}


@pytest.mark.parametrize("choices,expected", [
    ([True, False], "jump"), ([False, True], "custom"), ([True, True], None), ([False, False], None)
])
def test_saved_preset_is_distinct_from_highlighted_tile(monkeypatch, choices, expected):
    from dji360 import speed_graph

    monkeypatch.setattr(cb.ui, "_preset_point", Mock(return_value=(123, 123)))
    monkeypatch.setattr(cb.ui, "preset_active", Mock(side_effect=choices))
    if expected is None:
        with pytest.raises(gui.StudioError):
            speed_graph.highlighted_preset(None, [], "jump", .4)
    else:
        assert speed_graph.highlighted_preset(None, [], "jump", .4) == expected


@pytest.mark.parametrize("reason", ["ok", "raised", "too_high", "partial", "missing", "ambiguous", "next_clip", "no_dots", "solid"])
def test_more_button_requires_three_dots_inside_exactly_one_edge(reason):
    image = Image.new("RGB", (440, 200), "#16376a")
    boxes = [(106, 53, 164, 67)]
    if reason == "next_clip":
        boxes.append((270, 53, 328, 67))
    for y in range(53, 118):
        if reason != "missing":
            image.putpixel((280, y), (238,)*3)
        if reason == "ambiguous":
            image.putpixel((197, y), (238,)*3)
    if reason != "no_dots":
        for x in range(265, 278) if reason == "solid" else (268, 271, 274):
            y = {"raised": 59, "too_high": 58, "partial": 59 if x == 271 else 60}.get(reason, 60)
            image.putpixel((x, y), (190,)*3)
    if reason in ("ok", "raised"):
        assert cb.more_button(image, boxes, 0) == (271, 60)
    else:
        with pytest.raises(gui.StudioError):
            cb.more_button(image, boxes, 0)


@pytest.mark.parametrize("case", ["ok", "duplicate", "wrong_rate", "wrong_filter", "missing_title", "no_border", "fractional", "soft", "dim"])
def test_overflow_rows_require_heading_spacing_and_saved_resources(monkeypatch, case):
    st, clip, _ = scene(monkeypatch, speed=2)
    clip["filter"] = dict(enabled=True, linked=True, resource="FT_StyleAir08")
    image = Image.new("RGB", (640, 320), "#141414")
    if case != "no_border":
        for x in range(266, 420):
            value = {"soft": 49, "fractional": 55, "dim": 55}.get(case, 68)
            image.putpixel((x, 175), (value,)*3)
            if case in ("fractional", "soft"):
                image.putpixel((x, 50), (52,)*3)
            if case == "fractional":
                image.putpixel((x, 174), (35,)*3)
    info = [("Other" if case == "missing_title" else "Efecto ya aplicado", (246, 60, 333, 71))]
    st.ocr.side_effect = [info,
        [("Filtro:A02" if case == "wrong_filter" else "Filtro:AOI", (266, 89, 310, 99))],
        [("Velocidad:4x" if case == "wrong_rate" else "Velocidad:2x", (266, 121, 332, 131))],
        [("Velocidad:2x" if case == "duplicate" else "Panel de instrumentos: General", (266, 153, 418, 163))]]
    if case in ("duplicate", "missing_title", "no_border", "dim"):
        with pytest.raises(gui.StudioError):
            cb.more_rows(st, image, (223, 60), clip)
    else:
        count, result = cb.more_rows(st, image, (223, 60), clip)
        assert count == 3 and result["dashboard"] == (284, 158)
        assert ("adjust" in result) == (case != "wrong_filter")
        assert ("speed" in result) == (case != "wrong_rate")


@pytest.mark.parametrize("reason", ["ok", "missing_controls", "changed"])
def test_hidden_adjust_tab_requires_native_filter_controls(monkeypatch, reason):
    from dji360 import filters

    st = Mock(s=.4)
    st.shot.return_value = Image.new("RGB", (1920, 1032))
    controls = [(dict(role="CheckBox", name="Filtro"), Mock())]
    monkeypatch.setattr(cb.ui, "controls", lambda st: controls)
    monkeypatch.setattr(cb.ui, "_sections", lambda st, image: {"speed": (20, 10, 70, 30)})
    monkeypatch.setattr(cb.ui, "_header", lambda st: (1623, 0, 1915, 80))
    monkeypatch.setattr(cb.ui, "inspector_switch", lambda *args: None)
    monkeypatch.setattr(cb.ui, "speed_visible", lambda *args: False)
    monkeypatch.setattr(cb.ui, "editor", lambda *args: "other" if reason == "changed" else "editor")
    probe = Mock(return_value=(1623, True, 80), side_effect=gui.StudioError if reason == "missing_controls" else None)
    monkeypatch.setattr(filters, "controls", probe)
    if reason == "ok":
        assert cb.ui.inspector_status(st, 1, "editor")["section"] == "adjust"
    else:
        with pytest.raises(gui.StudioError):
            cb.ui.inspector_status(st, 1, "editor")
    probe.assert_called_once_with(st)


@pytest.mark.parametrize("case", ["changed", "absent", "moved"])
def test_more_menu_never_chooses_an_unverified_row(monkeypatch, case):
    menu = Mock()
    st = menu.st
    menu.anchor.return_value = (223, 60)
    menu.popup.side_effect = [True, False, False] if case == "changed" else [True]*3
    monkeypatch.setattr(cb.time, "sleep", Mock())
    monkeypatch.setattr(cb.ui, "identity", Mock())
    first = (1, {"speed": (284, 94)}) if case != "absent" else (1, {})
    monkeypatch.setattr(cb, "more_rows", Mock(side_effect=[first, (1, {"speed": (284, 126)})]))
    with pytest.raises(gui.StudioError):
        cb.MoreMenu.open(menu, "speed")
    assert st._send.call_count == (1 if case == "changed" else 2)
    assert all(c.args[1:] == (223, 60) for c in st._send.call_args_list)


@pytest.mark.parametrize("word,resource,match", [
    ("FiltroAOI", "FT_StyleAir08", True), ("Filter: A02", "FT_StyleAir06", True),
    ("Filtro BW01", "FT_StyleStyle", True), ("Free A01", "FT_StyleAir08", False),
    ("Filter A02", "FT_StyleAir08", False), ("Filtro A0...", "FT_StyleAir08", False),
    ("Filter A01", "local.cube", False),
])
def test_filter_badge_requires_linked_enabled_matching_resource(monkeypatch, word, resource, match):
    st, clip, buttons = scene(monkeypatch)
    clip["filter"] = dict(enabled=True, linked=True, resource=resource)
    for disabled in (None, "enabled", "linked"):
        if disabled:
            clip["filter"][disabled] = False
        st.ocr.side_effect = [[], [(word, ())], [], []]
        assert ("adjust" in read(st, clip, buttons)) == (match and disabled is None)
        if disabled:
            clip["filter"][disabled] = True


def test_filter_badge_verifies_inspector_resource_strength_and_switch(monkeypatch):
    from dji360 import filter_library, filters

    clip = {"filter": dict(strength=80, enabled=True, linked=True, resource="FT_StyleAir08")}
    preset = {"category": "aerial", "preset": "A01"}
    st = Mock()
    monkeypatch.setattr(filters, "controls", Mock(return_value=(123, True, 80)))
    monkeypatch.setattr(filter_library, "inspector_caption", Mock(return_value=("AOI", preset)))
    assert cb.verify_filter(st, clip) == {"filter": clip["filter"], "library_preset": preset}
    for enabled, strength, choice in [(False, 80, preset), (True, 81, preset), (True, 80, None),
                                     (True, 80, dict(preset, preset="A02"))]:
        filters.controls.return_value = (123, enabled, strength)
        filter_library.inspector_caption.return_value = ("AOI", choice)
        with pytest.raises(gui.StudioError):
            cb.verify_filter(st, clip)
