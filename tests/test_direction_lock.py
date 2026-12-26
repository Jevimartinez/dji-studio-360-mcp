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
