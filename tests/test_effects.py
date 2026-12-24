import json

import pytest
from PIL import Image, ImageDraw

from dji360 import effects, gui


def sample():
    return [{"name": "First", "preset": "FT_First"}, {"name": "Second", "preset": "FT_Second"},
            {"name": "Third", "preset": "FT_Third"}]


def test_catalog_does_not_expose_download_urls(tmp_path, monkeypatch):
    folder = tmp_path / "effect"
    folder.mkdir()
    path = folder / "cloud_resource.json"
    monkeypatch.setattr(effects.draft, "DJI_ROOT", tmp_path)
    rows = [{"type": "effect", "slug": row["preset"], "name": row["name"],
             "resource_url": "https://example.invalid"} for row in sample()]
    data = {"resources": [{"name": "Básico", "resources": rows}]}
    path.write_text(json.dumps(data))
    assert effects.catalog("basic") == sample()
    with pytest.raises(gui.StudioError):
        effects.catalog("light")
    rows[0]["slug"] = "file:///unexpected"
    path.write_text(json.dumps(data))
    with pytest.raises(gui.StudioError):
        effects.catalog("basic")


def test_grid_requires_aligned_labels_and_fully_visible_tiles():
    first = ("First", (141, 215, 187, 225))
    second = ("Second", (233, 215, 301, 225))
    assert effects.visible(sample(), [[first], [second], []], 630) == {
        "FT_First": (141, 128), "FT_Second": (233, 128)}
    assert not effects.visible(sample(), [[first], [], []], 630)
    assert not effects.visible(sample(), [[first], [second], []], 220)
    assert not effects.visible(sample(), [[first], [("Second", (233, 327, 302, 336))], []], 630)
    assert not effects.visible(sample(), [[second], [first], []], 630)


def test_caption_recognizes_only_expected_ends():
    assert effects.caption("Rolling Film 01", "Roll...lm01")
    assert not effects.caption("Rolling Film 02", "Roll...lm01")
    assert not effects.caption("Movie 01", "...")


def test_badges_distinguish_arrows_and_bright_backgrounds():
    im = Image.new("RGB", (16, 16))
    assert effects.icon_status(im, 8, 8) == "no_badge"
    draw = ImageDraw.Draw(im)
    draw.rectangle((7, 1, 8, 9), fill="white")
    draw.rectangle((4, 11, 11, 12), fill="white")
    assert effects.icon_status(im, 8, 8) == "download"
    draw.rectangle((0, 0, 15, 15), fill="white")
    assert effects.icon_status(im, 8, 8) == "unknown"


def test_missing_caption_is_only_inferred_from_two_confirmed_neighbors():
    matched = {"FT_First": (141, 128), "FT_Third": (325, 128)}
    assert effects.fill_rows(sample(), matched)["FT_Second"] == (233, 128)
    assert "FT_Second" not in matched
    matched["FT_First"] = (141, 240)
    assert effects.fill_rows(sample(), matched) == matched
    assert effects.caption("Blur 01", "Biur01")


def test_linked_effect_filter_survives_toggle():
    from dji360 import draft

    nodes = [
        {"id": "root", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "type": 1, "clips": [{"id": "clip", "e": 5000000}]},
        {"id": "clip", "__type__": "VideoClip", "filters": [{"k": "EffectFilter", "v": "fx"}]},
        {"id": "fx", "__type__": "EffectFilter", "parent_id": "clip", "resource_asset": "resource"},
        {"id": "resource", "__type__": "Asset", "type": 6, "locator": "FT_Snow1", "ref_nodes": ["fx"]},
    ]

    def read():
        return draft.summarize({"data": {"nodes": nodes}})["tracks"][0]["clips"][0]["effect"]

    assert read() == {"id": "fx", "preset": "FT_Snow1", "enabled": True, "linked": True}
    nodes[3]["effect_params"] = {"blur": .37}
    assert read()["parameters"] == {"blur": .37}
    for params in ({"blur": True}, {"name": "untrusted"}, {"blur": float("inf")}, ["x"], {"bad key": .4}):
        nodes[3]["effect_params"] = params
        assert "parameters" not in read()
    nodes[3]["disable"] = True
    assert not read()["enabled"] and read()["linked"]
    nodes[4]["ref_nodes"] = []
    assert not read()["linked"]


def clip_state(active=True):
    clip = {"clip_id": "clip", "type": "PanoramaVideo", "timeline": [0, 8]}
    if active:
        clip["effect"] = {"id": "fx", "preset": "FT_Snow1", "linked": True, "enabled": True}
    return {"tracks": [{"clips": [clip]}], "markers": []}


@pytest.mark.parametrize("action,identifier,category,preset,download", [
    ("disable", None, None, None, False), ("apply", "wrong", "split", "FT_New", True),
    ("enable", "fx", None, None, True), ("disable", "fx", "basic", "FT_New", False),
    ("apply", "fx", "basic", "FT_Snow1", False), ("apply", "fx", None, "FT_New", False),
    ("remove", "fx", None, None, False),
])
def test_effect_change_rejects_missing_or_mismatched_confirmation(action, identifier, category, preset, download):
    with pytest.raises(ValueError):
        effects.target(clip_state(), action, "clip", identifier, category, preset, download)


def test_effect_readback_accepts_only_the_requested_change():
    initial, added = clip_state(False), clip_state()
    assert effects.verified(initial, added, 0, "apply", "FT_Snow1")
    assert not effects.verified(initial, added, 0, "apply", "FT_Other")
    changed = clip_state()
    fx = changed["tracks"][0]["clips"][0]["effect"]
    fx["enabled"] = False
    assert effects.verified(added, changed, 0, "disable", None)
    assert effects.verified(changed, added, 0, "enable", None)
    fx["id"] = "other"
    assert not effects.verified(added, changed, 0, "disable", None)
    added["markers"].append("new")
    assert not effects.verified(initial, added, 0, "apply", "FT_Snow1")


def test_never_drag_inferred_tile_or_download_without_permission(monkeypatch):
    item = {"preset": "FT_Snow1", "center": [273, 168], "badge": "download", "identified_by": "row_only"}
    monkeypatch.setattr(effects, "browse", lambda *args: ({"visible": [item]}, None))
    monkeypatch.setattr(effects, "cached", lambda preset: False)
    player = type("Player", (), {"pid": 42})()
    with pytest.raises(gui.StudioError, match="caption"):
        effects.locate(None, player, {}, "basic", "FT_Snow1", True)
    item["identified_by"] = "caption"
    with pytest.raises(ValueError, match="permission"):
        effects.locate(None, player, {}, "basic", "FT_Snow1", False)
    with pytest.raises(ValueError):
        effects.target(clip_state(), "apply", "clip", None, "basic", "id", True)


def test_only_read_effect_configs_in_studio_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(effects.draft, "DJI_ROOT", tmp_path)
    assert not effects.cached("FT_Test")
    folder = tmp_path / "effect" / "FT_Test"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text("{}")
    assert effects.cached("FT_Test")
    with pytest.raises(ValueError):
        effects.cached("FT_../other")
