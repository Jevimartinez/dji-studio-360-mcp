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


def locked_fixture():
    doc, before = fixture()
    before["tracks"][0]["clips"][0]["view_mode"] = "direction lock"
    shot, keys, *groups = doc["data"]["nodes"]
    shot.update(view_type=1, dir_lock_kfs_id="locked", dir_lock_view_id="pose")
    locked = dict(deepcopy(keys), id="locked", parent_id="osv", view_type=1,
                  group_refs=[{"g": g["id"]} for g in groups])
    for g in groups:
        g["parent_id"] = "locked"
    doc["data"]["nodes"].extend([locked, {"id": "pose", "__type__": "PanoramaViewData",
                                         "view_type": 1, "parent_id": "osv"}])
    return doc, before


@pytest.mark.parametrize("frame,command", [(185, "linear"), (195, "linear"), (195, "apply_all")])
def test_direction_lock_preserves_free_view_and_updates_only_expected_eases(frame, command):
    doc, before = locked_fixture()
    doc["data"]["nodes"][-2]["keyframes"][0]["e"] = 8
    original = deepcopy(doc)
    result, expected = plan(doc, before, frame, command)
    assert doc == original
    assert result["current_ease"] == (3 if frame == 185 else 8)
    if command == "apply_all":
        for node in original["data"]["nodes"][2:5]:
            for key in node["keyframes"]:
                key["e"] = 8
    elif frame == 185:
        for key in original["data"]["nodes"][2]["keyframes"]:
            key["e"] = 1
    else:
        original["data"]["nodes"][-2]["keyframes"][0]["e"] = 1
    assert expected == original


def test_reject_foreign_groups_and_mixed_apply_all():
    doc, before = locked_fixture()
    clips = before["tracks"][0]["clips"]
    clips.append(dict(clips[0], timeline=[11, 12], clip_id="second", view_mode="free view"))
    with pytest.raises(gui.StudioError, match="shared perspective"):
        plan(doc, before, command="apply_all")
    doc["data"]["nodes"][2]["parent_id"] = "view"
    with pytest.raises(gui.StudioError, match="tracking group"):
        plan(doc, before, frame=185)


def test_animation_preserves_inactive_view_data(monkeypatch):
    doc, before = locked_fixture()
    monkeypatch.setattr(animation.draft, "summarize", lambda _: before)
    _, expected = plan(doc, before)
    saved = deepcopy(expected)
    saved["data"]["nodes"][-1]["view_offset"] = [1, 2, 3, 0, 0]
    assert not animation.matches(expected, saved)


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


def test_apply_all_waits_for_studio_notification_before_scrolling_back(monkeypatch):
    from contextlib import contextmanager

    doc, before = locked_fixture()
    doc["data"]["nodes"][-2]["keyframes"][0]["e"] = 1
    info, saved = plan(doc, before, command="apply_all")
    st, player = Mock(), Mock(scale=1, fps=30)
    player.running.return_value = False
    player.frame.return_value = 195
    st.shot.return_value.size = (1706, 960)
    st.ocr.return_value = [("Apply to all", (1619, 446, 1684, 459))]
    st.overlay.side_effect = [True, True, False]
    st.dialogs.return_value = []

    @contextmanager
    def reveal(*args):
        yield lambda: ((1430, -10), 6)
        assert st.overlay.call_count == 3

    monkeypatch.setattr(animation.animation_grid, "reveal", reveal)
    monkeypatch.setattr(animation.tracking_key, "key_button", lambda *_: (1631, 279))
    monkeypatch.setattr(animation, "Player", lambda *_: player)
    monkeypatch.setattr(animation.draft, "load", lambda _: (None, saved if st._send.called else doc))
    monkeypatch.setattr(animation.draft, "summarize", lambda _: before)
    monkeypatch.setattr(animation.framing, "video_selection", lambda *_: ([], [0]))
    monkeypatch.setattr(animation.ui, "inspector", Mock())
    monkeypatch.setattr(animation.draft, "backup", Mock())
    monkeypatch.setattr(animation.time, "sleep", Mock())
    result = animation.change(st, 8, "osv", 195, "apply_all", info["expected_revision"], True)
    assert result["status"] == "verified"
    st._send.assert_called_once_with(st.hwnd, 1652, 452, hover=.06)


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
    assert animation.framing.EASING_BY_INDEX[index] == code
    assert animation.animation_grid.highlighted(image, (50, 35), 1, index)
    assert not animation.animation_grid.highlighted(image, (50, 35), 1, (index+1) % 7)


@pytest.mark.parametrize("command", ["linear", "apply_all"])
def test_layered_animation_binds_title_format_and_raw_audio_gain(monkeypatch, command):
    doc, before = fixture()
    before["tracks"].extend([
        dict(id="text", type=3, clips=[dict(clip_id="caption", type="TextClip")]),
        dict(id="sound", type=2, clips=[dict(clip_id="music", type="AudioClip", audio=dict(extracted=False))]),
    ])
    doc["data"]["nodes"].extend([
        dict(id="text", __type__="Track"), dict(id="sound", __type__="Track"),
        dict(id="caption", __type__="TextClip", parent_id="text"),
        dict(id="music", __type__="AudioClip", parent_id="sound"),
        dict(id="font", __type__="TextBasicFilter", parent_id="caption", opacity=1.),
        dict(id="gain", __type__="AudioBasicFilter", parent_id="music", gain=.7),
    ])
    monkeypatch.setattr(animation.draft, "summarize", lambda _: before)
    info, expected = plan(doc, before, command=command)
    assert info["scope"] == ("all_clips" if command == "apply_all" else "manual_key")
    assert animation.matches(expected, deepcopy(expected))
    for index, field in [(-2, "opacity"), (-1, "gain")]:
        changed = deepcopy(doc)
        changed["data"]["nodes"][index][field] -= .00001
        assert plan(changed, before, command=command)[0]["expected_revision"] != info["expected_revision"]
        assert not animation.matches(doc, changed)
