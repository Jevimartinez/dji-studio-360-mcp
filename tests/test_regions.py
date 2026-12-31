from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, regions


def fixture(times):
    clip = {"clip_id": "shot", "timeline": [3, 18], "type": "PanoramaVideo", "source_in": 5,
            "source_out": 20, "view_mode": "camera view", "keyframes": [], "speed": 1}
    nodes = {}
    if times:
        clip["keyframe_groups"] = [{"id": "test", "source_in": 12, "source_out": 18, "type": 3,
                                    "keyframes": [{"t": t} for t in times]}]
        nodes["test"] = {"type": 3, "keyframes": [{"p": (5+t)*1000000, "v": [t]} for t in times]}
    return {"tracks": [{"id": "video", "type": 1, "clips": [clip]}]}, nodes


def test_select_camera_region_with_source_offset():
    before, _ = fixture([10, 11])
    assert regions.target(before, "shot", 30, 120, "add", None)[2] == "create"
    assert regions.target(before, "shot", 30, 390, "remove", "test")[2] == "remove"
    assert regions.target(before, "shot", 30, 405, "add", "test")[2] == "add"
    for frame, action, group in [(120, "remove", None), (120, "add", "test"),
                                 (390, "add", "test"), (405, "remove", "test"),
                                 (390, "remove", None), (390, "remove", "other")]:
        with pytest.raises((gui.StudioError, ValueError)):
            regions.target(before, "shot", 30, frame, action, group)


@pytest.mark.parametrize("change", [{"speed": 2}, {"view_mode": "free view"}, {"keyframes": [{}]},
                                    {"keyframe_groups": [{"id": "test", "type": 2}]}])
def test_other_camera_modes_and_tracking_are_rejected(change):
    before, _ = fixture([10])
    before["tracks"][0]["clips"][0].update(change)
    with pytest.raises(gui.StudioError):
        regions.target(before, "shot", 30, 390, "remove", "test")


def test_verify_full_precision_key_changes_and_restoration():
    blank, empty = fixture([])
    first, single = fixture([10])
    both, pair = fixture([10, 11])
    assert regions.verified(blank, first, 0, empty, single, None, "create", 390, 30)
    assert regions.verified(first, blank, 0, single, empty, "test", "remove", 390, 30)
    assert regions.verified(first, both, 0, single, pair, "test", "add", 420, 30)
    assert regions.verified(both, first, 0, pair, single, "test", "remove", 420, 30)
    assert not regions.verified(both, first, 0, pair, single, "test", "remove", 390, 30)
    changed = deepcopy(pair)
    changed["test"]["keyframes"][0]["v"] = [10.00001]
    assert not regions.verified(first, both, 0, single, changed, "test", "add", 420, 30)
    both["tracks"][0]["clips"][0]["speed"] = 2
    assert not regions.verified(first, both, 0, single, pair, "test", "add", 420, 30)


def test_native_diamond_variants():
    im = Image.new("L", (20, 20), 45)
    point = (10, 10)
    with pytest.raises(gui.StudioError):
        regions.icon(im, point)
    draw = ImageDraw.Draw(im)
    draw.polygon([(1, 10), (10, 1), (18, 10), (10, 18)], fill=238)
    draw.rectangle((7, 9, 12, 10), fill=95)
    assert regions.icon(im, point) == "remove"
    draw.rectangle((9, 7, 10, 12), fill=95)
    assert regions.icon(im, point) == "add"
    draw.rectangle((5, 9, 14, 10), fill=55)
    assert regions.icon(im, point) == "create"


def test_region_framing_keeps_neighbor_keys_and_summary_endpoints():
    from dji360 import framing

    before, _ = fixture([10, 11])
    clip = before["tracks"][0]["clips"][0]
    for key in clip["keyframe_groups"][0]["keyframes"]:
        key.update(yaw=70, ease=3)
    framing.sync_endpoints(clip, "test")
    view = framing.region_view(clip, "test", 300, 30)
    assert framing.key_at(view, 300, 30)["yaw"] == 70
    assert framing.neighbors(view, 405, 30) == (390, 420, False)
    after = deepcopy(before)
    group = after["tracks"][0]["clips"][0]["keyframe_groups"][0]
    key = group["keyframes"][0]
    key["yaw"] = 80
    assert framing.region_change(before, after, 0, "test", 300, 30, key)
    group["keyframes"][1]["yaw"] = 81
    assert not framing.region_change(before, after, 0, "test", 300, 30, key)
    for group_id, offset in [("test", 390), ("other", 300), ("test", 209)]:
        with pytest.raises(gui.StudioError):
            framing.region_view(clip, group_id, offset, 30)


def test_refuse_global_edits_from_a_region():
    from dji360 import framing

    with pytest.raises(ValueError):
        framing.change(None, 1, 120, "rocksteady", True, "region")
    with pytest.raises(ValueError):
        framing.animation(None, 1, 120, "apply_all", "region")


def test_camera_keys_preserve_music_and_neighboring_flat_shots():
    before, original = fixture([10])
    after, saved = fixture([10, 11])
    for project in (before, after):
        main = project["tracks"][0]
        main.update(id="main", type=1)
        main["clips"].insert(0, {"type": "VideoClip", "clip_id": "intro", "timeline": [0, 3]})
        project["tracks"].append({"id": "music", "type": 2, "clips": [
            {"type": "AudioClip", "clip_id": "song", "timeline": [3, 10], "audio": {"extracted": False}}]})
    assert regions.target(before, "shot", 30, 420, "add", "test")[0] == 1
    assert regions.verified(before, after, 1, original, saved, "test", "add", 420, 30)
    after["tracks"][1]["clips"][0]["timeline"] = [3, 9]
    assert not regions.verified(before, after, 1, original, saved, "test", "add", 420, 30)


def test_region_target_with_sound_and_titles_in_both_orders():
    summary, _ = fixture([10, 11])
    sound = dict(type="AudioClip", clip_id="wav", audio={"extracted": False})
    title = dict(type="TextClip", clip_id="caption")
    rows = summary["tracks"]
    rows.extend([dict(id="music", type=2, clips=[sound]), dict(id="text", type=3, clips=[title])])
    for _ in range(2):
        assert regions.target(summary, "shot", 30, 390, "remove", "test")[2] == "remove"
        assert regions.target(summary, "shot", 30, 120, "add", None)[2] == "create"
        rows[1], rows[2] = rows[2], rows[1]
    title["clip_id"] = "shot"
    with pytest.raises(gui.StudioError, match="unique"):
        regions.target(summary, "shot", 30, 390, "remove", "test")
