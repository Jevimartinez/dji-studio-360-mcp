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
