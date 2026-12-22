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


@pytest.mark.parametrize("names,ripple,want", [
    ("ab", True, [[0, 4]]), ("ab", False, [[5, 9]]),
    ("bc", True, [[0, 3]]), ("bc", False, [[0, 3]])])
def test_removal_preserves_survivors_and_input(names, ripple, want):
    old = fixture()
    plan = clip_menu.removal_plan(old, list(names), list("abc"), ripple)
    assert [c["timeline"] for c in plan["tracks"][0]["clips"]] == want
    assert old == fixture()


@pytest.mark.parametrize("names", ["", "ac", "bcx", "aa", "ca", "abc", "xa"])
def test_group_removal_refuses_unknown_nonconsecutive_or_all(names):
    with pytest.raises(ValueError):
        clip_menu.removal_plan(fixture(), list(names), list("abc"), True)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_group_rejects_transitions_at_either_edge_or_inside(index):
    old = fixture()
    clips = old["tracks"][0]["clips"]
    clips.append({"clip_id": "d", "timeline": [9, 10], "type": "PanoramaVideo"})
    clips[index]["transition_out"] = {"name": "Fade"}
    with pytest.raises(ValueError, match="transitions"):
        clip_menu.removal_plan(old, list("bc"), list("abcd"), True)


def test_group_preview_never_selects_or_deletes(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    monkeypatch.setattr(clip_menu.draft, "load", lambda pid: (None, fixture()))
    monkeypatch.setattr(clip_menu.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(clip_menu, "Player", lambda *args: SimpleNamespace(running=lambda: False, scale=1))
    monkeypatch.setattr(clip_menu.timeline, "switches", lambda *args: (None, {"magnet": True}))
    invoke, backup = Mock(), Mock()
    monkeypatch.setattr(clip_menu, "invoke", invoke)
    monkeypatch.setattr(clip_menu.draft, "backup", backup)
    plan = clip_menu.delete_group(None, 1, list("ab"), list("abc"), True)
    assert plan["status"] == "preview" and plan["remaining"] == ["c"] and plan["ranges"] == [[0, 4]]
    with pytest.raises(clip_menu.gui.StudioError, match="magnet"):
        clip_menu.delete_group(None, 1, list("ab"), list("abc"), False, True)
    invoke.assert_not_called()
    backup.assert_not_called()
