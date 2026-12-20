import pytest

from dji360 import clip_menu, draft, gui, properties


def fixture():
    def clip(name, level):
        return {"clip_id": name, "type": "PanoramaVideo", "hsl": {"enabled": True, "colors": [level]},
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
