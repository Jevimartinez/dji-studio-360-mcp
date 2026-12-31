from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import audio_range as ar, gui


def fixture():
    video = {"type": "VideoClip", "clip_id": "video", "timeline": [0, 8.5]}
    sound = {"type": "AudioClip", "clip_id": "music", "timeline": [3, 8], "speed": 1,
             "source_in": 0, "source_out": 5, "file": "test.wav",
             "audio": {"extracted": False, "volume": 80, "fade_in": 0, "fade_out": 0}}
    return {"tracks": [{"type": 1, "clips": [video]}, {"type": 2, "clips": [sound]}], "markers": []}


def plan(action, frame, before=None, start=90, end=240):
    return ar.plan(before or fixture(), "music", action, start, end, frame, 30, 5)


@pytest.mark.parametrize("op,frame,want,source", [
    ("move", 0, (0, 150), (0, 5)), ("move", 105, (105, 255), (0, 5)),
    ("start", 120, (120, 240), (1, 5)), ("end", 210, (90, 210), (0, 4)),
])
def test_audio_edit_changes_only_one_interval(op, frame, want, source):
    before = fixture()
    after, limits = plan(op, frame, before)
    assert limits == want and before == fixture()
    c = after["tracks"][1]["clips"][0]
    assert (c["source_in"], c["source_out"]) == source
    assert tuple(round(t*30) for t in c["timeline"]) == want
    assert ar.verified(after, after, 30)
    assert not ar.verified(after, before, 30)
    original, _ = plan(op, 240 if op == "end" else 90, after, *want)
    assert original == before


@pytest.mark.parametrize("op,frame", [
    ("move", -1), ("move", 106), ("start", 89), ("start", 240), ("end", 90), ("end", 241),
    ("start", 150.0), ("end", True), ("stretch", 180),
])
def test_out_of_bounds_or_unsupported_range(op, frame):
    with pytest.raises(ValueError):
        plan(op, frame)


def test_audio_bounds_and_affected_fades():
    with pytest.raises(ValueError, match="current"):
        plan("move", 60, start=91)
    before = fixture()
    before["tracks"][1]["clips"][0]["audio"].update(fade_in=2, fade_out=2)
    shorter, limits = plan("end", 180, before)
    assert limits == (90, 180)
    assert shorter["tracks"][1]["clips"][0]["audio"] == before["tracks"][1]["clips"][0]["audio"]
    before["markers"].append({"seconds": 2})
    with pytest.raises(ValueError, match="markers"):
        plan("move", 0, before)


def test_saved_comparison_rejects_an_extra_frame_or_an_unrelated_change():
    expected, _ = plan("start", 121)
    saved = deepcopy(expected)
    c = saved["tracks"][1]["clips"][0]
    c["source_in"] += .001
    assert ar.verified(expected, saved, 30)
    c["timeline"][0] += 1/30
    assert not ar.verified(expected, saved, 30)
    saved = deepcopy(expected)
    saved["tracks"][0]["muted"] = True
    assert not ar.verified(expected, saved, 30)


def test_audio_gestures_require_both_visible_borders_and_a_consistent_ruler():
    image = Image.new("RGB", (640, 380), (25, 25, 26))
    draw = ImageDraw.Draw(image)
    draw.rectangle((184, 125, 349, 180), fill=(46, 39, 109), outline="white", width=2)
    bounds = ar.geometry(image, 125, 90, 240, 120, 217)
    assert bounds[:2] == (184, 351)
    for action in ("move", "start", "end"):
        a, b = ar.drag_points(bounds, action, 251, 640)
        assert b[0]-a[0] == 251-(351 if action == "end" else 184)
    for frame, x in [(60, 150), (120, 217), (249, 360)]:
        overlay = image.copy()
        ImageDraw.Draw(overlay).line((x, 0, x, 379), fill="white")
        assert ar.geometry(overlay, 125, 90, 240, frame, x) == bounds
    for frame, x in [(120, 115), (3, 184)]:
        with pytest.raises(gui.StudioError):
            ar.geometry(image, 125, 90, 240, frame, x)
    with pytest.raises(gui.StudioError):
        ar.drag_points(bounds, "move", 185, 640)
    draw.line((349, 130, 349, 176), fill="black", width=5)
    with pytest.raises(gui.StudioError):
        ar.geometry(image, 125, 90, 240, 120, 217)


@pytest.mark.parametrize("initial", [False, True])
@pytest.mark.parametrize("failure", [False, True])
def test_one_gesture_and_restore_snapping(monkeypatch, initial, failure):
    from types import SimpleNamespace

    before = fixture()
    after, _ = plan("move", 60)
    values = {"snapping": initial, "magnet": True}
    changes, gestures = [], []
    player = SimpleNamespace(pid=1, fps=30, move=lambda f: None, frame=lambda: 60, check=lambda: None)

    def toggle(st, pid, option, value):
        assert option == "snapping"
        changes.append(value)
        values[option] = value

    def gesture(*args):
        assert values["snapping"]
        gestures.append(args)

    def wait(p, old, verify, backup):
        assert p is player and old == before and verify(after) and backup == "backup"
        if failure:
            raise gui.StudioError("pending save")
        return after

    monkeypatch.setattr(ar.playback, "Player", lambda *a: player)
    monkeypatch.setattr(ar.clip_audio, "read", lambda pid: after if gestures else before)
    monkeypatch.setattr(ar.clip_audio, "check", lambda *a: None)
    monkeypatch.setattr(ar.clip_audio, "wait", wait)
    monkeypatch.setattr(ar.local_audio, "catalog", lambda: [SimpleNamespace(path="test.wav", ticks=150000)])
    monkeypatch.setattr(ar.framing, "select_ids", lambda *a, **k: None)
    monkeypatch.setattr(ar.draft, "backup", lambda pid: "backup")
    monkeypatch.setattr(ar.timeline, "switches", lambda *a: (None, values.copy()))
    monkeypatch.setattr(ar.timeline, "options", toggle)
    monkeypatch.setattr(ar.ui, "_drag", gesture)
    monkeypatch.setattr(ar, "locate", lambda *a: (
        (150, 317, (233, 600)) if gestures else (184, 351, (267, 600)), 150, 640))
    args = (SimpleNamespace(hwnd=2), 1, "music", "move", 90, 240, 60)
    assert ar.edit(*args, preview=True)["status"] == "preview"
    assert not gestures and not changes
    if failure:
        with pytest.raises(gui.StudioError, match="pending"):
            ar.edit(*args)
    else:
        assert ar.edit(*args)["status"] == "verified"
    assert len(gestures) == 1 and values["snapping"] == initial
    assert changes == ([] if initial else [True, False])


def test_split_preserves_timing_and_only_assigns_a_new_right_id():
    before, _ = plan("start", 120)
    expected, index = ar.split_plan(before, "music", 120, 240, 180, 30)
    assert index == 0
    actual = deepcopy(expected)
    left, right = actual["tracks"][1]["clips"]
    assert left["timeline"] == [4, 6] and right["timeline"] == [6, 8]
    assert (left["source_in"], left["source_out"], right["source_in"], right["source_out"]) == (1, 3, 3, 5)
    assert not ar.split_verified(expected, actual, index, 30)
    right["clip_id"] = "video"
    assert not ar.split_verified(expected, actual, index, 30)
    right["clip_id"] = "new"
    assert ar.split_verified(expected, actual, index, 30)
    more, pos = ar.split_plan(actual, "new", 180, 240, 210, 30)
    assert pos == 1 and more["tracks"][1]["clips"][2]["source_in"] == 4
    moved, interval = ar.plan(actual, "music", "move", 120, 180, 90, 30, 5)
    assert interval == (90, 150)
    assert moved["tracks"][1]["clips"] == [dict(left, timeline=[3, 5]), right]
    saved = deepcopy(actual)
    right["audio"]["volume"] = 40
    assert ar.clip_audio.confirmed(saved, actual, "volume", 40, "new")
    assert not ar.split_verified(expected, actual, index, 30)
    right["audio"]["volume"] = 80
    right["source_in"] += 1/30
    assert not ar.split_verified(expected, actual, index, 30)


def test_refuse_split_at_boundary_or_with_markers():
    before = fixture()
    for start, frame in [(90, 90), (89, 150), (90, 240), (90, 120.5)]:
        with pytest.raises(ValueError):
            ar.split_plan(before, "music", start, 240, frame, 30)
    before["markers"].append({"seconds": 1})
    with pytest.raises(ValueError):
        ar.split_plan(before, "music", 90, 240, 150, 30)


def test_audio_segments_require_visible_cuts_and_unique_selection():
    image = Image.new("RGB", (640, 380), (25, 25, 26))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((184, 125, 249, 180), radius=4, fill=(46, 39, 109))
    draw.rounded_rectangle((251, 125, 349, 180), radius=4, fill=(46, 39, 109), outline="white", width=2)
    draw.line((250, 0, 250, 379), fill="white")
    parts = [{"timeline": [3, 5]}, {"timeline": [5, 8]}]
    bands = ar.framing.audio_bands(image, 125, parts)
    assert [active for _, active in bands] == [False, True]
    for wrong in [[5.1, 8], [4, 8], [5, 6]]:
        with pytest.raises(gui.StudioError):
            ar.framing.audio_bands(image, 125, [parts[0], {"timeline": wrong}])
    draw.rectangle((240, 125, 260, 180), fill=(46, 39, 109))
    with pytest.raises(gui.StudioError, match="cut"):
        ar.framing.audio_bands(image, 125, parts)


def test_audio_gaps_require_saved_positions_on_both_sides():
    image = Image.new("RGB", (640, 380), (25, 25, 26))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((184, 125, 249, 180), radius=4, fill=(46, 39, 109))
    draw.rounded_rectangle((301, 125, 349, 180), radius=4, fill=(46, 39, 109), outline="white", width=2)
    draw.line((275, 0, 275, 379), fill="white")
    parts = [{"timeline": [3, 5]}, {"timeline": [6.5, 8]}]
    bands = ar.framing.audio_bands(image, 125, parts)
    assert [active for _, active in bands] == [False, True]
    for wrong in [[5, 8], [5.1, 8], [6.1, 8], [6.9, 8]]:
        with pytest.raises(gui.StudioError, match="gap"):
            ar.framing.audio_bands(image, 125, [parts[0], {"timeline": wrong}])
    with pytest.raises(gui.StudioError):
        ar.framing.soundtrack_band(image, 125)


def test_removal_preview_identifies_just_the_requested_segment(monkeypatch):
    expected, _ = ar.split_plan(fixture(), "music", 90, 240, 150, 30)
    expected["tracks"][0]["id"] = "main"
    expected["tracks"][1]["id"] = "audio"
    expected["tracks"][1]["clips"][1]["clip_id"] = "right"
    monkeypatch.setattr(ar.clip_audio, "Player", lambda *a: None)
    monkeypatch.setattr(ar.clip_audio, "check", lambda *a: None)
    monkeypatch.setattr(ar.clip_audio, "read", lambda pid: deepcopy(expected))
    for key, times in (("music", [3, 5]), ("right", [5, 8])):
        preview = ar.clip_audio.remove(None, 1, "audio", key)
        assert preview["status"] == "preview" and preview["timeline"] == times
        with pytest.raises(ValueError):
            ar.clip_audio.remove(None, 1, "main", key, True)


def segmented():
    before, _ = ar.split_plan(fixture(), "music", 90, 240, 150, 30)
    before["tracks"][1]["clips"][1]["clip_id"] = "right"
    return before


@pytest.mark.parametrize("key,action,frame,source,times", [
    ("right", "move", 165, (2, 5), (165, 255)),
    ("right", "start", 180, (3, 5), (180, 240)),
    ("right", "end", 210, (2, 4), (150, 210)),
    ("music", "move", 0, (0, 2), (0, 60)),
    ("music", "end", 120, (0, 1), (90, 120)),
    ("music", "start", 120, (1, 2), (120, 150)),
    ("right", "move", 0, (2, 5), (0, 90)),
])
def test_segment_range_changes_only_target(key, action, frame, source, times):
    before = segmented()
    start, end = (150, 240) if key == "right" else (90, 150)
    after, limits = ar.plan(before, key, action, start, end, frame, 30, 5)
    assert limits == times and before == segmented()
    sounds = after["tracks"][1]["clips"]
    index = next(i for i, c in enumerate(sounds) if c["clip_id"] == key)
    assert sounds[0]["timeline"][1] <= sounds[1]["timeline"][0]
    assert sounds[1-index] == before["tracks"][1]["clips"][int(key == "music")]
    assert (sounds[index]["source_in"], sounds[index]["source_out"]) == source
    saved = deepcopy(after)
    saved["tracks"][1]["clips"][index]["source_out"] -= .001
    assert ar.verified(after, saved, 30, index)
    saved["tracks"][1]["clips"][1-index]["source_out"] -= .001
    assert not ar.verified(after, saved, 30, index)


@pytest.mark.parametrize("key,action,frame", [
    ("music", "end", 151), ("music", "move", 91), ("right", "start", 149), ("right", "move", 135),
])
def test_refuse_segment_overlap(key, action, frame):
    start, end = (150, 240) if key == "right" else (90, 150)
    with pytest.raises(ValueError, match="clear"):
        ar.plan(segmented(), key, action, start, end, frame, 30, 5)


def test_trimmed_gap_accounts_for_the_verified_selected_edge():
    im = Image.new("RGB", (850, 200), "#19191a")
    d = ImageDraw.Draw(im)
    d.rectangle((342, 90, 391, 145), fill=(46, 39, 109), outline="white", width=2)
    d.rectangle((428, 90, 512, 145), fill=(46, 39, 109))
    d.line((393, 0, 393, 199), fill="white")
    clips = [{"timeline": [7.467, 8.967]}, {"timeline": [9.967, 12.467]}]
    bands = ar.framing.audio_bands(im, 90, clips)
    assert [b[1] for b in bands] == [True, False]
    left, right, _ = ar.geometry(im, 90, 224, 269, 269, 393, bands[0])
    assert (left, right) == (342, 393)
    d.rectangle((390, 95, 391, 141), fill="black")
    with pytest.raises(gui.StudioError, match="gap"):
        ar.framing.audio_bands(im, 90, clips)


def layered():
    data = fixture()
    second = deepcopy(data["tracks"][1])
    second["clips"][0].update(clip_id="second")
    data["tracks"].append(second)
    return data


@pytest.mark.parametrize("action,frame", [("move", 0), ("end", 210), ("start", 120)])
def test_same_times_on_another_layer_do_not_block_a_single_audio_edit(action, frame):
    before = layered()
    after, limits = ar.plan(before, "second", action, 90, 240, frame, 30, 5)
    assert ar.row_of(before, "second") == 2 and before == layered()
    assert after["tracks"][:2] == before["tracks"][:2]
    assert ar.timeline.ranges(after["tracks"][2]["clips"], 30) == [limits]
    assert ar.verified(after, after, 30, row=2)
    wrong = deepcopy(after)
    wrong["tracks"][1]["clips"][0]["source_out"] -= .001
    assert not ar.verified(after, wrong, 30, row=2)


def test_split_on_lower_layer_checks_all_other_tracks_and_clip_ids():
    before = layered()
    expected, index = ar.split_plan(before, "second", 90, 240, 150, 30)
    assert expected["tracks"][:2] == before["tracks"][:2]
    saved = deepcopy(expected)
    right = saved["tracks"][2]["clips"][1]
    right["clip_id"] = "music"
    assert not ar.split_verified(expected, saved, index, 30, 2)
    right["clip_id"] = "new"
    assert ar.split_verified(expected, saved, index, 30, 2)
    saved["tracks"][1]["clips"][0]["audio"]["volume"] = 99
    assert not ar.split_verified(expected, saved, index, 30, 2)


def test_move_and_extend_short_sound_with_overlapping_fades():
    before = fixture()
    item = before["tracks"][1]["clips"][0]
    item.update(timeline=[0, 1.5], source_out=1.5)
    item["audio"].update(fade_in=2, fade_out=2)
    moved, limits = plan("move", 60, before, 0, 45)
    assert limits == (60, 105)
    longer, limits = plan("end", 150, moved, *limits)
    assert limits == (60, 150)
    assert longer["tracks"][1]["clips"][0]["audio"] == item["audio"]
    shorter, limits = plan("end", 90, moved, 60, 105)
    assert limits == (60, 90)
    assert shorter["tracks"][1]["clips"][0]["audio"] == item["audio"]


@pytest.mark.parametrize("fade_in,fade_out", [(2, 0), (0, 2), (2, 2)])
def test_split_retains_two_independent_sets_of_fades(fade_in, fade_out):
    before = fixture()
    before["tracks"][1]["clips"][0]["audio"].update(fade_in=fade_in, fade_out=fade_out)
    expected, index = ar.split_plan(before, "music", 90, 240, 120, 30)
    actual = deepcopy(expected)
    left, right = actual["tracks"][1]["clips"]
    right["clip_id"] = "new"
    assert ar.split_verified(expected, actual, index, 30)
    assert left["audio"] == right["audio"] == before["tracks"][1]["clips"][0]["audio"]
    right["audio"]["fade_out" if fade_out else "fade_in"] = 0
    assert left["audio"] != right["audio"]
    assert not ar.split_verified(expected, actual, index, 30)


def fade_doc(ids):
    nodes = []
    for cid in ids:
        nodes.extend([{"id": cid, "filters": [{"k": "FadeFilter", "v": "fade_"+cid}]},
                      {"id": "fade_"+cid, "__type__": "FadeFilter", "parent_id": cid,
                       "fade_in": 2000000, "fade_out": 2000000}])
    return {"data": {"nodes": nodes}}


@pytest.mark.parametrize("bad", ["shared", "missing", "parent", "time", "disabled"])
def test_split_must_verify_separate_fade_owners(bad):
    ids = ["music", "new"]
    doc = fade_doc(ids)
    audio = {"fade_in": 2, "fade_out": 2}
    assert ar.split_fades(doc, ids, audio)
    _, _, second, fade = doc["data"]["nodes"]
    if bad == "shared":
        second["filters"][0]["v"] = "fade_music"
    elif bad == "missing":
        second["filters"] = []
    elif bad == "parent":
        fade["parent_id"] = "music"
    elif bad == "time":
        fade["fade_in"] -= 1
    else:
        fade["disable"] = True
    assert not ar.split_fades(doc, ids, audio)


def test_preview_shows_overlap_for_each_segment_without_clicking(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    before = fixture()
    before["tracks"][1]["clips"][0]["audio"].update(fade_in=2, fade_out=2)
    monkeypatch.setattr(ar.draft, "load", lambda _: (None, fade_doc(["music"])))
    monkeypatch.setattr(ar.draft, "backup", Mock(side_effect=AssertionError))
    st = Mock()
    result = ar.split(st, SimpleNamespace(pid=1, fps=30), before, "music", 90, 240, 120, True)
    assert result["segment_fades"] == [
        {"duration_seconds": 1, "overlap_seconds": 1, "longer_than_clip": ["fade_in", "fade_out"]},
        {"duration_seconds": 4, "overlap_seconds": 0, "longer_than_clip": []}]
    st.click.assert_not_called()
