from copy import deepcopy

import pytest

from dji360 import draft, framing, gui


def shot():
    return {"type": "PanoramaVideo", "clip_id": "clip", "timeline": [2, 10],
            "speed": 1, "view_mode": "free view", "static_view": draft._kf_out({}, 0), "keyframes": []}


def document():
    return {"data": {"nodes": [
        {"id": "clip", "__type__": "PanoramaVideo", "freedom_view_id": "v", "viewing_view_id": "other"},
        {"id": "v", "__type__": "PanoramaViewData", "parent_id": "clip",
         "view_param": [0, 0, 0, 60, 1], "view_offset": [0]*5},
        {"id": "other", "__type__": "PanoramaViewData", "parent_id": "clip", "view_offset": [0]*5},
        {"id": "key", "__type__": "PanoramaViewKeyframes", "parent_id": "clip"},
        {"id": "panel", "__type__": "CustomRenderFilter", "parent_id": "clip", "custom_data": "{}"},
    ]}}


@pytest.mark.parametrize("offset", [0, 90, 239])
def test_static_pose_applies_throughout_the_shot_without_becoming_a_key(offset):
    clip = shot()
    assert framing.pose_at(clip, offset, 30) == clip["static_view"]
    assert framing.verified(clip, offset, 30, "fov", 60)
    with pytest.raises(gui.StudioError):
        framing.key_at(clip, offset, 30)


@pytest.mark.parametrize("change", [{"speed": .5}, {"speed_type": 3}, {"view_mode": "camera view"},
                                     {"keyframe_groups": [{"id": "tracking"}]}, {"static_view": None},
                                     {"keyframes": [{"t": 2}]}])
def test_static_edits_require_untracked_normal_speed_and_no_keys(change):
    with pytest.raises(gui.StudioError):
        framing.pose_at({**shot(), **change}, 90, 30)


@pytest.mark.parametrize("setting, updates", [
    ("yaw", {"yaw": 17}), ("pitch", {"pitch": -15}), ("roll", {"roll": 30}),
    ("fov", {"fov": 76}), ("distortion", {"distortion": .8}),
    ("zoom_plus", {"fov": 70, "distortion": .7}), ("zoom_minus", {"fov": 55, "distortion": .5}),
    ("asteroid", {"pitch": -90, "distortion": 1, "fov": 138}),
])
def test_only_the_requested_static_fields_change(setting, updates):
    old = {"tracks": [{"clips": [shot()]}, {"clips": [{"file": "music.wav"}]}]}
    after = deepcopy(old)
    clip = after["tracks"][0]["clips"][0]
    clip["static_view"].update(updates)
    assert framing.view_change(old, after, 0, setting, 90, 30)
    for field in set(framing.FIELDS)-set(updates):
        clip["static_view"][field] += 1
        assert not framing.view_change(old, after, 0, setting, 90, 30)
        clip["static_view"][field] -= 1
    after["tracks"][1]["clips"].clear()
    assert not framing.view_change(old, after, 0, setting, 90, 30)
    clip["keyframes"] = [clip.pop("static_view")]
    assert not framing.view_change(old, after, 0, setting, 90, 30)


def test_static_edit_preserves_all_hidden_channels_and_the_panel():
    before = document()
    channels = framing.static_channels(before, "clip")
    after = deepcopy(before)
    after["data"]["nodes"][1]["view_offset"][1] = .2
    assert framing.static_channels(after, "clip") == channels
    for i, patch in [(0, {"viewing_view_id": "missing"}), (1, {"view_param": [0]*5}),
                     (2, {"view_offset": [1]*5}), (3, {"keyframes": [{}]}), (4, {"custom_data": "changed"})]:
        after = deepcopy(before)
        after["data"]["nodes"][i].update(patch)
        assert framing.static_channels(after, "clip") != channels
    before["data"]["nodes"][1]["parent_id"] = "untargeted"
    with pytest.raises(gui.StudioError):
        framing.static_channels(before, "clip")
