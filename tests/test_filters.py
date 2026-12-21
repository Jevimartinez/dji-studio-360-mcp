from copy import deepcopy

import pytest

from dji360 import draft, filters


def summary():
    nodes = [
        {"id": "root", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "type": 1, "clips": [{"id": "clip", "e": 5000000}]},
        {"id": "clip", "__type__": "PanoramaVideo", "filters": [{"k": "StyleFilter", "v": "style"}]},
        {"id": "style", "__type__": "StyleFilter", "parent_id": "clip", "resource_asset": "resource",
         "factor": .8},
        {"id": "resource", "__type__": "Asset", "type": 7, "locator": "FT_StyleAir08", "ref_nodes": ["style"]},
    ]
    return draft.summarize({"data": {"nodes": nodes}})


def test_native_filter_readback():
    idx, current = filters.target(summary(), "clip", "status", None, None)
    assert idx == 0
    assert current == {"id": "style", "enabled": True, "strength": 80, "resource": "FT_StyleAir08", "linked": True}


@pytest.mark.parametrize("action,identifier,value", [
    ("strength", None, 50), ("strength", "other", 50), ("strength", "style", 101),
    ("strength", "style", -1), ("strength", "style", True), ("reset", "style", 75),
    ("unknown", "style", None), ("enable", None, None), ("disable", "other", None),
])
def test_bad_request_stops_before_ui(action, identifier, value):
    with pytest.raises(ValueError):
        filters.target(summary(), "clip", action, identifier, value)


def test_disable_keeps_filter_and_strength():
    before = summary()
    after = deepcopy(before)
    current = after["tracks"][0]["clips"][0]["filter"]
    current["enabled"] = False
    assert filters.verify(before, after, 0, "disable", False)
    with pytest.raises(ValueError):
        filters.target(after, "clip", "strength", "style", 40)
    current["strength"] = 0
    assert not filters.verify(before, after, 0, "disable", False)


def test_strength_preserves_all_other_fields():
    before = summary()
    after = deepcopy(before)
    current = after["tracks"][0]["clips"][0]["filter"]
    current["strength"] = 0
    assert filters.verify(before, after, 0, "strength", 0)
    current["resource"] = "other"
    assert not filters.verify(before, after, 0, "strength", 0)
