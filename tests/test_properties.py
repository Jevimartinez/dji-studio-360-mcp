import pytest
from PIL import Image, ImageDraw

from dji360 import clip_menu, draft, gui, properties


def fixture():
    def clip(name, level):
        return {"clip_id": name, "type": "PanoramaVideo", "view_mode": "free view", "hsl": {"enabled": True, "colors": [level]},
                "image": {"chromatic_correction": bool(level), "deflicker": "high" if level else "off",
                          "stitching": "high_precision" if level else "optical_flow",
                          "spherical_correction": bool(level)},
                "wheels": {"enabled": True, "offset": level},
                "log_wheels": {"enabled": True, "offset": -level},
                "basic": {"enabled": True, **dict.fromkeys(draft.BASIC_FIELDS, level)},
                "beauty": {"enabled": True, **dict.fromkeys(draft.BEAUTY, level)}}
    return {"tracks": [{"clips": [clip("a", 9), clip("b", 0), clip("c", 1)]}]}


def test_property_subset_preserves_other_adjustments():
    old = fixture()
    result = properties.plan(old, "a", "b", ["light", "hsl", "body"])
    a, b, c = result["tracks"][0]["clips"]
    assert a == old["tracks"][0]["clips"][0] and c == old["tracks"][0]["clips"][2]
    assert b["hsl"] == a["hsl"] and b["wheels"] != a["wheels"]
    assert b["basic"]["exposure"] == 9 and b["basic"]["saturation"] == 0
    assert b["beauty"]["head"] == 9 and b["beauty"]["eyes"] == 0
    assert old == fixture()


def test_all_groups_cover_basic_and_beauty():
    after = properties.plan(fixture(), "a", "b", ["all"])
    a, b, _ = after["tracks"][0]["clips"]
    assert b == {**a, "clip_id": "b"}


@pytest.mark.parametrize("target,sections", [("a", ["color"]), ("stale", ["face"]), ("b", []),
                                              ("b", ["hsl", "hsl"]), ("b", ["invalid"])])
def test_bad_request_does_not_open_menus(target, sections):
    with pytest.raises(ValueError):
        properties.plan(fixture(), "a", target, sections)


def test_recognize_clip_menu_in_order():
    labels = ["Copiar propiedades", "Pegar propiedades", "Sustituir clip", "Eliminar clip",
              "Exportar clips seleccionados", "Mostrar en el Álbum multimedia", "Extraer el audio"]
    lines = [(text, (12, i*32, 121, i*32+12)) for i, text in enumerate(labels)]
    for i, name in enumerate(clip_menu.ROWS):
        assert clip_menu.menu_item(lines, name) == lines[i][1]
    reversed_labels = [(name, box) for name, (_, box) in zip(reversed(labels), lines)]
    for malformed in (lines[1:], reversed_labels, lines+lines[:1]):
        with pytest.raises(gui.StudioError):
            clip_menu.menu_item(malformed, "copy properties")


@pytest.mark.parametrize("name,fields", [
    ("chromatic", {"chromatic_correction": True, "deflicker": "high"}),
    ("stitching", {"stitching": "high_precision"}),
    ("spherical_correction", {"spherical_correction": True}),
])
def test_paste_one_image_group(name, fields):
    old = fixture()
    source, target, _ = old["tracks"][0]["clips"]
    source["image"]["composition_correction"] = True
    target["image"]["composition_correction"] = False
    result = properties.plan(old, "a", "b", [name])
    saved = result["tracks"][0]["clips"][1]
    assert saved == {**target, "image": {**target["image"], **fields}}
    assert properties.plan(result, "a", "b", [name]) == result
    del target["image"][next(iter(fields))]
    with pytest.raises(ValueError):
        properties.plan(old, "a", "b", [name])


def test_omitted_switches_preserve_target():
    old = fixture()
    target, source, _ = old["tracks"][0]["clips"]
    assert properties.image_rows(source["image"]) == [2]
    assert properties.plan(old, "b", "a", ["chromatic", "spherical_correction"]) == old
    source["image"]["deflicker"] = "default"
    assert properties.image_rows(source["image"]) == [1, 2]
    result = properties.plan(old, "b", "a", ["chromatic"])
    assert result["tracks"][0]["clips"][0]["image"] == {**target["image"], "deflicker": "default"}


def layout(dashboard, scroll=0, rows=(1, 2, 3)):
    items = []

    def box(x, y):
        items.append({"role": "CheckBox", "enabled": True, "checked": False, "box": (x-7, y-7, x+7, y+7)})

    for x, indent in [
        (48, [0]*len(rows)), (232, [0]*3+[20]*3),
        (416, [0]+[20]*3+[0]+[20]*7+[0]+[20]*3+[0]+[20]*2),
        (600, [0]), (784, [0]),
    ]:
        if x == 784 and not dashboard:
            break
        box(x, 84)
        for i, offset in enumerate(indent):
            box(x+offset, 118+i*28-(scroll if x == 416 else 0))
    box(36, 416)
    return items


@pytest.mark.parametrize("dashboard", [False, True])
@pytest.mark.parametrize("scroll", [0, 274])
@pytest.mark.parametrize("rows", [[1, 2, 3], [1, 2], [2, 3], [2]])
def test_hidden_properties_must_also_be_clear(dashboard, scroll, rows):
    raw = layout(dashboard, scroll, rows)
    items = properties.validate_layout(raw, (0, 0, 600, 460), 1, rows)
    assert items[5] is raw[len(rows)+2] and items[-1] is raw[-1]
    assert not properties.selected(items)
    for i in rows + [32] + ([34] if dashboard else []):
        items[i]["checked"] = True
        assert properties.selected(items) == {i}
        items[i]["checked"] = False


@pytest.mark.parametrize("change", ["disabled", "missing", "extra", "reordered", "scrolled", "footer"])
def test_refuse_unrecognized_dialog(change):
    items = layout(True)
    if change == "disabled":
        items[34]["enabled"] = False
    elif change == "missing":
        del items[13:15]
    elif change == "extra":
        items.append(items[1])
    elif change == "reordered":
        items[1], items[2] = items[2], items[1]
    elif change == "scrolled":
        items[0]["box"] = (-327, 77, -313, 91)
    elif change == "footer":
        items[-1]["box"] = items[33]["box"]
    with pytest.raises(gui.StudioError):
        properties.validate_layout(items, (0, 0, 600, 460), 1, [1, 2, 3])


def test_preview_only_reports_actual_field_changes(monkeypatch):
    old = fixture()
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(draft, "backup", lambda _: pytest.fail("preview must not back up or edit"))
    result = properties.paste(None, 1, "b", "a", ["stitching", "chromatic", "light"], preview=True)
    assert result["status"] == "preview"
    assert result["changes"]["image"] == {"stitching": {"before": "high_precision", "after": "optical_flow"}}
    assert result["changes"]["basic"]["exposure"] == {"before": 9, "after": 0}
    assert result["unavailable"] == ["chromatic"]
    assert old == fixture()
    skipped = properties.paste(None, 1, "b", "a", ["spherical_correction"])
    assert skipped["status"] == "unchanged" and skipped["unavailable"] == ["spherical_correction"]


def test_equal_checkbox_counts_do_not_imply_equal_layouts():
    a, b = layout(False), layout(True, rows=[2])
    assert len(a) == len(b) == 34
    for raw, wrong_rows in [(a, [2]), (b, [1, 2, 3])]:
        with pytest.raises(gui.StudioError):
            properties.validate_layout(raw, (0, 0, 600, 460), 1, wrong_rows)


@pytest.mark.parametrize("field", tuple(draft.BEAUTY))
def test_paste_individual_beauty_field(field):
    old = fixture()
    name = "beauty_"+field
    result = properties.plan(old, "a", "b", [name])
    expected = fixture()
    expected["tracks"][0]["clips"][1]["beauty"][field] = 9
    assert result == expected and old == fixture()
    parent, = [k for k in ("skin", "face", "makeup", "body") if field in properties.FIELDS[k]]
    assert properties.INDEX[name] in properties.LEAVES[parent]
    with pytest.raises(ValueError, match="either"):
        properties.plan(old, "a", "b", [name, parent])


def test_schema_and_controls_cover_the_same_properties():
    from typing import get_args

    assert set(get_args(properties.Section)) == set(properties.INDEX) == set(properties.LEAVES)
    names = [name for name in properties.INDEX if name.startswith("beauty_")]
    assert len(set(properties.INDEX[name] for name in names)) == len(draft.BEAUTY)


def test_paste_scroll_keeps_mouth_and_head_visible(monkeypatch):
    from types import SimpleNamespace
    from dji360 import studio_ui as ui

    old = fixture()
    names = ["beauty_mouth", "beauty_head"]
    expected = properties.plan(old, "a", "b", names)
    area = (0, 0, 600, 460)
    state = (None, None, 17, (1,), (), (area,))
    player = SimpleNamespace(state=state, scale=1, check=lambda: None)
    selected, clicks = set(), []
    scroll = 0
    saved = old

    def controls(_):
        items = layout(False, scroll)
        for i in selected:
            items[i]["checked"] = True
        return [(item, None) for item in items]

    def wheel(x, y, steps):
        nonlocal scroll
        assert steps == -1 and x == 436 and y == 230
        scroll = min(280, scroll+72)

    def send(hwnd, x, y, **kwargs):
        nonlocal saved
        assert hwnd == 17
        if (x, y) == (532, 416):
            assert selected == {21, 30}
            saved = expected
            return
        assert x == 436 and 108 <= y <= 352
        i, = [i for i, (box, _) in enumerate(controls(None)) if ui.center(box["box"]) == (x, y)]
        clicks.append((i, y))
        selected.add(i)

    st = SimpleNamespace(wheel=wheel, _send=send, overlay=lambda: None, dialogs=lambda: [])
    monkeypatch.setattr(ui, "controls", controls)
    monkeypatch.setattr(ui, "identity", lambda _: state)
    monkeypatch.setattr(properties.time, "sleep", lambda _: None)
    monkeypatch.setattr(properties.native, "_find", lambda *a, **k: None if a[2] == "flight mode" else (532, 416))
    monkeypatch.setattr(clip_menu, "invoke", lambda *a, **kw: player)
    monkeypatch.setattr(draft, "load", lambda _: (None, saved))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(draft, "backup", lambda _: "backup")
    assert properties.paste(st, 1, "a", "b", names)["status"] == "verified"
    assert clicks == [(21, 298), (30, 342)]


@pytest.mark.parametrize("field", draft.BASIC_FIELDS)
def test_individual_basic_paste_preserves_other_levels(field):
    name = "basic_"+field
    result = properties.plan(fixture(), "a", "b", [name])
    expected = fixture()
    expected["tracks"][0]["clips"][1]["basic"][field] = 9
    assert result == expected
    parent, = [k for k in properties.BASIC if field in properties.FIELDS[k]]
    assert properties.INDEX[name] in properties.LEAVES[parent]
    with pytest.raises(ValueError, match="parent"):
        properties.plan(fixture(), "a", "b", [parent, name])


def expanded_layout(groups, rows, dashboard, bottom):
    items = layout(dashboard, rows=rows)
    first = len(rows)+2
    xs = [232]*3
    for group, count in zip(("light", "color", "effect"), (7, 4, 2)):
        xs.append(252)
        if group in groups:
            xs.extend([272]*count)
    shift = max(0, 118+(len(xs)-1)*28-342) if bottom else 0
    adjust = []
    for i, x in enumerate(xs):
        y = 118+i*28-shift
        adjust.append({**items[first], "box": (x-7, y-7, x+7, y+7)})
    items[first:first+6] = adjust
    return items


@pytest.mark.parametrize("mask", range(8))
@pytest.mark.parametrize("bottom", [True, False])
@pytest.mark.parametrize("rows,dashboard", [([1, 2, 3], False), ([2], True)])
def test_basic_disclosures_preserve_semantic_indices(mask, bottom, rows, dashboard):
    expanded = [group for i, group in enumerate(properties.BASIC) if mask & (1 << i)]
    items = expanded_layout(expanded, rows, dashboard, bottom)
    boxes = properties.validate_layout(items, (0, 0, 600, 460), 1, rows)
    assert properties.ui.center(boxes[11]["box"]) == (416, 84)
    assert (34 in boxes) == dashboard
    assert not properties.selected(boxes)
    expected = set()
    for group in properties.BASIC:
        boxes[properties.INDEX[group]]["checked"] = True
        children = properties.LEAVES[group]
        if group in expanded:
            # Expanded groups are verified through their children, even with a partial parent mark.
            assert properties.selected(boxes) == expected
            boxes[children[-1]]["checked"] = True
            expected.add(children[-1])
        else:
            assert not set(children).intersection(boxes)
            expected.update(children)
        assert properties.selected(boxes) == expected


@pytest.mark.parametrize("change", ["extra", "missing", "misaligned", "bad_indent"])
def test_malformed_expanded_basic_group(change):
    rows = [1, 2, 3]
    items = expanded_layout(properties.BASIC, rows, True, False)
    if change == "extra":
        items.insert(11, items[11])
    elif change == "missing":
        del items[11]
    elif change == "misaligned":
        items[11]["box"] = items[10]["box"]
    else:
        items[11]["box"] = (245, 279, 259, 293)
    with pytest.raises(gui.StudioError):
        properties.validate_layout(items, (0, 0, 600, 460), 1, rows)


def test_disclosure_requires_unique_enabled_button_on_parent_row():
    from types import SimpleNamespace
    parent = {"box": (245, 195, 259, 209)}
    item = {"role": "Button", "enabled": True, "box": (283, 194, 299, 210)}
    button = SimpleNamespace(ClassName="UIIconButton_QMLTYPE")
    controls = [(item, button), ({**item, "box": (296, 222, 312, 238)}, button)]
    assert properties.disclosure(controls, parent, 1) == (291, 202)
    for invalid in [controls[1:], controls*2, [({**item, "enabled": False}, button)],
                    [(item, SimpleNamespace(ClassName="Unknown"))]]:
        with pytest.raises(gui.StudioError):
            properties.disclosure(invalid, parent, 1)


@pytest.mark.parametrize("dashboard, distance", [(True, 368), (False, 184)])
@pytest.mark.parametrize("expanded", [(), properties.BASIC])
def test_scroll_and_identify_final_rows(dashboard, distance, expanded):
    area = (0, 0, 600, 460)
    items = expanded_layout(expanded, [2], dashboard, True)
    boxes = properties.validate_layout(items, area, 1, [2])
    assert properties.scroll_distance(boxes) == distance
    boxes[10]["checked"] = True
    expected = properties.selected(boxes)
    for item in items[:-1]:
        a, b, c, d = item["box"]
        item["box"] = a-distance, b, c-distance, d
    moved = properties.validate_layout(items, area, 1, [2], shift=distance)
    assert properties.selected(moved) == expected
    x = 600-distance
    labels = [("Seleccionarperspectiva", (x+12, 112, x+145, 123))]
    if dashboard:
        labels += [("Panel de instrumentos", (428, y, 560, y+11)) for y in (78, 112)]
    properties.verify_labels(labels, moved, 1)
    for malformed in (labels[1:], labels+labels, [("Select Perspective", (x+12, 78, x+144, 90))]):
        with pytest.raises(gui.StudioError):
            properties.verify_labels(malformed, moved, 1)
    with pytest.raises(gui.StudioError):
        properties.validate_layout(items, area, 1, [2])
    im = Image.new("L", (600, 460), 48)
    with pytest.raises(gui.StudioError):
        properties.verify_scrollbar(im, area, 1, distance)
    ImageDraw.Draw(im).rectangle((28, 366, 368 if dashboard else 435, 371), 70)
    properties.verify_scrollbar(im, area, 1, distance)
    with pytest.raises(gui.StudioError):
        properties.verify_scrollbar(im, area, 1, 552-distance)


def test_wheels_preview_distinguishes_the_two_offsets_and_detects_a_log_only_change(monkeypatch):
    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    old["data"] = {"nodes": [{"id": k} for k in "ab"]}
    a["wheels"]["offset"] = {"b": .25}
    a["log_wheels"]["offset"] = {"b": -.14}
    for key in ("wheels", "log_wheels"):
        b[key]["offset"] = {"b": 0}
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(draft, "backup", lambda _: pytest.fail("preview must not edit"))
    result = properties.paste(None, 1, "a", "b", ["wheels"], preview=True)
    assert result["changes"] == {
        "wheels": {"offset": {"before": {"b": 0}, "after": {"b": .25}}},
        "log_wheels": {"offset": {"before": {"b": 0}, "after": {"b": -.14}}},
    }
    b["wheels"]["offset"]["b"] = .25
    result = properties.paste(None, 1, "a", "b", ["wheels"], preview=True)
    assert set(result["changes"]) == {"log_wheels"}
    b["log_wheels"]["offset"]["b"] = -.14
    assert properties.paste(None, 1, "a", "b", ["wheels"])["status"] == "unchanged"


def test_wheels_paste_checks_raw_channels_and_protects_the_destination_movement():
    from copy import deepcopy

    source, target = [{"clip_id": k} for k in ("a", "b")]
    nodes = [dict(id="motion", __type__="KeyFrameGroup", samples=[1, 2, 3])]
    for key in ("a", "b"):
        refs = []
        nodes.append(dict(id=key, __type__="PanoramaVideo", filters=refs))
        for kind, value in (("PrimaryWheelsFilter", .25), ("LogWheelsFilter", -.14)):
            ref = key+kind
            refs.append(dict(k=kind, v=ref))
            nodes.append(dict(id=ref, __type__=kind, parent_id=key, offset_b=value if key == "a" else 0))
    original = {"data": {"nodes": nodes}}
    saved = deepcopy(original)
    rows = saved["data"]["nodes"]
    rows[-2]["offset_b"] = .25
    assert not properties.wheels_verified(original, saved, source, target)
    rows[-1]["offset_b"] = -.14
    assert properties.wheels_verified(original, saved, source, target)
    rows[-1]["offset_b"] += 1e-9
    assert not properties.wheels_verified(original, saved, source, target)
    rows[-1]["offset_b"] = -.14
    rows[0]["samples"][1] = 4
    assert not properties.wheels_verified(original, saved, source, target)


@pytest.mark.parametrize("dashboard", [False, True])
@pytest.mark.parametrize("groups", [(), ("color",), properties.BASIC])
@pytest.mark.parametrize("bottom", [False, True])
def test_optional_filter_row_retains_every_other_index(groups, dashboard, bottom):
    rows = [1, 2, 3]
    area = (0, 0, 600, 460)
    items = expanded_layout(groups, rows, dashboard, False)
    first = len(rows)+2
    count = 7+sum(len(properties.LEAVES[group]) for group in groups)
    items.insert(first+2, dict(items[first+2], checked=True))
    shift = max(0, 118+(count-1)*28-342) if bottom else 0
    for i, item in enumerate(items[first:first+count]):
        x, y = properties.ui.center(item["box"])[0], 118+i*28-shift
        item["box"] = x-7, y-7, x+7, y+7
    boxes = properties.validate_layout(items, area, 1, rows, has_filter=True)
    assert properties.selected(boxes) == {properties.INDEX["filter"]}
    assert boxes[7] is items[first+3]
    assert (34 in boxes) == dashboard
    with pytest.raises(gui.StudioError):
        properties.validate_layout(items, area, 1, rows)


def test_paste_filter_preview_omits_inactive_sources_and_never_reuses_ids(monkeypatch):
    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(draft, "backup", lambda _: pytest.fail("unexpected edit"))

    def preview():
        return properties.paste(None, 1, "a", "b", ["filter"], preview=True)

    b["filter"] = dict(id="dest", resource="B", enabled=True, linked=True, strength=12)
    assert preview()["unavailable"] == ["filter"]
    a["filter"] = dict(id="src", resource="A", enabled=False, linked=True, strength=40)
    assert preview()["changes"] == {}
    assert properties.paste(None, 1, "a", "b", ["filter"])["status"] == "unchanged"
    a["filter"]["enabled"] = True
    assert preview()["changes"] == {"filter": {"before": b["filter"], "after": dict(a["filter"], id=None)}}
    b["filter"] = dict(a["filter"], id="other")
    assert properties.paste(None, 1, "a", "b", ["filter"])["status"] == "unchanged"
    for item in (a, b):
        item["filter"]["linked"] = False
        with pytest.raises(ValueError):
            preview()
        item["filter"]["linked"] = True


def test_resolve_filter_paste_verifies_asset_source_raw_factor_and_surrounding_data(monkeypatch):
    from copy import deepcopy

    nodes = [dict(id="root", __type__="Draft", assets=["style"]),
             dict(id="style", __type__="Asset", type=7, locator="A", ref_nodes=["src"]),
             dict(id="a", __type__="PanoramaVideo", filters=[dict(k="StyleFilter", v="src")]),
             dict(id="b", __type__="PanoramaVideo", filters=[]),
             dict(id="src", __type__="StyleFilter", parent_id="a", resource_asset="style", factor=.39)]
    original = {"data": {"nodes": nodes}}
    saved = deepcopy(original)
    rows = saved["data"]["nodes"]
    rows[1]["ref_nodes"].append("new")
    rows[3]["filters"].append(dict(k="StyleFilter", v="new"))
    rows.append(dict(rows[4], id="new", parent_id="b"))
    old = fixture()
    source = old["tracks"][0]["clips"][0]
    source["filter"] = dict(id="src", resource="A", strength=39, linked=True, enabled=True)
    expected = properties.plan(old, "a", "b", ["filter"])
    summary = deepcopy(expected)
    dest = summary["tracks"][0]["clips"][1]["filter"]
    dest["id"] = "new"
    monkeypatch.setattr(draft, "summarize", lambda _: summary)

    def verify():
        return properties.resolved_filter(original, saved, expected, 1, source, only_filter=True)

    assert verify() == summary and expected["tracks"][0]["clips"][1]["filter"]["id"] is None
    dest["id"] = "src"
    assert verify() is None
    dest["id"] = "new"
    rows[-1]["factor"] += 1e-8
    assert verify() is None
    rows[-1]["factor"] = .39
    rows[4]["factor"] = .4
    assert verify() is None


@pytest.mark.parametrize("header,child", [
    ("image", "stitching"), ("adjust", "basic_exposure"), ("basic", "color"),
    ("beauty", "beauty_mouth"), ("video", "perspective"), ("all", "dashboard"),
    ("all", "filter"), ("adjust", "basic"), ("beauty", "skin"),
])
def test_prevent_overlapping_header_and_child_clicks(header, child):
    with pytest.raises(ValueError, match="parent"):
        properties.plan(fixture(), "a", "b", [header, child])


@pytest.mark.parametrize("header,groups", [
    ("image", ["chromatic", "stitching", "spherical_correction"]),
    ("basic", ["light", "color", "effect"]),
    ("beauty", ["skin", "face", "makeup", "body"]),
    ("video", ["perspective"]),
    ("adjust", ["wheels", "hsl", "filter", "light", "color", "effect"]),
    ("all", ["image", "adjust", "beauty", "video", "dashboard"]),
])
def test_header_plan_matches_its_components_and_leaves_curves_alone(header, groups):
    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    a["filter"] = dict(id="src", resource="A", enabled=True, linked=True, strength=39)
    a["curves"], b["curves"] = {"g": [.5]}, {"g": [.75]}
    grouped = properties.plan(old, "a", "b", [header])
    assert grouped == properties.plan(old, "a", "b", groups)
    assert grouped["tracks"][0]["clips"][1]["curves"] == b["curves"]


def test_select_all_preview_reports_omitted_rows_and_hidden_columns(monkeypatch):
    old = fixture()
    old["data"] = {"nodes": [{"id": k} for k in "ab"]}
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    result = properties.paste(None, 1, "b", "a", ["all"], preview=True)
    assert result["unavailable"] == ["flight_mode", "chromatic", "spherical_correction", "filter", "dashboard"]
    assert result["included"] == ["stitching", "wheels", "hsl", "light", "color", "effect",
                                   "skin", "face", "makeup", "body", "perspective"]
    assert set(result["changes"]) == {"image", "wheels", "log_wheels", "hsl", "basic", "beauty"}
    assert old["tracks"] == fixture()["tracks"]


def test_hidden_grading_differences_are_reported_even_when_summaries_match(monkeypatch):
    from copy import deepcopy

    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    a.update({key: deepcopy(b[key]) for key in ("wheels", "hsl", "log_wheels")})
    refs = [dict(k="HslFilter", v="h"), dict(k="LogWheelsFilter", v="l")]
    curve = dict(k="CurveColorFilter", v="c")
    nodes = [dict(id="a", filters=refs), dict(id="b", filters=[curve]),
             dict(id="h", __type__="HslFilter", presets=[{"selection": {"h": {"range": .5}}}]),
             dict(id="l", __type__="LogWheelsFilter", offset_b=1e-8),
             dict(id="c", __type__="CurveColorFilter", knots_g=[[[0, 0], [.45, .2]]])]
    old["data"] = {"nodes": nodes}
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    result = properties.paste(None, 1, "a", "b", ["wheels", "hsl"], preview=True)
    assert result["changes"] == {} and result["additional_changes"] == ["wheels", "hsl"]
    grade, _ = properties.grading_plan(old, a, b, ["wheels", "hsl"])
    assert grade["curves"]["knots_g"] == nodes[-1]["knots_g"]
    assert grade["wheels"]["log_wheels"]["offset_b"] == 1e-8
    assert grade["hsl"]["presets"] == nodes[-3]["presets"]


@pytest.mark.parametrize("mismatch", [None, "unexpected_flight", "missing_flight"])
def test_conflicting_image_rows_or_partial_basic_selection_cancel_without_pasting(monkeypatch, mismatch):
    from types import SimpleNamespace
    from dji360 import studio_ui as ui

    old = fixture()
    area = (0, 0, 600, 460)
    state = (None, None, 17, (1,), (), (area,))
    player = SimpleNamespace(state=state, scale=1, check=lambda: None)
    boxes = layout(False)
    if mismatch == "missing_flight":
        # The same three positions now represent Flight, Stitching and Spherical.
        source = old["tracks"][0]["clips"][0]
        source["view_mode"] = "camera view"
        source["image"].update(chromatic_correction=False, deflicker="off", flight_mode="fpv")
    clicks = []

    def send(hwnd, x, y, **kwargs):
        clicks.append((x, y))
        if (x, y) == (232, 174):
            # Basic looks checked, but Studio missed the final child.
            for i in (7, 8, 9):
                boxes[i]["checked"] = True

    st = SimpleNamespace(_send=send)
    monkeypatch.setattr(ui, "controls", lambda _: [(item, None) for item in boxes])
    monkeypatch.setattr(ui, "identity", lambda _: state)
    monkeypatch.setattr(properties.time, "sleep", lambda _: None)
    labels = {"cancel still": (444, 416), "flight mode": (123, 118) if mismatch == "unexpected_flight" else None}
    monkeypatch.setattr(properties.native, "_find", lambda st, area, name, **kw: labels.get(name, (532, 416)))
    monkeypatch.setattr(clip_menu, "invoke", lambda *a, **kw: player)
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(draft, "backup", lambda _: "backup")
    message = "flight mode disagree" if mismatch else "Cannot confirm the basic"
    with pytest.raises(gui.StudioError, match=message):
        properties.paste(st, 1, "a", "b", ["basic"])
    assert clicks == ([(444, 416)] if mismatch else [(232, 174), (444, 416)])
    assert old["tracks"][0]["clips"][1:] == fixture()["tracks"][0]["clips"][1:]


@pytest.mark.parametrize("disabled,columns", [
    ({"wheels"}, [(48, [0, 0, 0]), (232, [0, 0, 20, 20, 20]), (416, None), (600, [0])]),
    ({"wheels", "hsl"}, [(48, [0, 0, 0]), (232, [0, 20, 20, 20]), (416, None), (600, [0])]),
    ({"wheels", "hsl", "basic"}, [(48, [0, 0, 0]), (232, None), (416, [0])]),
    ({"wheels", "hsl", "basic", "beauty"}, [(48, [0, 0, 0]), (258, [0])]),
])
def test_dynamic_osv_dialog_positions_and_omissions(disabled, columns):
    items = []
    width = 468 if len(columns) == 2 else 600

    def add(x, y):
        items.append({"enabled": True, "checked": True, "box": (x-7, y-7, x+7, y+7)})

    for x, offsets in columns:
        add(x, 84)
        if offsets is None:
            offsets = [0]+[20]*3+[0]+[20]*7+[0]+[20]*3+[0]+[20]*2
        for row, dx in enumerate(offsets):
            add(x+dx, 118+28*row)
    add(36, 416)
    area = (0, 0, width, 460)
    boxes = properties.validate_layout(items, area, 1, [1, 2, 3], disabled=disabled, dashboard=False)
    assert properties.scroll_distance(boxes) == max(0, len(columns)-3)*184
    assert (11 in boxes) == ("beauty" not in disabled)
    expected = {1, 2, 3, 32}
    for group in ("wheels", "hsl", "basic", "beauty"):
        if group not in disabled:
            expected.update(properties.LEAVES[group])
    assert properties.selected(boxes) == expected
    with pytest.raises(gui.StudioError):
        properties.validate_layout(items, area, 1, [1, 2, 3], dashboard=False)


def test_select_all_excludes_disabled_source_groups_and_individual_levels(monkeypatch):
    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    for key in ("basic", "wheels", "hsl", "beauty"):
        a[key]["enabled"] = False
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    preview = properties.paste(None, 1, "a", "b", ["all"], preview=True)
    assert preview["included"] == ["chromatic", "stitching", "spherical_correction", "perspective"]
    assert set(preview["changes"]) == {"image"}
    choices = ["basic_tint", "wheels", "hsl", "beauty_head"]
    result = properties.paste(None, 1, "a", "b", choices)
    assert result["status"] == "unchanged" and result["unavailable"] == choices


@pytest.mark.parametrize("names", [["adjust", "beauty"], ["basic_contrast", "beauty_smooth"], ["hsl"], ["wheels"]])
def test_paste_turns_on_only_receiving_groups(names):
    old = fixture()
    source, target, _ = old["tracks"][0]["clips"]
    for key in ("basic", "wheels", "log_wheels", "hsl", "beauty"):
        target[key]["enabled"] = False
    dest = properties.plan(old, "a", "b", names)["tracks"][0]["clips"][1]
    enabled = {k for k in ("basic", "wheels", "log_wheels", "hsl", "beauty") if dest[k]["enabled"]}
    if "adjust" in names:
        assert enabled == {"basic", "beauty", "wheels", "log_wheels", "hsl"}
    elif "basic_contrast" in names:
        assert enabled == {"basic", "beauty"}
        assert dest["basic"]["contrast"] == source["basic"]["contrast"]
        assert dest["basic"]["exposure"] == 0 and dest["beauty"]["head"] == 0
    elif "hsl" in names:
        assert enabled == {"hsl"}
    else:
        assert enabled == {"wheels", "log_wheels"}
    assert target["basic"]["enabled"] is False


def test_speed_and_video_columns_cannot_silently_select_speed():
    raw = layout(True)
    area = (0, 0, 600, 460)
    boxes = properties.validate_layout(raw, area, 1, [1, 2, 3], speed=True, dashboard=False)
    assert 34 not in boxes and properties.ui.center(boxes[32]["box"]) == (784, 118)
    boxes[50]["checked"] = True
    assert properties.selected(boxes) == {50}
    assert properties.scroll_distance(boxes) == 368
    for item in raw[:-1]:
        a, b, c, d = item["box"]
        item["box"] = (a-368, b, c-368, d)
    boxes = properties.validate_layout(raw, area, 1, [1, 2, 3], speed=True, dashboard=False, shift=368)
    lines = [("Velocidad", (244, 78, 314, 90)), ("Velocidad", (244, 112, 314, 124)),
             ("Seleccionar perspectiva", (428, 112, 554, 124))]
    properties.verify_labels(lines, boxes, 1)
    with pytest.raises(gui.StudioError):
        properties.verify_labels([("Panel de instrumentos", lines[0][1]), *lines[1:]], boxes, 1)
    with pytest.raises(gui.StudioError):
        properties.verify_labels([lines[0], lines[2]], boxes, 1)


@pytest.mark.parametrize("flat", ["a", "b", "ab"])
def test_mixed_preview_restricts_paste_to_shared_controls(monkeypatch, flat):
    old = fixture()
    old["data"] = {"nodes": [{"id": k} for k in "ab"]}
    a, b, _ = old["tracks"][0]["clips"]
    for clip in (a, b):
        if clip["clip_id"] in flat:
            clip["type"] = "VideoClip"
            del clip["view_mode"], clip["image"]
        else:
            clip["view_mode"] = "camera view"
            clip["dashboard"] = {"id": "private"}
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    preview = properties.paste(None, 1, "a", "b", ["all"], preview=True)
    assert set(preview["changes"]) == {"basic", "beauty", "wheels", "log_wheels", "hsl"}
    assert set(preview["unavailable"]) == {*properties.IMAGE, "perspective", "dashboard", "filter"}
    assert properties.plan(old, "a", "b", ["all"]) == properties.plan(old, "a", "b", ["adjust", "beauty"])
    result = properties.paste(None, 1, "a", "b", ["image", "video", "dashboard"])
    assert result["included"] == [] and result["status"] == "unchanged"


def test_two_flat_columns_match_native_adjust_and_beauty_positions():
    items = layout(False)[4:31]
    for i, item in enumerate(items):
        a, b, c, d = item["box"]
        dx = 184 if i < 7 else 158
        item["box"] = (a-dx, b, c-dx, d)
        item["checked"] = True
    items.append(layout(False)[-1])
    area = (0, 0, 468, 460)
    boxes = properties.validate_layout(items, area, 1, [], video=False, dashboard=False)
    assert properties.scroll_distance(boxes) == 0
    assert properties.selected(boxes) == set(properties.LEAVES["all"])-{1, 2, 3, 32, 34, 48, 50, 51}
    with pytest.raises(gui.StudioError):
        properties.validate_layout(items, area, 1, [], video=True, dashboard=False)


def test_extra_flight_mode_row_cannot_pass_as_chromatic_correction():
    raw = layout(False)
    raw.insert(4, {"enabled": True, "checked": False, "box": (41, 195, 55, 209)})
    area = (0, 0, 600, 460)
    with pytest.raises(gui.StudioError):
        properties.validate_layout(raw, area, 1, [1, 2, 3], dashboard=False)
    boxes = properties.validate_layout(raw, area, 1, [51, 1, 2, 3], dashboard=False)
    assert properties.ui.center(boxes[1]["box"]) == (48, 146)
    boxes[51]["checked"] = True
    assert properties.selected(boxes) == {51}
    assert gui.matches("flight mode", "Modo de vuelo")


def test_six_columns_keep_speed_perspective_and_dashboard_separate():
    items = layout(True)
    items[-1:-1] = [{"enabled": True, "checked": False, "box": (961, y-7, 975, y+7)}
                    for y in (84, 118)]
    area = (0, 0, 600, 460)
    boxes = properties.validate_layout(items, area, 1, [1, 2, 3], speed=True, dashboard=True)
    assert properties.scroll_distance(boxes) == 552
    im = Image.new("L", (600, 460), 48)
    ImageDraw.Draw(im).rectangle((28, 366, 303, 371), 70)
    properties.verify_scrollbar(im, area, 1, 552)
    for wrong in [184, 368, 736]:
        with pytest.raises(gui.StudioError):
            properties.verify_scrollbar(im, area, 1, wrong)
    for item in items[:-1]:
        a, b, c, d = item["box"]
        item["box"] = a-552, b, c-552, d
    moved = properties.validate_layout(items, area, 1, [1, 2, 3], speed=True, dashboard=True, shift=552)
    labels = [("Speed", (60, 78, 111, 90)), ("Speed", (60, 112, 111, 124)),
              ("Select perspective", (244, 112, 378, 124)), ("Dashboard", (428, 112, 560, 124))]
    properties.verify_labels(labels, moved, 1)
    moved[50]["checked"] = True
    assert properties.selected(moved) == {50}


@pytest.mark.parametrize("source,dest", [
    ("free view", "camera view"), ("direction lock", "camera view"),
    ("camera view", "free view"), ("camera view", "direction lock"),
])
def test_unavailable_flight_mode_does_not_open_menus(monkeypatch, source, dest):
    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    a["view_mode"], b["view_mode"] = source, dest
    a["image"]["flight_mode"], b["image"]["flight_mode"] = "fpv", "follow"
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    result = properties.paste(None, 1, "a", "b", ["flight_mode"])
    assert result["status"] == "unchanged" and result["unavailable"] == ["flight_mode"]
    assert properties.plan(old, "a", "b", ["image"])["tracks"][0]["clips"][1]["image"]["flight_mode"] == "follow"


@pytest.mark.parametrize("sections", [
    ["flight_mode", "perspective"], ["video", "flight_mode"], ["image", "video"], ["all"],
])
def test_pasting_camera_perspective_enables_flight_regardless_of_checkbox_order(monkeypatch, sections):
    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    a["view_mode"] = "camera view"
    a["image"]["flight_mode"], b["image"]["flight_mode"] = "fpv", "auto"
    monkeypatch.setattr(properties, "project_mode", lambda doc, clip, mode: clip.update(view_mode=mode))
    target = properties.plan(old, "a", "b", sections)["tracks"][0]["clips"][1]
    assert target["image"]["flight_mode"] == "fpv" and target["view_mode"] == "camera view"
    assert b["image"]["flight_mode"] == "auto" and b["view_mode"] == "free view"


@pytest.mark.parametrize("source,target", [("auto", "fpv"), ("follow", "auto"), ("fpv", "follow")])
def test_camera_flight_preview_only_changes_the_stored_mode(monkeypatch, source, target):
    old = fixture()
    a, b, _ = old["tracks"][0]["clips"]
    a["view_mode"] = b["view_mode"] = "camera view"
    a["image"]["flight_mode"], b["image"]["flight_mode"] = source, target
    assert properties.image_rows(a["image"], camera=True) == [51, 1, 2, 3]
    assert properties.image_rows(b["image"], camera=True) == [51, 2]
    monkeypatch.setattr(draft, "load", lambda _: (None, old))
    monkeypatch.setattr(draft, "summarize", lambda doc: doc)
    if source == "auto":
        with pytest.raises(ValueError, match="active flight mode"):
            properties.plan(old, "a", "b", ["flight_mode"])
        monkeypatch.setattr(properties.flight_mode, "read_source", lambda *args: "follow")
    result = properties.paste(None, 1, "a", "b", ["flight_mode"], preview=True)
    assert result["unavailable"] == []
    expected = "follow" if source == "auto" else source
    assert result["changes"] == {"image": {"flight_mode": {"before": target, "after": expected}}}
    if source == "auto":
        assert result["active_flight_mode"] == expected
    assert a["image"]["flight_mode"] == source
    assert b["image"]["flight_mode"] == target
    b["image"]["flight_mode"] = "unknown"
    with pytest.raises(ValueError, match="flight modes"):
        properties.plan(old, "a", "b", ["image"])
    with pytest.raises(ValueError, match="parent group"):
        properties.plan(old, "a", "b", ["image", "flight_mode"])
