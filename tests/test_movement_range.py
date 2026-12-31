from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import draft, gui, movement_range as mr, native


def fixture():
    spec = draft.ClipSpec("C:/x.OSV", 16, 24, [])
    cid, nodes = draft._clip_nodes(spec, "track", 0, 8000000, 16000000, 24000000, "asset", "lut")
    doc = {"data": {"nodes": [
        {"__type__": "Draft", "id": "d", "tracks": ["track"], "draft_settings": "s"},
        {"__type__": "DraftSettings", "id": "s", "fps": [30, 1], "ratio": [9, 16]},
        {"__type__": "Track", "id": "track", "type": 1, "clips": [{"id": cid, "s": 0, "e": 8000000}]},
        {"__type__": "Asset", "id": "asset", "locator": "C:/x.OSV"}, *nodes]}}
    channel = native.free_channel(doc, cid)
    channel["group_refs"] = [{"g": "g", "ss": 17000000, "se": 22000000, "kt": 1}]
    poses = [{"p": t, "v": [0, 0, 0, fov, 1], "e": 3}
             for t, fov in [(17000000, 80), (19500000, 120), (21999999, 75)]]
    doc["data"]["nodes"].extend([
        {"__type__": "Asset", "id": "preset", "type": 15, "locator": "Camera_360_25", "ref_nodes": ["g"]},
        {"__type__": "PanoramaKeyframeGroup", "id": "g", "type": 1, "asset_id": "preset",
         "source_start": 17000000, "source_end": 22000000, "original_start": 17000000,
         "original_end": 22000000, "keyframes": poses}])
    return doc, cid, draft.summarize(doc)["tracks"][0]["clips"][0]


def resized(doc, cid, edge):
    saved = deepcopy(doc)
    ref = native.free_channel(saved, cid)["group_refs"][0]
    group = saved["data"]["nodes"][-1]
    if edge == "start":
        group["source_start"] = ref["ss"] = 17500000
        times = [17500000, 19750000, 22000000]
    else:
        group["source_end"] = ref["se"] = 21000000
        times = [17000000, 19000000, 21000000]
    for key, t in zip(group["keyframes"], times):
        key["p"] = t
    return saved


@pytest.mark.parametrize("edge,current,frame,limits", [("start", 30, 45, (45, 180)), ("end", 180, 150, (30, 150))])
def test_handles_retime_middle_keys_and_keep_template_duration(edge, current, frame, limits):
    doc, cid, shot = fixture()
    original = deepcopy(doc)
    group, previous, desired, keys = mr.plan(shot, "g", edge, current, frame, 30)
    assert (previous, desired, keys) == ((30, 180), limits, [30, 105, 180])
    saved = resized(doc, cid, edge)
    assert mr.verified(doc, saved, cid, "g", edge, limits, 30)
    assert doc == original
    assert not mr.verified(doc, saved, cid, "g", edge, (30, 180), 30)


@pytest.mark.parametrize("case", ["stale", "movement", "manual", "mode", "speed", "id",
                                  "outside", "invalid", "collapse", "touch", "mixed"])
def test_range_rejects_collisions_and_invalid_targets(case):
    _, _, shot = fixture()
    if case == "manual":
        shot["keyframes"] = [{"t": 7}]
    if case in ("movement", "touch"):
        other = deepcopy(shot["keyframe_groups"][0])
        other.update(id="other", source_in=23, source_out=24)
        for k, t in zip(other["keyframes"], (7, 7.5, 8)):
            k["t"] = t
        shot["keyframe_groups"].append(other)
    if case == "mode":
        shot["view_mode"] = "camera view"
    if case == "speed":
        shot["speed"] = 2
    if case == "mixed":
        shot["keyframe_groups"][0]["type"] = 2
    target = {"outside": 241, "invalid": 120.5, "collapse": 31, "movement": 211}.get(case, 210)
    with pytest.raises((ValueError, gui.StudioError)):
        mr.plan(shot, "bad" if case == "id" else "g", "end", 179 if case == "stale" else 180, target, 30)


@pytest.mark.parametrize("case", ["pose", "ease", "middle", "channel", "template", "link", "summary", "missing"])
def test_refuse_unrelated_raw_edits_and_incorrect_retiming(case):
    doc, cid, _ = fixture()
    saved = resized(doc, cid, "end")
    group = saved["data"]["nodes"][-1]
    if case == "pose":
        group["keyframes"][0]["v"][0] += 1e-8
    elif case == "ease":
        group["keyframes"][1]["e"] = 1
    elif case == "middle":
        group["keyframes"][1]["p"] += 500
    elif case == "channel":
        native.free_channel(saved, cid)["group_refs"][0]["se"] += 1
    elif case == "template":
        group["original_end"] -= 1
    elif case == "link":
        group["asset_id"] = "missing"
    elif case == "summary":
        saved["data"]["nodes"][1]["ratio"] = [16, 9]
    elif case == "missing":
        group["keyframes"].pop()
    assert not mr.verified(doc, saved, cid, "g", "end", (30, 150), 30)


def test_preview_never_selects_or_drags(monkeypatch):
    doc, cid, _ = fixture()
    player = Mock(scale=1, fps=30)
    player.running.return_value = False
    monkeypatch.setattr(mr, "Player", lambda *_: player)
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(draft, "backup", Mock())
    monkeypatch.setattr(mr.ui, "_drag", Mock())
    st = Mock()
    result = mr.change(st, 1, cid, "g", "end", 180, 150, True)
    assert result["status"] == "preview" and result["previous_keys"] == [30, 105, 180]
    assert mr.change(st, 1, cid, "g", "end", 180, 180)["status"] == "unchanged"
    draft.backup.assert_not_called()
    mr.ui._drag.assert_not_called()
    st._send.assert_not_called()


@pytest.mark.parametrize("case", ["wrong_selection", "unselected", "stale", "paused", "geometry", "adjacent", "valid"])
def test_drag_requires_a_stable_selected_movement_and_exact_save(monkeypatch, case):
    doc, cid, _ = fixture()
    saved = resized(doc, cid, "end")
    stale = deepcopy(doc)
    stale["data"]["nodes"][-1]["keyframes"][0]["v"][0] += .0000001
    player, st = Mock(scale=1, fps=30), Mock(hwnd=11)
    player.running.return_value = False
    player.frame.return_value = 105
    st.overlay.return_value = None
    monkeypatch.setattr(mr, "Player", lambda *_: player)
    monkeypatch.setattr(mr.time, "sleep", lambda _: None)
    monkeypatch.setattr(draft, "load", Mock(side_effect=[
        (None, doc), (None, doc), (None, stale if case == "stale" else doc), (None, saved)]))
    monkeypatch.setattr(draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(mr.ui, "_drag", Mock())
    monkeypatch.setattr(mr.framing, "video_selection", lambda *_: (["header"], [] if case == "wrong_selection" else [0]))
    shape = (100, 580, 160, 460, 230, 235)

    def first_click(*args, **kwargs):
        if case == "paused":
            player.frame.return_value = 106

    st._send.side_effect = first_click
    monkeypatch.setattr(mr.movement_remove, "geometry", Mock(side_effect=[
        (shape, False), (shape[:-1]+(236,) if case == "geometry" else shape, case != "unselected")]))
    if case == "adjacent":
        with pytest.raises(gui.StudioError, match="saved the movement end at frame 150, requested 151"):
            mr.change(st, 1, cid, "g", "end", 180, 151)
        mr.ui._drag.assert_called_once()
    elif case == "valid":
        result = mr.change(st, 1, cid, "g", "end", 180, 150)
        assert result["key_frames"] == [30, 90, 150] and result["status"] == "verified"
        mr.ui._drag.assert_called_once()
        draft.backup.assert_called_once()
        st._send.assert_called_once()
    else:
        with pytest.raises(gui.StudioError):
            mr.change(st, 1, cid, "g", "end", 180, 150)
        mr.ui._drag.assert_not_called()
        if case == "wrong_selection":
            st._send.assert_not_called()


def test_exclude_only_the_owned_template_from_raw_camera_checks():
    doc, cid, shot = fixture()
    channel = native.free_channel(doc, cid)
    nodes = mr.timeline.history_nodes(doc)
    nodes["g"]["parent_id"] = channel["id"]
    keep = native.tracking_channels(doc, shot, ["g"], movements=True)
    with pytest.raises(gui.StudioError):
        native.tracking_channels(doc, shot, ["g"])
    detached = deepcopy(doc)
    detached["data"]["nodes"].remove(nodes["g"])
    del native.free_channel(detached, cid)["group_refs"]
    assert native.tracking_channels(detached, shot) == keep
    native.free_channel(detached, cid)["keyframes"] = [{"p": 16000000}]
    assert native.tracking_channels(detached, shot) != keep
    nodes["g"]["parent_id"] = "other"
    with pytest.raises(gui.StudioError):
        native.tracking_channels(doc, shot, ["g"], movements=True)
