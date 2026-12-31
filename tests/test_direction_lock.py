from copy import deepcopy

import pytest

from dji360 import draft, framing, gui, move_key, timeline


def project():
    nodes = [
        {"id": "d", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "clips": [{"id": "c", "s": 2_000_000, "e": 10_000_000}]},
        {"id": "c", "__type__": "PanoramaVideo", "view_type": 1},
    ]
    for mode, name in enumerate(("freedom", "dir_lock", "viewing")):
        for kind, suffix in (("PanoramaViewData", "view_id"), ("PanoramaViewKeyframes", "kfs_id")):
            key = name+"_"+suffix
            nodes[2][key] = key
            node = {"id": key, "parent_id": "c", "__type__": kind, "view_type": mode}
            if suffix == "view_id":
                node.update(view_param=[0, 0, 0, 60, 1], view_offset=[0]*5)
            else:
                node.update(keyframes=[draft._kf_in({"t": 3, "yaw": mode*12}, 0)])
            nodes.append(node)
    return {"data": {"nodes": nodes}}


def node(doc, key):
    return next(n for n in doc["data"]["nodes"] if n["id"] == key)


def test_direction_lock_uses_its_own_diamonds():
    doc = project()
    summary = draft.summarize(doc)
    shot = timeline.tracks(summary)[0][0]
    assert shot["keyframes"][0]["yaw"] == 12
    assert timeline.key_plan(summary, "add_keyframe", "c", 210, 30) == (0, [150, 210])
    assert timeline.key_plan(summary, "remove_keyframe", "c", 150, 30) == (0, [])
    assert move_key.plan(shot, None, 150, 165, 30) == (None, (60, 300), 0, [150])
    channel = move_key.channel(doc, "c", None)
    assert channel == "dir_lock_kfs_id"
    after = deepcopy(doc)
    node(after, channel)["keyframes"][0]["p"] = 3_500_000
    assert move_key.verified(doc, after, channel, 0, 0, 105, 30)
    node(after, "freedom_kfs_id")["keyframes"].clear()
    assert not move_key.verified(doc, after, channel, 0, 0, 105, 30)


@pytest.mark.parametrize("channel", ["freedom", "dir_lock", "viewing"])
@pytest.mark.parametrize("keys", [True, False])
def test_only_the_requested_direction_lock_channel_can_change(channel, keys):
    before = project()
    after = deepcopy(before)
    if keys:
        node(after, channel+"_kfs_id")["keyframes"].clear()
    else:
        node(after, channel+"_view_id")["view_offset"][0] = 1
    for use_keys in [False, True]:
        def snapshot(doc):
            return framing.manual_channels(doc, "c", keys=use_keys, offset=not use_keys)

        assert (snapshot(before) == snapshot(after)) == (channel == "dir_lock" and keys == use_keys)


@pytest.mark.parametrize("change", [{"view_type": 2}, {"parent_id": "other"}, {"__type__": "Wrong"}])
@pytest.mark.parametrize("key", ["dir_lock_kfs_id", "dir_lock_view_id"])
def test_locked_channels_require_the_selected_owner_and_mode(change, key):
    doc = project()
    node(doc, key).update(change)
    with pytest.raises(gui.StudioError):
        framing.manual_channels(doc, "c", keys=True)


@pytest.mark.parametrize("change", [{"speed": .5}, {"speed_type": 3}, {"keyframe_groups": [{"id": "g"}]}])
def test_direction_lock_timing_requires_manual_keys_and_normal_speed(change):
    before = draft.summarize(project())
    clip = timeline.tracks(before)[0][0]
    clip.update(change)
    with pytest.raises(gui.StudioError):
        timeline.key_plan(before, "add_keyframe", "c", 210, 30)
    with pytest.raises(ValueError):
        move_key.plan(clip, None, 150, 165, 30)


def test_direction_lock_static_pose_does_not_change_free_view():
    doc = project()
    node(doc, "dir_lock_kfs_id").pop("keyframes")
    node(doc, "dir_lock_view_id")["view_offset"][3] = 12
    before = draft.summarize(doc)
    shot = timeline.tracks(before)[0][0]
    assert framing.pose_at(shot, 30, 30)["fov"] == 72
    node(doc, "dir_lock_view_id")["view_offset"][3] = 16
    after = draft.summarize(doc)
    assert framing.view_change(before, after, 0, "fov", 30, 30)
    node(doc, "c")["view_type"] = 0
    assert timeline.tracks(draft.summarize(doc))[0][0]["keyframes"][0]["yaw"] == 0


def test_locked_keyframe_uses_only_the_pose_at_the_active_frame():
    from dji360 import player_drag

    doc = project()
    before = draft.summarize(doc)
    shot = timeline.tracks(before)[0][0]
    assert framing.verified(shot, 90, 30, "yaw", 12)
    node(doc, "dir_lock_kfs_id")["keyframes"][0]["v"][1] = 0.4
    after = draft.summarize(doc)
    assert player_drag.confirm(shot, timeline.tracks(after)[0][0], "reframe", 90, 30, None)
    assert framing.view_change(before, after, 0, "yaw", 90, 30)
    with pytest.raises(gui.StudioError):
        framing.pose_at(shot, 89, 30)


def test_animation_scope_excludes_hidden_keys_and_rejects_mixed_modes():
    doc = project()
    clip = timeline.tracks(draft.summarize(doc))[0][0]
    assert len(framing.all_keys([clip, deepcopy(clip)])) == 2
    with pytest.raises(gui.StudioError):
        framing.all_keys([clip, {**clip, "view_mode": "free view"}])
    saved = deepcopy(doc)
    node(saved, "dir_lock_kfs_id")["keyframes"][0]["e"] = 7
    original = framing.animation_channels(doc, ["c"])
    assert framing.animation_channels(saved, ["c"]) == original
    for channel, field in [("freedom", "e"), ("viewing", "e"), ("dir_lock", "p")]:
        changed = deepcopy(saved)
        node(changed, channel+"_kfs_id")["keyframes"][0][field] = 1
        assert framing.animation_channels(changed, ["c"]) != original
    node(saved, "dir_lock_kfs_id")["keyframes"][0]["v"][0] += 0.00001
    assert framing.animation_channels(saved, ["c"]) != original


@pytest.mark.parametrize("setting", ["horizon", "rocksteady"])
def test_locked_stabilization_cannot_be_toggled(monkeypatch, setting):
    from types import SimpleNamespace

    old = draft.summarize(project())
    player = SimpleNamespace(scale=1, fps=30)
    controls = {"rocksteady": {"box": (20, 40, 100, 54)}}
    monkeypatch.setattr(framing, "active", lambda *a, **k: (player, old, timeline.tracks(old)[0], 0, 90, controls))
    with pytest.raises(ValueError, match="locks"):
        framing.change(None, 22, 150, setting, False)


@pytest.mark.parametrize("mode,channel", [(0, "freedom"), (1, "dir_lock")])
def test_layered_animation_protects_raw_nodes(mode, channel):
    doc = project()
    node(doc, "c")["view_type"] = mode
    doc["data"]["nodes"].extend([
        dict(id="text", __type__="TextBasicFilter", opacity=1.),
        dict(id="sound", __type__="AudioBasicFilter", gain=.1),
    ])
    original = framing.animation_channels(doc, ["c"], layered=True)
    node(doc, channel+"_kfs_id")["keyframes"][0]["e"] = 1
    assert framing.animation_channels(doc, ["c"], layered=True) == original
    for target, key in [("text", "opacity"), ("sound", "gain")]:
        saved = deepcopy(doc)
        node(saved, target)[key] -= .00001
        assert framing.animation_channels(saved, ["c"], layered=True) != original
    node(doc, channel+"_kfs_id")["keyframes"][0]["p"] += 1
    assert framing.animation_channels(doc, ["c"], layered=True) != original
