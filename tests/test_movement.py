import json
from copy import deepcopy

import pytest

from dji360 import gui, movement as mv


def test_catalog_uses_installed_order_and_ids(tmp_path, monkeypatch):
    folder = tmp_path / "camera_movement"
    folder.mkdir()
    path = folder / "davinci_resource_zh_en.json"
    monkeypatch.setattr(mv.draft, "DJI_ROOT", tmp_path)
    with pytest.raises(gui.StudioError):
        mv.catalog("classic")
    data = {"resources": []}
    for cat, identifiers in zip(mv.CATEGORIES, mv.ORDER):
        prefix = "WACamera_360_" if cat == "flight" else "Camera_360_"
        items = [{"name": "Test", "slug": prefix+n,
                  "meta": json.dumps({"length": 120000, "recordData": [
                      {"in": 0}, {"in": 119999}, {"in": 120000, "isMirrorTailHide": 1}]})}
                 for n in identifiers.split()]
        data["resources"].append({"name": cat.title(), "resources": items})
    path.write_text(json.dumps(data))
    assert len({a["preset"] for c in mv.CATEGORIES for a in mv.catalog(c)}) == 50
    assert mv.catalog("classic")[0] == {"name": "Test", "preset": "Camera_360_05", "seconds": 4, "samples": 2, "key_times": [0, 4]}
    data["resources"][1]["resources"].reverse()
    path.write_text(json.dumps(data))
    with pytest.raises(gui.StudioError):
        mv.catalog("classic")


@pytest.mark.parametrize("title,observed", [("Push In", "PushIn"), ("Wide Push-In", "WidePush-ln"),
                                            ("Asteroid Morph 2", "Aster...rph2"),
                                            ("360° Asteroid Unfold", "3600...nfold")])
def test_native_captions(title, observed):
    assert mv.caption(title, observed)
    assert not mv.caption(title, "CWOrbit")
    assert not mv.caption(title, "...")


def before():
    shot = {"clip_id": "id", "type": "PanoramaVideo", "view_mode": "free view", "speed": 1,
            "timeline": [0, 7], "source_in": 16, "keyframes": [], "static_view": {"yaw": 40}}
    return {"tracks": [{"clips": [shot]}], "markers": []}


ITEM = {"preset": "Camera_360_05", "seconds": 4, "samples": 2, "key_times": [0, 4]}


@pytest.mark.parametrize("extra", [{"transition_out": {"id": "fx"}}, {"keyframe_groups": [{"id": "g"}]},
                                  {"keyframes": [{"t": 1}]}, {"view_mode": "camera view"},
                                  {"speed": .5}, {"timeline": [0, 3]}])
def test_incompatible_shots(extra):
    old = before()
    old["tracks"][0]["clips"][0].update(extra)
    with pytest.raises((gui.StudioError, ValueError)):
        mv.target(old, "id", ITEM, 30)


@pytest.mark.parametrize("key", [True, False])
def test_confirm_exact_motion_and_preserve_manual_key(key):
    old = before()
    if key:
        clip = old["tracks"][0]["clips"][0]
        clip["keyframes"].append({"t": 0, "yaw": 42})
        clip.pop("static_view")
    assert mv.target(old, "id", ITEM, 30) == 0
    new = deepcopy(old)
    after = new["tracks"][0]["clips"][0]
    after.pop("static_view", None)
    start = 16 + (1/30 if key else 0)
    group = {"id": "g", "type": 1, "movement": {"preset": "Camera_360_05"}, "samples": 2,
             "source_in": start, "source_out": start+4, "first": {"fov": 80}, "last": {"fov": 40}}
    group["keyframes"] = [{"t": start - 16}, {"t": start - 12}]
    after["keyframe_groups"] = [group]
    assert mv.confirmed(old, new, 0, ITEM, 30)
    for attr, value in (("type", 2), ("samples", 3), ("keyframes", [{"t": 0}, {"t": 3}]), ("source_out", 21), ("movement", {"preset": "other"})):
        after["keyframe_groups"] = [dict(group, **{attr: value})]
        assert not mv.confirmed(old, new, 0, ITEM, 30)
    after["keyframe_groups"] = [group]
    new["markers"].append("unexpected")
    assert not mv.confirmed(old, new, 0, ITEM, 30)


def test_preview_rejects_another_category_before_touching_player(monkeypatch):
    monkeypatch.setattr(mv, "catalog", lambda category: [ITEM])
    with pytest.raises(ValueError):
        mv.preview(None, 1, "classic", "Camera_360_01")


@pytest.mark.parametrize("stale", ["tile", "frame", "sample", None])
def test_preview_rechecks_movement_without_a_timeline_drag(monkeypatch, stale):
    from unittest.mock import Mock
    from dji360 import playback

    item = dict(ITEM, name="Push In")
    st = Mock()
    st.rel.return_value = (146, 840, 156, 1100)
    player = Mock(scale=1)
    player.indicator.IsEnabled = True
    player.running.return_value = False
    player.frame.side_effect = [50, 51 if stale == "frame" else 50]
    monkeypatch.setattr(mv, "Player", lambda st, pid: player)
    monkeypatch.setattr(mv.draft, "load", lambda pid: (None, before()))
    monkeypatch.setattr(mv.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(mv, "catalog", lambda category: [item])
    monkeypatch.setattr(mv, "show", Mock())
    monkeypatch.setattr(mv, "guard", Mock())
    monkeypatch.setattr(mv, "tile", Mock(side_effect=[(181, 168), (273 if stale == "tile" else 181, 168)]))
    monkeypatch.setattr(playback, "ruler_position", Mock())
    monkeypatch.setattr(mv.effects, "selected_sample", lambda *args: stale == "sample")
    sample = Mock(return_value=(13, "image"))
    monkeypatch.setattr(mv.effects, "play_sample", sample)
    if stale:
        with pytest.raises(gui.StudioError):
            mv.preview(st, 1, "classic", ITEM["preset"])
        sample.assert_not_called()
    else:
        report, image = mv.preview(st, 1, "classic", ITEM["preset"])
        sample.assert_called_once()
        assert report["timeline_frame"] == 50 and report["sample_frame"] == 13 and image == "image"
        assert report["preset"] == ITEM["preset"] and report["seconds"] == 4
    st._send.assert_not_called()


def test_heading_retries_the_same_image_without_relaxing_alignment():
    from unittest.mock import Mock

    st, image = Mock(), object()
    st.ocr.side_effect = [[("Flight", (145, 460, 181, 472))], [("Flight", (143, 460, 179, 472))]]
    assert mv.heading(st, "flight", image) == 466
    assert [c.args[1] for c in st.ocr.call_args_list] == [3, 2]
    assert all(c.kwargs["image"] is image for c in st.ocr.call_args_list)
    st.ocr.side_effect = [[("Flight", (141, 460, 181, 472))]*2]
    with pytest.raises(gui.StudioError):
        mv.heading(st, "flight", image)


def test_add_badge_requires_cross_and_red_background():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (100, 100), "#406590")
    draw = ImageDraw.Draw(image)
    draw.ellipse((50, 50, 69, 69), fill="#f22443")
    draw.line((55, 60, 64, 60), fill="white")
    assert not mv.plus_badge(image, 60, 60)
    draw.line((60, 55, 60, 64), fill="white")
    for dy in range(-3, 4):
        assert mv.plus_badge(image, 60, 60+dy)
    assert not mv.plus_badge(image, 1, 1)
    assert not mv.plus_badge(Image.new("RGB", (100, 100), "white"), 60, 60)


def test_playhead_must_fit_the_full_template_on_the_requested_shot():
    doc = before()
    clip = doc["tracks"][0]["clips"][0]
    clip["timeline"] = [5, 12]
    for frame in (149, 241, 365, True, 160.5):
        with pytest.raises((gui.StudioError, ValueError)):
            mv.target(doc, "id", ITEM, 30, frame)
    assert mv.target(doc, "id", ITEM, 30, 240) == 0
    assert mv.start_offset(clip, 30, 195) == 1.5
    new = deepcopy(doc)
    shot = new["tracks"][0]["clips"][0]
    shot.pop("static_view")
    group = {"type": 1, "movement": {"preset": ITEM["preset"]}, "samples": 2,
             "source_in": 17.5, "source_out": 21.5, "first": {"yaw": 40}, "last": {"yaw": 0},
             "keyframes": [{"t": 1.5}, {"t": 5.5}]}
    shot["keyframe_groups"] = [group]
    assert mv.confirmed(doc, new, 0, ITEM, 30, 195)
    assert not mv.confirmed(doc, new, 0, ITEM, 30, 194)
    assert not mv.confirmed(doc, new, 0, ITEM, 30)
    group["keyframes"][1]["t"] = 4
    assert not mv.confirmed(doc, new, 0, ITEM, 30, 195)


@pytest.mark.parametrize("case", ["badge", "border", "position", "summary", "tile", "frame", "ok"])
def test_add_uses_only_the_verified_sample_and_saved_handle(monkeypatch, case):
    from unittest.mock import Mock, call
    from dji360 import playback

    st, player = Mock(), Mock(pid=1, state="editor")
    st.overlay.return_value = None
    st.rel.return_value = "handle"
    player.frame.return_value = 46 if case == "frame" else 45
    player.indicator.IsEnabled = True
    monkeypatch.setattr(mv, "guard", Mock())
    monkeypatch.setattr(mv.ui, "editor", Mock(return_value="editor"))
    monkeypatch.setattr(mv.draft, "load", lambda _: (None, {"new": 1} if case == "summary" else {}))
    monkeypatch.setattr(mv.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(mv, "tile", Mock(side_effect=[(181, 168), (273 if case == "tile" else 181, 168)]))
    monkeypatch.setattr(mv, "plus_badge", lambda *args: case != "badge")
    monkeypatch.setattr(mv.effects, "selected_sample", Mock(side_effect=[False, case != "border"]))
    monkeypatch.setattr(playback, "ruler_position", Mock())
    monkeypatch.setattr(playback, "return_to_timeline", Mock())
    monkeypatch.setattr(mv.effects, "restore_frame", Mock())

    def wait(*args):
        player.indicator.IsEnabled = False
        if case == "position":
            st.rel.return_value = "moved"
        return 168

    monkeypatch.setattr(mv.effects, "wait_sample", wait)

    def press():
        mv.add_at_player(st, player, {}, "classic", {"name": "Push In"}, 0, (181, 168), 45)

    clicks = [] if case == "frame" else [call(st.hwnd, 181, 168, hover=.15)]
    if case == "ok":
        press()
        clicks.append(call(st.hwnd, 207, 194, hover=.15))
    else:
        with pytest.raises(gui.StudioError):
            press()
    assert st._send.call_args_list == clicks
    if case in ("badge", "border", "tile"):
        mv.effects.restore_frame.assert_called_once_with(st, 1, "editor", {}, 45, "handle")
    else:
        mv.effects.restore_frame.assert_not_called()


def test_add_rejects_preview_browse_and_a_key_at_the_same_frame():
    from dji360 import server

    for extra in ({}, {"preset": ITEM["preset"], "preview": True},
                  {"category": "favorites", "preset": ITEM["preset"], "clip_id": "id"}):
        with pytest.raises(server.ToolError, match="Use expected_frame"):
            server.dji_camera_movement(1, expected_frame=0, **extra)
    doc = before()
    doc["tracks"][0]["clips"][0]["keyframes"].append({"t": 0})
    with pytest.raises(ValueError, match="first-frame key"):
        mv.target(doc, "id", ITEM, 30, 0)
    assert mv.target(doc, "id", ITEM, 30, 15) == 0
