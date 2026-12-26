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


@pytest.mark.parametrize("action,key,value", [("strength", "factor", .41), ("reset", "factor", .8),
                                               ("disable", "disable", True)])
def test_style_filter_edits_keep_raw_effect_and_audio(action, key, value):
    from dji360 import effects

    def mixed():
        shot = dict(id="clip", __type__="VideoClip",
                    filters=[{"k": "StyleFilter", "v": "style"}, {"k": "EffectFilter", "v": "fx"}])
        style = dict(id="style", __type__="StyleFilter", parent_id="clip", factor=.5)
        fx = dict(id="fx", __type__="EffectFilter", parent_id="clip", effect_params={"strength": .5})
        audio = dict(id="audio", __type__="AudioBasicFilter", volume=.12345678)
        return {"data": {"nodes": [shot, style, fx, audio]}}

    expected = effects.protected_nodes(mixed(), "clip", action, style=True)
    doc = mixed()
    _, style, fx, audio = doc["data"]["nodes"]
    style[key] = value
    assert effects.protected_nodes(doc, "clip", action, style=True) == expected
    fx["effect_params"]["strength"] = .7
    assert effects.protected_nodes(doc, "clip", action, style=True) != expected
    fx["effect_params"]["strength"] = .5
    audio["volume"] += 1e-8
    assert effects.protected_nodes(doc, "clip", action, style=True) != expected


def test_style_application_does_not_ignore_existing_video_effect():
    from dji360 import effects, gui

    shot = dict(id="clip", __type__="VideoClip", filters=[{"k": "EffectFilter", "v": "fx"}])
    root = dict(id="draft", __type__="Draft", assets=["existing"])
    original = {"data": {"nodes": [root, shot]}}
    updated = deepcopy(original)
    nodes = updated["data"]["nodes"]
    nodes[0]["assets"].append("air")
    nodes[1]["filters"].append({"k": "StyleFilter", "v": "style"})
    nodes.extend([dict(id="style", __type__="StyleFilter", resource_asset="air", parent_id="clip"),
                  dict(id="air", __type__="Asset", type=7, ref_nodes=["style"])])
    expected = effects.protected_nodes(original, "clip", "apply", style=True)
    assert effects.protected_nodes(updated, "clip", "apply", style=True) == expected
    nodes[1]["filters"].pop(0)
    assert effects.protected_nodes(updated, "clip", "apply", style=True) != expected
    nodes[-1]["type"] = 6
    with pytest.raises(gui.StudioError):
        effects.protected_nodes(updated, "clip", "apply", style=True)


def test_retained_filter_asset_keeps_exact_metadata_and_catalog_position():
    from dji360 import effects

    shot = dict(id="clip", __type__="VideoClip", filters=[{"k": "StyleFilter", "v": "style"}])
    root = dict(id="draft", __type__="Draft", assets=["existing", "air"])
    style = dict(id="style", __type__="StyleFilter", resource_asset="air", parent_id="clip")
    asset = dict(id="air", __type__="Asset", type=7, locator="FT_A", ref_nodes=["style"])
    original = {"data": {"nodes": [root, shot, style, asset]}}
    updated = deepcopy(original)
    nodes = updated["data"]["nodes"]
    nodes[0]["assets"].append("night")
    nodes[2]["resource_asset"] = "night"
    del nodes[3]["ref_nodes"]
    nodes.append(dict(asset, id="night", locator="FT_B"))
    assert effects.application_verified(original, updated, "clip", style=True)
    assert effects.application_verified(updated, original, "clip", style=True)
    for field, value in [("locator", "FT_C"), ("ref_nodes", ["style"]), ("type", 6)]:
        stale = deepcopy(updated)
        stale["data"]["nodes"][3][field] = value
        assert not effects.application_verified(original, stale, "clip", style=True)
        assert not effects.application_verified(stale, original, "clip", style=True)
    nodes[0]["assets"] = ["air", "existing", "night"]
    assert not effects.application_verified(original, updated, "clip", style=True)
