import json
from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import dashboard, draft, gui


@pytest.mark.parametrize("offset", [13, 21])
def test_switch_anchors_grid_to_unique_checkbox(monkeypatch, offset):
    class View:
        def by_id(self, name):
            assert name == "playerOverlay"
            return (0, 80, 1000, 774)

        def rel(self, obj):
            return obj

    item = dict(role="CheckBox", enabled=True, name="Panel de instrumentos",
                box=(1000+offset, 90, 1190, 118), checked=False)
    items = [(item, None)]
    monkeypatch.setattr(dashboard.ui, "controls", lambda st: items)
    assert dashboard.switch(View()) == (1000+offset-21, False)
    items.append((dict(item, box=(1034-offset, 90, 1190, 118)), None))
    assert dashboard.switch(View()) is None
    for attr in [dict(box=(1014, 90, 1190, 118)), dict(box=(1013, 91, 1190, 119)),
                 dict(enabled=False), dict(name="Filter"), dict(checked=1)]:
        items[:] = [(dict(item, **attr), None)]
        assert dashboard.switch(View()) is None


def sample():
    data = {"category": "general", "enabled": True, "fitDataPath": "private",
            "stickers": [{"type": "date", "text": "private"}, {"type": "altitude"}]}
    return {"__type__": "CustomRenderFilter", "id": "id", "parent_id": "clip",
            "custom_data": json.dumps(data)}


def project(active=True):
    shot = {"type": "PanoramaVideo", "clip_id": "clip", "timeline": [0, 8]}
    if active:
        shot["dashboard"] = draft.dashboard_summary(sample(), "clip")
    return {"tracks": [{"type": 1, "clips": [shot]}], "markers": []}


def test_read_back_without_disclosing_activity_file_or_overlay_content():
    node = sample()
    result = draft.dashboard_summary(node, "clip")
    assert result == {"id": "id", "linked": True, "enabled": True, "template": "general",
                      "external_data": True, "time_alignment": False, "offset_ms": None, "unit_index": None,
                      "metrics": ["date", "altitude"]}
    assert "private" not in str(result)
    node["disable"] = True
    assert not draft.dashboard_summary(node, "clip")["enabled"]
    assert not draft.dashboard_summary(node, "other")["linked"]


@pytest.mark.parametrize("data", ["", "[]", "null", "{}", '{"category":"other"}',
                                  '{"category":"general","enabled":true,"stickers":[{}]}'])
def test_unrecognized_custom_render_filters_cannot_be_edited(data):
    node = dict(sample(), custom_data=data)
    assert not draft.dashboard_summary(node, "clip")["linked"]


@pytest.mark.parametrize("action,key,metric,download", [
    ("add", None, None, False), ("disable", None, None, False), ("enable", "other", None, False),
    ("show", "id", "wrong", False), ("hide", "id", None, False), ("reset", "id", "timer", False),
    ("status", None, None, True), ("remove", "id", None, False),
])
def test_validate_action_before_ui(action, key, metric, download):
    with pytest.raises(ValueError):
        dashboard.target(project(), "clip", action, key, metric, download)


def test_layout_history_checks_position_and_units_even_if_summary_is_unchanged():
    node = sample()
    doc = {"data": {"nodes": [node]}}
    before = draft.dashboard_controls(doc)
    data = json.loads(node["custom_data"])
    data["stickers"][0]["text"] = "different"
    node["custom_data"] = json.dumps(data)
    assert draft.dashboard_controls(doc) == before
    for key in ("x", "y", "width", "height", "unitOption"):
        changed = deepcopy(data)
        changed["stickers"][0][key] = 1
        node["custom_data"] = json.dumps(changed)
        assert draft.dashboard_summary(node, "clip") == draft.dashboard_summary(sample(), "clip")
        assert draft.dashboard_controls(doc, "id") != before
        assert draft.dashboard_controls(doc, "other") == {}
    assert "private" not in str(before)


def test_only_history_compares_activity_paths_without_changing_public_readback():
    node = sample()
    doc = {"data": {"nodes": [node]}}
    before = draft.dashboard_controls(doc)
    history = draft.dashboard_controls(doc, include_source=True)
    data = json.loads(node["custom_data"])
    data["fitDataPath"] = "different"
    node["custom_data"] = json.dumps(data)
    assert draft.dashboard_controls(doc) == before
    assert draft.dashboard_controls(doc, include_source=True) != history
    assert draft.dashboard_summary(node, "clip") == draft.dashboard_summary(sample(), "clip")


def test_confirm_exact_change():
    old, after = project(), project()
    entry = after["tracks"][0]["clips"][0]["dashboard"]
    entry["metrics"].insert(0, "timer")
    assert dashboard.verified(old, after, 0, "show", "timer")
    assert not dashboard.verified(old, after, 0, "show", "speed")
    assert dashboard.verified(after, old, 0, "hide", "timer")
    assert not dashboard.verified(project(False), after, 0, "add", None)
    entry["external_data"] = False
    assert dashboard.verified(project(False), after, 0, "add", None)
    assert not dashboard.verified(old, after, 0, "show", "timer")
    old = deepcopy(after)
    entry["enabled"] = False
    assert dashboard.verified(old, after, 0, "disable", None)
    after["markers"].append("different")
    assert not dashboard.verified(old, after, 0, "disable", None)


@pytest.mark.parametrize("color,status", [("#ff093b", "selected"), ("white", "available"),
                                         ("#5f5f5f", "unavailable")])
def test_metric_icon_states(color, status):
    image = Image.new("RGB", (300, 600), "#202123")
    point = dashboard.metric_point(0, "timer")
    assert point == (114, 273)
    with pytest.raises(gui.StudioError):
        dashboard.icon(image, point)
    ImageDraw.Draw(image).rectangle((108, 267, 120, 280), fill=color)
    assert dashboard.icon(image, point) == status


def test_download_requires_explicit_permission(monkeypatch):
    monkeypatch.setattr(dashboard.ui, "panel", lambda *args: None)
    monkeypatch.setattr(dashboard, "tile", lambda *args: "download")
    monkeypatch.setattr(dashboard, "cached", lambda: False)
    with pytest.raises(ValueError, match="permission"):
        dashboard.add(None, type("Player", (), {"pid": 42})(), {}, 0, False)


def test_clear_only_the_verified_dashboard_tooltip(monkeypatch):
    class View:
        cleared = False
        hwnd = 42

        def shot(self):
            return self.cleared

        def ocr(self, area, scale, image):
            if area[1] == 122:
                return [("General", (228, 131, 268, 141))]
            return [("posicion predeterminada", (5, 270, 275, 285))]

        def dialogs(self):
            return []

        def overlay(self):
            return None

        def _send(self, hwnd, x, y, hover):
            assert (hwnd, x, y) == (42, 248, 136)
            self.cleared = True

    view = View()
    monkeypatch.setattr(dashboard, "switch", lambda st: (0, True))
    monkeypatch.setattr(dashboard.time, "sleep", lambda _: None)
    monkeypatch.setattr(dashboard, "grid_state", lambda st, image, right:
                        {"timer": "available" if image else "selected"})
    _, items = dashboard.controls(view, {"enabled": True, "metrics": []})
    assert view.cleared and all(state == "available" for state in items.values())


def test_video_source_sentinel_and_native_mileage_spelling():
    node = sample()
    data = json.loads(node["custom_data"])
    data.update(fitDataPath="videoSource", stickers=[{"type": "totalmMileage"}])
    node["custom_data"] = json.dumps(data)
    saved = draft.dashboard_summary(node, "clip")
    assert not saved["external_data"]
    assert saved["metrics"] == ["totalMileage"]
    assert "offset_ms" not in saved
    data.update(fitDataPath="private", offsetTime=100, timeType=0, offsetTimeEnabled=True)
    node["custom_data"] = json.dumps(data)
    saved = draft.dashboard_summary(node, "clip")
    assert saved["offset_ms"] == 100 and saved["unit_index"] == 0 and saved["time_alignment"]


def test_reordered_activity_grid_uses_current_labels(monkeypatch):
    order = list(dashboard.GRID)
    order[2], order[6] = order[6], order[2]
    names = iter(order)
    monkeypatch.setattr(dashboard, "metric_name", lambda *args: next(names))
    monkeypatch.setattr(dashboard, "icon", lambda *args: "available")
    grid = dashboard.grid_state(None, None, 0)
    assert dashboard.point_for(None, 0, grid, "show", "speed") == (180, 273)
    assert dashboard.point_for(None, 0, grid, "show", "altitude") == (180, 343)
    monkeypatch.setattr(dashboard, "metric_name", lambda *args: "date")
    with pytest.raises(gui.StudioError, match="Duplicate"):
        dashboard.grid_state(None, None, 0)


def test_dashboard_badge_after_effect_must_belong_to_same_shot():
    boxes = [(106, 1043, 164, 1057), (506, 1043, 564, 1057)]
    first, second = (167, 1043, 254, 1057), (257, 1043, 414, 1057)
    badges = dashboard.visible_badges
    assert badges([second, first], boxes, 0, 960) == [first, second]
    assert badges([second], boxes, 0, 960) == []
    assert badges([first, second, second], boxes, 0, 960) == [first]
    assert badges([first, second], boxes, 1, 960) == []
    assert badges([first, second], boxes[:1], 0, 410) == [first]
    assert badges([first, second], [boxes[0], (420, 1043, 478, 1057)], 0, 960) == [first]
    assert badges([first, (257, 1044, 414, 1058)], boxes, 0, 960) == [first]


@pytest.mark.parametrize("selection,cleared,saves_on,expected", [
    (True, True, 2, 2), (True, True, 1, 1), (False, True, 1, 1), (True, False, 1, 1)])
def test_reset_rechecks_selection_and_layout_before_retry(monkeypatch, selection, cleared, saves_on, expected):
    from types import SimpleNamespace

    class View:
        hwnd = 42
        clicks = 0

        def _send(self, hwnd, x, y, hover):
            assert (hwnd, x, y) == (42, 267, 235)
            self.clicks += 1

    view = View()
    saved = project()
    player = SimpleNamespace(pid=1, scale=1, running=lambda: False, state="editor")
    monkeypatch.setattr(dashboard, "Player", lambda st, pid: player)
    monkeypatch.setattr(dashboard.framing, "select_ids", lambda *args, **kwargs: None)
    monkeypatch.setattr(dashboard.filters, "guard", lambda *args: None)
    monkeypatch.setattr(dashboard, "open_panel", lambda *args: None)
    monkeypatch.setattr(dashboard, "controls", lambda *args: (0, {}))
    monkeypatch.setattr(dashboard, "point_for", lambda *args: (267, 235))
    monkeypatch.setattr(dashboard, "has_selection", lambda st: selection if not st.clicks else not cleared)
    monkeypatch.setattr(dashboard.ui, "identity", lambda st: "editor")
    monkeypatch.setattr(dashboard.time, "sleep", lambda delay: None)
    monkeypatch.setattr(dashboard, "protected_nodes", lambda *args: {})
    monkeypatch.setattr(draft, "load", lambda pid: (None, view.clicks))
    monkeypatch.setattr(draft, "summarize", lambda doc: saved)
    monkeypatch.setattr(draft, "dashboard_controls", lambda doc, key: {"id": doc >= saves_on})
    monkeypatch.setattr(draft, "backup", lambda pid: "backup")
    result = dashboard.change(view, 1, "clip", "reset", "id")
    assert result["status"] == "verified" and view.clicks == expected


@pytest.mark.parametrize("case", ["verified", "stale", "missing", "unlinked", "ambiguous"])
def test_obscured_badge_uses_guarded_inspector(monkeypatch, case):
    from types import SimpleNamespace

    state = project(case != "unlinked")
    seen = []
    tabs = []
    item = SimpleNamespace(ClassName="IconTextButton_QMLTYPE")
    buttons = [({"role": "Button", "enabled": True, "box": box}, item)
               for box in ((167, 1043, 324, 1057), (327, 1043, 484, 1057))]
    player = SimpleNamespace(pid=1, scale=1, frame=lambda: 301 if case == "stale" and tabs else 300)
    view = SimpleNamespace(shot=lambda: SimpleNamespace(width=960),
                           ocr=lambda *args: [("Dashboard General" if case == "ambiguous" else "anel", None)])
    monkeypatch.setattr(dashboard.ui, "controls", lambda st: buttons)
    monkeypatch.setattr(dashboard.framing, "video_selection", lambda *args: ([(106, 1043, 164, 1057)], [0]))
    monkeypatch.setattr(dashboard.filters, "guard", lambda st, p, before, i: seen.append((p.pid, i)))
    monkeypatch.setattr(dashboard, "switch", lambda st: bool(tabs) and case != "missing")
    monkeypatch.setattr(dashboard.ui, "inspector", lambda st, pid, name: tabs.append((pid, name)))
    if case == "verified":
        dashboard.open_panel(view, player, state, 0)
        assert seen == [(1, 0), (1, 0)]
    else:
        with pytest.raises(gui.StudioError):
            dashboard.open_panel(view, player, state, 0)
    assert tabs == ([] if case in ("unlinked", "ambiguous") else [(1, "dashboard")])


def mixed():
    state = project()
    picture, = state["tracks"]
    picture.update(type=1, id="video")
    picture["clips"].insert(0, {"type": "VideoClip", "clip_id": "flat", "timeline": [0, 4]})
    picture["clips"][1]["timeline"] = [4, 12]
    state["tracks"].append({"type": 2, "id": "audio", "clips": [
        {"type": "AudioClip", "clip_id": "music", "timeline": [5, 10], "audio": {"extracted": False}}]})
    return state


def test_dashboard_targets_only_video_on_mixed_rows():
    state = mixed()
    assert dashboard.target(state, "flat", "add", None, None, False) == (0, None)
    assert dashboard.target(state, "clip", "status", None, None, False)[0] == 1
    with pytest.raises(ValueError):
        dashboard.target(state, "music", "add", None, None, False)
    state["tracks"][1]["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError):
        dashboard.target(state, "clip", "status", None, None, False)


def test_mixed_dashboard_verifies_neighbors_and_independent_soundtrack():
    from dji360 import dashboard_source

    state = mixed()
    after = deepcopy(state)
    panel = after["tracks"][0]["clips"][1]["dashboard"]
    panel["metrics"].remove("date")
    assert dashboard.verified(state, after, 1, "hide", "date")
    assert dashboard_source.verified(state, after, 1, True)
    for row in (0, 1):
        changed = deepcopy(after)
        changed["tracks"][row]["clips"][0]["volume"] = .9
        assert not dashboard.verified(state, changed, 1, "hide", "date")
        assert not dashboard_source.verified(state, changed, 1, True)
    after["tracks"].pop()
    assert not dashboard.verified(state, after, 1, "hide", "date")
    assert not dashboard_source.verified(state, after, 1, True)


def test_dashboard_addition_preserves_exact_native_neighbors():
    video = {"id": "clip", "__type__": "VideoClip", "filters": [{"k": "StyleFilter", "v": "style"}]}
    music = {"id": "music", "__type__": "AudioClip", "volume": .600001}
    other = {"id": "other", "__type__": "PanoramaVideo", "filters": []}
    doc = {"data": {"nodes": [video, music, other]}}
    old = deepcopy(dashboard.protected_nodes(doc, "clip", None, "add"))
    link = {"k": "CustomRenderFilter", "v": "id"}
    video["filters"].insert(0, link)
    node = sample()
    doc["data"]["nodes"].append(node)
    active = draft.dashboard_summary(node, "clip")
    assert dashboard.protected_nodes(doc, "clip", active, "add") == old
    before = deepcopy(dashboard.protected_nodes(doc, "clip", active, "move"))
    data = json.loads(node["custom_data"])
    data["stickers"][0]["x"] = 20
    node["custom_data"] = json.dumps(data)
    assert dashboard.protected_nodes(doc, "clip", active, "move") == before
    node["custom_data"] = json.dumps(dict(data, fitDataPath="different"))
    assert dashboard.protected_nodes(doc, "clip", active, "move") != before
    node["custom_data"] = json.dumps(data)
    music["volume"] += .000001
    assert dashboard.protected_nodes(doc, "clip", active, "move") != before
    assert dashboard.protected_nodes(doc, "clip", active, "add") != old
    other["filters"].append(link)
    with pytest.raises(gui.StudioError, match="ownership"):
        dashboard.protected_nodes(doc, "clip", active, "move")
    other["filters"].clear()
    video["filters"].append(link)
    with pytest.raises(gui.StudioError, match="reference"):
        dashboard.protected_nodes(doc, "clip", active, "move")
