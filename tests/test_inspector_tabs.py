"""Navigation across the horizontally scrolling inspector, including attached resources."""
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import dashboard, effects, gui, studio_ui as ui


def tabs(*names):
    return {name: (x, 50, x+42, 63) for name, x in zip(names, range(2010, 2260, 60))}


@pytest.mark.parametrize("names,goal,step", [
    (("effects", "dashboard"), "video", "effects"),
    (("speed", "effects", "dashboard"), "image", "speed"),
    (("beauty", "speed", "effects"), "video", "beauty"),
    (("image", "adjust", "beauty"), "video", "image"),
    (("video", "image", "adjust", "beauty"), "dashboard", "beauty"),
    (("adjust", "beauty", "speed"), "effects", "speed"),
    (("adjust", "beauty", "speed"), "audio", "adjust"),
    (("video", "audio", "adjust"), "audio", "audio"),
    (("video", "image", "adjust", "beauty"), "audio", None),
    (("speed",), "effects", None),
    ((), "video", None),
])
def test_walk_toward_target_with_optional_tabs(names, goal, step):
    assert ui._next_tab(tabs(*names), goal) == step


def test_reject_reversed_navigation_order():
    with pytest.raises(gui.StudioError):
        ui._next_tab(tabs("speed", "adjust"), "video")


@pytest.mark.parametrize("words,present", [
    (["Dashboard"], True), (["Panel", "de", "instrumentos"], True),
    (["Panel", "de", "inst"], True), (["Panel", "de", "instalación"], False),
    (["Panel", "de", "in"], False), (["Panel", "instrumentos"], False),
])
def test_spanish_dashboard_header(words, present):
    rows = [(word, (i*40, 50, i*40+35, 62)) for i, word in enumerate(words)]
    assert bool(list(ui._dashboard_words(rows))) is present
    if len(words) == 3:
        rows[1] = (words[1], (40, 72, 75, 84))
        assert not list(ui._dashboard_words(rows))


@pytest.mark.parametrize("prev,gap,tail,ok", [
    ("Velocidad", 22, "in", True), ("Velocidad", 22, "ins", True),
    ("Belleza", 22, "in", False), ("Velocidad", 48, "in", False), ("Velocidad", 22, "i", False),
])
def test_shortest_dashboard_caption_requires_adjacent_speed(prev, gap, tail, ok):
    words = [(prev, (10, 50, 90-gap, 62)), ("Panel", (90, 50, 120, 62)),
             ("de", (125, 50, 140, 62)), (tail, (145, 50, 155, 62))]
    assert bool(list(ui._dashboard_words(words))) is ok


def test_duplicate_dashboard_headers_are_ambiguous(monkeypatch):
    st = Mock()
    monkeypatch.setattr(ui, "_header", lambda _: (0, 30, 289, 79))
    st.ocr.return_value = [("Dashboard", (1, 50, 70, 61)), ("Dashboard", (75, 50, 150, 61))]
    with pytest.raises(gui.StudioError, match="Ambiguous"):
        ui._sections(st, None)


def control(name, pos, checked=False):
    return (dict(role="CheckBox", enabled=True, name=name, box=(*pos, 2160, 114), checked=checked), None)


@pytest.mark.parametrize("offset", [13, 21])
def test_inspector_origin_follows_actual_switch(monkeypatch, offset):
    st = Mock()
    st.rel.return_value = (810, 80, 1999-offset, 820)
    controls = [control("Efectos", (1999, 97)), control("Panel de instrumentos", (1999, 90), True)]
    monkeypatch.setattr(ui, "controls", lambda _: controls)
    assert effects.switch(st, {"enabled": False}) == (2006, 106)
    assert dashboard.switch(st) == (1978, True)
    with pytest.raises(gui.StudioError):
        effects.switch(st, {"enabled": True})
    controls.append(controls[0])
    with pytest.raises(gui.StudioError):
        effects.switch(st, {"enabled": False})
    st.rel.return_value = (810, 80, 1982, 820)
    assert dashboard.switch(st) is None


def editor(monkeypatch, steps):
    st = Mock(s=.4)
    st.ocr.return_value = []
    st.shot.return_value = Image.new("L", (2300, 100), 0)
    monkeypatch.setattr(ui, "editor", Mock(return_value=("fixed",)))
    monkeypatch.setattr(ui, "_sections", Mock(side_effect=steps))
    monkeypatch.setattr(ui, "_header", lambda _: (1986, 36, 2274, 79))
    monkeypatch.setattr(ui, "inspector_switch", Mock(return_value=None))
    monkeypatch.setattr(ui.time, "sleep", Mock())
    return st


def test_round_trip_from_far_end_requires_visible_target(monkeypatch):
    steps = [tabs(*names.split()) for names in ("effects dashboard", "speed effects dashboard",
             "beauty speed effects", "adjust beauty speed", "image adjust beauty", "video image adjust beauty")]
    st = editor(monkeypatch, steps)
    ImageDraw.Draw(st.shot.return_value).rectangle(steps[-1]["video"], fill=235)
    # Intermediate tabs have a different position in this mock image.
    for step in steps[:-1]:
        name = next(iter(step))
        step[name] = (2060, 50, 2095, 63)
    assert ui.inspector(st, 1, "video") == {"status": "verified", "section": "video"}
    assert st.click.call_count == 5


def test_badge_can_activate_panel_without_moving_strip(monkeypatch):
    st = editor(monkeypatch, [tabs("video", "image", "adjust")])
    ui.inspector_switch.return_value = {"checked": False}
    assert ui.inspector(st, 1, "dashboard")["status"] == "verified"
    st.click.assert_not_called()


def test_never_click_other_windows_or_keep_clicking_a_stuck_tab(monkeypatch):
    layout = tabs("speed", "effects")
    st = editor(monkeypatch, [layout, layout])
    with pytest.raises(gui.StudioError):
        ui.inspector(st, 1, "video")
    st.click.assert_called_once()
    st = editor(monkeypatch, [layout])
    ui.editor.side_effect = [(1,), (2,)]
    with pytest.raises(gui.StudioError, match="Studio changed"):
        ui.inspector(st, 1, "video")
    st.click.assert_not_called()


@pytest.mark.parametrize("name", ["effects", "dashboard"])
def test_status_identifies_inactive_switch_even_with_hidden_tab(monkeypatch, name):
    layout = tabs("image", "adjust", "beauty")
    st = editor(monkeypatch, [layout])
    monkeypatch.setattr(ui, "controls", lambda _: [])
    ui.inspector_switch.side_effect = lambda st, section, items: {"checked": False} if name == section else None
    assert ui.inspector(st, 1, "status") == {
        "status": "verified", "section": name, "visible_tabs": list(layout), "enabled": False}
    st.click.assert_not_called()


@pytest.mark.parametrize("case", ["missing", "ambiguous", "conflict", "dashboard", "stale", "valid"])
def test_read_only_status_requires_unambiguous_section(monkeypatch, case):
    layout = tabs("beauty", "speed", "effects", "dashboard")
    st = editor(monkeypatch, [layout])
    monkeypatch.setattr(ui, "controls", lambda _: [])
    draw = ImageDraw.Draw(st.shot.return_value)
    if case != "missing":
        draw.rectangle(layout["dashboard" if case == "dashboard" else "speed"], fill=235)
    if case == "ambiguous":
        draw.rectangle(layout["beauty"], fill=235)
    if case == "conflict":
        ui.inspector_switch.side_effect = [{"checked": True}, None]
    if case == "stale":
        ui.editor.side_effect = [(1,), (2,)]
    if case == "valid":
        assert ui.inspector(st, 1, "status") == {
            "status": "verified", "section": "speed", "visible_tabs": list(layout)}
    else:
        with pytest.raises(gui.StudioError):
            ui.inspector(st, 1, "status")
    st.click.assert_not_called()


@pytest.mark.parametrize("caption", ["Vista de cámara", "Free View", "Bloqueo de dirección", "Unknown"])
def test_video_badge_status_needs_both_stabilizer_and_current_mode(monkeypatch, caption):
    layout = tabs("speed", "effects")
    st = editor(monkeypatch, [layout])
    item = control("RockSteady", (1999, 186))
    item[0]["enabled"] = False
    monkeypatch.setattr(ui, "controls", lambda _: [item])
    st.ocr.return_value = [(caption, (2000, 130, 2120, 140))]
    if caption == "Unknown":
        with pytest.raises(gui.StudioError):
            ui.inspector(st, 1, "status")
    else:
        assert ui.inspector(st, 1, "status") == {
            "status": "verified", "section": "video", "visible_tabs": ["speed", "effects"]}
    st.click.assert_not_called()


@pytest.mark.parametrize("first,second,ok", [
    ("Velocidad constante", "Velocidad variable", True),
    ("Constant Speed", "Variable Speed", True),
    ("Variable Speed", "Constant Speed", False),
    ("Constant Speed", "Speed", False),
])
def test_hidden_speed_tab_requires_both_mode_labels(monkeypatch, first, second, ok):
    layout = tabs("video", "image", "adjust")
    st = editor(monkeypatch, [layout])
    monkeypatch.setattr(ui, "controls", lambda _: [])
    st.ocr.return_value = [(first, (2000, 101, 2120, 112)), (second, (2132, 101, 2260, 112))]
    if ok:
        assert ui.inspector(st, 1, "status") == {
            "status": "verified", "section": "speed", "visible_tabs": list(layout)}
    else:
        with pytest.raises(gui.StudioError):
            ui.inspector(st, 1, "status")
    st.click.assert_not_called()


def test_do_not_click_a_tab_that_moved_during_editor_check(monkeypatch):
    moving = tabs("image", "adjust")
    moving["image"] = (2030, 50, 2072, 63)
    stable = tabs("video", "image", "adjust")
    st = editor(monkeypatch, [moving, stable, stable])
    first = st.shot.return_value
    second = first.copy()
    ImageDraw.Draw(second).rectangle(stable["image"], fill=225)
    final = first.copy()
    ImageDraw.Draw(final).rectangle(stable["video"], fill=230)
    st.shot.side_effect = [first, second, second, second, final, final, final]
    assert ui.inspector(st, 1, "video")["section"] == "video"
    st.click.assert_called_once_with(*ui.center(stable["video"]))


@pytest.mark.parametrize("selection,grouped,changed,expected", [
    ([0], False, False, True), ([], False, False, False), ([0, 1], False, False, False),
    ([0], True, False, False), ([0], False, True, False)])
def test_recenter_after_undo_checks_selection_and_saved_shot(monkeypatch, selection, grouped, changed, expected):
    from dji360 import playback, framing, timeline

    st = editor(monkeypatch, [])
    st.s = .4
    player = Mock(state=("fixed",))
    player.frame.return_value = 15
    player.running.return_value = False
    monkeypatch.setattr(playback, "Player", lambda *a: player)
    monkeypatch.setattr(ui, "speed_visible", Mock(return_value=True))
    monkeypatch.setattr(ui.draft, "load", Mock(side_effect=[
        (None, {}), (None, {}), (None, {"new": True} if changed else {}), (None, {}), (None, {})]))
    monkeypatch.setattr(ui.draft, "summarize", lambda doc: {})
    monkeypatch.setattr(timeline, "layer_video", lambda s: [{"clip_id": "video", "keyframe_groups": grouped}])
    monkeypatch.setattr(framing, "layer_selection", Mock(side_effect=[
        ([], selection), ([], selection), ([], []), ([], selection)]))
    monkeypatch.setattr(timeline, "select_layer", Mock())
    if changed:
        with pytest.raises(gui.StudioError, match="Studio changed"):
            ui._recenter_speed(st, 1, player.state, st.shot())
    else:
        assert ui._recenter_speed(st, 1, player.state, st.shot()) is expected
    assert [a.args[-1] for a in timeline.select_layer.call_args_list] == ([[], ["video"]] if expected else [])
    st.click.assert_not_called()


def test_clipped_header_recovery_only_once_and_never_on_status(monkeypatch):
    st = editor(monkeypatch, [{}, {}])
    monkeypatch.setattr(ui, "_recenter_speed", Mock(return_value=True))
    with pytest.raises(gui.StudioError):
        ui.inspector(st, 1, "adjust")
    ui._recenter_speed.assert_called_once()
    st.click.assert_not_called()
    monkeypatch.setattr(ui, "inspector_status", Mock(return_value={"section": "speed"}))
    assert ui.inspector(st, 1, "status")["section"] == "speed"
    ui._recenter_speed.assert_called_once()


def test_clipped_header_after_intermediate_speed_step(monkeypatch):
    end = tabs("video", "image", "adjust", "beauty")
    st = editor(monkeypatch, [tabs("speed", "dashboard"), {}, end])
    ImageDraw.Draw(st.shot.return_value).rectangle(end["adjust"], fill=235)
    monkeypatch.setattr(ui, "_recenter_speed", Mock(return_value=True))
    assert ui.inspector(st, 1, "adjust")["section"] == "adjust"
    ui._recenter_speed.assert_called_once()
    st.click.assert_called_once()
