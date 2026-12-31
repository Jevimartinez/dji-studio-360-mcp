"""Video inspector targets must exclude all native titles and sound layers."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import dashboard, effects, filter_library, filters, framing, gui, title_range


def layered():
    def audio(key):
        return {"type": 2, "id": key, "clips": [
            {"type": "AudioClip", "clip_id": key+"1", "audio": {"extracted": False}}]}

    return {"tracks": [
        {"type": 1, "id": "v", "clips": [
            {"type": "VideoClip", "clip_id": "first"},
            {"type": "PanoramaVideo", "clip_id": "shot"}]},
        audio("a"),
        {"type": 3, "id": "text", "clips": [{"type": "TextClip", "clip_id": "title", "text": "Test"}]},
        audio("b"),
    ]}


@pytest.mark.parametrize("target", ["shot", "title", "a1", "b1", "unknown"])
def test_inspector_targets_preserve_video_order(target):
    doc = layered()
    requests = [
        lambda: effects.target(doc, "apply", target, None, "retro", "FT_RollingShow", False),
        lambda: filter_library.target(doc, target, None),
        lambda: dashboard.target(doc, target, "add", None, None, False),
    ]
    for request in requests:
        if target == "shot":
            assert request() == (1, None)
        else:
            with pytest.raises(ValueError):
                request()
    assert framing.video_drop(doc, (490, 700), layers=True) == (500, 735)
    with pytest.raises(gui.StudioError):
        framing.video_index(doc, "shot")


@pytest.mark.parametrize("selected", [[], ["shot"], ["shot", "title"], ["title"], ["a1"], ["shot", "b1"]])
def test_live_selection_excludes_every_overlay(monkeypatch, selected):
    boxes = [(92, 750, 105, 760), (490, 750, 503, 760)]
    locate = Mock(return_value=({}, 84, 1920, selected, boxes, {}))
    monkeypatch.setattr(title_range, "locate", locate)
    doc = layered()
    if selected in ([], ["shot"]):
        assert framing.layer_selection("st", "player", doc) == (boxes, [1] if selected else [])
    else:
        with pytest.raises(gui.StudioError):
            framing.layer_selection("st", "player", doc)
    locate.assert_called_once_with("st", "player", doc)


@pytest.mark.parametrize("case", ["empty", "duplicate", "extracted", "foreign", "video"])
def test_mixed_targets_reject_ambiguous_or_unsupported_tracks(case):
    doc = layered()
    row = doc["tracks"][-1]
    if case == "empty":
        row["clips"].clear()
    elif case == "duplicate":
        row["clips"][0]["clip_id"] = "shot"
    elif case == "extracted":
        row["clips"][0]["audio"]["extracted"] = True
    elif case == "foreign":
        doc["tracks"][2]["clips"][0]["type"] = "Unknown"
    else:
        row["type"] = 1
    with pytest.raises(gui.StudioError):
        filter_library.target(doc, "shot", None)


@pytest.mark.parametrize("row", [0, 1, 2, 3])
def test_filter_strength_preserves_all_other_clips(row):
    doc = layered()
    style = dict(id="style", linked=True, enabled=True, strength=80)
    doc["tracks"][0]["clips"][1]["filter"] = style
    assert filters.target(doc, "shot", "strength", "style", 21) == (1, style)
    after = deepcopy(doc)
    after["tracks"][0]["clips"][1]["filter"]["strength"] = 21
    assert filters.verify(doc, after, 1, "strength", 21)
    after["tracks"][row]["clips"][0]["timeline"] = [3, 5]
    assert not filters.verify(doc, after, 1, "strength", 21)
