from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import gui, shortcut_map as sm, shortcut_reset as reset


def maps():
    return {p: dict.fromkeys(sm.ALL, "Space") for p in sm.PROFILES}


@pytest.mark.parametrize("custom,template", [("custom_1", "premiere_pro"), ("custom_2", "final_cut_pro")])
def test_reset_lists_visible_and_hidden_differences_including_empty_keys(custom, template):
    before = maps()
    before[custom].update(Pause="J", SelectAll=None)
    before[template].update(Pause=None, SelectAll="Ctrl+A")
    plan, goal = reset.plan(1, 23, custom, before)
    assert plan["default_profile"] == template
    assert plan["status"] == "preview" and not plan["changed"]
    assert plan["changes"] == [
        dict(page="player", slot="left_1", command="Pause", previous_key="J", default_key=None),
        dict(page=None, slot=None, command="SelectAll", previous_key=None, default_key="Ctrl+A")]
    assert goal[custom] == before[template] and before[custom]["Pause"] == "J"
    assert all(goal[p] == before[p] for p in sm.PROFILES if p != custom)
    assert reset.plan(1, 23, custom, goal)[0]["status"] == "unchanged"


@pytest.mark.parametrize("profile,confirm,token", [("premiere_pro", False, None), ("custom_3", False, None),
                                                  ("custom_1", True, None), ("custom_1", 1, "0"*64),
                                                  ("custom_2", True, ""), ("custom_1", False, "0"*64)])
def test_bad_request_never_reaches_studio(profile, confirm, token):
    with pytest.raises(ValueError):
        reset.reset(None, 1, profile, confirm, token)


@pytest.mark.parametrize("mismatch", ["label", "position", "color", "dirty", "focus", None])
def test_button_needs_native_caption_color_position_and_clean_dialog(monkeypatch, mismatch):
    st = Mock()
    card = Image.new("RGB", (600, 380))
    card.putpixel((34, 342), (104, 105, 109) if mismatch != "color" else (104, 105, 111))
    monkeypatch.setattr(reset.binding, "footer", lambda *args: mismatch == "dirty")
    monkeypatch.setattr(reset.binding, "focused", lambda *args: mismatch == "focus")
    st.ocr.return_value = [("Restablec.." if mismatch != "label" else "Cancelar",
                            (39, 336, 101, 349) if mismatch != "position" else (50, 336, 125, 349))]
    if mismatch:
        with pytest.raises(gui.StudioError):
            reset.check_button(st, card)
    else:
        reset.check_button(st, card)
    st._send.assert_not_called()


@pytest.fixture
def prepared(monkeypatch):
    st = Mock()
    session = Mock(owner=23, expected=maps())
    session.expected["custom_2"]["Pause"] = "J"
    state = (10, 23, 71)
    before = {"player": {"left_1": "J", "left_2": "Q"}}
    after = {"player": {"left_1": "Space", "left_2": "Q"}}
    card = Image.new("RGB", (600, 380))
    session.start.side_effect = [(state, before, (100, 200), card), (state, after, (100, 200), card)]
    monkeypatch.setattr(reset.binding, "Session", Mock(return_value=session))
    monkeypatch.setattr(reset.binding, "current_card", lambda *args: card)
    monkeypatch.setattr(reset.binding, "cells", lambda *args: before["player"])
    monkeypatch.setattr(reset.binding, "sheet", Mock(return_value=(after, (100, 200), card)))
    monkeypatch.setattr(reset, "check_button", Mock())
    monkeypatch.setattr(reset, "time", Mock())
    monkeypatch.setattr(sm, "read", maps)
    monkeypatch.setattr(reset.ui, "identity", Mock(return_value=state))
    return st, session


def test_preview_never_opens_dialog_or_presses_reset(prepared):
    st, session = prepared
    assert reset.reset(st, 1, "custom_2")["status"] == "preview"
    session.expected = maps()
    unchanged = reset.reset(st, 1, "custom_2")
    assert unchanged["status"] == "unchanged" and "expected_revision" not in unchanged
    session.start.assert_not_called()
    st._send.assert_not_called()


@pytest.mark.parametrize("difference", ["project", "process", "other_profile", "hidden", "original", "template"])
def test_stale_reset_is_rejected_before_opening(prepared, difference):
    st, session = prepared
    token = reset.reset(st, 1, "custom_2")["expected_revision"]
    if difference == "process":
        session.owner += 1
    if difference in ("other_profile", "hidden", "original", "template"):
        profile = {"other_profile": "custom_1", "template": "final_cut_pro"}.get(difference, "custom_2")
        session.expected[profile]["Cut" if difference == "hidden" else "Pause"] = "Ctrl+X"
    with pytest.raises(gui.StudioError, match="preview changed"):
        reset.reset(st, 2 if difference == "project" else 1, "custom_2", True, token)
    session.start.assert_not_called()
    st._send.assert_not_called()


@pytest.mark.parametrize("difference", ["new_overlay", "extra_change", "save_missing", "visual", None])
def test_one_press_and_complete_readback(monkeypatch, prepared, difference):
    st, session = prepared
    token = reset.reset(st, 1, "custom_2")["expected_revision"]
    if difference == "new_overlay":
        reset.ui.identity.return_value = (10, 23, 72)
    if difference in ("extra_change", "save_missing"):
        observed = maps()
        observed["custom_1" if difference == "extra_change" else "custom_2"]["Pause"] = "J"
        monkeypatch.setattr(sm, "read", lambda: observed)
    if difference == "visual":
        reset.binding.sheet.return_value = ({"player": {"left_1": "Space", "left_2": "X"}}, (100, 200), None)
    if difference:
        with pytest.raises(gui.StudioError):
            reset.reset(st, 1, "custom_2", True, token)
    else:
        result = reset.reset(st, 1, "custom_2", True, token)
        assert result["changed"] and result["status"] == "verified"
        assert session.start.call_count == session.close.call_count == 2
    if difference == "new_overlay":
        st._send.assert_not_called()
    else:
        st._send.assert_called_once_with(71, 172, 542, hover=.15)
