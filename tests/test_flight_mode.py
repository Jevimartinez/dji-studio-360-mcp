"""Camera View flight switches, including the stored default and the active UI state."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dji360 import draft, flight_mode as flight, gui, image_controls


def fixture(code=-1):
    return {"data": {"nodes": [
        {"id": "root", "__type__": "Draft", "tracks": ["track"]},
        {"id": "track", "__type__": "Track", "clips": [{"id": "shot", "e": 3000000}]},
        {"id": "shot", "__type__": "PanoramaVideo", "view_type": 2,
         "filters": [{"k": "PanoramaFilter", "v": "pf"}]},
        {"id": "pf", "__type__": "PanoramaFilter", "parent_id": "shot", "base_mode": code,
         "viewing_mode": 6, "stabilize_inter_frame": 1},
        {"id": "pose", "__type__": "PanoramaViewData", "parent_id": "shot", "view_param": [1, 2, 3, 60, 1]},
    ]}}


@pytest.mark.parametrize("code,label", [(-1, "auto"), (0, "follow"), (1, "fpv"), (99, "unknown")])
def test_saved_flight_mode(code, label):
    doc = fixture(code)
    assert draft.summarize(doc)["tracks"][0]["clips"][0]["image"]["flight_mode"] == label
    if code == 99:
        with pytest.raises(gui.StudioError):
            flight.projected_nodes(doc, "shot", "fpv")
        return
    assert flight.projected_nodes(doc, "shot", "fpv") == {n["id"]: n for n in fixture(1)["data"]["nodes"]}
    assert doc == fixture(code)


@pytest.mark.parametrize("problem", ["id", "duplicate", "owner", "type", "link"])
def test_check_filter_ownership(problem):
    doc = fixture()
    nodes = doc["data"]["nodes"]
    if problem == "id":
        nodes[3]["id"] = "elsewhere"
    elif problem == "duplicate":
        nodes.append(nodes[3])
    elif problem == "owner":
        nodes[3]["parent_id"] = "other"
    elif problem == "type":
        nodes[3]["__type__"] = "TransformFilter"
    else:
        nodes[2]["filters"] *= 2
    with pytest.raises(gui.StudioError):
        flight.projected_nodes(doc, "shot", "fpv")


@pytest.mark.parametrize("problem", [None, "disabled", "shift", "both", "none", "label", "duplicate", "clipped"])
def test_check_both_labels_and_switches(monkeypatch, problem):
    labels = [("Mododevuelo", (1430, 103, 1519, 114)), ("ModoFPV", (1430, 137, 1485, 147)),
              ("Mododeseguimiento", (1430, 170, 1546, 182))]
    control = SimpleNamespace(ClassName="LightBaseSwitch_QMLTYPE")
    rows = [({"role": "CheckBox", "box": (1662, y, 1686, y+14), "enabled": True, "checked": y == 168}, control)
            for y in (135, 168, 277)]
    if problem == "disabled":
        rows[1][0]["enabled"] = False
    if problem == "shift":
        rows[0][0]["box"] = (1662, 141, 1686, 155)
    if problem == "both":
        rows[0][0]["checked"] = True
    if problem == "none":
        rows[1][0]["checked"] = False
    if problem == "label":
        labels[1] = ("RockSteady", labels[1][1])
    if problem == "duplicate":
        labels.append(labels[-1])
    st = SimpleNamespace(by_id=lambda _: None, rel=lambda _: (435, 80, 1409, 183 if problem == "clipped" else 568),
                         ocr=lambda *_: labels)
    monkeypatch.setattr(flight.ui, "_header", lambda _: (1409, 0, 1705, 79))
    monkeypatch.setattr(flight.ui, "controls", lambda _: rows)
    if problem:
        with pytest.raises(gui.StudioError):
            flight.switches(st, 1)
    else:
        assert flight.switches(st, 1) == ("follow", {"fpv": rows[0][0], "follow": rows[1][0]})


@pytest.mark.parametrize("action,result", [("status", "verified"), ("follow", "unchanged"), ("fpv", "verified")])
def test_status_or_edit_from_default_preserves_other_nodes(monkeypatch, action, result):
    original = fixture()
    saved = deepcopy(original)
    old = draft.summarize(original)
    rows = {"fpv": {"box": (10, 10, 20, 20)}, "follow": {"box": (10, 30, 20, 40)}}
    player = Mock(pid=19, scale=1, fps=30)
    player.running.return_value = False
    player.frame.return_value = 45
    st = Mock()
    st.dialogs.return_value = []
    st.overlay.return_value = None
    st.click.side_effect = lambda *_: saved.update(fixture(1))
    backup = Mock(return_value="local")
    monkeypatch.setattr(draft, "load", lambda _: (None, deepcopy(saved)))
    monkeypatch.setattr(draft, "backup", backup)
    monkeypatch.setattr(flight.time, "sleep", lambda _: None)
    monkeypatch.setattr(flight.framing, "video_selection", lambda *_: ([], [0]))
    monkeypatch.setattr(flight, "switches", lambda *_: ("follow" if saved == original else "fpv", rows))
    image_controls.validate("flight_mode", action)
    response = flight.change(st, player, old, old["tracks"][0]["clips"], 0, action)
    assert response["status"] == result
    if action == "fpv":
        st.click.assert_called_once_with(15, 15)
        assert response["active_flight_mode"] == "fpv" and saved == fixture(1)
    else:
        st.click.assert_not_called()
        backup.assert_not_called()
        assert response["active_flight_mode"] == "follow" and response["image"]["flight_mode"] == "auto"


@pytest.mark.parametrize("value", [True, False, "auto", "off", "default", "high"])
def test_flight_switches_are_exclusive(value):
    with pytest.raises(ValueError):
        image_controls.validate("flight_mode", value)


@pytest.mark.parametrize("selection,active", [([0], "fpv"), ([0], "follow"), ([], "fpv")])
def test_read_auto_requires_the_source_switches_without_selecting(monkeypatch, selection, active):
    original = fixture()
    old = draft.summarize(original)
    player = Mock(pid=19, scale=1, fps=30)
    player.running.return_value = False
    player.frame.return_value = 45
    st, backup = Mock(), Mock()
    monkeypatch.setattr(flight, "Player", lambda *_: player)
    monkeypatch.setattr(draft, "load", lambda _: (None, deepcopy(original)))
    monkeypatch.setattr(draft, "backup", backup)
    monkeypatch.setattr(flight.framing, "video_selection", lambda *_: ([], selection))
    monkeypatch.setattr(flight, "switches", lambda *_: (active, {}))
    if selection:
        assert flight.read_source(st, 19, old, "shot") == active
    else:
        with pytest.raises(gui.StudioError, match="value=status"):
            flight.read_source(st, 19, old, "shot")
    assert not st.mock_calls
    backup.assert_not_called()
