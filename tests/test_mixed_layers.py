from copy import deepcopy

import pytest

from dji360 import gui, timeline, titles
from tests.test_local_audio import layered


def project():
    data = layered()
    caption = dict(clip_id="first", type="TextClip", timeline=[0, 3], text="Default text",
                   text_style=dict(bold=True))
    data["tracks"].insert(1, dict(id="lower", type=3, clips=[caption]))
    data["tracks"].append(dict(id="upper", type=3, clips=[dict(caption, clip_id="second")]))
    data["tracks"].append(dict(id="effects", type=2, clips=[
        dict(deepcopy(data["tracks"][2]["clips"][0]), clip_id="sound")]))
    for i, t in enumerate(data["tracks"]):
        t["track"] = i
    data["tracks"][0]["id"] = "video"
    return data


def test_creation_order_is_independent_of_physical_layer():
    before = project()
    assert [t["id"] for t in timeline.layer_rows(before, 2)] == ["video", "music", "effects"]
    assert [t["id"] for t in timeline.layer_rows(before, 3)] == ["video", "lower", "upper"]
    assert titles.insertion(before, "v", 30, 60, None) == (0, 60, 3)
    assert titles.insertion(before, "v", 30, 90, 2) == (0, 90, 2)
    assert titles.title(before, "second") is before["tracks"][3]["clips"][0]
    assert before == project()


def test_insertion_and_removal_preserve_interleaved_soundtracks():
    before = project()
    after = titles.without(before, "first")
    assert [t["id"] for t in after["tracks"]] == ["video", "music", "upper", "effects"]
    assert [t["track"] for t in after["tracks"]] == list(range(4))
    assert titles.inserted(after, before, 0, 1) == "first"
    assert titles.inserted(after, before, 0, 2) is None
    after["tracks"][1]["clips"][0]["audio"]["volume"] = 20
    assert titles.inserted(after, before, 0, 1) is None
    assert before == project()


@pytest.mark.parametrize("fault", ["extra", "video", "empty", "wrong", "extracted", "duplicate"])
def test_mixed_layers_reject_ambiguous_clips(fault):
    d = project()
    if fault == "extra":
        d["tracks"][3]["type"] = 4
    if fault == "video":
        d["tracks"][1]["type"] = 1
    if fault == "empty":
        d["tracks"][3]["clips"].clear()
    if fault == "wrong":
        d["tracks"][1]["clips"][0]["type"] = "AudioClip"
    if fault == "extracted":
        d["tracks"][2]["clips"][0]["audio"]["extracted"] = True
    if fault == "duplicate":
        d["tracks"][2]["clips"][0]["clip_id"] = "second"
    for kind in (2, 3):
        with pytest.raises(gui.StudioError):
            timeline.layer_rows(d, kind)


def test_audio_insertion_counts_only_overlapping_sounds():
    from dji360 import local_audio
    from tests.test_local_audio import asset

    before = project()
    assert local_audio.placement(before, 90, 30, asset(), True) == (225, ["music", "effects"])
    assert local_audio.placement(before, 225, 30, asset(), False) == (360, [])
    after = deepcopy(before)
    extra = deepcopy(before["tracks"][-1])
    extra.update(id="new", track=5, muted=False, volume=1)
    extra["clips"][0]["clip_id"] = "new_sound"
    after["tracks"].append(extra)
    assert local_audio.inserted(before, after, asset(), 90, 30)
    after["tracks"][1]["clips"][0]["text"] = "unexpected"
    assert not local_audio.inserted(before, after, asset(), 90, 30)


def test_audio_track_and_clip_selection_keep_original_references():
    from dji360 import clip_audio

    d = project()
    assert timeline.audio_track(d, "effects", layers=True) is d["tracks"][4]
    assert clip_audio.target(d, "sound", layers=True) is d["tracks"][4]["clips"][0]
    with pytest.raises(gui.StudioError):
        timeline.audio_track(d, "upper", layers=True)
    with pytest.raises(ValueError):
        clip_audio.target(d, "first", layers=True)
    expected = clip_audio.without_audio(d, 2, 0)
    assert [t["id"] for t in expected["tracks"]] == ["video", "lower", "upper", "effects"]
    assert d == project()


def test_audio_move_and_split_use_saved_index_and_protect_text():
    from dji360 import audio_range as ar

    before = project()
    row = ar.row_of(before, "sound")
    assert row == 4 and timeline.layer_rows(before, 2).index(before["tracks"][row]) == 2
    expected, limits = ar.plan(before, "sound", "move", 90, 225, 0, 30, 4.5)
    assert limits == (0, 135)
    assert expected["tracks"][:4] == before["tracks"][:4]
    assert ar.verified(expected, expected, 30, row=row)
    after = deepcopy(expected)
    after["tracks"][3]["clips"][0]["text"] = "changed"
    assert not ar.verified(expected, after, 30, row=row)
    split, index = ar.split_plan(before, "sound", 90, 225, 150, 30)
    after = deepcopy(split)
    after["tracks"][row]["clips"][1]["clip_id"] = "right"
    assert ar.split_verified(split, after, index, 30, row)
    after["tracks"][1]["clips"][0]["text"] = "wrong"
    assert not ar.split_verified(split, after, index, 30, row)


def test_marker_positions_use_physical_audio_rows_and_saved_owners():
    from dji360 import marker_menu

    d = project()
    for owner in ["id", "sound", "v", None]:
        scope = "clip" if owner else "timeline"
        assert timeline.marker_plan(d, "add_marker", scope, owner, 135, 30) == ([owner] if owner else [])
    with pytest.raises(ValueError, match="timeline marker"):
        timeline.marker_plan(d, "add_marker", "clip", "first", 30, 30)
    d["markers"] = [dict(scope="clip", seconds=4, clip_id="id", id="a"),
                    dict(scope="clip", seconds=5, clip_id="sound", id="b")]
    for pos, marker in enumerate(d["markers"], 1):
        assert marker_menu.owner_row(d, marker) == pos
        assert marker_menu.row_markers(d, marker, 30) == ("audio", [round(30*marker["seconds"])], 0)
    with pytest.raises(ValueError, match="different target"):
        timeline.marker_plan(d, "remove_marker", "clip", "sound", 120, 30)


@pytest.mark.parametrize("command", ["split", "trim_left", "trim_right"])
@pytest.mark.parametrize("magnet", [False, True])
def test_video_cuts_never_retime_text_or_audio(command, magnet):
    from tests.test_timeline import scored_project

    before = project()
    before["tracks"][0] = scored_project()["tracks"][0]
    plan, index = timeline.video_plan(before, command, "0", 75, 30, magnet)
    assert index == 0 and plan["tracks"][1:] == before["tracks"][1:]
    saved = deepcopy(plan)
    if command == "split":
        saved["tracks"][0]["clips"][1]["clip_id"] = "new-shot"
    assert timeline.video_verified(plan, saved, 30)
    saved["tracks"][1]["clips"][0]["timeline"][1] -= .1
    assert not timeline.video_verified(plan, saved, 30)
    saved["tracks"][1] = deepcopy(plan["tracks"][1])
    saved["tracks"][4]["clips"][0]["audio"]["volume"] -= 1
    assert not timeline.video_verified(plan, saved, 30)


def test_manual_diamond_keeps_both_title_and_audio_layers():
    from tests.test_timeline import scored_project

    before = project()
    before["tracks"][0] = scored_project()["tracks"][0]
    assert timeline.key_plan(before, "add_keyframe", "0", 60, 30) == (0, [60])
    after = deepcopy(before)
    after["tracks"][0]["clips"][0]["keyframes"].append(dict(t=2, yaw=12))
    assert timeline.keys_verified(before, after, 0, [60], 30)
    assert timeline.key_plan(after, "remove_keyframe", "0", 60, 30) == (0, [])
    after["tracks"][3]["clips"][0]["text"] = "unrelated change"
    assert not timeline.keys_verified(before, after, 0, [60], 30)


def gesture_scene():
    from PIL import Image

    d = project()
    d["tracks"].pop()
    lower = d["tracks"][1]["clips"]
    lower.append(dict(lower[0], clip_id="later", timeline=[4, 7]))
    d["tracks"][3]["clips"][0]["timeline"] = [2, 5]
    d["tracks"][2]["clips"][0]["timeline"] = [1, 6]
    d["tracks"][0]["clips"][0]["timeline"] = [0, 8]
    image = Image.new("RGB", (620, 380), (30, 30, 30))
    bounds = {"first": (84, 234, (159, 155)), "later": (284, 434, (359, 155)),
              "second": (184, 334, (259, 123))}
    return image, d, (bounds, 134, 620, [], [(106, 180, 164, 194)], {"id": (259, 289)})


@pytest.mark.parametrize("ids", [
    ["first", "later"], ["first", "second"], ["later", "second"], ["v", "id"],
    ["v", "id", "second"], ["v", "first", "later", "id", "second"],
])
def test_rectangle_hits_only_requested_clips_across_visual_layers(ids):
    from dji360 import title_range

    image, d, state = gesture_scene()
    start, end = title_range.marquee(image, d, state, ids, 30)
    regions = dict(state[0], v=(84, 484, (284, 198)), id=(134, 384, (259, 289)))
    assert abs(start[0]-134) > 5
    assert {cid for cid, (a, b, (_, y)) in regions.items()
            if start[1] < y <= end[1] and start[0] < b and end[0] > a} == set(ids)


@pytest.mark.parametrize("ids", [[], ["id", "second"], ["second", "first"], ["first", "first"], ["bad"]])
def test_refuse_intervening_video_or_bad_ids(ids):
    from dji360 import title_range

    image, d, state = gesture_scene()
    with pytest.raises((ValueError, gui.StudioError)):
        title_range.marquee(image, d, state, ids, 30)


def test_refuse_covered_gap_or_inconsistent_scale():
    from dji360 import title_range

    image, d, state = gesture_scene()
    image.paste("white", (0, 0, image.width, 145))
    with pytest.raises(gui.StudioError):
        title_range.marquee(image, d, state, ["v", "first", "second"], 30)
    state[5]["id"] = (200, 289)
    with pytest.raises(gui.StudioError):
        title_range.marquee(image, d, state, ["v", "id"], 30)
