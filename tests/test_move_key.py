from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, move_key


def shot():
    region = {"id": "early", "type": 3, "source_in": 17, "source_out": 20,
              "keyframes": [{"t": 1.5}, {"t": 2}, {"t": 2.5}]}
    return {"timeline": [3, 10], "source_in": 16, "view_mode": "camera view", "keyframes": [],
            "keyframe_groups": [region]}


def test_key_frames_are_timeline_relative_and_preserve_order():
    clip = shot()
    assert move_key.plan(clip, "early", 150, 155, 30)[1:] == ((120, 210), 1, [135, 150, 165])
    flat = dict(clip, view_mode="free view", keyframes=clip["keyframe_groups"][0]["keyframes"], keyframe_groups=[])
    assert move_key.plan(flat, None, 150, 155, 30) == (None, (90, 300), 1, [135, 150, 165])
    for args in [(flat, "early"), (clip, None), (clip, "other"), (dict(clip, speed_type=3), "early")]:
        with pytest.raises(ValueError):
            move_key.plan(*args, 150, 155, 30)


@pytest.mark.parametrize("prev,frame", [(150, 165), (150, 134), (149, 151), (165, 210), (135, 119), (150, True)])
def test_wrong_or_crossing_positions_are_blocked(prev, frame):
    with pytest.raises(ValueError):
        move_key.plan(shot(), "early", prev, frame, 30)


@pytest.mark.parametrize("first,source,last,keys", [(3, 16, 5.4, [1.5, 2, 2.5]), (5, 18, 10, [-.5, 0, .5])])
def test_region_move_uses_only_the_visible_blue_bar(first, source, last, keys):
    clip = dict(shot(), timeline=[first, last], source_in=source)
    group = clip["keyframe_groups"][0]
    group["keyframes"] = [{"t": t} for t in keys]
    _, limits, index, frames = move_key.plan(clip, "early", 150, 155, 30)
    assert limits == (max(120, first*30), min(210, last*30))
    assert index == 1 and frames == [135, 150, 165]
    for f in [int(limits[0])-1, int(limits[1])]:
        with pytest.raises(ValueError):
            move_key.plan(clip, "early", 150, f, 30)


def test_diamond_requires_white_center_and_dark_surroundings():
    image = Image.new("RGB", (80, 80), "blue")
    draw = ImageDraw.Draw(image)
    with pytest.raises(gui.StudioError):
        move_key.diamond(image, 40, 40)
    draw.polygon([(40, 32), (48, 40), (40, 48), (32, 40)], fill="white")
    move_key.diamond(image, 40, 40)
    draw.rectangle((30, 30, 50, 50), fill="white")
    with pytest.raises(gui.StudioError):
        move_key.diamond(image, 40, 40)


def test_key_verification_compares_unrounded_pose_and_other_channels(monkeypatch):
    nodes = [{"id": name, "__type__": "PanoramaViewKeyframes", "keyframes": [{"p": 17000000, "v": [0.12345]}]}
             for name in ("target", "other")]
    original = {"data": {"nodes": nodes}}
    saved = deepcopy(original)
    saved["data"]["nodes"][0]["keyframes"][0]["p"] = 17500000
    monkeypatch.setattr(move_key.draft, "summarize", lambda doc: doc.get("other"))
    args = original, saved, "target", 0, 16, 45, 30
    assert move_key.verified(*args)
    assert not move_key.verified(*args[:-2], 46, 30)
    for index in (0, 1):
        key = saved["data"]["nodes"][index]["keyframes"][0]
        key["v"] = [0.12346]
        assert not move_key.verified(*args)
        key["v"] = [0.12345]
    saved["other"] = "changed"
    assert not move_key.verified(*args)


def test_selected_free_view_diamond_is_red_with_a_white_pencil():
    image = Image.new("RGB", (80, 80), "black")
    draw = ImageDraw.Draw(image)
    draw.polygon([(40, 29), (51, 40), (40, 51), (29, 40)], fill="#f22443")
    draw.line([(38, 42), (42, 38)], fill="white", width=3)
    move_key.diamond(image, 40, 40, free=True)
    with pytest.raises(gui.StudioError):
        move_key.diamond(image, 40, 40)
    draw.rectangle((30, 30, 50, 55), fill="#f22443")
    with pytest.raises(gui.StudioError):
        move_key.diamond(image, 40, 40, free=True)


def tracked_shot():
    return dict(shot(), view_mode="free view", speed=1, keyframe_groups=[
        {"type": 2, "id": "early", "source_in": 17, "source_out": 18},
        {"type": 2, "id": "late", "source_in": 20, "source_out": 21}],
        keyframes=[{"t": t} for t in [.5, 2.5, 3.5, 6]])


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_move_gap_key_uses_absolute_frame_and_original_channel_index(mode):
    clip = dict(tracked_shot(), view_mode=mode)
    assert move_key.plan(clip, None, 165, 175, 30) == (None, (150, 210), 1, [105, 165, 195, 270])
    assert move_key.plan(clip, None, 105, 110, 30)[1] == (90, 120)
    assert move_key.plan(clip, None, 270, 250, 30)[1] == (240, 300)


@pytest.mark.parametrize("old,new", [(105, 151), (165, 149), (195, 210), (195, 241), (270, 238), (165, 195)])
@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_never_drag_a_manual_key_across_tracking_or_another_key(old, new, mode):
    with pytest.raises(ValueError):
        move_key.plan(dict(tracked_shot(), view_mode=mode), None, old, new, 30)


def test_never_drag_key_on_top_of_an_active_tracking_sample():
    clip = tracked_shot()
    clip["keyframes"][1]["t"] = 1.5
    with pytest.raises(gui.StudioError):
        move_key.plan(clip, None, 135, 165, 30)
    with pytest.raises(gui.StudioError):
        move_key.plan(clip, None, 195, 185, 30)


def test_layered_diamond_move_changes_only_one_timestamp():
    original = {"data": {"nodes": [
        dict(id="channel", __type__="PanoramaViewKeyframes", keyframes=[dict(p=17000000, v=[.1])]),
        dict(id="title", __type__="TextBasicFilter", opacity=1.),
        dict(id="wav", __type__="AudioBasicFilter", gain=.3),
    ]}}
    saved = deepcopy(original)
    saved["data"]["nodes"][0]["keyframes"][0]["p"] = 17500000
    args = original, saved, "channel", 0, 16., 45, 30
    saved["data"]["nodes"].reverse()
    assert move_key.verified(*args, layered=True)
    for i, key in [(0, "gain"), (1, "opacity")]:
        node = saved["data"]["nodes"][i]
        node[key] -= .00001
        assert not move_key.verified(*args, layered=True)
        node[key] += .00001
    saved["data"]["nodes"].append(saved["data"]["nodes"][0])
    assert not move_key.verified(*args, layered=True)
