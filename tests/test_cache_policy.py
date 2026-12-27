from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import cache_policy as policy, gui


INI = """[General]
system_mode=99
[CacheCleaner]
resource_mode=0
resource_ageDays=90
resource_maxBytes=5368709120
resource_maxCount=-1
system_mode=3
system_ageDays=30
system_maxBytes=5368709120
system_maxCount=-1
"""

BASE = dict(resource=dict(mode="off", limit_gb=5, age_days=90),
            system=dict(mode="size", limit_gb=5, age_days=30))


def test_file_contains_hidden_limits_and_uses_binary_units(tmp_path):
    path = tmp_path / "setting.ini"
    path.write_text(INI, encoding="utf-8-sig")
    assert policy.saved(path) == BASE
    path.write_text(INI.replace("system_mode=3", "system_mode=1"), encoding="utf-8")
    assert policy.saved(path)["system"] == dict(BASE["system"], mode="age")


@pytest.mark.parametrize("line", ["", "system_mode=2", "system_mode=size", "system_mode=3\nsystem_mode=3",
                                  "system_mode=3\nresource_ageDays=90", "system_mode=-1",
                                  "system_mode=3\n[Unrelated]"])
def test_mode_must_be_unambiguous(tmp_path, line):
    path = tmp_path / "setting.ini"
    path.write_text(INI.replace("system_mode=3", line), encoding="utf-8")
    with pytest.raises(gui.StudioError):
        policy.saved(path)


@pytest.mark.parametrize("old,new", [("5368709120", "5368709121"), ("5368709120", "0"),
                                     ("maxCount=-1", "maxCount=2"), ("ageDays=30", "ageDays=-1")])
def test_unrecognized_limits_fail_closed(tmp_path, old, new):
    path = tmp_path / "setting.ini"
    path.write_text(INI.replace(old, new), encoding="utf-8")
    with pytest.raises(gui.StudioError):
        policy.saved(path)


@pytest.mark.parametrize("kw", [{}, {"mode": "bad"}, {"limit_gb": 0}, {"age_days": -1},
                                {"age_days": True}, {"limit_gb": 1.1}, {"limit_gb": 100000},
                                {"mode": "off", "limit_gb": 5}, {"age_days": 30, "limit_gb": 5},
                                {"mode": "age", "confirm": True}, {"mode": "age", "expected_revision": "a"},
                                {"mode": "age", "accept_cleanup": True}])
def test_validate_before_entering_studio(monkeypatch, kw):
    player = Mock()
    monkeypatch.setattr(policy, "Player", player)
    with pytest.raises(ValueError):
        policy.change(None, 1, "system", **kw)
    player.assert_not_called()


@pytest.mark.parametrize("mode,gb,days,cleanup", [
    ("off", None, None, False), ("size", None, None, False), ("age", None, None, True),
    (None, 5, None, False), (None, 6, None, False), (None, 4, None, True),
    (None, None, 31, False), (None, None, 29, True)])
def test_preview_only_targets_one_policy(mode, gb, days, cleanup):
    before = deepcopy(BASE)
    if days:
        before["system"]["mode"] = "age"
    original = deepcopy(before)
    info, after = policy.plan(7, 42, before, "system", mode, gb, days)
    assert info["requires_cleanup_consent"] == cleanup == ("warning" in info)
    assert info["already_set"] == (before == after)
    assert info["previous"] == before["system"] and info["requested"] == after["system"]
    assert before == original and before["resource"] == after["resource"]
    assert after["system"] == dict(mode=mode or before["system"]["mode"], limit_gb=gb or 5, age_days=days or 30)


def test_disallow_inactive_or_wrong_limit():
    for cache, size, age in [("resource", 6, None), ("resource", None, 30), ("system", None, 30)]:
        with pytest.raises(ValueError, match="matching"):
            policy.plan(1, 42, BASE, cache, None, size, age)


def test_revision_binds_both_caches_project_process_and_exact_change():
    def revision(pid=1, owner=42, source=BASE, cache="system", mode="age"):
        return policy.plan(pid, owner, source, cache, mode, None, None)[0]["expected_revision"]

    changed = deepcopy(BASE)
    changed["resource"]["limit_gb"] = 6
    assert len({revision(), revision(pid=2), revision(owner=41), revision(source=changed),
                revision(cache="resource"), revision(mode="size")}) == 6


def context(monkeypatch):
    state = deepcopy(BASE)
    player = Mock(scale=1, state=(100, 42))
    player.running.return_value = False
    player.frame.return_value = 10
    dialog, opened = Mock(), Mock()
    monkeypatch.setattr(policy, "Player", lambda *_: player)
    monkeypatch.setattr(policy, "saved", lambda _: deepcopy(state))
    monkeypatch.setattr(policy.draft, "load", lambda _: (None, {"draft": 1}))
    monkeypatch.setattr(policy.draft, "summarize", lambda _: {})
    monkeypatch.setattr(policy.ui, "open_settings", opened)
    monkeypatch.setattr(policy.prefs, "Preferences", lambda *_: dialog)
    monkeypatch.setattr(policy.prefs, "check_idle", Mock())
    monkeypatch.setattr(policy.time, "sleep", lambda _: None)
    return state, dialog, opened


def test_reject_stale_or_unapproved_cleanup_before_opening(monkeypatch):
    _, _, opened = context(monkeypatch)
    token = policy.plan(1, 42, BASE, "system", "age", None, None)[0]["expected_revision"]
    with pytest.raises(gui.StudioError, match="preview changed"):
        policy.change(None, 1, "system", mode="age", confirm=True, expected_revision="stale", accept_cleanup=True)
    with pytest.raises(ValueError, match="permission"):
        policy.change(None, 1, "system", mode="age", confirm=True, expected_revision=token)
    opened.assert_not_called()


@pytest.mark.parametrize("issue", ["saved", "order", "unchanged", "correct", "wrong"])
def test_native_mode_click_is_guarded_and_never_repeated(monkeypatch, issue):
    state, dialog, _ = context(monkeypatch)
    monkeypatch.setattr(policy, "inspect", lambda *_: ([], {}))
    clicks = []

    def menu(d, controls, index, select=None, guard=None):
        assert d is dialog and index == 1
        if select is not None:
            if issue == "saved":
                state["resource"]["age_days"] = 80
            guard(policy.LABELS[::-1] if issue == "order" else policy.LABELS)
            clicks.append(select)
            if issue == "correct":
                state["system"]["mode"] = "age"
            elif issue == "wrong":
                state["resource"]["mode"] = "age"
        return policy.LABELS

    monkeypatch.setattr(policy.prefs, "cache_menu", menu)
    mode = "size" if issue == "unchanged" else "age"
    info = policy.change(None, 1, "system", mode=mode)
    assert info["status"] == "preview" and not clicks
    kwargs = dict(mode=mode, confirm=True, accept_cleanup=True, expected_revision=info["expected_revision"])
    if issue in ("correct", "unchanged"):
        result = policy.change(None, 1, "system", **kwargs)
        assert result["status"] == ("verified" if issue == "correct" else "unchanged")
    else:
        with pytest.raises(gui.StudioError):
            policy.change(None, 1, "system", **kwargs)
    assert clicks == ([2] if issue in ("correct", "wrong") else [])


@pytest.mark.parametrize("cache", policy.CACHES)
@pytest.mark.parametrize("mode,box,value,new", [
    ("size", (366, 272, 414, 296), 5, 6), ("age", (359, 272, 407, 296), 30, 31)])
@pytest.mark.parametrize("issue", [None, "password", "stale", "readonly", "blur", "rejected", "moved"])
def test_numeric_input_sends_one_complete_value_only_to_the_bound_field(monkeypatch, cache, mode, box, value, new, issue):
    dialog, field, guard = Mock(), Mock(), Mock()
    view = dialog.view
    if cache == "resource":
        box = (box[0], box[1]-143, box[2], box[3]-143)
    view.rel.return_value = box
    view._target.return_value = view.hwnd
    field.IsEnabled = True
    field.HasKeyboardFocus = True
    field.IsPassword = issue == "password"
    pattern = field.GetValuePattern.return_value
    pattern.IsReadOnly = issue == "readonly"
    pattern.Value = str(value)
    policies = deepcopy(BASE)
    policies[cache].update(mode=mode, age_days=30)
    monkeypatch.setattr(policy, "inspect", lambda *_: ([], {cache: field}))
    monkeypatch.setattr(policy.time, "sleep", lambda _: None)

    def set_value(text):
        if issue == "blur":
            field.HasKeyboardFocus = False
        if issue == "moved":
            view.rel.return_value = (1, 2, 3, 4)
        if issue != "rejected":
            pattern.Value = text

    pattern.SetValue.side_effect = set_value
    if issue == "stale":
        guard.side_effect = [None, gui.StudioError("stale")]
    if not issue:
        policy.set_limit(dialog, policies, cache, new, guard)
        view.press_enter.assert_called_once_with()
        pattern.SetValue.assert_called_once_with(str(new))
        assert guard.call_count == 2
    else:
        with pytest.raises(gui.StudioError):
            policy.set_limit(dialog, policies, cache, new, guard)
        view.press_enter.assert_not_called()
        if issue in ("readonly", "password", "stale"):
            pattern.SetValue.assert_not_called()
        if issue == "rejected":
            assert [x.args[0] for x in pattern.SetValue.call_args_list] == [str(new), str(value)]
    assert all(c.args[0] for c in pattern.SetValue.call_args_list)


@pytest.mark.parametrize("problem", [None, "wrong_value", "unknown", "wrong_unit", "other_field"])
def test_both_policies_must_match_native_dialog(monkeypatch, problem):
    dialog = Mock()
    rows = [(dict(role="ComboBox", name=policy.LABELS[index], enabled=True,
                  box=(215, y, 439, y+28)), Mock()) for index, y in enumerate((93, 236))]
    edit = Mock()
    rows.append((dict(role="Edit", box=(366, 272, 414, 296), value="5"), edit))
    dialog.view.ocr.return_value = [("GB", ())]
    monkeypatch.setattr(policy.ui, "controls", lambda *_: rows)
    if problem == "wrong_value":
        rows[2][0]["value"] = "6"
    elif problem == "unknown":
        rows[0][0]["name"] = "unrecognized"
    elif problem == "wrong_unit":
        dialog.view.ocr.return_value = [("MB", ())]
    elif problem == "other_field":
        rows.append((dict(role="Edit", box=(15, 25, 30, 45)), Mock()))
    if problem:
        with pytest.raises(gui.StudioError):
            policy.inspect(dialog, BASE)
    else:
        assert policy.inspect(dialog, BASE)[1] == {"system": edit}
