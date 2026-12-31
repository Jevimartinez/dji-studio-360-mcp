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


@pytest.mark.parametrize("mode", ["free view", "direction lock"])
def test_trim_and_restore_only_existing_samples_in_timeline_frames(mode):
    clip = dict(shot(), view_mode=mode)
    assert ranges.plan(clip, "early", "end", 180, 210, 30)[1:] == ((90, 180), (90, 210))
    assert ranges.plan(clip, "late", "start", 210, 240, 30)[1:] == ((210, 330), (240, 330))
    clip["keyframe_groups"][1]["source_in"] = 19.5
    with pytest.raises(ValueError, match="overlap"):
        ranges.plan(clip, "early", "end", 180, 210, 30)


@pytest.mark.parametrize("key,edge,prev,frame", [
    ("early", "start", 90, 89), ("late", "end", 330, 331), ("early", "end", 180, 211),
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
    snapped = (*args[:5], (90, 211), *args[6:])
    assert not ranges.verified(*snapped)
    with pytest.raises(gui.StudioError, match="end edge at frame 210 instead of 211"):
        ranges.verified(*snapped, backup="copy")
    saved["early"]["keyframes"][1] = 4
    assert not ranges.verified(*snapped, backup="copy")
    assert not ranges.verified(*args)
    saved["early"]["keyframes"][1] = 2
    saved["late"]["source_start"] = 21000000
    assert not ranges.verified(*args)


@pytest.mark.parametrize("key,edge,prev,frame,limits", [
    ("early", "start", 90, 120, (120, 180)), ("late", "end", 330, 300, (210, 300)),
])
def test_exterior_trims_and_restores(key, edge, prev, frame, limits):
    clip = shot()
    group, original, new = ranges.plan(clip, key, edge, prev, frame, 30)
    assert new == limits
    group["source_in" if edge == "start" else "source_out"] = 16+(frame-90)/30
    assert ranges.plan(clip, key, edge, frame, prev, 30)[2] == original


@pytest.mark.parametrize("a,b,edge,prev,frame,desired,points", [
    (84, 284, "start", 0, 30, (30, 120), (89, 139)),
    (134, 284, "start", 30, 0, (0, 120), (136, 86)),
    (284, 484, "end", 240, 210, (120, 210), (479, 429)),
    (284, 434, "end", 210, 240, (120, 240), (432, 482)),
    (84, 284, "end", 120, 90, (0, 90), (282, 232)),
])
def test_insets(a, b, edge, prev, frame, desired, points):
    assert ranges.drag_points(84, 484, a, b, 0, 240, edge, prev, frame, desired) == points


def test_locked_group_checks_manual_keys_in_its_own_channel():
    clip = dict(shot(), clip_id="c", view_mode="direction lock", keyframes=[{"t": 3.5}])
    nodes = [{"__type__": "PanoramaVideo", "id": "c", "view_type": 1, "dir_lock_kfs_id": "k",
              "dir_lock_view_id": "v", "freedom_kfs_id": "f"},
             {"__type__": "PanoramaViewData", "id": "v", "view_type": 1, "parent_id": "c"},
             {"__type__": "PanoramaViewKeyframes", "id": "f", "parent_id": "c", "keyframes": [{"p": 0}]},
             {"__type__": "PanoramaViewKeyframes", "id": "k", "parent_id": "c", "view_type": 1,
              "keyframes": [{"p": 19500000}]}]
    assert ranges.manual_keys({"data": {"nodes": nodes}}, clip) == [{"p": 19500000}]
    with pytest.raises(ValueError, match="manual key"):
        ranges.plan(clip, "early", "end", 180, 210, 30)
    clip["view_mode"] = "camera view"
    with pytest.raises(ValueError, match="Direction Lock"):
        ranges.plan(clip, "early", "end", 180, 185, 30)


def test_small_or_ambiguous_near_edge_drags_are_refused():
    for x, prev, frame in [(84, 0, 2), (89, 3, 30), (134, 30, 2)]:
        with pytest.raises(gui.StudioError):
            ranges.drag_points(84, 484, x, 284, 0, 240, "start", prev, frame, (frame, 120))


def test_vertical_playhead_can_cover_right_edge_but_plain_gray_background_cannot():
    image = Image.new("RGB", (550, 350), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((85, 214, 482, 284), outline="#eeeeee")
    draw.rectangle((284, 217, 481, 282), fill="#269f83")
    draw.rectangle((483, 217, 484, 283), fill="#848484")
    args = image, (106, 217), shot(), (210, 330), 30
    with pytest.raises(gui.StudioError):
        ranges.geometry(*args)
    draw.rectangle((483, 180, 484, 283), fill="#848484")
    assert ranges.geometry(*args) == (84, 484, 284, 484, 249, True)


def test_handle_readback_preserves_the_independent_audio_row():
    old = {"tracks": [{"clips": [shot()]}, {"type": 2, "clips": [{"timeline": [3, 8]}]}]}
    after = deepcopy(old)
    after["tracks"][0]["clips"][0]["keyframe_groups"][0].update(source_out=20, active_samples=120)
    original = {"early": {"source_end": 19000000, "keyframes": [1, 2, 3]}, "late": {}}
    saved = deepcopy(original)
    saved["early"]["source_end"] = 20000000
    args = old, after, 0, "early", "end", (90, 210), 30, original, saved
    assert ranges.verified(*args)
    after["tracks"][1]["clips"][0]["timeline"][1] = 9
    assert not ranges.verified(*args)


@pytest.mark.parametrize("positions,goal,x,expected", [
    ([989, 990, 991, 990], 990, 1597, [1598, 1599, 1598]),
    ([1042, 1042, 1043, 1042], 1042, 1669, [1670, 1671, 1670]),
    ([29, 30, 30, 31, 31, 30], 30, 400, [401, 402, 403, 402, 401]),
    ([30, 30, 31, 29, 30], 30, 400, [401, 402, 401, 402]),
    ([29, 30, 30, 30, 30], 30, 400, [401, 402, 403, 402]),
    ([29, 30, 30, 31, 33], 30, 400, [401, 402, 403, 402]),
])
def test_green_handle_corrects_the_live_frame_before_release(monkeypatch, positions, goal, x, expected):
    from unittest.mock import Mock

    player = Mock()
    player.frame.side_effect = positions
    player.running.return_value = False
    monkeypatch.setattr(ranges.time, "sleep", lambda _: None)
    assert list(ranges.refine(player, goal, 267, 1720, x)) == expected


def test_fractional_zoom_requires_an_antialiased_left_border():
    image = Image.new("RGB", (550, 350), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((86, 214, 482, 284), outline="#eeeeee")
    args = image, (106, 217), shot(), (90, 180), 30
    with pytest.raises(gui.StudioError, match="outline"):
        ranges.shot_geometry(*args)
    draw.line((85, 216, 85, 281), fill=(165, 170, 177))
    assert ranges.shot_geometry(*args)[:2] == (85, 484)
    draw.line((85, 238, 85, 267), fill=(206, 211, 213))
    assert ranges.shot_geometry(*args)[:2] == (85, 484)
    draw.line((85, 238, 85, 267), fill=(248, 248, 248))
    with pytest.raises(gui.StudioError, match="outline"):
        ranges.shot_geometry(*args)
    draw.line((85, 216, 85, 281), fill=(30, 180, 90))
    with pytest.raises(gui.StudioError, match="outline"):
        ranges.shot_geometry(*args)


def test_manual_keys_in_gaps_must_stay_outside_adjusted_tracking_ranges():
    clip = shot()
    clip["keyframes"] = [{"t": 3.333}, {"t": 3.667}]
    assert ranges.manual_frames(clip, 30) == [190, 200]
    assert ranges.plan(clip, "early", "end", 180, 190, 30)[2] == (90, 190)
    with pytest.raises(ValueError, match="manual key"):
        ranges.plan(clip, "early", "end", 180, 191, 30)
    clip["keyframe_groups"][1]["first"] = {"t": 3.5}
    with pytest.raises(ValueError, match="manual key"):
        ranges.plan(clip, "late", "start", 210, 200, 30)
    assert ranges.plan(clip, "late", "start", 210, 201, 30)[2] == (201, 330)


@pytest.mark.parametrize("times", [[-.1], [1.2], [4], [8], [3.1, 3.1], [3.6, 3.1]])
def test_manual_keys_must_be_ordered_distinct_and_in_a_gap(times):
    clip = shot()
    clip["keyframes"] = [{"t": t} for t in times]
    with pytest.raises(gui.StudioError, match="Manual keys"):
        ranges.manual_frames(clip, 30)


def test_manual_keys_are_compared_at_full_precision(monkeypatch):
    clip = dict(shot(), keyframes=[{"t": 3.333}], clip_id="osv")
    saved = [{"p": 19333333, "v": [0., .123456789, 0., 60., 1.]}]
    monkeypatch.setattr(ranges.native, "free_channel", lambda doc, cid: doc)
    assert ranges.manual_keys({"keyframes": saved}, clip) == saved
    with pytest.raises(gui.StudioError):
        ranges.manual_keys({"keyframes": []}, clip)


@pytest.mark.parametrize("at_end,current,expected", [(True, 239, [486]), (False, 239, []),
                                                     (True, 240, []), (True, 238, [])])
def test_only_extend_the_last_pixel_for_an_exclusive_end(monkeypatch, at_end, current, expected):
    from unittest.mock import Mock

    player = Mock()
    player.frame.return_value = current
    player.running.return_value = False
    monkeypatch.setattr(ranges.time, "sleep", lambda _: None)
    assert list(ranges.refine(player, 240, 84, 486, 484, right_edge=at_end)) == expected


def test_remeasure_the_selected_path_when_playhead_leaves_the_right_edge():
    before = (84, 487, 84, 286, 870, False)
    active = (84, 486, 84, 285, 870, True)
    assert ranges.selected_geometry(before, active, True) == active
    assert ranges.selected_geometry(active, active, False) == active
    with pytest.raises(gui.StudioError):
        ranges.selected_geometry(before, active, False)
    with pytest.raises(gui.StudioError):
        ranges.selected_geometry((*before[:5], True), active, True)
    for wrong in [(85, 486, 84, 285, 870, True), (84, 485, 84, 285, 870, True),
                  (84, 486, 84, 284, 870, True), (84, 486, 84, 285, 871, True),
                  (84, 486, 84, 285, 870, False)]:
        with pytest.raises(gui.StudioError):
            ranges.selected_geometry(before, wrong, True)


def test_one_pixel_header_rounding_still_needs_one_continuous_outline():
    image = Image.new("RGB", (550, 350), "#19191a")
    draw = ImageDraw.Draw(image)
    draw.rectangle((85, 215, 482, 285), outline="#eeeeee")
    args = image, (106, 217), shot(), (90, 180), 30
    assert ranges.shot_geometry(*args)[:2] == (84, 484)
    draw.line((200, 215, 240, 215), fill="#19191a")
    draw.line((200, 214, 240, 214), fill="#eeeeee")
    with pytest.raises(gui.StudioError, match="whole selected clip"):
        ranges.shot_geometry(*args)


def test_only_interior_motion_handles_allow_a_five_pixel_single_frame_move():
    args = (84, 1355, 677, 1117, 0, 240, "end", 195, 196, (112, 196))
    assert ranges.drag_points(*args, movement=True) == (1115, 1120)
    with pytest.raises(gui.StudioError):
        ranges.drag_points(*args)
    with pytest.raises(gui.StudioError):
        ranges.drag_points(84, 1044, 532, 864, *args[4:], movement=True)
    with pytest.raises(gui.StudioError):
        ranges.drag_points(84, 1355, 677, 1355, 0, 240, "end", 240, 239, (112, 239), movement=True)
