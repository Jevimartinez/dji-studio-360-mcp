from copy import deepcopy
from unittest.mock import Mock, call

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, movement_remove as rm


def fixture():
    def group(name, start):
        points = [{"t": start}, {"t": start+4}]
        return {"id": name, "type": 1, "source_in": 16+start, "source_out": 20+start,
                "movement": {"preset": "Camera_360_05"}, "samples": 2, "keyframes": points,
                "first": points[0], "last": points[1]}

    shot = {"clip_id": "clip", "type": "PanoramaVideo", "view_mode": "free view", "speed": 1,
            "timeline": [8, 24], "source_in": 16, "keyframes": [],
            "keyframe_groups": [group("a", 1), group("b", 7)]}
    doc = {"tracks": [{"type": 1, "id": "video", "clips": [shot]}]}
    return doc, shot, {"a": {"p": 11}, "b": {"p": 12}}


def test_preview_binds_the_complete_sequence_and_reports_frame_numbers():
    before, shot, nodes = fixture()
    idx, result = rm.plan(1, before, nodes, "clip", "a", 330, 30)
    assert idx == 0 and result["key_frames"] == [270, 390]
    assert result["preserved_groups"] == ["b"] and result["manual_frames"] == []
    nodes["b"]["p"] += 1
    assert rm.plan(1, before, nodes, "clip", "a", 330, 30)[1]["expected_revision"] != result["expected_revision"]
    shot["keyframes"] = [{"t": 0}]
    assert rm.plan(1, before, nodes, "clip", "a", 330, 30)[1]["manual_frames"] == [240]


@pytest.mark.parametrize("problem", ["start", "end", "wrong", "mixed", "unknown", "manual", "speed", "mode"])
def test_preview_refuses_unverified_target(problem):
    before, shot, nodes = fixture()
    frame = {"start": 270, "end": 390, "wrong": 480}.get(problem, 330)
    if problem == "mixed":
        shot["keyframe_groups"][1]["type"] = 2
    if problem == "unknown":
        nodes.pop("b")
    if problem == "manual":
        shot["keyframes"] = [{"t": 3}]
    if problem == "speed":
        shot["speed"] = 2
    if problem == "mode":
        shot["view_mode"] = "camera view"
    with pytest.raises(gui.StudioError):
        rm.plan(1, before, nodes, "clip", "a", frame, 30)


def test_confirm_exact_removal_requires_unmodified_neighbors_and_no_stale_reference(monkeypatch):
    before, _, nodes = fixture()
    after = deepcopy(before)
    other = after["tracks"][0]["clips"][0]
    other["keyframe_groups"].pop(0)
    saved = {"data": {"nodes": []}}
    channel = {"group_refs": [{"g": "b"}]}
    keep = {"b": nodes["b"]}
    monkeypatch.setattr(rm.native, "free_channel", lambda *_: channel)
    monkeypatch.setattr(rm.movement, "saved_groups", lambda *_: keep)
    assert rm.removed(before, after, 0, "a", saved, keep)
    assert not rm.removed(before, after, 0, "b", saved, keep)
    assert not rm.removed(before, after, 0, "a", saved, {})
    saved["data"]["nodes"] = [{"id": "a"}]
    assert not rm.removed(before, after, 0, "a", saved, keep)
    saved["data"]["nodes"] = []
    channel["group_refs"].append({"g": "a"})
    assert not rm.removed(before, after, 0, "a", saved, keep)
    channel["group_refs"].pop()
    other["keyframe_groups"][0]["first"]["t"] += .001
    assert not rm.removed(before, after, 0, "a", saved, keep)


@pytest.mark.parametrize("dy", [0, 1])
def test_compact_strip_and_selected_block_are_distinct(monkeypatch, dy):
    before, shot, nodes = fixture()
    _, info = rm.plan(1, before, nodes, "clip", "a", 330, 30)
    monkeypatch.setattr(rm.tracking_range, "shot_geometry", lambda *_: (100, 900, 150, 350))
    im = Image.new("RGB", (1000, 360), (20, 54, 104))
    draw = ImageDraw.Draw(im)

    def geometry():
        return rm.geometry(im, (122, 200, 190, 214), shot, info, 30)

    with pytest.raises(gui.StudioError):
        geometry()
    draw.line((155, 225+dy, 345, 225+dy), fill=(255, 147, 51))
    draw.line((155, 244-dy, 345, 244-dy), fill=(255, 147, 51))
    with pytest.raises(gui.StudioError, match="strip"):
        geometry()
    draw.line((155, 243+dy, 345, 243+dy), fill=(255, 147, 51))
    shape, selected = geometry()
    assert not selected and shape[-2:] == (300, 235)
    draw.line((150, 259, 349, 259), fill=(161, 110, 73))
    with pytest.raises(gui.StudioError):
        geometry()
    for x in (150, 350):
        draw.rectangle((x-6, 232, x+6, 236), fill="white")
    assert geometry() == (shape, True)
    draw.line((145, 235, 149, 235), fill=(248, 145, 161))
    with pytest.raises(gui.StudioError, match="diamonds"):
        geometry()
    draw.line((145, 237, 149, 237), fill="white")
    assert geometry() == (shape, True)
    draw.line((145, 235, 149, 235), fill=(255, 147, 51))
    with pytest.raises(gui.StudioError, match="diamonds"):
        geometry()
    draw.line((145, 235, 149, 235), fill="white")
    draw.line((451, 259, 600, 259), fill=(161, 110, 73))
    with pytest.raises(gui.StudioError):
        geometry()


@pytest.mark.parametrize("case", ["preview", "missing", "stale", "focus", "highlight", "wrong", "confirmed"])
def test_remove_requires_preview_and_verified_range_before_one_delete(monkeypatch, case):
    before, shot, nodes = fixture()
    after = deepcopy(before)
    after["tracks"][0]["clips"][0]["keyframe_groups"].pop(0)
    st = Mock(hwnd=11)
    st.dialogs.return_value = []
    st.overlay.return_value = None
    player = Mock(scale=1, fps=30)
    player.running.return_value = False
    player.frame.return_value = 330
    shape = (100, 900, 150, 350, 300, 235)
    result = rm.plan(1, before, nodes, "clip", "a", 330, 30)[1]
    revision = result["expected_revision"]
    send = Mock(return_value=True)
    monkeypatch.setattr(rm.gui, "_user32", Mock(PostMessageW=send))
    monkeypatch.setattr(rm, "Player", lambda *_: player)
    monkeypatch.setattr(rm.draft, "load", lambda _: (None, after if send.call_count == 3 else before))
    monkeypatch.setattr(rm.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(rm.draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(rm.movement, "saved_groups", lambda *args: nodes)
    monkeypatch.setattr(rm.framing, "layer_selection", lambda *args: (["box"], [0]))
    monkeypatch.setattr(rm.ui, "controls", lambda st: [({"role": "Edit"}, Mock(HasKeyboardFocus=case == "focus"))])
    monkeypatch.setattr(rm, "geometry", lambda *args:
                        (("moved" if case == "wrong" and st._send.called else shape), case != "highlight"))
    monkeypatch.setattr(rm, "removed", Mock(return_value=True))
    monkeypatch.setattr(rm.time, "sleep", Mock())

    def change():
        return rm.change(st, 1, "clip", "a", 330, revision, case != "preview")

    if case == "preview":
        assert change()["status"] == "preview"
    elif case == "confirmed":
        assert change()["status"] == "verified"
    elif case in ("missing", "stale"):
        revision = None if case == "missing" else "old"
        with pytest.raises(ValueError):
            change()
    else:
        with pytest.raises(gui.StudioError):
            change()
    if case in ("preview", "missing", "stale"):
        rm.draft.backup.assert_not_called()
        send.assert_not_called()
        st._send.assert_not_called()
    else:
        rm.draft.backup.assert_called_once()
        expected = [call(11, 7, 0, 0)]
        if case == "confirmed":
            expected.extend([call(11, 256, 46, 0x1530001), call(11, 257, 46, 0xC1530001)])
        assert send.call_args_list == expected
        st._send.assert_called_once_with(11, 300, 235, hover=.15)


def test_separate_resource_history_step_requires_only_a_matching_asset_and_metadata():
    draft = {"__type__": "Draft", "id": "draft", "assets": ["old"]}
    clip = {"__type__": "PanoramaVideo", "id": "clip"}
    asset = {"__type__": "Asset", "type": 15, "locator": "Camera_360_05", "id": "new", "metadata_id": "meta"}
    meta = {"__type__": "Metadata", "parent_id": "new", "id": "meta"}
    small = {"data": {"nodes": [draft, clip]}}
    large = {"data": {"nodes": [dict(draft, assets=["old", "new"]), clip, asset, meta]}}
    result = rm.timeline.movement_history(small, large)
    assert result == {"history_change": "movement_asset", "asset_action": "restored",
                      "preset": "Camera_360_05", "track_changed": False}
    assert rm.timeline.movement_history(large, small) == dict(result, asset_action="removed")
    for pos, extra in [(0, {"assets": ["new"]}), (1, {"speed": 2}), (2, {"type": 13}),
                       (2, {"ref_nodes": ["clip"]}), (2, {"locator": "unknown"}), (3, {"parent_id": "other"})]:
        damaged = deepcopy(large)
        damaged["data"]["nodes"][pos].update(extra)
        assert not rm.timeline.movement_history(small, damaged)
    assert not rm.timeline.movement_history(small, small)


def test_removing_one_movement_requires_unchanged_title_and_audio(monkeypatch):
    before, _, nodes = fixture()
    before["tracks"].extend([
        dict(id="title", type=3, clips=[dict(clip_id="caption", type="TextClip", text="Hello")]),
        dict(id="sound", type=2, clips=[dict(clip_id="wav", type="AudioClip", audio={"extracted": False})])])
    idx, result = rm.plan(1, before, nodes, "clip", "a", 330, 30)
    assert idx == 0 and result["preserved_groups"] == ["b"]
    after = deepcopy(before)
    after["tracks"][0]["clips"][0]["keyframe_groups"].pop(0)
    monkeypatch.setattr(rm.native, "free_channel", lambda *_: {"group_refs": [{"g": "b"}]})
    monkeypatch.setattr(rm.movement, "saved_groups", lambda *_: {"b": nodes["b"]})
    args = before, after, idx, "a", {"data": {"nodes": []}}, {"b": nodes["b"]}
    assert rm.removed(*args)
    after["tracks"][1]["clips"][0]["text"] = "Changed"
    assert not rm.removed(*args)
    after["tracks"].pop()
    assert not rm.removed(*args)
