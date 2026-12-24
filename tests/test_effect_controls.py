from copy import deepcopy

import pytest

from dji360 import effect_controls as ctl, effects, gui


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
    before = {"tracks": [{"clips": [{"effect": film()}]}]}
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
    config = ctl.PARAMETERS["FT_BlackWhiteFilm"]
    assert ctl.slider_values(100, rows, config) == film()["parameters"]
    with pytest.raises(gui.StudioError):
        ctl.slider_values(100, rows[::-1], config)


def test_label_order_matters_even_at_equal_parameter_values():
    from unittest.mock import Mock

    st = Mock()
    strength, speed = [("Intensidad", ())], [("Velocidad", ())]
    st.ocr.side_effect = [strength, speed]
    ctl.check_labels(st, 100, ctl.PARAMETERS["FT_BlackWhiteFilm"])
    st.ocr.side_effect = [speed, strength]
    with pytest.raises(gui.StudioError):
        ctl.check_labels(st, 100, ctl.PARAMETERS["FT_BlackWhiteFilm"])


def test_stop_before_stepper_when_project_changes_after_slider(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 0
    before = {"tracks": [{"clips": [{"clip_id": "clip", "type": "PanoramaVideo", "effect": mosaic()}]}]}
    node = {"id": "fx", "__type__": "EffectFilter", "effect_params": {"blur": .5}}
    render = {"summary": before, "data": {"nodes": [node]}}
    monkeypatch.setattr(ctl.draft, "load", lambda _: (None, deepcopy(render)))
    monkeypatch.setattr(ctl.draft, "summarize", lambda doc: doc["summary"])
    monkeypatch.setattr(ctl.draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(effects, "catalog", lambda _: [{"name": "Mosaic", "preset": "FT_Mosaic"}])
    monkeypatch.setattr(ctl, "Player", lambda *a: player)
    monkeypatch.setattr(ctl.framing, "select", Mock())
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

    st._send.side_effect = click
    monkeypatch.setattr(ctl, "inspector", read_panel)
    with pytest.raises(gui.StudioError, match="Studio changed"):
        ctl.change(st, 1, "clip", "set", "fx", .06)
    st._send.assert_called_once()


def test_verify_only_blur_changed():
    old = {"tracks": [{"clips": [{"effect": mosaic(), "dashboard": {"id": "dash"}}]}]}
    node = {"id": "fx", "effect_params": {"blur": .5}, "layer": -1}
    new = deepcopy(old)
    new["tracks"][0]["clips"][0]["effect"] = mosaic(.4)
    changed = dict(node, effect_params={"blur": .4})
    assert ctl.verify(old, new, 0, node, changed, "blur", .4)
    assert not ctl.verify(old, new, 0, node, dict(changed, layer=1), "blur", .4)
    assert not ctl.verify(old, new, 0, node, changed, "blur", .41)
    new["tracks"][0]["clips"][0]["dashboard"]["id"] = "other"
    assert not ctl.verify(old, new, 0, node, changed, "blur", .4)
