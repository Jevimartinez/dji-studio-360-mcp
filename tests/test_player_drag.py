from copy import deepcopy

from dji360 import player_drag


def fixture():
    return {"clip_id": "selected", "view_mode": "free view", "speed": 1,
            "transform": {"translate_x": 0, "translate_y": 0, "rotation": 0},
            "keyframes": [{"t": 0, "yaw": 59, "pitch": -37, "fov": 58},
                          {"t": 1, "yaw": 70, "pitch": -30, "fov": 60}]}


def test_only_the_requested_transform_can_change():
    before, after = fixture(), fixture()
    after["transform"].update(translate_x=0.129683, translate_y=0.115274)
    delta = (160/1234, 80/694)
    assert player_drag.confirm(before, after, "translate", 0, 30, delta)
    assert not player_drag.confirm(before, after, "translate", 0, 30, (0, 0))
    after["keyframes"][0]["yaw"] = 10
    assert not player_drag.confirm(before, after, "translate", 0, 30, delta)


def test_reframing_requires_a_change_to_only_the_active_view_key():
    before = fixture()
    after = deepcopy(before)
    assert not player_drag.confirm(before, after, "reframe", 0, 30, None)
    after["keyframes"][0].update(yaw=77.38, pitch=-25.63)
    assert player_drag.confirm(before, after, "reframe", 0, 30, None)
    assert not player_drag.confirm(before, after, "reframe", 30, 30, None)
    after["keyframes"][1]["pitch"] = -27
    assert not player_drag.confirm(before, after, "reframe", 0, 30, None)


def test_drag_without_keys_only_moves_the_static_pose():
    before = fixture()
    before["static_view"] = before["keyframes"][0]
    before["keyframes"] = []
    after = deepcopy(before)
    assert not player_drag.confirm(before, after, "reframe", 60, 30, None)
    after["static_view"].update(yaw=-13, pitch=12)
    assert player_drag.confirm(before, after, "reframe", 60, 30, None)
    after["static_view"]["fov"] = 33
    assert not player_drag.confirm(before, after, "reframe", 60, 30, None)
    after["static_view"]["fov"] = 58
    after["transform"]["rotation"] = 10
    assert not player_drag.confirm(before, after, "reframe", 60, 30, None)
