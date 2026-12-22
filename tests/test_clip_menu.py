import pytest

from dji360 import clip_menu


def fixture():
    return {"tracks": [{"clips": [{"clip_id": name, "timeline": [a, b], "type": "PanoramaVideo"}
                                  for name, a, b in [("a", 0, 3), ("b", 3, 5), ("c", 5, 9)]]}], "markers": []}


@pytest.mark.parametrize("name,ripple,ranges", [
    ("a", True, [[0, 2], [2, 6]]), ("b", True, [[0, 3], [3, 7]]),
    ("b", False, [[0, 3], [5, 9]]), ("c", False, [[0, 3], [3, 5]])])
def test_delete_only_one_shot(name, ripple, ranges):
    old = fixture()
    plan = clip_menu.deletion_plan(old, name, ["a", "b", "c"], ripple)
    shots = plan["tracks"][0]["clips"]
    assert [c["timeline"] for c in shots] == ranges
    assert [c["clip_id"] for c in shots] == [ch for ch in "abc" if ch != name]
    assert old == fixture()


@pytest.mark.parametrize("ids", [[], ["a", "b"], ["b", "a", "c"], ["a", "b", "b"]])
def test_stale_list_fails_closed(ids):
    with pytest.raises(ValueError):
        clip_menu.deletion_plan(fixture(), "a", ids, True)


def test_mixed_menu_requires_explicit_support_and_keeps_neighbors():
    old = fixture()
    clips = old["tracks"][0]["clips"]
    clips[0]["type"] = clips[2]["type"] = "VideoClip"
    with pytest.raises(clip_menu.gui.StudioError):
        clip_menu.index_of(old, "b")
    assert clip_menu.index_of(old, "a", allow_flat=True) == 0
    kept = clip_menu.deletion_plan(old, "b", list("abc"), True)["tracks"][0]["clips"]
    assert kept == [clips[0], dict(clips[2], timeline=[3, 7])]
    clips[2]["type"] = "AudioClip"
    with pytest.raises(clip_menu.gui.StudioError):
        clip_menu.deletion_plan(old, "a", list("abc"), True)


def test_no_implicit_marker_loss_or_removal_of_last_clip():
    old = fixture()
    old["markers"].append({"seconds": 1})
    with pytest.raises(ValueError):
        clip_menu.deletion_plan(old, "a", list("abc"), True)
    old["markers"] = []
    old["tracks"][0]["clips"] = old["tracks"][0]["clips"][:1]
    with pytest.raises(ValueError):
        clip_menu.deletion_plan(old, "a", ["a"], True)
