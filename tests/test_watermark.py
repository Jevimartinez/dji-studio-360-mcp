import pytest

from dji360 import draft, gui, watermark


def document():
    return {"data": {"nodes": [
        {"id": "p", "__type__": "Draft", "watermark": "w", "assets": ["a"]},
        {"id": "w", "__type__": "Watermark", "parent_id": "p", "resource_asset": "a",
         "translate_x": -.75, "translate_y": -.86, "scale_x": 1.1, "scale_y": 1.1, "content_mode": 3},
        {"id": "a", "__type__": "Asset", "type": 16, "scheme": 5,
         "locator": "avata_360_1", "ref_nodes": ["w"]},
    ]}}


@pytest.mark.parametrize("x,y,position", [
    (-.7, -.8, "top_left"), (.7, -.8, "top_right"), (None, -.8, "top"),
    (-.7, .8, "bottom_left"), (.7, .8, "bottom_right"), (None, .8, "bottom"),
    (0, 0, None), (1.5, .8, None),
])
def test_watermark_position(x, y, position):
    doc = document()
    mark = doc["data"]["nodes"][1]
    mark.update(translate_x=x, translate_y=y)
    if x is None:
        del mark["translate_x"]
    value = draft.watermark_summary(doc)
    assert value["linked"] and value["enabled"] and value["design"] == "avata_360_1"
    assert value["position"] == position
    mark["disable"] = True
    assert draft.watermark_summary(doc) == {**value, "enabled": False}


@pytest.mark.parametrize("node,field,value", [
    (0, "assets", []), (1, "parent_id", "clip"), (1, "resource_asset", "gone"),
    (1, "__type__", "EffectFilter"), (2, "type", 17), (2, "ref_nodes", []),
])
def test_project_watermark_needs_bidirectional_links(node, field, value):
    doc = document()
    doc["data"]["nodes"][node][field] = value
    assert not draft.watermark_summary(doc)["linked"]


def test_private_watermark_paths_are_not_exposed():
    doc = document()
    doc["data"]["nodes"][2]["locator"] = "D:/private/mark.png"
    assert draft.watermark_summary(doc)["design"] is None
    del doc["data"]["nodes"][0]["watermark"]
    assert draft.watermark_summary(doc) is None


def test_detached_watermark_asset_is_a_separate_history_entry():
    from copy import deepcopy
    from dji360 import timeline

    small = {"data": {"nodes": [{"id": "p", "__type__": "Draft", "assets": ["video"]}]}}
    large = deepcopy(small)
    large["data"]["nodes"][0]["assets"].append("a")
    asset = {"id": "a", "__type__": "Asset", "locator": "avata_360_1", "scheme": 5, "type": 16}
    large["data"]["nodes"].append(asset)
    result = timeline.asset_history(small, large)
    assert result == {"history_change": "watermark_asset", "design": "avata_360_1",
                      "asset_action": "restored", "track_changed": False}
    assert timeline.asset_history(large, small) == {**result, "asset_action": "removed"}
    assert timeline.movement_history(small, large) is None
    for field, value in [("ref_nodes", ["w"]), ("type", 15), ("scheme", 1), ("locator", "C:/user/asset")]:
        invalid = deepcopy(large)
        invalid["data"]["nodes"][1][field] = value
        assert timeline.asset_history(small, invalid) is None
    large["data"]["nodes"][0]["other"] = "changed"
    assert timeline.asset_history(small, large) is None


@pytest.mark.parametrize("position", watermark.POSITIONS)
def test_position_edits_change_only_placement(position):
    before = draft.watermark_summary(document())
    expected = watermark.target(before, "position", position)
    assert expected == {"enabled": True, "position": position, "design": "avata_360_1"}
    assert watermark.matches({**before, "position": position}, expected)
    for wrong in ({"linked": False}, {"enabled": False}, {"design": "dji"}):
        assert not watermark.matches({**before, **expected, **wrong}, expected)
    with pytest.raises(ValueError):
        watermark.target({**before, "enabled": False}, "position", position)


@pytest.mark.parametrize("action,position", [("position", None), ("position", "left"), ("enable", "top"),
                                               ("disable", "bottom_left"), ("status", "top"), ("delete", None)])
def test_bad_options_precede_ui(action, position):
    with pytest.raises(ValueError):
        watermark.validate(action, position)


def test_watermark_position_rows_are_unique_in_native_order():
    labels = ["Esquina inferior derecha", "Esquina superior derecha", "Esquina inferior izquierda",
              "Esquina superior izquierda", "Inferior", "Superior"]
    lines = [(label, (34, i*32+13, 144, i*32+25)) for i, label in enumerate(labels)]
    box = 0, 0, 186, 196
    assert watermark.position_rows(lines, box)["top_left"] == (89, 115)
    for invalid in [lines[:-1], lines[::-1], lines+[lines[-1]], [(labels[0], lines[1][1])]+lines[1:]]:
        with pytest.raises(gui.StudioError):
            watermark.position_rows(invalid, box)


@pytest.mark.parametrize("extra", [None, "volume", "track", "camera", "new_asset"])
def test_enable_preserves_mixed_tracks_and_full_precision_audio(extra):
    from copy import deepcopy

    old = {"data": {"nodes": [
        {"id": "p", "__type__": "Draft", "assets": ["file"], "tracks": ["video", "music"]},
        {"id": "file", "__type__": "Asset", "type": 1},
        {"id": "video", "__type__": "Track", "clips": ["mov", "osv"]},
        {"id": "music", "__type__": "Track", "clips": ["bed"]},
        {"id": "v", "__type__": "AudioBasicFilter", "volume": .123456789},
        {"id": "cam", "__type__": "PanoramaFilter", "base_mode": -1},
    ]}}
    saved = deepcopy(old)
    rows = saved["data"]["nodes"]
    rows[0].update(watermark="w", assets=["file", "a"])
    rows.extend(document()["data"]["nodes"][1:])
    if extra == "volume":
        rows[4]["volume"] += 1e-10
    if extra == "track":
        rows[3]["clips"] = []
    if extra == "camera":
        rows[5]["base_mode"] = 1
    if extra == "new_asset":
        rows.append({"id": "extra", "__type__": "Asset", "scheme": 5, "type": 16, "locator": "dji"})
        rows[0]["assets"].append("extra")
    original = deepcopy(saved)
    assert watermark.preserved(old, saved) == (extra is None)
    assert saved == original


def test_watermark_design_can_leave_an_unused_asset_but_cannot_claim_a_shared_resource():
    old, new = document(), document()
    rows = new["data"]["nodes"]
    rows[0]["assets"].append("b")
    rows[1]["resource_asset"] = "b"
    rows.append(dict(rows[2], id="b", locator="dji"))
    del rows[2]["ref_nodes"]
    assert watermark.preserved(old, new)
    rows[-1]["ref_nodes"] = ["w", "other"]
    with pytest.raises(gui.StudioError, match="ownership"):
        watermark.preserved(old, new)
    rows[-1]["ref_nodes"] = []
    with pytest.raises(gui.StudioError, match="links"):
        watermark.preserved(old, new)


@pytest.mark.parametrize("action,changes", [
    ("enable", {"disable": False}), ("disable", {"disable": True}),
    ("position", {"translate_x": .9, "translate_y": .8}),
])
def test_existing_watermark_switch_and_position_preserve_scale_and_design(action, changes):
    before, saved = document(), document()
    if action == "enable":
        before["data"]["nodes"][1]["disable"] = True
    mark, asset = saved["data"]["nodes"][1:]
    mark.update(changes)
    assert watermark.preserved(before, saved, action)
    mark["scale_x"] += .001
    assert not watermark.preserved(before, saved, action)
    mark["scale_x"] = 1.1
    asset["locator"] = "dji"
    assert not watermark.preserved(before, saved, action)
    del saved["data"]["nodes"][0]["watermark"]
    assert not watermark.preserved(before, saved, action)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_mixed_watermark_preview_rechecks_the_selected_shot_before_confirming(monkeypatch, index):
    from unittest.mock import Mock

    doc = document()
    clips = [{"type": kind, "clip_id": str(i)}
             for i, kind in enumerate(("VideoClip", "PanoramaVideo", "VideoClip"))]
    audio = {"type": "AudioClip", "clip_id": "bed", "audio": {"extracted": False}}
    old = {"tracks": [{"id": "picture", "type": 1, "clips": clips},
                      {"id": "music", "type": 2, "clips": [audio]}]}
    player = Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 165
    selected = Mock(return_value=([], [index]))
    backup = Mock()
    monkeypatch.setattr(watermark.image_controls, "Player", lambda *_: player)
    monkeypatch.setattr(watermark.framing, "video_selection", selected)
    monkeypatch.setattr(watermark.ui, "inspector", Mock())
    monkeypatch.setattr(watermark.curves, "tab", Mock())
    monkeypatch.setattr(watermark.image_controls, "scroll_image", Mock())
    monkeypatch.setattr(watermark, "panel", lambda _: ((0, 0), True, "top_left"))
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(draft, "summarize", lambda _: old)
    monkeypatch.setattr(draft, "backup", backup)
    st = Mock()
    result = watermark.change(st, 1, str(index), "position", "bottom", False)
    assert result["status"] == "preview" and result["scope"] == "project"
    assert result["target"]["position"] == "bottom" and doc == document()
    selected.side_effect = [([], [index]), ([], [(index+1) % 3])]
    with pytest.raises(gui.StudioError):
        watermark.change(st, 1, str(index), "position", "bottom", True)
    backup.assert_not_called()
    assert not st.mock_calls
