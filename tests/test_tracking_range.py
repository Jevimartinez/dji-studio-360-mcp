from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, tracking_range as ranges


def shot():
    early = {"id": "early", "type": 2, "source_in": 16, "source_out": 19, "active_samples": 90,
             "first": {"t": 0}, "last": {"t": 3.967}}
    late = {"id": "late", "type": 2, "source_in": 20, "source_out": 24, "active_samples": 120,
            "first": {"t": 4}, "last": {"t": 7.967}}
    return {"timeline": [3, 11], "source_in": 16, "view_mode": "free view", "keyframes": [],
            "keyframe_groups": [early, late]}


def test_trim_and_restore_only_existing_samples_in_timeline_frames():
    assert ranges.plan(shot(), "early", "end", 180, 210, 30)[1:] == ((90, 180), (90, 210))
    assert ranges.plan(shot(), "late", "start", 210, 240, 30)[1:] == ((210, 330), (240, 330))
    clip = shot()
    clip["keyframe_groups"][1]["source_in"] = 19.5
    with pytest.raises(ValueError, match="overlap"):
        ranges.plan(clip, "early", "end", 180, 210, 30)


@pytest.mark.parametrize("key,edge,prev,frame", [
    ("early", "start", 90, 120), ("late", "end", 330, 300), ("early", "end", 180, 211),
    ("late", "start", 210, 209), ("late", "start", 210, 329), ("early", "end", 178, 210),
    ("bad", "start", 210, 220), ("early", "middle", 180, 200),
])
def test_bad_edge_cannot_move_a_handle(key, edge, prev, frame):
    with pytest.raises(ValueError):
        ranges.plan(shot(), key, edge, prev, frame, 30)


def test_timeline_selection_checks_both_clip_outline_and_tracking_band():
    image = Image.new("RGB", (550, 350), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((85, 214, 482, 284), outline="#eeeeee")
    draw.rectangle((86, 242, 233, 260), fill="#32e494")
    draw.line((153, 183, 153, 314), fill="white")
    args = image, (106, 217), shot(), (90, 180), 30
    assert ranges.geometry(*args) == (84, 484, 84, 234, 249, False)
    draw.rectangle((86, 217, 233, 282), fill="#269f83")
    assert ranges.geometry(*args)[-1]
    draw.rectangle((86, 217, 283, 282), fill="#269f83")
    with pytest.raises(gui.StudioError):
        ranges.geometry(*args)


def test_check_changed_boundary_and_all_recorded_samples():
    old = {"tracks": [{"clips": [shot()]}]}
    after = deepcopy(old)
    group = after["tracks"][0]["clips"][0]["keyframe_groups"][0]
    group.update(source_out=20, active_samples=120)
    original = {"early": {"source_end": 19000000, "keyframes": [1, 2, 3]}, "late": {}}
    saved = deepcopy(original)
    saved["early"]["source_end"] = 20000000
    args = old, after, 0, "early", "end", (90, 210), 30, original, saved
    assert ranges.verified(*args)
    saved["early"]["keyframes"][1] = 4
    assert not ranges.verified(*args)
    saved["early"]["keyframes"][1] = 2
    saved["late"]["source_start"] = 21000000
    assert not ranges.verified(*args)
