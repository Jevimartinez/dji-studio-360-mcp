import pytest

from dji360 import clip_menu, draft, gui, properties


def fixture():
    def clip(name, level):
        return {"clip_id": name, "type": "PanoramaVideo", "hsl": {"enabled": True, "colors": [level]},
                "image": {"chromatic_correction": bool(level), "deflicker": "high" if level else "off",
                          "stitching": "high_precision" if level else "optical_flow",
                          "spherical_correction": bool(level)},
                "wheels": {"enabled": True, "offset": level},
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
    after = properties.plan(fixture(), "a", "b", list(properties.INDEX))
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
        items.append({"enabled": True, "checked": False, "box": (x-7, y-7, x+7, y+7)})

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
