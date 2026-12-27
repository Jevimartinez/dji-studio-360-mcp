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


def native_doc():
    links = []
    nodes = [dict(id="project", __type__="Draft", tracks=["video"]),
             dict(id="video", __type__="Track", type=1, clips=links, parent_id="project"),
             dict(id="shared", __type__="Asset", ref_nodes=list("abcde")),
             dict(id="filter", __type__="TransformFilter", parent_id="b"),
             dict(id="nested", __type__="Metadata", parent_id="filter")]
    start = 0
    for name in "abcde":
        end = start+1000555
        links.append(dict(id=name, s=start, e=end))
        nodes.append(dict(id=name, parent_id="video", __type__="VideoClip",
                          time_range=[start, end], resource_asset="shared"))
        start = end
    return dict(data=dict(nodes=nodes))


@pytest.mark.parametrize("names", ["xz", "aa", "ca", "aca", "cf"])
def test_separated_removal_needs_unique_ordered_ids(names):
    with pytest.raises(ValueError):
        clip_menu.removal_runs(list("abcde"), list(names))


@pytest.mark.parametrize("magnet", [False, True])
def test_separated_group_and_single_preserve_precise_ranges(magnet):
    doc = native_doc()
    runs = clip_menu.removal_runs(list("abcde"), list("abd"))
    assert runs == [["a", "b"], ["d"]]
    first, last = clip_menu.separate_steps(doc, runs, list("abcde"), magnet)
    assert first[0] == ["d"] and last[0] == ["a", "b"]
    assert first[4] == last[2] and first[3] == last[1]
    result = last[4]
    assert set(result) == {"project", "video", "shared", "c", "e"}
    assert result["shared"]["ref_nodes"] == ["c", "e"]
    assert result["c"]["time_range"] == ([0, 1000555] if magnet else [2001110, 3001665])
    assert result["e"]["time_range"] == ([1000555, 2001110] if magnet else [4002220, 5002775])
    assert last[3]["tracks"][0]["clips"][1]["timeline"] == ([1.001, 2.001] if magnet else [4.002, 5.003])
    assert doc == native_doc()


@pytest.mark.parametrize("problem", ["duplicate", "parent", "range", "gap", "marker", "stale"])
def test_separate_preflight_covers_the_last_command_before_any_input(monkeypatch, problem):
    doc = native_doc()
    nodes = clip_menu.timeline.history_nodes(doc)
    order = list("abcde")
    if problem == "duplicate":
        doc["data"]["nodes"].append(nodes["nested"])
    elif problem == "parent":
        nodes["a"]["parent_id"] = "other"
    elif problem == "range":
        nodes["c"]["time_range"][0] += 1
    elif problem == "gap":
        nodes["c"]["time_range"][0] += 1
        nodes["video"]["clips"][2]["s"] += 1
    elif problem == "marker":
        nodes["project"]["marks_id"] = "nested"
        nodes["nested"]["marks"] = [dict(p=100)]
    else:
        order[-1] = "stale"
    monkeypatch.setattr(clip_menu.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(clip_menu, "invoke", lambda *_a, **_kw: pytest.fail("unexpected input"))
    with pytest.raises((ValueError, clip_menu.gui.StudioError)):
        clip_menu.delete_group(None, 1, list("ad"), order, True, True)


def mock_removals(monkeypatch, doc):
    from unittest.mock import Mock

    player = Mock(scale=1)
    player.running.return_value = False
    monkeypatch.setattr(clip_menu, "Player", lambda *_: player)
    monkeypatch.setattr(clip_menu.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(clip_menu.timeline, "switches", lambda *_: (None, {"magnet": True}))
    monkeypatch.setattr(clip_menu.ui, "editor", lambda *_: player.state)
    monkeypatch.setattr(clip_menu.time, "sleep", lambda *_: None)
    backup, invoke = Mock(return_value="backup-path"), Mock()
    monkeypatch.setattr(clip_menu.draft, "backup", backup)
    monkeypatch.setattr(clip_menu, "invoke", invoke)
    return Mock(overlay=lambda: None, dialogs=lambda: []), backup, invoke


def test_separate_preview_binds_raw_nodes_selection_and_project(monkeypatch):
    doc = native_doc()
    st, backup, invoke = mock_removals(monkeypatch, doc)
    order = list("abcde")
    plan = clip_menu.delete_group(st, 1, list("abd"), order, True)
    assert plan["undo_steps"] == 2 and plan["remaining"] == ["c", "e"]
    assert plan["selections"] == [["d"], ["a", "b"]]
    token = plan["expected_revision"]
    for pid, ids, revision in [(1, "abd", None), (1, "ad", token), (2, "abd", token)]:
        with pytest.raises(clip_menu.gui.StudioError, match="expected_revision"):
            clip_menu.delete_group(st, pid, list(ids), order, True, True, revision)
    with pytest.raises(ValueError):
        clip_menu.delete_group(st, 1, list("ab"), order, True, True, token)
    doc["data"]["nodes"][4]["hidden"] = 1
    with pytest.raises(clip_menu.gui.StudioError, match="expected_revision"):
        clip_menu.delete_group(st, 1, list("abd"), order, True, True, token)
    backup.assert_not_called()
    invoke.assert_not_called()


@pytest.mark.parametrize("fault", [None, "raw", "changed", "menu"])
def test_separate_menu_checks_every_step_and_stops_on_error(monkeypatch, fault):
    doc = native_doc()
    st, backup, invoke = mock_removals(monkeypatch, doc)
    order, ids = list("abcde"), list("abd")
    preview = clip_menu.delete_group(st, 1, ids, order, True)

    def simulate(*args, expected_nodes, clip_ids, **kwargs):
        if fault == "menu" and invoke.call_count == 2:
            raise clip_menu.gui.StudioError("missing menu")
        new = clip_menu.remaining_nodes(expected_nodes, "video", clip_ids or [args[3]], True)
        if fault == "raw":
            new["filter"] = dict(new["filter"], hidden=True)
        if fault == "changed":
            new["video"] = dict(new["video"], is_muted=True)
        doc["data"]["nodes"] = list(new.values())

    invoke.side_effect = simulate
    if fault:
        count = int(fault == "menu")
        with pytest.raises(clip_menu.gui.StudioError, match=f"{count} of 2.*backup-path"):
            clip_menu.delete_group(st, 1, ids, order, True, True, preview["expected_revision"])
        assert invoke.call_count == count+1
    else:
        report = clip_menu.delete_group(st, 1, ids, order, True, True, preview["expected_revision"])
        assert report["status"] == "verified" and report["removed_clips"] == ids
        assert report["remaining"] == ["c", "e"] and report["undo_steps"] == 2
        assert [c.args[3] for c in invoke.call_args_list] == ["d", "b"]
    backup.assert_called_once_with(1)
