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
