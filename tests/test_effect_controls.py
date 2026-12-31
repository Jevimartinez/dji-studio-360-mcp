from copy import deepcopy
import json

import pytest

from dji360 import effect_controls as ctl, effects, gui


@pytest.fixture(autouse=True)
def installed(tmp_path, monkeypatch):
    monkeypatch.setattr(ctl.draft, "DJI_ROOT", tmp_path)

    def write(preset, **defaults):
        path = tmp_path / "effect" / preset / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [dict(identifier=key, title=effects.TITLES[key], minimum=0, maximum=1, default=value,
                     mutable=1, type="float") for key, value in defaults.items()]
        data = dict(objectType="filter", version=0, filter=dict(slug=preset, parameters=rows))
        path.write_text(json.dumps(data), encoding="utf-8")
        return path, data

    write("FT_Mosaic", blur=0)
    write("FT_BlackWhiteFilm", strength=1, speed=.3)
    return write


def mosaic(value=.5):
    return {"id": "fx", "preset": "FT_Mosaic", "linked": True, "enabled": True,
            "parameters": {"blur": value}}


@pytest.mark.parametrize("action,value", [
    ("increase", 0), ("status", .2), ("reset", 1), ("set", None), ("set", True), ("slider", None),
    ("set", .001), ("set", 1.01), ("slider", -.01), ("set", float("nan")), ("slider", float("inf")),
    ("remove", None),
])
def test_bad_parameter_request(action, value):
    with pytest.raises(ValueError):
        ctl.desired(mosaic(), action, value)


def test_stepper_defaults_and_bounds():
    assert ctl.desired(mosaic(), "reset", None) == 0
    assert ctl.desired(mosaic(.1), "increase", None) == .11
    assert ctl.desired(mosaic(.1), "decrease", None) == .09
    assert ctl.desired(mosaic(), "set", .37) == .37
    for start, action in [(0, "decrease"), (1, "increase")]:
        with pytest.raises(ValueError):
            ctl.desired(mosaic(start), action, None)
    for active in (dict(mosaic(), preset="FT_Other"), dict(mosaic(), parameters={"unexpected": 0}),
                   dict(mosaic(), parameters={"blur": .1, "other": 1}), mosaic(.123)):
        with pytest.raises(gui.StudioError):
            ctl.desired(active, "reset", None)
    with pytest.raises(ValueError):
        ctl.desired(dict(mosaic(), enabled=False), "set", .5)


def test_no_download_or_replacement_options_on_parameter_edits():
    for options in [dict(download=True), dict(category="basic"), dict(preset="FT_Mosaic")]:
        with pytest.raises(ValueError):
            effects.change(None, 1, "clip", "reset", **options)
    with pytest.raises(ValueError):
        effects.change(None, 1, "clip", "apply", value=.3)


def test_require_unique_effect_and_consistent_slider():
    node = {"id": "fx", "__type__": "EffectFilter"}
    assert ctl.node({"data": {"nodes": [node]}}, mosaic()) == node
    for nodes in [[], [node, node], [dict(node, __type__="StyleFilter")]]:
        with pytest.raises(gui.StudioError):
            ctl.node({"data": {"nodes": nodes}}, mosaic())
    row = {"box": (193, 168, 297, 180), "value": .5, "enabled": True}
    assert ctl.slider_values(100, [row], ["blur"]) == {"blur": .5}
    for rows in [[], [row, row], [dict(row, enabled=False)], [dict(row, box=(0, 0, 10, 10))]]:
        with pytest.raises(gui.StudioError):
            ctl.slider_values(100, rows, ["blur"])


def test_sliders_allow_only_float_roundoff_on_identical_rows():
    live = {"style_factor": .41, "speed": .7}
    assert ctl.sliders_match(live, {"style_factor": .41000000000000003, "speed": .7000000000000001})
    for saved in [None, {}, {"speed": .7}, dict(live, extra=0), dict(live, speed=.700001),
                  dict(live, speed=True), dict(live, speed=float("nan")), dict(live, speed="0.7")]:
        assert not ctl.sliders_match(live, saved)


def test_every_hundredth_is_reachable_in_at_most_two_verified_edits():
    skipped = set()
    for start in range(101):
        for finish in range(101):
            current, goal = start/100, finish/100
            plan = ctl.steps("set", current, goal)
            assert len(plan) <= 2
            for method, want in plan:
                if method == "slider":
                    x, y = ctl.point(100, method, want)
                    assert 199 <= x <= 291 and y == 174
                    current = round((x-199)/92, 2)
                elif method == "set":
                    assert round(want, 1) == want
                    current = want
                else:
                    skipped.add(finish)
                    current = ctl.desired(mosaic(current), method, None)
                assert current == want
            assert current == goal
    assert len(skipped) == 8
    assert ctl.steps("slider", 0, .06) == [("slider", .07), ("decrease", .06)]
    assert ctl.steps("set", .93, .94) == [("increase", .94)]


def test_buttons_and_numeric_field_use_separate_targets():
    assert ctl.point(100, "reset", 0) == (367, 106)
    assert ctl.point(100, "increase", .51) == (371, 168)
    assert ctl.point(100, "decrease", .49) == (371, 180)
    assert ctl.point(100, "set", .6) == (337, 174)
    assert ctl.steps("reset", .5, 0) == [("reset", 0)]
    assert ctl.steps("increase", .5, .51) == [("increase", .51)]


def test_effect_inspector_requires_the_full_name_near_the_name_field():
    from unittest.mock import Mock

    st = Mock()
    fragment = [("Film", (224, 132, 246, 145))]
    st.ocr.return_value = fragment
    assert not ctl.name_visible(st, 100, "B&W Film")
    st.ocr.return_value = [("B&WFilm", (224, 132, 275, 145))]
    assert not ctl.name_visible(st, 100, "B&W Film")
    st.ocr.side_effect = [fragment, [("B&WFilm", (193, 132, 246, 145))]]
    assert ctl.name_visible(st, 100, "B&W Film")


def film():
    return dict(mosaic(), preset="FT_BlackWhiteFilm", parameters={"strength": .4, "speed": .1})


def test_double_reset_is_explicit_and_preserves_every_other_field():
    for parameter in (None, "speed", "strength"):
        with pytest.raises(ValueError, match="every"):
            ctl.desired(film(), "reset", None, parameter)
    defaults = ctl.desired(film(), "reset", None, "all")
    assert defaults == {"strength": 1, "speed": .3}
    before = {"tracks": [{"type": 1, "clips": [{"effect": film()}]}]}
    node = {"id": "fx", "effect_params": film()["parameters"]}
    after = deepcopy(before)
    after["tracks"][0]["clips"][0]["effect"]["parameters"] = defaults
    assert ctl.verify(before, after, 0, node, dict(node, effect_params=defaults), "all", defaults)
    assert not ctl.verify(before, after, 0, node, dict(node, effect_params=defaults), "strength", 1)


def test_two_slider_effect_requires_an_explicit_recognized_row():
    for key in ("all", "blur", None):
        with pytest.raises(ValueError):
            ctl.desired(film(), "set", .6, key)
    assert ctl.desired(film(), "increase", None, "speed") == .11
    assert ctl.desired(film(), "decrease", None, "strength") == .39
    assert ctl.point(100, "slider", .5, 1) == (245, 210)
    assert ctl.point(100, "reset", None, 1) == (367, 106)
    rows = [dict(enabled=True, value=.4, box=(193, 168, 297, 180)),
            dict(enabled=True, value=.1, box=(193, 204, 297, 216))]
    config = ctl.configuration("FT_BlackWhiteFilm")
    assert ctl.slider_values(100, rows, config) == film()["parameters"]
    with pytest.raises(gui.StudioError):
        ctl.slider_values(100, rows[::-1], config)


def test_label_order_matters_even_at_equal_parameter_values():
    from unittest.mock import Mock

    st = Mock()
    strength, speed = [("Intensidad", ())], [("Velocidad", ())]
    st.ocr.side_effect = [strength, speed]
    ctl.check_labels(st, 100, ctl.configuration("FT_BlackWhiteFilm"))
    st.ocr.side_effect = [speed, strength]
    with pytest.raises(gui.StudioError):
        ctl.check_labels(st, 100, ctl.configuration("FT_BlackWhiteFilm"))


def test_stop_before_stepper_when_project_changes_after_slider(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 0
    before = {"tracks": [{"type": 1, "clips": [{"clip_id": "clip", "type": "PanoramaVideo", "effect": mosaic()}]}]}
    node = {"id": "fx", "__type__": "EffectFilter", "effect_params": {"blur": .5}}
    node["parent_id"] = "clip"
    shot = {"id": "clip", "filters": [{"k": "EffectFilter", "v": "fx"}]}
    render = {"summary": before, "data": {"nodes": [node, shot]}}
    monkeypatch.setattr(ctl.draft, "load", lambda _: (None, deepcopy(render)))
    monkeypatch.setattr(ctl.draft, "summarize", lambda doc: doc["summary"])
    monkeypatch.setattr(ctl.draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(effects, "catalog", lambda _: [{"name": "Mosaic", "preset": "FT_Mosaic"}])
    monkeypatch.setattr(ctl, "Player", lambda *a: player)
    monkeypatch.setattr(ctl.framing, "select_ids", Mock())
    monkeypatch.setattr(ctl.framing, "video_selection", lambda *a: ([], [0]))
    monkeypatch.setattr(ctl.ui, "inspector", Mock())
    monkeypatch.setattr(ctl.time, "sleep", lambda _: None)

    def click(*args, **kwargs):
        node["effect_params"]["blur"] = .07
        before["tracks"][0]["clips"][0]["effect"] = mosaic(.07)

    def read_panel(*args):
        if st._send.call_count:
            before["markers"] = ["unexpected"]
        return 100, [{"box": (193, 168, 297, 180), "value": node["effect_params"]["blur"], "enabled": True}]

    st.ocr.return_value = [("pccut_eff...", ())]
    st._send.side_effect = click
    monkeypatch.setattr(ctl, "inspector", read_panel)
    with pytest.raises(gui.StudioError, match=r"Studio changed.*blur=0.07.*Backup"):
        ctl.change(st, 1, "clip", "set", "fx", .06)
    st._send.assert_called_once()


def test_verify_only_blur_changed():
    old = {"tracks": [{"type": 1, "clips": [{"effect": mosaic(), "dashboard": {"id": "dash"}}]}]}
    node = {"id": "fx", "effect_params": {"blur": .5}, "layer": -1}
    new = deepcopy(old)
    new["tracks"][0]["clips"][0]["effect"] = mosaic(.4)
    changed = dict(node, effect_params={"blur": .4})
    assert ctl.verify(old, new, 0, node, changed, "blur", .4)
    assert not ctl.verify(old, new, 0, node, dict(changed, layer=1), "blur", .4)
    assert not ctl.verify(old, new, 0, node, changed, "blur", .41)
    new["tracks"][0]["clips"][0]["dashboard"]["id"] = "other"
    assert not ctl.verify(old, new, 0, node, changed, "blur", .4)


def test_light_and_retro_use_their_own_identifiers_order_and_defaults(installed):
    installed("FT_SoftLight", strength=.8)
    installed("FT_BacklightFocus", style_factor=.6)
    installed("FT_ShootingExtract", style_factor=.6, speed=.3)
    installed("FT_BubbleZoom", speed=.3, strength=1)
    assert ctl.configuration("FT_SoftLight") == {"strength": .8}
    assert ctl.configuration("FT_BacklightFocus") == {"style_factor": .6}
    assert list(ctl.configuration("FT_BubbleZoom")) == ["speed", "strength"]
    active = dict(film(), preset="FT_ShootingExtract", parameters={"style_factor": .1, "speed": .4})
    assert ctl.desired(active, "reset", None, "all") == {"style_factor": .6, "speed": .3}
    with pytest.raises(ValueError):
        ctl.desired(active, "set", .5, "strength")
    assert ctl.desired(active, "decrease", None, "style_factor") == .09


def test_parameter_info_never_includes_scripts_or_resource_links(installed):
    path, data = installed("FT_SoftLight", strength=.8)
    data["filter"].update(input="filter.xjs", resource_url="https://example.invalid", service="test")
    path.write_text(json.dumps(data))
    assert effects.parameter_info("FT_SoftLight") == [
        {"parameter": "strength", "min": 0, "max": 1, "default": .8}]
    data["filter"]["slug"] = "FT_Film"
    path.write_text(json.dumps(data))
    assert not effects.parameter_info("FT_SoftLight")
    for content in [b"{}", b"null", b"[1]", b"broken", bytes([255]), bytes(65537)]:
        path.write_bytes(content)
        assert not effects.parameter_info("FT_SoftLight")
    assert not effects.parameter_info("FT_../escape")


@pytest.mark.parametrize("bad", [
    {"minimum": True}, {"maximum": -1}, {"default": False}, {"default": 1.01}, {"mutable": 0},
    {"identifier": []}, {"identifier": "unknown"}, {"title": "Speed"}, {"default": .123},
    {"type": "string"}, {"default": float("nan")}, {"maximum": float("inf")},
    {"identifier": "speed", "title": "Speed"},
])
def test_reject_incomplete_or_ambiguous_controls(installed, bad):
    path, data = installed("FT_Test", strength=.8, speed=.3)
    data["filter"]["parameters"][0].update(bad)
    path.write_text(json.dumps(data))
    assert not effects.parameter_info("FT_Test")
    assert not ctl.configuration("FT_Test")


def test_unknown_range_does_not_drive_normalized_controls(installed):
    path, data = installed("FT_Test", speed=.5)
    data["filter"]["parameters"][0].update(minimum=1, maximum=100, default=50)
    path.write_text(json.dumps(data))
    assert effects.parameter_info("FT_Test")[0]["max"] == 100
    assert not ctl.configuration("FT_Test")


def test_even_one_strength_label_must_match():
    from unittest.mock import Mock

    screen = Mock()
    screen.ocr.return_value = [("Intensidad", ())]
    ctl.check_labels(screen, 100, {"style_factor": .6})
    screen.ocr.return_value = [("Speed", ())]
    with pytest.raises(gui.StudioError):
        ctl.check_labels(screen, 100, {"strength": .8})


def test_only_requested_value_allows_numeric_roundoff():
    before = {"tracks": [{"type": 1, "clips": [{"effect": film()}]}]}
    node = {"id": "fx", "effect_params": film()["parameters"]}
    updated = {"strength": .4, "speed": .7000000000000001}
    after = deepcopy(before)
    after["tracks"][0]["clips"][0]["effect"]["parameters"] = updated
    new_node = dict(node, effect_params=updated)
    assert ctl.verify(before, after, 0, node, new_node, "speed", .7)
    assert ctl.verify(before, after, 0, node, new_node, "all", {"strength": .4, "speed": .7})
    assert not ctl.verify(before, after, 0, node, new_node, "all", {"speed": .7})
    updated["strength"] = .4000000000000001
    assert not ctl.verify(before, after, 0, node, new_node, "speed", .7)
    updated["strength"] = .4
    for wrong in (.70001, .71, False, "0.70", None):
        updated["speed"] = wrong
        assert not ctl.verify(before, after, 0, node, new_node, "speed", .7)


def test_videotape_checks_all_three_rows_and_a_joint_reset(installed):
    from unittest.mock import Mock

    installed("FT_OldVhs", speed=.33, horizon=.45, vertical=.4)
    cfg = ctl.configuration("FT_OldVhs")
    assert list(cfg) == ["speed", "horizon", "vertical"]
    st = Mock()
    st.ocr.side_effect = [[(label, ())] for label in ("Velocidad", "Horizontal", "Vertical")]
    ctl.check_labels(st, 100, cfg)
    active = dict(film(), preset="FT_OldVhs", parameters=dict(cfg, vertical=.35))
    assert ctl.desired(active, "increase", None, "vertical") == .36
    assert ctl.desired(active, "reset", None, "all") == cfg
    assert ctl.point(100, "decrease", .34, 2) == (371, 252)
    rows = [dict(enabled=True, value=v, box=(193, 168+36*i, 297, 180+36*i))
            for i, v in enumerate(cfg.values())]
    assert ctl.slider_values(100, rows, cfg) == cfg
    with pytest.raises(gui.StudioError):
        ctl.slider_values(100, rows[:2], cfg)


def test_film_frame_order_must_match_at_equal_defaults(installed):
    from unittest.mock import Mock

    installed("FT_Film02", horizon=.55, vertical=.55)
    cfg = ctl.configuration("FT_Film02")
    assert list(cfg) == ["horizon", "vertical"]
    screen = Mock()
    screen.ocr.side_effect = [[("Vertical", ())], [("Horizontal", ())]]
    with pytest.raises(gui.StudioError):
        ctl.check_labels(screen, 100, cfg)
    active = dict(film(), preset="FT_Film02", parameters=cfg)
    with pytest.raises(ValueError):
        ctl.desired(active, "set", .6, "horizontal")
    assert ctl.desired(active, "increase", None, "horizon") == .56


def test_rolling_film_has_its_own_speed_domain(installed):
    path, data = installed("FT_RollingFilm", speed=5)
    assert not ctl.configuration("FT_RollingFilm")
    row = data["filter"]["parameters"][0]
    row.update(minimum=1, maximum=10)
    path.write_text(json.dumps(data))
    assert ctl.configuration("FT_RollingFilm") == {"speed": 5}
    active = dict(film(), preset="FT_RollingFilm", parameters={"speed": 5})
    assert ctl.desired(active, "increase", None) == 5.01
    assert ctl.desired(active, "reset", None) == 5
    for goal in [.99, 10.01, 2.001]:
        with pytest.raises(ValueError):
            ctl.desired(active, "set", goal)
    for start, action in [(1, "decrease"), (10, "increase")]:
        with pytest.raises(ValueError):
            ctl.desired(dict(active, parameters={"speed": start}), action, None)
    with pytest.raises(ValueError):
        ctl.desired(film(), "set", 5, "speed")
    row.update(minimum=0, maximum=1, default=.6)
    path.write_text(json.dumps(data))
    assert not ctl.configuration("FT_RollingFilm")


def test_rolling_film_reaches_all_901_hundredths_on_92_pixels():
    limits = (1, 10)
    assert ctl.steps("set", 5, 8.4, limits) == [("set", 8.4)]
    assert ctl.steps("slider", 5, 4.25, limits) == [("slider", 4.23), ("increase", 4.24), ("increase", 4.25)]
    for start in [1, 4.23, 5, 10]:
        for n in range(100, 1001):
            goal, current = n/100, start
            plan = ctl.steps("slider", start, goal, limits)
            assert len(plan) <= 6
            for method, want in plan:
                if method == "slider":
                    x, y = ctl.point(100, method, want, limits=limits)
                    assert 199 <= x <= 291 and y == 174
                    current = round(1+(x-199)*9/92, 2)
                else:
                    assert method in ("increase", "decrease")
                    current = round(current+(.01 if method == "increase" else -.01), 2)
                assert 1 <= current == want <= 10
            assert current == goal


def test_focus_legacy_slug_is_scoped_to_its_own_resource(installed):
    path, data = installed("FT_FocusV2", blurSize=1)
    data["filter"]["slug"] = "FT_Focus02"
    path.write_text(json.dumps(data))
    assert ctl.configuration("FT_FocusV2") == {"blurSize": 1}
    active = dict(mosaic(), preset="FT_FocusV2", parameters={"blurSize": .4})
    assert ctl.desired(active, "reset", None) == 1
    with pytest.raises(ValueError):
        ctl.desired(active, "set", .6, "blur")
    data["filter"]["slug"] = "FT_Mosaic"
    path.write_text(json.dumps(data))
    assert not ctl.configuration("FT_FocusV2")
    path, data = installed("FT_Other", blurSize=1)
    data["filter"]["slug"] = "FT_Focus02"
    path.write_text(json.dumps(data))
    assert not effects.parameter_info("FT_Other")


def test_internal_blur_label_only_accepted_for_one_blur_control():
    from unittest.mock import Mock

    screen = Mock()
    for title in ("pccut_eff...", "pccuteff..."):
        screen.ocr.return_value = [(title, ())]
        ctl.check_labels(screen, 100, {"blurSize": 1})
        ctl.check_labels(screen, 100, {"blur": 0})
        for config in ({"strength": 1}, {"blurSize": 1, "speed": .3}):
            with pytest.raises(gui.StudioError):
                ctl.check_labels(screen, 100, config)
    screen.ocr.return_value = [("Other", ())]
    with pytest.raises(gui.StudioError):
        ctl.check_labels(screen, 100, {"blurSize": 1})


@pytest.mark.parametrize("action,parameter,value,values", [
    ("status", None, None, {"blur": .5}),
    ("set", "blur", None, {"blur": .5}),
    ("slider", None, .5, {"blur": .5}),
    ("set", None, None, {}),
    ("set", None, None, {"all": .5}),
    ("set", None, None, {"blur": True}),
    ("set", None, None, {"blur": .2, "speed": .4}),
    ("reset", None, None, {"blur": .5}),
    ("increase", None, None, {"blur": .5}),
])
def test_mixed_or_invalid_effect_requests_rejected(action, parameter, value, values):
    with pytest.raises(ValueError):
        ctl.plan(mosaic(), ctl.configuration("FT_Mosaic"), action, parameter, value, values)


@pytest.mark.parametrize("action", ["enable", "disable", "apply"])
def test_preview_is_never_an_edit_for_other_actions(action):
    with pytest.raises(ValueError):
        effects.change(None, 1, "clip", action, preview=True)
    with pytest.raises(ValueError):
        effects.change(None, 1, "clip", action, values={"speed": .1})


def test_effect_preview_follows_installed_row_order_and_omits_unchanged_values(installed):
    installed("FT_OldVhs", speed=.33, horizon=.45, vertical=.4)
    config = ctl.configuration("FT_OldVhs")
    active = dict(film(), preset="FT_OldVhs", parameters=dict(config))
    previous, edits = ctl.plan(active, config, "set", None, None, {"vertical": .6, "horizon": .45, "speed": .06})
    assert previous == config
    assert edits == [("speed", "slider", .07), ("speed", "decrease", .06), ("vertical", "set", .6)]
    assert ctl.plan(active, config, "slider", None, None, {"speed": .33}) == ({"speed": .33}, [])
    assert ctl.plan(active, config, "set", None, None, {"vertical": .5}) == (
        {"vertical": .4}, [("vertical", "set", .5)])
    with pytest.raises(ValueError):
        ctl.plan(active, config, "set", None, None, {"speed": .22, "vertical": 1.1})
    assert active["parameters"] == config


def test_effect_reset_preview_identifies_every_affected_row():
    config = ctl.configuration("FT_BlackWhiteFilm")
    assert ctl.plan(film(), config, "reset", "all", None, None) == (
        film()["parameters"], [("all", "reset", config)])
    same = dict(film(), parameters=dict(config))
    assert ctl.plan(same, config, "reset", "all", None, None) == (config, [])
    with pytest.raises(ValueError):
        ctl.plan(film(), config, "reset", None, None, None)


def test_preview_does_not_send_edit_or_create_backup(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 0
    before = {"tracks": [{"type": 1, "clips": [{"clip_id": "clip", "type": "PanoramaVideo", "effect": film()}]}]}
    node = {"id": "fx", "__type__": "EffectFilter", "effect_params": film()["parameters"], "parent_id": "clip"}
    shot = {"id": "clip", "filters": [{"k": "EffectFilter", "v": "fx"}]}
    doc = {"summary": before, "data": {"nodes": [node, shot]}}
    monkeypatch.setattr(ctl.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(ctl.draft, "summarize", lambda d: d["summary"])
    monkeypatch.setattr(ctl.draft, "backup", Mock())
    monkeypatch.setattr(effects, "catalog", lambda _: [{"name": "B&W Film", "preset": "FT_BlackWhiteFilm"}])
    monkeypatch.setattr(ctl, "Player", lambda *a: player)
    monkeypatch.setattr(ctl.framing, "select_ids", Mock())
    monkeypatch.setattr(ctl.framing, "video_selection", lambda *a: ([], [0]))
    monkeypatch.setattr(ctl.ui, "inspector", Mock())
    monkeypatch.setattr(ctl.image_controls, "enter_number", Mock())
    rows = [dict(enabled=True, value=.4, box=(193, 168, 297, 180)),
            dict(enabled=True, value=.1, box=(193, 204, 297, 216))]
    monkeypatch.setattr(ctl, "inspector", lambda *a: (100, rows))
    st.ocr.side_effect = [[("Strength", ())], [("Speed", ())]]
    result = effects.change(st, 1, "clip", "set", effect_id="fx", values={"speed": .6, "strength": .06},
                            preview=True)
    assert result["status"] == "preview" and result["edits"] == 3
    assert result["steps"] == [dict(parameter="strength", method="slider", value=.07),
                               dict(parameter="strength", method="decrease", value=.06),
                               dict(parameter="speed", method="set", value=.6)]
    st._send.assert_not_called()
    ctl.image_controls.enter_number.assert_not_called()
    ctl.draft.backup.assert_not_called()


def test_individual_reset_does_not_press_the_group_arrow(installed):
    installed("FT_OldVhs", speed=.33, horizon=.45, vertical=.4)
    cfg = ctl.configuration("FT_OldVhs")
    active = dict(film(), preset="FT_OldVhs", parameters=dict(speed=.5, horizon=.2, vertical=.6))
    original = deepcopy(active)
    for name in cfg:
        previous, steps = ctl.plan(active, cfg, "reset_parameter", name, None, None)
        assert previous == active["parameters"][name]
        assert all(key == name and method != "reset" for key, method, _ in steps)
        assert steps[-1][-1] == cfg[name]
    assert active == original
    assert ctl.plan(mosaic(0), {"blur": 0}, "reset_parameter", None, None, None) == (0, [])
    for option in (None, "all", "strength"):
        with pytest.raises(ValueError):
            ctl.plan(active, cfg, "reset_parameter", option, None, None)
    with pytest.raises(ValueError):
        ctl.plan(active, cfg, "reset_parameter", "vertical", .5, None)
    with pytest.raises(ValueError):
        ctl.plan(active, cfg, "reset_parameter", "vertical", None, {"vertical": .4})


@pytest.mark.parametrize("operation", ["apply", "replace", "enable", "disable"])
def test_preview_application_and_switches_never_write(monkeypatch, operation):
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 30
    clip = {"clip_id": "clip", "type": "PanoramaVideo"}
    active = None if operation == "apply" else film()
    if active:
        clip["effect"] = active
    summary = {"tracks": [{"type": 1, "clips": [clip]}]}
    doc = {"summary": summary}
    monkeypatch.setattr(effects.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(effects.draft, "summarize", lambda d: d["summary"])
    monkeypatch.setattr(effects.draft, "backup", Mock(side_effect=AssertionError))
    monkeypatch.setattr(effects, "Player", lambda *a: player)
    monkeypatch.setattr(effects, "protected_nodes", Mock())
    monkeypatch.setattr(effects.timeline, "select_layer", Mock())
    monkeypatch.setattr(effects.framing, "layer_selection", lambda *a: ([(106, 839)], [0]))
    monkeypatch.setattr(effects.ui, "inspector", Mock())
    monkeypatch.setattr(effects.ui, "_drag", Mock(side_effect=AssertionError))
    monkeypatch.setattr(effects, "switch", Mock(return_value=(123, 106)))
    monkeypatch.setattr(effects, "locate", Mock(return_value=(175, 140, [])))
    monkeypatch.setattr(effects, "check", Mock())
    monkeypatch.setattr(effects, "source_page", Mock(return_value=(None, {}, {"FT_Mosaic": (135, 100)})))
    applying = operation in ("apply", "replace")
    params = dict(category="basic", preset="FT_Mosaic") if applying else {}
    action = "apply" if applying else operation
    result = effects.change(st, 1, "clip", action, effect_id="fx" if active else None, preview=True, **params)
    assert result["status"] == "preview" and result["effect"] == active and result["operation"] == operation
    assert result["edits"] == int(operation != "enable")
    if applying:
        assert result["target"] == {"preset": "FT_Mosaic", "enabled": True, "parameters": {"blur": 0}}
        assert effects.locate.call_args.args[-1] is False
        effects.source_page.return_value = None, {}, {"FT_Mosaic": (135, 105)}
        with pytest.raises(gui.StudioError):
            effects.change(st, 1, "clip", "apply", effect_id="fx" if active else None, preview=True, **params)
    else:
        assert result["target"] == dict(active, enabled=operation == "enable")
        effects.locate.assert_not_called()
    st._send.assert_not_called()
    assert active is None or active == film()


def test_preview_cannot_initiate_a_download():
    with pytest.raises(ValueError, match="download"):
        effects.change(None, 1, "clip", "apply", "basic", "FT_Mosaic", download=True, preview=True)
