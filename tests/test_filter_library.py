import pytest

from dji360 import filter_library as library, gui


def test_filter_categories_have_unique_codes_and_a_hidden_slot():
    assert tuple(library.ROWS) == library.CATEGORIES
    codes = [k for row in library.ROWS.values() for k in row if k != "-"]
    assert len(set(codes)) == len(codes) == 131
    assert library.ROWS["retro"][2] == "-"
    assert not library.ROWS["lut"]


@pytest.mark.parametrize("category,preset", [("retro", "-"), ("retro", "W03"), ("bad", None),
                                             ("lut", "A01"), ("aerial", "S01")])
def test_bad_request_stops_before_reading_studio(category, preset):
    with pytest.raises(ValueError):
        library.browse(None, 1, category, preset)


@pytest.mark.parametrize("code,text", [("Vista Pro", "VistaPro"), ("S05", "sos"), ("A01", "AOI"),
                                       ("BW01", "BWOI"), ("U03", "IJ03"), ("AUT01", "AUTOI")])
def test_filter_code_normalizes_only_ambiguous_suffixes(code, text):
    assert library.match(code, text)
    assert not library.match(code, "unknown")
    assert not library.match("A02", text)
    assert not library.match("-", "...")


def test_scrolled_grid_checks_row_offsets():
    class View:
        def ocr(self, box, zoom, image):
            if box[0] == 138:
                return [("A02", (141, 168, 161, 181)), ("A05", (141, 280, 161, 292))]
            return []

    assert library.scroll_origin(View(), None, "aerial", 822) == -143

    class Broken:
        def ocr(self, box, zoom, image):
            return [("A02", (141, 168, 161, 181)), ("A05", (141, 311, 161, 325))]

    with pytest.raises(gui.StudioError):
        library.scroll_origin(Broken(), None, "aerial", 822)


@pytest.mark.parametrize("top,delta", [(-130, 2), (81, 2), (82, 0), (718, 0), (719, -2)])
def test_scroll_in_both_directions_when_studio_remembers_offset(top, delta):
    assert library.scroll_step(top, 822) == delta


def project(resource=None):
    clip = {"clip_id": "c", "type": "PanoramaVideo", "timeline": [0, 8]}
    if resource:
        clip["filter"] = {"id": "style", "resource": resource, "strength": 80, "enabled": True, "linked": True}
    return {"tracks": [{"clips": [clip]}], "markers": []}


def test_filter_replacement_requires_exact_enabled_link():
    assert library.target(project(), "c", None) == (0, None)
    with pytest.raises(ValueError):
        library.target(project(), "c", "style")
    current = project("FT_test")
    assert library.target(current, "c", "style")[0] == 0
    for wrong in ("", None, "wrong"):
        with pytest.raises(ValueError):
            library.target(current, "c", wrong)
    for field in ("linked", "enabled"):
        current = project("FT_test")
        current["tracks"][0]["clips"][0]["filter"][field] = False
        with pytest.raises(ValueError):
            library.target(current, "c", "style")


def test_filter_readback_checks_new_asset_and_unrelated_edits():
    assets = {"FT_A", "FT_B"}
    new = project("FT_A")
    assert library.verified(project(), new, 0, assets)
    assert library.verified(project("FT_B"), new, 0, assets)
    assert not library.verified(project("FT_A"), new, 0, assets)
    assert not library.verified(project(), new, 0, {"FT_B"})
    assert not library.verified(project(), project(), 0, assets)
    new["markers"].append("other")
    assert not library.verified(project(), new, 0, assets)


@pytest.mark.parametrize("key,value", [("id", ""), ("enabled", False), ("linked", False),
                                       ("strength", -1), ("strength", 101)])
def test_filter_rejects_bad_links_and_strength(key, value):
    after = project("FT_A")
    after["tracks"][0]["clips"][0]["filter"][key] = value
    assert not library.verified(project(), after, 0, {"FT_A"})


def test_filter_requires_permission_before_download(monkeypatch):
    item = {"preset": "A02", "center": [181, 387], "badge": "download"}
    monkeypatch.setattr(library, "browse", lambda *args: ({"visible": [item]}, None))
    monkeypatch.setattr(library, "cache", lambda: {"FT_A"})
    player = type("Player", (), {"pid": 42})()
    with pytest.raises(ValueError, match="permission"):
        library.locate(None, player, {}, "aerial", "A02", False)
    item["badge"] = "unknown"
    with pytest.raises(gui.StudioError):
        library.locate(None, player, {}, "aerial", "A02", True)


def test_filter_cache_requires_a_real_config_and_safe_resource_name(tmp_path, monkeypatch):
    monkeypatch.setattr(library.draft, "DJI_ROOT", tmp_path)
    assert not library.cache()
    for name in ("FT_test", "FT_wrong!", "random"):
        root = tmp_path / "filter" / name
        root.mkdir(parents=True)
        (root / "config.json").write_text("{}")
    assert library.cache() == {"FT_test"}
