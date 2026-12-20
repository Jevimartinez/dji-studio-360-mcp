from copy import deepcopy

import pytest

from dji360 import replace_clip


def fixture():
    def shot(cid, start):
        return {"clip_id": cid, "timeline": [start, start+3], "type": "PanoramaVideo",
                "view_mode": "free view", "file": "C:/first.osv", "source_in": 10,
                "source_out": 13, "basic": {"exposure": 12}, "keyframes": [{"t": 0}]}
    return {"tracks": [{"clips": [shot("a", 0), shot("b", 3)]}], "markers": []}


def test_preview_lists_potential_losses_before_confirming():
    old = fixture()
    old["tracks"][0]["clips"][1]["keyframe_groups"] = [{"id": "tracked"}]
    idx, result = replace_clip.plan(old, "b", "C:/other.osv", 10, False, None, None)
    assert idx == 1 and result["keys_at_risk"] == 1 and result["groups_at_risk"] == ["tracked"]
    for count, groups in [(None, None), (1, []), (0, ["tracked"]), (1, ["stale"])]:
        with pytest.raises(ValueError):
            replace_clip.plan(old, "b", "C:/other.osv", 10, True, count, groups)
    assert replace_clip.plan(old, "b", "C:/other.osv", 10, True, 1, ["tracked"]) == (idx, result)


@pytest.mark.parametrize("file,duration", [("C:/first.osv", 8), ("C:/other.osv", 2)])
def test_wrong_media(file, duration):
    with pytest.raises(ValueError):
        replace_clip.plan(fixture(), "a", file, duration, False, None, None)


def test_replace_confirms_only_one_source_and_preserved_effects():
    old = fixture()
    idx, result = replace_clip.plan(old, "b", "C:/other.osv", 10, True, 1, [])
    new = deepcopy(old)
    a, b = new["tracks"][0]["clips"]
    b.update(file="C:/other.osv", source_in=0, source_out=3, keyframes=[], static_view={"yaw": 0})
    assert replace_clip.confirmed(old, new, idx, result, True)
    b["basic"]["exposure"] = 0
    assert not replace_clip.confirmed(old, new, idx, result, True)
    assert replace_clip.confirmed(old, new, idx, result, False)
    a["file"] = "C:/unexpected.osv"
    assert not replace_clip.confirmed(old, new, idx, result, False)
