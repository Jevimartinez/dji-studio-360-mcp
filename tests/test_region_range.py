from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, region_range as regions


def shot():
    early = {"id": "early", "type": 3, "source_in": 16, "source_out": 20, "keyframes": [{"t": 1}]}
    late = {"id": "late", "type": 3, "source_in": 23, "source_out": 29,
            "keyframes": [{"t": 10}, {"t": 10.5}, {"t": 11}]}
    return {"timeline": [3, 17], "source_in": 16, "view_mode": "camera view", "keyframes": [],
            "keyframe_groups": [early, late]}


def test_moving_a_region_edge_uses_timeline_frames_and_keeps_all_keys():
    assert regions.plan(shot(), "late", "start", 300, 330, 30)[2] == (330, 480)
    assert regions.plan(shot(), "early", "end", 210, 300, 30)[2] == (90, 300)
    assert regions.plan(shot(), "late", "end", 480, 421, 30)[2] == (300, 421)


@pytest.mark.parametrize("key,edge,prev,frame", [
    ("early", "start", 90, 89), ("late", "end", 480, 511), ("early", "end", 210, 301),
    ("late", "start", 300, 209), ("late", "start", 300, 391), ("early", "end", 209, 250),
    ("bad", "start", 90, 100), ("late", "end", 480, 420), ("early", "end", 210, 120)])
def test_bad_edge_cannot_move_a_handle(key, edge, prev, frame):
    with pytest.raises(ValueError):
        regions.plan(shot(), key, edge, prev, frame, 30)


def test_same_clip_with_mixed_tracking_or_speed_changes_is_not_supported():
    for changes in ({"speed": 2}, {"view_mode": "free view"}, {"keyframes": [1]}):
        with pytest.raises(ValueError):
            regions.plan(dict(shot(), **changes), "late", "start", 300, 330, 30)
    clip = shot()
    clip["keyframe_groups"][0]["type"] = 2
    with pytest.raises(ValueError):
        regions.plan(clip, "late", "start", 300, 330, 30)


def test_only_the_requested_native_boundary_may_change():
    before = {"tracks": [{"clips": [shot()]}]}
    after = deepcopy(before)
    after["tracks"][0]["clips"][0]["keyframe_groups"][1]["source_in"] = 24
    original = {"early": {}, "late": {"source_start": 23000000, "keyframes": [1, 2, 3]}}
    saved = deepcopy(original)
    saved["late"]["source_start"] = 24000000
    args = before, after, 0, "late", "start", (330, 480), 30, original, saved
    assert regions.verified(*args)
    saved["late"]["keyframes"][1] = 4
    assert not regions.verified(*args)
    saved["late"]["keyframes"][1] = 2
    saved["early"]["type"] = 2
    assert not regions.verified(*args)


def test_verify_blue_region_and_choose_clear_selection_point():
    image = Image.new("RGB", (1100, 350), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((85, 214, 922, 284), outline="#eeeeee")
    draw.rectangle((504, 242, 863, 260), outline="#3392ff")
    args = image, (106, 217), shot(), (300, 480), 30
    assert regions.geometry(*args) == (84, 924, 504, 864, 249, False)
    draw.rectangle((504, 217, 863, 282), fill="#276ec3")
    assert regions.geometry(*args)[-1]
    group = shot()["keyframe_groups"][1]
    point = regions.select_point(group, 84, 924, 90, 510, 504, 864, 30)
    assert 516 <= point < 672
    draw.rectangle((504, 217, 883, 282), fill="#276ec3")
    with pytest.raises(gui.StudioError):
        regions.geometry(*args)


@pytest.mark.parametrize("positions,goal,x,expected", [
    ([389, 389, 390, 391, 390], 390, 859, [860, 861, 862, 861]),
    ([361, 360], 360, 799, [798]),
    ([360, 360, 361, 360], 360, 799, [800, 801, 800]),
    ([210, 210, 210, 210], 210, 594, [595, 596, 595]),
    ([360, 360, 361, 361, 359], 360, 799, [800, 801, 800, 799]),
    ([370], 360, 799, []),
    ([359, 361], 360, 799, [800]),
    ([359]*6, 360, 799, [800, 801, 802, 803, 804]),
    ([1], 0, 86, [])])
def test_correct_the_drag_before_releasing_without_oscillating(monkeypatch, positions, goal, x, expected):
    from unittest.mock import Mock
    player = Mock()
    player.frame.side_effect = positions
    player.running.return_value = False
    monkeypatch.setattr(regions.time, "sleep", lambda _: None)
    assert list(regions.refine(player, goal, 84, 1981, x)) == expected


def test_drag_releases_at_last_live_point_on_error(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    windows = Mock()
    windows.IsWindowVisible.return_value = True
    monkeypatch.setattr(gui, "_user32", windows)
    monkeypatch.setattr(gui.uia, "ControlFromHandle", lambda handle: SimpleNamespace(ProcessId=17))
    monkeypatch.setattr(regions.time, "sleep", lambda _: None)

    def interrupted(x):
        yield x+1
        raise gui.StudioError("stale")

    with pytest.raises(gui.StudioError):
        regions.ui._drag(SimpleNamespace(hwnd=55), 55, (200, 125), (240, 125), refine_x=interrupted)
    assert windows.PostMessageW.call_args.args == (55, 0x202, 0, (125 << 16) | 241)


def test_region_edge_verification_protects_the_soundtrack():
    before = {"tracks": [{"clips": [{"type": "VideoClip"}, shot()]},
                         {"clips": [{"type": "AudioClip", "timeline": [3, 10]}]}]}
    after = deepcopy(before)
    after["tracks"][0]["clips"][1]["keyframe_groups"][1]["source_in"] = 24
    original = {"early": {}, "late": {"source_start": 23000000, "keyframes": [1, 2, 3]}}
    saved = deepcopy(original)
    saved["late"]["source_start"] = 24000000
    args = before, after, 1, "late", "start", (330, 480), 30, original, saved
    assert regions.verified(*args)
    after["tracks"][1]["clips"][0]["timeline"] = [4, 11]
    assert not regions.verified(*args)
