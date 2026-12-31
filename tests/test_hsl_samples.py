"""Exercise Studio HSL sample targeting, native ranges and saved-node invariants."""
from copy import deepcopy
from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import eyedropper, gui, hsl_samples as hs


def sample(key="one"):
    return {"id": key, "rgba": 0x805020ff, "hsl": [0., 0., 0.], "init_hsl": [.125, .375, .25],
            "selection": {axis: {"center": center, "range": width, "softness": width/2}
                          for axis, center, width in zip("hsl", [.125, .375, .25], [1/18, .3, .4])}}


def effect():
    return {"id": "fx", "__type__": "HslFilter", "parent_id": "video", "layer": -1,
            "customs": [sample(), sample("two")], "presets": [{"preset": 4, "hsl": [0, .1, 0]}]}


@pytest.mark.parametrize("action,key,axis,field,value,x,y", [
    ("pick", None, None, None, None, 1.01, .5),
    ("pick", None, None, None, None, True, 0),
    ("pick", None, None, None, None, .5, float("nan")),
    ("pick", "one", None, None, None, .2, .5),
    ("status", "one", None, None, None, None, None),
    ("delete", "missing", None, None, None, None, None),
    ("select", "one", None, None, None, .2, .2),
    ("reset", "one", None, None, 0, None, None),
    ("set", "one", "hue", "center", 10, None, None),
    ("set", "one", "hue", None, -100.5, None, None),
    ("set", "one", "hue", None, True, None, None),
    ("range", "one", "hue", "center", 12.35, None, None),
    ("range", "one", "saturation", "range", 101, None, None),
    ("range", "one", "lightness", "center", .2, None, None),
    ("range", "one", "lightness", "other", 32, None, None),
    ("range", "one", "lightness", "softness", float("inf"), None, None),
])
def test_bad_arguments(action, key, axis, field, value, x, y):
    with pytest.raises(ValueError):
        hs.plan(action, effect()["customs"], key, axis, field, value, x, y)


def test_pick_bounds_and_full_capacity():
    rows = [{"id": str(i)} for i in range(7)]
    with pytest.raises(ValueError):
        hs.plan("pick", rows, None, None, None, None, .1, 0)
    with pytest.raises(gui.StudioError):
        hs.plan("delete", rows[:2]*2, "1", None, None, None, None, None)
    assert hs.plan("range", rows, "6", "hue", "range", 3.2, None, None) == 6
    frame = (100, 30, 200, 160)
    assert eyedropper.point(frame, (50, 20, 220, 160), 1, 0) == (199, 30)
    with pytest.raises(gui.StudioError):
        eyedropper.point(frame, (101, 30, 200, 160), .1, .2)


@pytest.mark.parametrize("action", ["pick", "set", "range", "reset", "delete"])
def test_verify_preserves_other_sample_and_standard_presets(action):
    old = effect()
    old["customs"][1]["hsl"][1] = -.17
    new = deepcopy(old)
    args = ()
    if action == "pick":
        new["customs"].append(sample("three"))
    elif action == "set":
        args = ("saturation", None, -25)
        new["customs"][1]["hsl"][1] = -.25
    elif action == "range":
        args = ("hue", "center", 12.5)
        new["customs"][1]["selection"]["h"]["center"] = .875
    elif action == "reset":
        new["customs"][1] = sample("two")
    else:
        new["customs"].pop()
    assert hs.verified(old, new, action, 1, *args)
    for array in ("customs", "presets"):
        changed = deepcopy(new)
        changed[array][0]["hsl"][1] += .000001
        assert not hs.verified(old, changed, action, 1, *args)
    if action != "delete":
        new["customs"][-1]["selection"]["l"]["range"] += .001
        assert not hs.verified(old, new, action, 1, *args)


def test_pick_requires_new_identity_and_default_adjustments():
    first = effect()
    del first["presets"]
    first["customs"].pop()
    assert hs.verified({}, first, "pick")
    assert hs.verified(first, {k: v for k, v in first.items() if k != "customs"}, "delete", 0)
    second = deepcopy(first)
    second["customs"].append(sample())
    assert not hs.verified(first, second, "pick")
    first["customs"][0]["hsl"][0] = .2
    assert not hs.verified({}, first, "pick")


def test_swatch_requires_visible_color_and_unique_outline():
    image = Image.new("RGB", (410, 644), (32, 32, 32))
    samples = [{"rgb": [128, 80, 32]}, {"rgb": [31, 69, 92]}]
    for i, row in enumerate(samples):
        image.putpixel((12+33*i, 269), tuple(row["rgb"]))
    for point in ((45, 257), (33, 269)):
        image.putpixel(point, (238,)*3)
    assert hs.swatches(image, 0, samples) == 1
    with pytest.raises(gui.StudioError):
        hs.swatches(image, 0, list(reversed(samples)))
    image.putpixel((12, 190), (238,)*3)
    with pytest.raises(gui.StudioError):
        hs.swatches(image, 0, samples)


@pytest.mark.parametrize("case", ["changed", "moved", "unexpected", "good"])
def test_menu_rechecks_saved_project_and_both_labels(monkeypatch, case):
    st, player = Mock(), Mock(pid=1)
    player.running.return_value = False
    player.frame.return_value = 10
    st.dialogs.return_value = [Mock(ClassName="QQuickPopupItem")]
    st.overlay.return_value = None
    st.rel.return_value = (200, 269, 360, 349)
    st.ocr.return_value = [("Reset selection", (210, 285, 290, 295)),
                           ("Other" if case == "unexpected" else "Eliminar selección",
                            (210, 322, 310, 332 if case != "moved" else 347))]
    monkeypatch.setattr(hs.time, "sleep", Mock())
    monkeypatch.setattr(hs.draft, "load", lambda pid: (None, {"ok": case != "changed"}))
    if case == "good":
        hs.menu(st, player, {"ok": True}, 200, "delete", 10)
        st.click.assert_called_once_with(245, 327)
    else:
        with pytest.raises(gui.StudioError):
            hs.menu(st, player, {"ok": True}, 200, "delete", 10)
        st.click.assert_not_called()


def test_neutral_pick_has_a_fixed_hue_range():
    item = sample()
    item.update(hue_invalid=True, init_hsl=[0., .000545, .25], rgba=0xdad9d9ff)
    item["selection"].update(h={"range": .5}, s={"center": .000545, "range": .01, "softness": .005})
    assert hs.initial(item)
    row = hs.draft.hsl_sample(item)
    assert row["hue_available"] is False
    assert row["selection"]["hue"] == {"center": 25, "range": 50, "softness": 0}
    assert hs.plan("range", [row], "one", "saturation", "center", 30, None, None) == 0
    with pytest.raises(ValueError):
        hs.plan("range", [row], "one", "hue", "center", 30, None, None)
    item["selection"]["s"]["range"] = .3
    assert not hs.initial(item)


@pytest.mark.parametrize("active", [True, False])
def test_picker_and_preview_require_visual_state(active):
    image = Image.new("RGB", (410, 644), (32, 32, 32))
    white, red = (255,)*3, (239, 34, 73)
    image.paste(red if active else white, (9, 266, 16, 274))
    image.putpixel((239, 575), red if active else white)
    if active:
        image.putpixel((249, 575), white)
    assert eyedropper.dropper(image, (12, 269)) is active
    assert hs.mask(image, 0) is active
    with pytest.raises(gui.StudioError):
        hs.mask(image, 40)
    with pytest.raises(gui.StudioError):
        eyedropper.dropper(image, (44, 269))


def test_targeting_a_preset_after_a_custom_pick(monkeypatch):
    image = Image.new("RGB", (410, 644), (32,)*3)
    image.putpixel((12, 269), (33, 72, 81))
    for point in ((12, 257), (0, 269)):
        image.putpixel(point, (238,)*3)
    next_image = image.copy()
    next_image.putpixel((45, 190), (238,)*3)
    st = Mock(hwnd=4)
    st.shot.side_effect = [image, next_image]
    monkeypatch.setattr(hs.hsl.time, "sleep", Mock())
    monkeypatch.setattr(hs.gui, "_user32", Mock(GetDoubleClickTime=Mock(return_value=500)))
    hs.hsl.swatch(st, Mock(scale=1), {"box": (0, 128, 54, 156)}, "orange",
                  [{"rgb": [33, 72, 81]}])
    st._send.assert_called_once_with(4, 45, 202, hover=.03)


def test_light_gray_is_not_a_selection_border():
    image = Image.new("RGB", (410, 644), (32,)*3)
    samples = [{"rgb": [128, 80, 32]}, {"rgb": [218, 217, 217]}]
    for i, sample in enumerate(samples):
        image.paste(tuple(sample["rgb"]), (33*i, 257, 33*i+25, 282))
    for point in ((12, 257), (0, 269)):
        image.putpixel(point, (238,)*3)
    assert hs.swatches(image, 0, samples) == 0


@pytest.mark.parametrize("role", ["shared", "foreign", "missing", "duplicate"])
def test_verify_hsl_ownership(role):
    item = effect()
    link = {"k": "HslFilter", "v": "fx"}
    rows = [item, {"id": "video", "filters": [link]}]
    doc = {"data": {"nodes": rows}}
    assert hs.node(doc, "video") == item
    if role == "shared":
        rows.append({"id": "other", "filters": [link]})
    elif role == "foreign":
        item["parent_id"] = "elsewhere"
    elif role == "missing":
        rows.pop(0)
    else:
        rows[1]["filters"].append(link)
    with pytest.raises(gui.StudioError):
        hs.node(doc, "video")


@pytest.mark.parametrize("color", hs.draft.HSL_COLORS)
def test_preset_ranges_preserve_original_grade_and_customs(color):
    first = hs.default_preset(color)
    first["hsl"][1] = -.19
    before = {"presets": [first], "customs": [sample()]}
    after = deepcopy(before)
    after["presets"][0]["selection"]["h"]["range"] = .104000002
    after["metadata_id"] = "metadata"
    assert hs.preset_verified(before, after, "range", color, "hue", "range", 10.4)
    restored = dict(before, metadata_id="metadata")
    assert hs.preset_verified(after, restored, "reset_range", color, None, None, None)
    for part in ("presets", "customs"):
        wrong = deepcopy(restored)
        wrong[part][0]["hsl"][1] = .11
        assert not hs.preset_verified(after, wrong, "reset_range", color, None, None, None)
    assert hs.plan("range", [], None, "hue", "range", 10.4, None, None, color) is None
    with pytest.raises(ValueError):
        hs.plan("range", [sample()], "one", "hue", "range", 10.4, None, None, color)
    with pytest.raises(ValueError):
        hs.plan("delete", [], None, None, None, None, None, None, color)


def test_preset_first_edit_checks_every_default_and_materialized_link():
    applied = hs.default_preset("blue")
    applied["selection"]["h"]["range"] = .095
    new = {"__type__": "HslFilter", "id": "fx", "parent_id": "clip",
           "metadata_id": "meta", "presets": [applied]}
    assert hs.preset_verified({}, new, "range", "blue", "hue", "range", 9.5)
    applied["selection"]["s"]["center"] = .49
    assert not hs.preset_verified({}, new, "range", "blue", "hue", "range", 9.5)


def test_analytics_filter_only_ignores_target_color_and_valid_rows():
    item = effect()
    item["metadata_id"] = "m"
    entry = "pc.hsl.analytics.preset_ranges.blue"
    doc = {"data": {"nodes": [item, {"id": "video", "__type__": "VideoClip",
           "filters": [{"k": "HslFilter", "v": "fx"}]},
           {"id": "m", "parent_id": "fx", "__type__": "Metadata",
            "entries": {entry: "-1 34.2 -1 -1 -1 -1 -1 -1 -1 "}}]}}
    assert "m" not in hs.ic.protected_nodes(doc, ["video"], "hsl_range_blue")
    assert "m" in hs.ic.protected_nodes(doc, ["video"], "hsl_range_red")
    meta = doc["data"]["nodes"][-1]
    meta["entries"]["other"] = "preserved"
    assert hs.ic.protected_nodes(doc, ["video"], "hsl_range_blue")["m"]["entries"] == {"other": "preserved"}
    meta["entries"][entry] = "12"
    with pytest.raises(gui.StudioError):
        hs.ic.protected_nodes(doc, ["video"], "hsl_range_blue")


def test_custom_range_reset_leaves_adjustment_intact():
    goal = effect()
    goal["customs"][0]["hsl"][2] = .33
    old = deepcopy(goal)
    old["customs"][0]["selection"]["h"]["center"] = .5
    assert hs.verified(old, goal, "reset_range", 0)
    goal["customs"][0]["hsl"][2] = 0
    assert not hs.verified(old, goal, "reset_range", 0)
