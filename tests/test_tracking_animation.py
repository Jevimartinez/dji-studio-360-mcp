from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import gui, tracking_animation as animation


def fixture():
    groups = [{"id": name, "type": 2, "source_in": a, "source_out": b, "samples": 4}
              for name, a, b in [("early", 16, 19), ("late", 20, 24)]]
    clip = {"clip_id": "osv", "type": "PanoramaVideo", "view_mode": "free view", "speed": 1,
            "timeline": [3, 11], "source_in": 16, "keyframe_groups": groups,
            "keyframes": [{"t": 3.333, "ease": 3}, {"t": 3.667, "ease": 3}]}
    summary = {"tracks": [{"type": 1, "id": "film", "clips": [clip]}]}
    nodes = [{"id": "osv", "__type__": "PanoramaVideo", "freedom_kfs_id": "view"},
             {"id": "view", "__type__": "PanoramaViewKeyframes", "keyframes": [
                 {"p": t, "e": 3, "v": [0., .23456789, 0., 60., 1.]} for t in (19333333, 19666667)]}]
    for group in groups:
        start = group["source_in"]
        nodes.append({"id": group["id"], "type": 2, "__type__": "PanoramaKeyframeGroup",
                      "keyframes": [{"p": (start+i)*1000000, "e": 3, "v": [0., i, 0., 60., 1.]}
                                    for i in range(4)]})
    return {"data": {"nodes": nodes}}, summary


def plan(doc, before, frame=195, command="linear"):
    index, result, expected = animation.plan(doc, before, 8, "osv", frame, 30, command)
    assert index == 0
    return result, expected


@pytest.mark.parametrize("frame,start,stop,owner,manual,recorded", [
    (185, 179, 190, "early", 0, 4), (195, 190, 200, None, 1, 0), (205, 200, 210, None, 1, 0)])
def test_resolve_left_curve_owner_in_each_interval(frame, start, stop, owner, manual, recorded):
    doc, before = fixture()
    original = deepcopy(doc)
    result, expected = plan(doc, before, frame)
    assert result["gap"] == [180, 210]
    assert (result["from_frame"], result["to_frame"], result["outgoing_group"]) == (start, stop, owner)
    assert (result["manual_keys"], result["recorded_samples"]) == (manual, recorded)
    assert doc == original
    target = original["data"]["nodes"][2 if owner else 1]["keyframes"]
    for k in target if owner else [target[int(start == 200)]]:
        k["e"] = 1
    assert expected == original


@pytest.mark.parametrize("frame,command,goal", [(195, "previous", 190), (190, "next", 200), (200, "previous", 190)])
def test_navigation_is_limited_to_manual_keys_in_the_gap(frame, command, goal):
    result, expected = plan(*fixture(), frame, command)
    assert result[command] == goal and expected is None


@pytest.mark.parametrize("frame,command", [(190, "previous"), (200, "next"), (185, "previous"), (205, "next"),
                                            (200, "smooth"), (190, "apply_all"), (195, "bad")])
def test_reject_invalid_interval_or_navigation(frame, command):
    with pytest.raises(ValueError):
        plan(*fixture(), frame, command)


@pytest.mark.parametrize("frame", [90, 179, 210, 329])
def test_reject_active_tracking_frames(frame):
    with pytest.raises(gui.StudioError):
        plan(*fixture(), frame)


def test_apply_all_includes_inactive_samples_and_the_last_key():
    doc, before = fixture()
    doc["data"]["nodes"][1]["keyframes"][0]["e"] = 1
    info, expected = plan(doc, before, command="apply_all")
    assert info["scope"] == "all_clips" and info["clip_ids"] == ["osv"]
    assert info["manual_keys"] == 2 and info["recorded_samples"] == 8
    for node in expected["data"]["nodes"][1:]:
        assert all(k["e"] == 1 for k in node["keyframes"])
    assert doc["data"]["nodes"][-1]["keyframes"][0]["e"] == 3


def test_preview_is_invalidated_by_an_inactive_sample_or_new_command():
    doc, before = fixture()
    token = plan(doc, before)[0]["expected_revision"]
    assert plan(doc, before, command="none")[0]["expected_revision"] != token
    doc["data"]["nodes"][2]["keyframes"][-1]["v"][1] += .000001
    assert plan(doc, before)[0]["expected_revision"] != token


def test_full_precision_verification_allows_only_an_omitted_zero_code(monkeypatch):
    doc, before = fixture()
    monkeypatch.setattr(animation.draft, "summarize", lambda _: before)
    _, expected = plan(doc, before, command="none")
    saved = deepcopy(expected)
    del saved["data"]["nodes"][1]["keyframes"][0]["e"]
    assert animation.matches(expected, saved)
    saved["data"]["nodes"][-1]["keyframes"][1]["v"][0] += .000001
    assert not animation.matches(expected, saved)


def test_no_click_on_preview_stale_or_missing_confirmation(monkeypatch):
    doc, before = fixture()
    st, player = Mock(), Mock(scale=1, fps=30)
    player.running.return_value = False
    player.frame.return_value = 195
    monkeypatch.setattr(animation, "Player", lambda *_: player)
    monkeypatch.setattr(animation.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(animation.draft, "summarize", lambda _: before)
    monkeypatch.setattr(animation.framing, "video_selection", lambda *_: ([], [0]))
    monkeypatch.setattr(animation.ui, "inspector", Mock())
    monkeypatch.setattr(animation.draft, "backup", Mock())
    args = st, 8, "osv", 195, "linear"
    preview = animation.change(*args)
    assert preview["status"] == "preview"
    doc["data"]["nodes"][2]["keyframes"][-1]["e"] = 7
    for token in [None, "bad", preview["expected_revision"]]:
        with pytest.raises(ValueError, match="expected_revision"):
            animation.change(*args, expected_revision=token, confirm=True)
    animation.ui.inspector.assert_not_called()
    animation.draft.backup.assert_not_called()
    st._send.assert_not_called()


@pytest.mark.parametrize("command", ["previous", "next"])
@pytest.mark.parametrize("color,enabled", [("white", True), ("#f22443", True), ("#444444", False)])
def test_arrow_checks_both_direction_and_enabled_state(command, color, enabled):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (40, 40), "#202020")
    draw = ImageDraw.Draw(image)
    x = 20 if command == "previous" else 19
    sign = -1 if command == "previous" else 1
    draw.line((x-sign, 16, x+2*sign, 19, x+2*sign, 20, x-sign, 23), fill=color)
    assert animation.arrow_ready(image, (20, 20), command) is enabled
    opposite = "previous" if command == "next" else "next"
    assert not animation.arrow_ready(image, (20, 20), opposite)


def test_apply_all_includes_other_free_view_shots_and_rejects_flat_media():
    doc, before = fixture()
    doc["data"]["nodes"][1]["keyframes"][0]["e"] = 37
    doc["data"]["nodes"].extend([
        {"id": "second", "__type__": "PanoramaVideo", "freedom_kfs_id": "extra"},
        {"id": "extra", "__type__": "PanoramaViewKeyframes", "keyframes": [{"p": 0, "e": 3}]}])
    clips = before["tracks"][0]["clips"]
    clips.append(dict(clips[0], timeline=[11, 14], clip_id="second", keyframe_groups=[], keyframes=[{"t": 0}]))
    info, changed = plan(doc, before, command="apply_all")
    assert info["manual_keys"] == 3 and info["clip_ids"] == ["osv", "second"]
    assert changed["data"]["nodes"][-1]["keyframes"] == [{"p": 0, "e": 37}]
    clips[1] = {"clip_id": "flat", "type": "VideoClip", "timeline": [11, 14]}
    with pytest.raises(gui.StudioError):
        plan(doc, before, command="apply_all")


def test_no_manual_keys_between_paths_still_has_two_interval_boundaries():
    doc, before = fixture()
    before["tracks"][0]["clips"][0]["keyframes"] = []
    doc["data"]["nodes"][1].pop("keyframes")
    result, _ = plan(doc, before)
    assert result["outgoing_group"] == "early"
    assert (result["from_frame"], result["to_frame"]) == (179, 210)
    with pytest.raises(ValueError):
        plan(doc, before, command="next")


def test_group_with_mixed_outgoing_eases_requires_inspection():
    doc, before = fixture()
    doc["data"]["nodes"][2]["keyframes"][-1]["e"] = 1
    with pytest.raises(gui.StudioError):
        plan(doc, before, 185)


@pytest.mark.parametrize("index,code", [(0, 0), (1, 3), (2, 8), (3, 7), (4, 37), (5, 9), (6, 1)])
def test_apply_all_checks_the_selected_grid_tile(index, code):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (380, 660), "#202020")
    x, y = 50+28+67*(index % 4), 35+500+67*(index//4)
    ImageDraw.Draw(image).line((x-8, y+5, x+8, y-5), fill="#f22443", width=2)
    assert animation.highlighted(image, (50, 35), code)
    assert not animation.highlighted(image, (50, 35), 3 if code != 3 else 37)
    assert not animation.highlighted(image, (50, 35), 99)
