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
