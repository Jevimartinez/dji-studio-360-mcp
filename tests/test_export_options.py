"""Exercise the native option lifetime during preset capture and submission."""
from unittest.mock import Mock, call

import pytest

from dji360 import export_catalog, export_controls as controls, export_presets, gui


@pytest.fixture
def form(monkeypatch):
    state = {controls.PRIORITIES: "speed", controls.POSITIONS: "bottom_right"}
    scroll = Mock()
    monkeypatch.setattr(controls, "_scroll", scroll)
    monkeypatch.setattr(gui, "_export_surface", lambda _: (5, None))
    monkeypatch.setattr(controls, "_choice", lambda _, options: (state[options], None))
    monkeypatch.setattr(controls, "_select", lambda _, options, value: state.update({options: value}))
    return state, scroll


def test_preview_keeps_choices_until_capture_and_restores_after_failure(form):
    state, scroll = form
    original = state.copy()
    with pytest.raises(gui.StudioError, match="cancel capture"):
        with controls.option_scope(None, "quality", "top_left", preview=True) as desired:
            assert scroll.call_args_list == [call(None, -12), call(None, 12)]
            settings = dict(noise_reduction=True, watermark=True, **desired)
            assert controls.read_choices(None, settings) == desired == {
                "noise_priority": "quality", "watermark_position": "top_left"}
            raise gui.StudioError("cancel capture")
    assert state == original
    assert scroll.call_args_list == [call(None, -12), call(None, 12)] * 3


def test_submission_keeps_values_after_readback(form):
    state, _ = form
    choices = controls.advanced(None, "quality", "bottom")
    assert state == {controls.PRIORITIES: "quality", controls.POSITIONS: "bottom"}
    assert controls.read_choices(None, dict(noise_reduction=True, watermark=True)) == choices
    state[controls.PRIORITIES] = "speed"
    with pytest.raises(gui.StudioError, match="advanced"):
        controls.read_choices(None, dict(noise_reduction=True, watermark=True, **choices))


def test_partial_failure_restores_first_choice(form, monkeypatch):
    state, scroll = form
    original = state.copy()

    def select(_, choices, value):
        if value == "top_left":
            raise gui.StudioError("missing row")
        state[choices] = value

    monkeypatch.setattr(controls, "_select", select)
    with pytest.raises(gui.StudioError, match="missing row"):
        with controls.option_scope(None, "quality", "top_left", preview=True):
            pytest.fail("Should not reach Save")
    assert state == original
    assert scroll.call_args_list == [call(None, -12), call(None, 12)]


@pytest.mark.parametrize("noise, mark, expected", [
    (True, None, {"noise_priority": "speed"}),
    (False, True, {"watermark_position": "bottom_right"}),
    (False, False, {}),
])
def test_read_only_enabled_options(form, noise, mark, expected):
    state, scroll = form
    original = state.copy()
    assert controls.read_choices(None, dict(noise_reduction=noise, watermark=mark)) == expected
    assert state == original
    assert scroll.call_count == (2 if expected else 0)


@pytest.mark.parametrize("field", ["noise_priority", "watermark_position"])
def test_failed_restoration_is_detected(field):
    with pytest.raises(gui.StudioError, match="Reopened"):
        export_presets.restored({field: "before"}, {field: "after"})


@pytest.mark.parametrize("scope", [{"clip_id": "clip"}, {"clip_ids": ["a", "b"]}, {"individual_clips": True}])
def test_personal_watermark_cannot_silently_disappear_in_batch(scope, monkeypatch):
    row = {"mode": 0, "waterMark": {"enabled": True}}
    monkeypatch.setattr(export_catalog, "read", lambda: [row])
    preset = export_catalog.token(row)
    wait = Mock()
    monkeypatch.setattr(gui, "_wait_export_ready", wait)
    with pytest.raises(ValueError, match="single-file"):
        gui.start_export(None, 1, None, False, None, None, None, preset=preset, **scope)
    wait.assert_not_called()
    with pytest.raises(ValueError, match="single-file"):
        controls.inspect(None, 1, preset=preset, **{"clip_id": None, **scope})
    assert export_presets.check_scope(row, None, None, None) is False


@pytest.mark.parametrize("initial", [
    [1, 0, 1, 0, 0], [1, 0, 1, 0, 1], [0, 1, 1, 1],
])
def test_restore_switches_and_visible_submenus_before_cancel(monkeypatch, initial):
    active = len(initial) == 5 and bool(initial[4])
    baseline = {"noise_priority": "speed"}
    if active:
        baseline["watermark_position"] = "bottom_right"
    steps = []
    monkeypatch.setattr(controls, "configure", lambda _, *args: steps.append(args))
    monkeypatch.setattr(controls, "advanced", lambda _, *args: steps.append(args))
    current = initial.copy()
    monkeypatch.setattr(controls, "switches", lambda _: (None, current))
    controls.restore_options(None, initial, baseline)
    assert steps == [(True, active if len(initial) == 5 else None, bool(initial[3])),
                     ("speed", "bottom_right" if active else None, None)]
    current[2] = 0
    with pytest.raises(gui.StudioError, match="restore"):
        controls.restore_options(None, initial, baseline)
