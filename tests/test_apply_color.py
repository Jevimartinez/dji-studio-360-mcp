import pytest

from dji360 import apply_color


def video(key):
    return {"clip_id": key, "type": "PanoramaVideo", "hsl": {"enabled": True}}


@pytest.mark.parametrize("ids", [[], ["a"], ["b", "a"], ["a", "a"], ["a", "b", "c"]])
def test_apply_all_requires_the_exact_track(ids):
    with pytest.raises(ValueError):
        apply_color.plan([video("a"), video("b")], ids, 0, "hsl")


def test_only_allow_enabled_section_on_multiple_osv_clips():
    clips = [video("a"), video("b")]
    ids = ["a", "b"]
    clips[0]["hsl"]["enabled"] = False
    assert apply_color.plan(clips, ids, 1, "hsl") == clips[1]["hsl"]
    with pytest.raises(ValueError):
        apply_color.plan(clips, ids, 0, "hsl")
    with pytest.raises(ValueError):
        apply_color.plan(clips[1:], ids[1:], 0, "hsl")
    clips[0]["type"] = "VideoClip"
    with pytest.raises(ValueError):
        apply_color.plan(clips, ids, 1, "hsl")


def test_verify_full_filter_including_hidden_settings():
    nodes = [{"id": name, "filters": [{"k": "HslFilter", "v": name+"f"}]} for name in "ab"]
    nodes.extend({"id": key+"f", "parent_id": key, "presets": [{"selection": {"h": {"range": .5}}}]}
                 for key in "ab")

    def saved():
        return apply_color.payloads({"data": {"nodes": nodes}}, [video("a"), video("b")], "hsl")

    assert saved()[0] == saved()[1]
    nodes[-1]["presets"][0]["selection"]["h"]["range"] = .25
    assert saved()[0] != saved()[1]
    nodes[0]["filters"] *= 2
    with pytest.raises(apply_color.gui.StudioError):
        saved()


def test_check_style_resource_and_strength_in_saved_payload():
    nodes = []
    for key in ("a", "b"):
        nodes.extend([
            {"id": key, "filters": [{"k": "StyleFilter", "v": key+"f"}]},
            {"id": key+"f", "parent_id": key, "resource_asset": key+"r", "factor": .75},
            {"id": key+"r", "type": 7, "locator": "FT_Test", "ref_nodes": [key+"f"]},
        ])

    def saved():
        return apply_color.payloads({"data": {"nodes": nodes}}, [video("a"), video("b")], "filter")

    assert saved()[0] == saved()[1]
    nodes[-1]["locator"] = "FT_Other"
    assert saved()[0] != saved()[1]
    nodes[-1]["ref_nodes"] = []
    with pytest.raises(apply_color.gui.StudioError):
        saved()


def test_verify_style_allows_new_unique_ids_including_the_source():
    from copy import deepcopy

    a, b = video("a"), video("b")
    old = {"tracks": [{"clips": [a, b]}], "markers": []}
    with pytest.raises(ValueError):
        apply_color.plan([a, b], ["a", "b"], 0, "filter")
    a["filter"] = {"id": "style", "resource": "FT_Test", "linked": True, "enabled": True, "strength": 80}
    assert apply_color.plan([a, b], ["a", "b"], 0, "filter") == a["filter"]
    new = deepcopy(old)
    dest = new["tracks"][0]["clips"][1]
    dest["filter"] = a["filter"].copy()
    assert not apply_color.verified(old, new, "filter", 0)
    dest["filter"]["id"] = "another"
    assert apply_color.verified(old, new, "filter", 0)
    new["tracks"][0]["clips"][0]["filter"]["id"] = "new-source"
    assert apply_color.verified(old, new, "filter", 0)
    dest["filter"]["strength"] = 79
    assert not apply_color.verified(old, new, "filter", 0)
    dest["filter"]["strength"] = 80
    new["markers"].append("new")
    assert not apply_color.verified(old, new, "filter", 0)
    assert "filter" not in b
