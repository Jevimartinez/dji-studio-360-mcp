from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, move_clip as move


def fixture():
    clips, links = [], []
    nodes = {"v": {"__type__": "Track", "id": "v", "type": 1, "clips": links},
             "grade": {"id": "grade", "parent_id": "b", "contrast": -4}}
    start = 0
    for key, end in zip("abc", (4000000, 35733333, 38733333)):
        kind = "PanoramaVideo" if key == "b" else "VideoClip"
        nodes[key] = {"id": key, "parent_id": "v", "__type__": kind, "time_range": [start, end]}
        clips.append({"clip_id": key, "type": kind})
        links.append({"id": key, "e": end, **({"s": start} if start else {})})
        start = end
    return {"tracks": [{"id": "v", "type": 1, "clips": clips}], "markers": []}, nodes


@pytest.mark.parametrize("source,target,order", [
    ("a", "c", "bac"), ("a", None, "bca"), ("c", "a", "cab"), ("c", "b", "acb"),
    ("b", "a", "bac"), ("b", None, "acb"), ("a", "b", "abc"), ("c", None, "abc")
])
def test_exact_reorder(source, target, order):
    summary, nodes = fixture()
    expected, details = move.plan(summary, nodes, source, target)
    assert (summary, nodes) == fixture()
    assert details["previous_order"] == list("abc")
    assert details["clip_ids"] == list(order)
    assert expected["grade"] == nodes["grade"]
    links = expected["v"]["clips"]
    assert "s" not in links[0] and links[-1]["e"] == 38733333
    start = 0
    for link, key, times in zip(links, order, details["ranges_us"], strict=True):
        end = start+dict(a=4000000, b=31733333, c=3000000)[key]
        assert link["id"] == key and link.get("s", 0) == start and link["e"] == end
        assert times == [start, end] == expected[key]["time_range"]
        start = end


@pytest.mark.parametrize("source,target", [("a", "a"), ("a", "missing"), ("x", None), ("a", "")])
def test_invalid_destination(source, target):
    with pytest.raises(ValueError):
        move.plan(*fixture(), source, target)


@pytest.mark.parametrize("modify", [
    lambda s, n: s["markers"].append({}),
    lambda s, n: s["tracks"].append({"type": 2}),
    lambda s, n: s["tracks"][0]["clips"][0].update(transition_out={"id": 1}),
    lambda s, n: s["tracks"][0]["clips"][1].update(clip_id="a"),
    lambda s, n: n["v"]["clips"].reverse(),
    lambda s, n: n["v"]["clips"][1].update(s=4000001),
    lambda s, n: n["v"]["clips"][2].update(extra=True),
    lambda s, n: n["c"].update(parent_id="other"),
    lambda s, n: n["a"].update(time_range=[0, 3999999]),
    lambda s, n: n["b"].update(__type__="AudioClip"),
])
def test_ambiguous_source(modify):
    summary, nodes = fixture()
    modify(summary, nodes)
    with pytest.raises((gui.StudioError, ValueError)):
        move.plan(summary, nodes, "a", "c")


def row():
    image = Image.new("RGB", (850, 150), (28, 28, 28))
    draw = ImageDraw.Draw(image)
    for left, end in ((84, 135), (135, 543), (543, 581)):
        draw.rectangle((left+1, 40, end-1, 108), fill=(20, 54, 104))
    boxes = [(x, 40, x+12, 54) for x in (92, 143, 551)]
    summary, nodes = fixture()
    return image, boxes, summary["tracks"][0]["clips"], [nodes[key]["time_range"] for key in "abc"]


def test_drag_offsets_for_different_widths():
    image, boxes, clips, ranges = row()
    assert move.geometry(image, boxes, clips, 0, 2, ranges) == ((102, 75), (510, 75))
    assert move.geometry(image, boxes, clips, 1, 3, ranges) == ((153, 75), (191, 75))
    ImageDraw.Draw(image).rectangle((579, 40, 580, 108), fill="white")
    assert move.geometry(image, boxes, clips, 2, 1, ranges) == ((561, 75), (153, 75))


@pytest.mark.parametrize("fault", ["truncated", "playhead", "wrong_edge", "offset", "row", "color"])
def test_refuse_uncertain_geometry(fault):
    image, boxes, clips, ranges = row()
    if fault == "truncated":
        image = image.crop((0, 0, 552, 150))
    elif fault == "playhead":
        image.putpixel((102, 99), (240, 240, 240))
    elif fault == "wrong_edge":
        boxes[1] = (151, 40, 163, 54)
    elif fault == "offset":
        boxes[0] = (101, 40, 113, 54)
    elif fault == "row":
        boxes[0] = (92, 46, 104, 60)
    else:
        ImageDraw.Draw(image).rectangle((140, 90, 160, 105), fill="black")
    with pytest.raises(gui.StudioError):
        move.geometry(image, boxes, clips, 0, 2, ranges)


@pytest.fixture
def editor(monkeypatch):
    image, boxes, _, _ = row()
    summary, nodes = fixture()
    player = Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 90
    monkeypatch.setattr(move, "Player", lambda *_: player)
    st = Mock(hwnd=91)
    st.shot.return_value = image
    st.nodes = nodes
    st.switches = dict(magnet=True, hover_preview=False)
    st.active = [0]
    monkeypatch.setattr(move.timeline, "switches", lambda *_: (None, st.switches))
    monkeypatch.setattr(move.framing, "selection", lambda *a, **k: (boxes, st.active))
    monkeypatch.setattr(move.draft, "load", lambda _: (None, {"data": {"nodes": list(st.nodes.values())}}))
    monkeypatch.setattr(move.draft, "summarize", lambda _: summary)
    monkeypatch.setattr(move.draft, "backup", st.backup)
    st.backup.return_value = "safe"
    monkeypatch.setattr(move.timeline, "saved_editor", lambda *_: True)
    monkeypatch.setattr(move.ui, "_drag", st.drag)
    monkeypatch.setattr(move.time, "sleep", lambda _: None)
    return st, player


@pytest.mark.parametrize("fault", ["wrong_clip", "group", "magnet", "hover", "playing", "scale",
                                   "frame", "unrelated", "destination", "missing"])
def test_stale_preview_never_drags(editor, fault):
    st, player = editor
    preview = move.change(st, 7, "a", "c", False, None)
    assert preview["status"] == "preview"
    if fault == "wrong_clip":
        st.active = [1]
    if fault == "group":
        st.active = [0, 1]
    if fault == "magnet":
        st.switches["magnet"] = False
    if fault == "hover":
        st.switches["hover_preview"] = True
    if fault == "playing":
        player.running.return_value = True
    if fault == "scale":
        player.scale = 1.25
    if fault == "frame":
        player.frame.return_value = 91
    if fault == "unrelated":
        st.nodes["grade"]["contrast"] = -7
    with pytest.raises(gui.StudioError):
        move.change(st, 7, "a", None if fault == "destination" else "c", True,
                    None if fault == "missing" else preview["expected_revision"])
    st.backup.assert_not_called()
    st.drag.assert_not_called()


def test_selection_change_during_backup(editor):
    st, _ = editor
    preview = move.change(st, 7, "a", "c", False, None)
    st.backup.side_effect = lambda _: st.active.append(1)
    with pytest.raises(gui.StudioError):
        move.change(st, 7, "a", "c", True, preview["expected_revision"])
    st.drag.assert_not_called()


@pytest.mark.parametrize("fault", ["ok", "other_edit", "wrong_drop", "moved_playhead"])
def test_single_drag_and_exact_saved_state(editor, fault):
    st, player = editor
    token = move.change(st, 7, "a", "c", False, None)["expected_revision"]

    def drag(*_):
        st.nodes = move.plan(*fixture(), "a", None if fault == "wrong_drop" else "c")[0]
        if fault == "other_edit":
            st.nodes["grade"]["contrast"] = 0
        if fault == "moved_playhead":
            player.frame.return_value = 91

    st.drag.side_effect = drag
    if fault == "ok":
        result = move.change(st, 7, "a", "c", True, token)
        assert result["status"] == "verified" and result["clip_ids"] == list("bac")
    else:
        with pytest.raises(gui.StudioError, match="Backup: safe"):
            move.change(st, 7, "a", "c", True, token)
    st.backup.assert_called_once_with(7)
    st.drag.assert_called_once_with(st, 91, (102, 75), (510, 75))


@pytest.mark.parametrize("field", ["keyframes", "keyframe_groups"])
def test_grab_below_animation_handles(field):
    image, boxes, clips, ranges = row()
    clips[1][field] = [{"t": 0}]
    assert move.geometry(image, boxes, clips, 1, 0, ranges) == ((153, 99), (102, 99))


@pytest.mark.parametrize("moving,target,order,ranges", [
    ("ab", None, "cab", [[0, 3000000], [3000000, 7000000], [7000000, 38733333]]),
    ("bc", "a", "bca", [[0, 31733333], [31733333, 34733333], [34733333, 38733333]]),
    ("ab", "c", "abc", [[0, 4000000], [4000000, 35733333], [35733333, 38733333]]),
])
def test_move_block_preserves_internal_order_and_precision(moving, target, order, ranges):
    summary, nodes = fixture()
    expected, details = move.plan(summary, nodes, None, target, list(moving))
    assert details["moving_ids"] == list(moving)
    assert details["clip_ids"] == list(order)
    assert details["ranges_us"] == ranges
    assert [expected[key]["time_range"] for key in order] == ranges
    assert expected["grade"] == nodes["grade"]
    assert fixture() == (summary, nodes)


@pytest.mark.parametrize("source,moving,target", [
    (None, [], None), (None, ["c", "b"], "a"), ("a", ["b", "c"], None),
    (None, ["a", "c"], None), (None, ["b", "b"], "a"), (None, ["a", "b"], "b"),
    (None, ["b", "missing"], "a"), (None, "ab", None), (None, None, None),
])
def test_reject_ambiguous_group(source, moving, target):
    with pytest.raises(ValueError):
        move.plan(*fixture(), source, target, moving)


@pytest.mark.parametrize("first,point", [(0, ((102, 75), (140, 75))), (1, ((153, 75), (102, 75)))])
def test_single_drag_for_consecutive_shots(editor, first, point):
    st, _ = editor
    st.active = [first, first+1]
    ids = list("abc")[first:first+2]
    target = "a" if first else None
    preview = move.change(st, 7, None, target, False, None, ids)
    st.drag.assert_not_called()
    expected, _ = move.plan(*fixture(), None, target, ids)
    st.drag.side_effect = lambda *a: setattr(st, "nodes", expected)
    result = move.change(st, 7, None, target, True, preview["expected_revision"], ids)
    assert result["status"] == "verified" and st.nodes == expected
    st.drag.assert_called_once_with(st, 91, *point)


def test_drag_revision_does_not_authorize_smaller_group(editor):
    st, _ = editor
    st.active = [0, 1]
    preview = move.change(st, 7, None, None, False, None, ["a", "b"])
    st.active = [0]
    with pytest.raises(gui.StudioError):
        move.change(st, 7, "a", None, True, preview["expected_revision"])
    st.drag.assert_not_called()


@pytest.mark.parametrize("reason", ["ok", "missing", "selected", "both", "extracted", "saved_change"])
def test_verify_independent_audio_before_and_after_drag(editor, monkeypatch, reason):
    st, _ = editor
    summary, nodes = fixture()
    audio = [dict(type="AudioClip", clip_id=k, audio={"extracted": reason == "extracted"}) for k in ("u", "w")]
    summary["tracks"].append(dict(type=2, clips=audio))
    nodes["u"] = dict(id="u", time_range=[0, 1000000])
    nodes["w"] = dict(id="w", time_range=[1000000, 2000000])
    st.nodes = nodes
    monkeypatch.setattr(move.draft, "summarize", lambda _: summary)
    monkeypatch.setattr(move.timeline, "check_pair", lambda *a: {})
    bands = [] if reason == "missing" else [(0, reason == "both"), (1, reason in ("both", "selected"))]
    monkeypatch.setattr(move.framing, "audio_bands", lambda *a: bands)
    if reason not in ("ok", "saved_change"):
        with pytest.raises((gui.StudioError, ValueError)):
            move.change(st, 7, "a", "c", False, None)
        st.drag.assert_not_called()
        return
    token = move.change(st, 7, "a", "c", False, None)["expected_revision"]
    expected, _ = move.plan(summary, nodes, "a", "c")
    if reason == "saved_change":
        expected["w"] = dict(expected["w"], time_range=[1200000, 2200000])
    st.drag.side_effect = lambda *a: setattr(st, "nodes", expected)
    if reason == "saved_change":
        with pytest.raises(gui.StudioError, match="Backup"):
            move.change(st, 7, "a", "c", True, token)
    else:
        assert move.change(st, 7, "a", "c", True, token)["status"] == "verified"
    st.drag.assert_called_once()


@pytest.mark.parametrize("fault", [None, "missing_row", "selected", "embedded"])
def test_verify_all_layers_on_video_reorder(editor, monkeypatch, fault):
    from dji360 import audio_layers

    st, _ = editor
    summary, nodes = fixture()
    for key in ("first", "second", "third"):
        sound = dict(type="AudioClip", clip_id=key, audio={"extracted": fault == "embedded" and key == "third"})
        summary["tracks"].append(dict(type=2, clips=[sound]))
        nodes[key] = dict(id=key, time_range=[0, 1000000])
    st.nodes = nodes
    monkeypatch.setattr(move.draft, "summarize", lambda _: summary)
    bands = [(0, False), (1, False), (2, fault == "selected")]
    if fault == "missing_row":
        bands.pop()
    monkeypatch.setattr(audio_layers, "inspect", lambda *a: (bands, 30))
    if fault:
        with pytest.raises((gui.StudioError, ValueError)):
            move.change(st, 7, "a", "c", False, None)
        st.drag.assert_not_called()
        return
    token = move.change(st, 7, "a", "c", False, None)["expected_revision"]
    expected, _ = move.plan(summary, nodes, "a", "c")
    st.drag.side_effect = lambda *a: setattr(st, "nodes", expected)
    assert move.change(st, 7, "a", "c", True, token)["status"] == "verified"
    st.drag.assert_called_once()


def test_reorder_with_titles_and_sounds_preserves_every_other_layer():
    from tests.test_mixed_layers import project

    summary, nodes = fixture()
    layered = project()
    summary["tracks"].extend(layered["tracks"][1:])
    for track in summary["tracks"][1:]:
        nodes[track["id"]] = dict(track)
        for clip in track["clips"]:
            nodes[clip["clip_id"]] = dict(clip, parent_id=track["id"])
    expected, details = move.plan(summary, nodes, None, "a", ["b", "c"])
    assert details["clip_ids"] == ["b", "c", "a"]
    assert all(expected[k] == nodes[k] for k in nodes.keys()-{"a", "b", "c", "v"})
    summary["tracks"][1]["clips"][0]["clip_id"] = "b"
    with pytest.raises(gui.StudioError):
        move.plan(summary, nodes, None, "a", ["b", "c"])
