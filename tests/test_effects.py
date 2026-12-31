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


def test_dim_download_badge_needs_the_entire_arrow():
    icon = Image.new("L", (16, 16), 36)
    draw = ImageDraw.Draw(icon)
    draw.line((4, 10, 11, 10), fill=162)
    draw.rectangle((7, 1, 8, 7), fill=162)
    assert effects.icon_status(icon, 8, 8) == "unknown"
    draw.line((4, 4, 7, 7), fill=192)
    draw.line((11, 4, 8, 7), fill=192)
    assert effects.icon_status(icon, 8, 8) == "download"
    draw.point((10, 3), fill=211)
    assert effects.icon_status(icon, 8, 8) == "unknown"


def test_recover_only_complete_captions_at_expected_position():
    from unittest.mock import Mock

    st, image = Mock(), object()
    word = ("B&WFilm", (325, 280, 381, 290))
    st.ocr.side_effect = lambda box, zoom, **kw: [word] if zoom == 2 else []
    assert effects.confirm_caption(st, image, "B&W Film", 325, 193)
    assert not effects.confirm_caption(st, image, "B&W", 325, 193)
    for result in ([], [word, word], [("Film", word[1])], [("BOWFilm", word[1])],
                   [("B&WFilm", (325, 392, 381, 403))], [("B&WFilm", (233, 280, 294, 290))]):
        st.ocr.side_effect = None
        st.ocr.return_value = result
        assert not effects.confirm_caption(st, image, "B&W Film", 325, 193)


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
    return {"tracks": [{"type": 1, "clips": [clip]}], "markers": []}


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


@pytest.mark.parametrize("misses", [0, 1, 2, 3])
def test_refresh_position_after_download_requires_direct_caption(monkeypatch, misses):
    from unittest.mock import Mock

    item = {"preset": "FT_First", "center": [181, 168], "badge": "download", "identified_by": "caption"}
    st, player = Mock(), Mock(pid=42)
    monkeypatch.setattr(effects, "browse", lambda *args: ({"visible": [item], "presets": sample()}, None))
    monkeypatch.setattr(effects, "cached", Mock(side_effect=[False, False, True, True]))
    monkeypatch.setattr(effects, "check", Mock())
    monkeypatch.setattr(effects.time, "sleep", lambda _: None)
    boxes = {"FT_First": (141, 194)}
    monkeypatch.setattr(effects, "icon_status", lambda *args: "download")
    frames = [(None, {}, {"FT_First": (141, 128)})] + [(None, boxes, {})] * misses
    pages = Mock(side_effect=frames + [(None, boxes, boxes)])
    monkeypatch.setattr(effects, "page", pages)
    if misses < 3:
        assert effects.locate(st, player, {}, "basic", "FT_First", True) == (181, 234, sample())
    else:
        with pytest.raises(gui.StudioError, match="caption"):
            effects.locate(st, player, {}, "basic", "FT_First", True)
    assert pages.call_count == min(misses+2, 4)
    st._send.assert_called_once_with(st.hwnd, 207, 195, hover=.15)


def test_find_category_heading_above_grid_without_trusting_wrong_rows(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), Mock()
    items = sample()+[{"preset": "FT_"+k, "name": k} for k in ("Fourth", "Fifth", "Sixth")]
    old_grid = {v["preset"]: (141+i%3*92, 94+i//3*112) for i, v in enumerate(items)}
    new_grid = {key: (x, y+34) for key, (x, y) in old_grid.items()}
    monkeypatch.setattr(effects.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(effects.draft, "summarize", lambda _: {})
    monkeypatch.setattr(effects, "Player", lambda *args: player)
    monkeypatch.setattr(effects.ui, "panel", Mock())
    monkeypatch.setattr(effects, "catalog", lambda _: items)
    monkeypatch.setattr(effects.time, "sleep", lambda _: None)
    monkeypatch.setattr(effects, "check", Mock())
    a, b = Image.new("RGB", (440, 820)), Image.new("RGB", (440, 820))
    st.ocr.side_effect = lambda *args, **kw: [] if kw.get("image") is a else [("Básico", (30, 180, 90, 200))]
    pages = Mock(side_effect=[(a, old_grid, old_grid), (b, new_grid, new_grid)])
    monkeypatch.setattr(effects, "page", pages)
    report, _ = effects.browse(st, 1, "basic")
    st.wheel.assert_called_once_with(266, 370, 3)
    assert report["visible"][0]["center"] == [181, 168]
    st.wheel.reset_mock()
    pages.side_effect = None
    pages.return_value = (a, old_grid, {})
    with pytest.raises(gui.StudioError, match="active Studio"):
        effects.browse(st, 1, "basic")
    st.wheel.assert_not_called()


def test_preview_needs_installed_effect_and_selected_border(monkeypatch):
    monkeypatch.setattr(effects, "cached", lambda _: False)
    for preset in [None, "FT_Missing"]:
        with pytest.raises(ValueError):
            effects.preview(None, 1, "basic", preset)
    red = (242, 36, 67)
    im = Image.new("RGB", (120, 120), (32, 32, 32))
    draw = ImageDraw.Draw(im)
    assert not effects.outlined(im, 60, 60)
    draw.rectangle((20, 20, 99, 99), outline=red, width=2)
    assert effects.outlined(im, 60, 60)
    assert not effects.outlined(im, 61, 60)
    assert effects.selected_sample(im, 60, 62)
    assert not effects.selected_sample(im, 60, 64)
    assert not effects.outlined(im, 2, 60)
    draw.line((28, 98, 91, 98), fill=(127, 19, 35))
    assert effects.selected_sample(im, 60, 62)
    draw.rectangle((20, 20, 99, 99), fill=red)
    assert not effects.outlined(im, 60, 60)


def test_shifted_sample_requires_red_frame_and_its_own_caption():
    from unittest.mock import Mock

    st = Mock()
    image = Image.new("RGB", (434, 818), (31, 32, 33))
    ImageDraw.Draw(image).rectangle((325, 192, 404, 271), outline=(242, 36, 67), width=2)
    st.ocr.return_value = [("B&WFilm", (326, 280, 382, 290))]
    assert effects.sample_row(st, image, 365, 168, "B&W Film") in (231, 232, 233)
    assert effects.sample_row(st, image, 365, 168, "B&W") is None
    assert effects.sample_row(st, image, 273, 168, "B&W Film") is None
    assert effects.sample_row(st, image, 365, 344, "B&W Film") is None


def test_failed_effect_capture_returns_to_same_project_only(monkeypatch):
    from unittest.mock import Mock
    from dji360 import playback

    st, player = Mock(), Mock(scale=1, state="editor")
    player.running.return_value = False
    player.frame.return_value = 61
    st.rel.return_value = (181, 874, 190, 1259)
    st.shot.return_value = Image.new("RGB", (2275, 1280))
    st.player.side_effect = gui.StudioError("capture failed")
    monkeypatch.setattr(effects, "Player", lambda *args: player)
    monkeypatch.setattr(effects, "cached", lambda *_: True)
    monkeypatch.setattr(effects.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(effects.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(effects, "locate", lambda *args: (273, 168, [{"preset": "FT_Snow1", "name": "Snow 01"}]))
    monkeypatch.setattr(effects, "check", Mock())
    monkeypatch.setattr(effects, "page", lambda *args: (st.shot(), {}, {"FT_Snow1": (233, 128)}))
    monkeypatch.setattr(effects.ui, "editor", Mock(return_value="editor"))
    monkeypatch.setattr(effects.time, "sleep", Mock())
    monkeypatch.setattr(playback, "return_to_timeline", Mock())
    monkeypatch.setattr(effects, "restore_frame", Mock())
    for changed in [False, True]:
        player.indicator.IsEnabled = False
        player.frame.side_effect = [61, 61, 61, 0, 3]
        player.running.side_effect = [False, True]
        monkeypatch.setattr(effects, "selected_sample", Mock(side_effect=[False, True, True, True]))
        effects.ui.editor.side_effect = ["editor"]*3+["other" if changed else "editor"]
        with pytest.raises(gui.StudioError, match="capture failed"):
            effects.preview(st, 1, "basic", "FT_Snow1")
    playback.return_to_timeline.assert_called_once_with(st, 1)
    effects.restore_frame.assert_called_once_with(st, 1, "editor", {}, 61, st.rel.return_value)


@pytest.mark.parametrize("case", ["ok", "already", "playing", "window", "handle", "timeline", "miss", "changed"])
def test_restore_corrects_only_stale_sample_slider(monkeypatch, case):
    from unittest.mock import Mock

    st, player = Mock(), Mock(state="other" if case == "window" else "editor")
    st.rel.return_value = "shifted" if case == "handle" else "original"
    player.running.return_value = case == "playing"
    player.frame.side_effect = [125 if case == "already" else 115, 124 if case == "miss" else 125]
    monkeypatch.setattr(effects, "Player", lambda *args: player)
    monkeypatch.setattr(effects.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(effects.draft, "summarize", Mock(side_effect=[
        {"edited": True} if case == "timeline" else {}, {"edited": True} if case == "changed" else {}]))

    def restore():
        effects.restore_frame(st, 1, "editor", {}, 125, "original")

    if case in ("ok", "already"):
        restore()
    else:
        with pytest.raises(gui.StudioError):
            restore()
    if case in ("ok", "miss", "changed"):
        player.move.assert_called_once_with(125)
    else:
        player.move.assert_not_called()


def test_only_read_effect_configs_in_studio_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(effects.draft, "DJI_ROOT", tmp_path)
    assert not effects.cached("FT_Test")
    folder = tmp_path / "effect" / "FT_Test"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text("{}")
    assert effects.cached("FT_Test")
    with pytest.raises(ValueError):
        effects.cached("FT_../other")


@pytest.fixture
def favorites_panel(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), Mock()
    monkeypatch.setattr(effects.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(effects.draft, "summarize", lambda _: {})
    monkeypatch.setattr(effects, "Player", lambda *args: player)
    monkeypatch.setattr(effects.ui, "panel", Mock())
    monkeypatch.setattr(effects.time, "sleep", lambda _: None)
    monkeypatch.setattr(effects, "check", Mock())
    player.frame.return_value = 61
    active = Image.new("RGB", (440, 820))
    ImageDraw.Draw(active).rectangle((37, 106, 52, 110), fill=(242, 36, 67))
    inactive = Image.new("RGB", (440, 820))
    st.shot.return_value = active
    rows = {
        86: [("Favori...", (37, 105, 80, 117))],
        132: [("Efecto...v", (36, 149, 99, 160))],
        90: [("Nofavoritos", (246, 477, 317, 487))],
        88: [],
    }
    st.ocr.side_effect = lambda box, zoom, **kw: rows[box[1]]
    return st, player, rows, active, inactive


def test_favorites_opens_once_and_requires_a_positive_empty_message(favorites_panel):
    st, _, rows, active, inactive = favorites_panel
    st.shot.side_effect = [inactive, inactive, active, active]
    result, image = effects.favorites(st, 1)
    assert result == {"category": "favorites", "status": "verified", "timeline_frame": 61, "empty": True}
    assert image.size == (426, 738)
    st.shot.side_effect = None
    for lines in ([], [("No favorites", (135, 107, 210, 117))], rows[90] + [("Snow", (150, 100, 175, 112))]):
        rows[90] = lines
        assert effects.favorites(st, 1)[0]["empty"] is None
    st._send.assert_called_once_with(st.hwnd, 58, 111, hover=.15)


def test_favorites_refuses_an_unconfirmed_selection_or_changed_frame(favorites_panel):
    st, player, rows, active, inactive = favorites_panel
    st.shot.return_value = inactive
    with pytest.raises(gui.StudioError, match="did not select"):
        effects.favorites(st, 1)
    st._send.reset_mock()
    st.shot.side_effect = [inactive, active]
    with pytest.raises(gui.StudioError):
        effects.favorites(st, 1)
    st.shot.side_effect = None
    st.shot.return_value = active
    player.frame.side_effect = [61, 62]
    with pytest.raises(gui.StudioError):
        effects.favorites(st, 1)
    player.frame.side_effect = None
    rows[86] *= 2
    with pytest.raises(gui.StudioError):
        effects.favorites(st, 1)
    st._send.assert_not_called()


def test_category_reopens_only_from_verified_favorites(favorites_panel):
    st, player, rows, active, inactive = favorites_panel
    st.shot.return_value = inactive
    with pytest.raises(gui.StudioError):
        effects.category_button(st, player, {}, "basic", 190)
    st.shot.return_value = active
    rows[132] = [("Efecto...A", (36, 149, 99, 160))]
    with pytest.raises(gui.StudioError):
        effects.category_button(st, player, {}, "basic", 190)
    st._send.assert_not_called()
    rows[132] = [("Efecto...v", (36, 149, 99, 160))]
    box = (36, 185, 72, 196)
    st._send.side_effect = lambda *a, **kw: rows[88].append(("Básico", box))
    assert effects.category_button(st, player, {}, "basic", 190) == (box, 4)
    st._send.assert_called_once_with(st.hwnd, 67, 154, hover=.15)


@pytest.mark.parametrize("pos,badge,cached", [
    ((141, 130), "download", False), (None, "download", False),
    ((141, 128), "unknown", False), ((141, 128), "download", True),
])
def test_recheck_download_button_before_click(monkeypatch, pos, badge, cached):
    from unittest.mock import Mock

    item = {"preset": "FT_First", "center": [181, 168], "badge": "download", "identified_by": "caption"}
    st, player = Mock(), Mock(pid=42)
    monkeypatch.setattr(effects, "browse", lambda *args: ({"visible": [item], "presets": sample()}, None))
    monkeypatch.setattr(effects, "cached", Mock(side_effect=[False, cached]))
    monkeypatch.setattr(effects, "check", Mock())
    monkeypatch.setattr(effects, "page", lambda *args: (None, {}, {"FT_First": pos}))
    monkeypatch.setattr(effects, "icon_status", lambda *args: badge)
    with pytest.raises(gui.StudioError):
        effects.locate(st, player, {}, "basic", "FT_First", True)
    st._send.assert_not_called()


def test_download_only_verifies_installed_effect_and_playhead(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 61
    monkeypatch.setattr(effects, "Player", lambda *args: player)
    monkeypatch.setattr(effects, "check", Mock())
    monkeypatch.setattr(effects.draft, "load", lambda _: (None, {}))
    monkeypatch.setattr(effects.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(effects, "locate", Mock(return_value=(181, 168, sample())))
    image = Image.new("RGB", (440, 820))
    monkeypatch.setattr(effects, "page", lambda *args: (image, {}, {"FT_First": (141, 128)}))
    for installed in (True, False):
        monkeypatch.setattr(effects, "cached", Mock(side_effect=[installed, True]))
        result, panel = effects.download_effect(st, 42, "basic", "FT_First")
        assert result["status"] == ("unchanged" if installed else "verified")
        assert result["cached"] and result["timeline_frame"] == 61 and panel.size == (426, 738)
    monkeypatch.setattr(effects, "cached", lambda _: False)
    with pytest.raises(gui.StudioError):
        effects.download_effect(st, 42, "basic", "FT_First")
    monkeypatch.setattr(effects, "cached", lambda _: True)
    player.frame.side_effect = [61, 62]
    with pytest.raises(gui.StudioError):
        effects.download_effect(st, 42, "basic", "FT_First")
    st._send.assert_not_called()


def mixed_state():
    summary = clip_state(False)
    video = summary["tracks"][0]
    video.update(id="picture", type=1)
    video["clips"].append({"clip_id": "flat", "type": "VideoClip", "timeline": [8, 11]})
    sound = {"clip_id": "sound", "type": "AudioClip", "timeline": [0, 5], "audio": {"extracted": False}}
    summary["tracks"].append({"id": "bed", "type": 2, "clips": [sound]})
    return summary


def test_effect_on_second_video_leaves_osv_and_soundtrack_intact():
    before, after = mixed_state(), mixed_state()
    assert effects.target(before, "apply", "flat", None, "retro", "FT_BlackFilm", False) == (1, None)
    shot = after["tracks"][0]["clips"][1]
    shot["effect"] = dict(id="fx", preset="FT_BlackFilm", enabled=True, linked=True)
    assert effects.verified(before, after, 1, "apply", "FT_BlackFilm")
    assert effects.target(after, "disable", "flat", "fx", None, None, False) == (1, shot["effect"])
    assert not effects.verified(before, after, 0, "apply", "FT_BlackFilm")
    after["tracks"][1]["clips"][0]["timeline"][1] = 4
    assert not effects.verified(before, after, 1, "apply", "FT_BlackFilm")
    after["tracks"].pop()
    assert not effects.verified(before, after, 1, "apply", "FT_BlackFilm")


def test_effect_refuses_audio_targets_extracted_audio_and_extra_tracks():
    before = mixed_state()
    with pytest.raises(ValueError):
        effects.target(before, "apply", "sound", None, "basic", "FT_Snow1", False)
    before["tracks"][1]["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError):
        effects.target(before, "apply", "clip", None, "basic", "FT_Snow1", False)
    before = mixed_state()
    before["tracks"].append(before["tracks"][0])
    with pytest.raises(gui.StudioError):
        effects.target(before, "apply", "clip", None, "basic", "FT_Snow1", False)


def effect_doc(shared=False):
    return {"data": {"nodes": [
        {"id": "root", "__type__": "Draft", "assets": ["main", "asset"]},
        {"id": "clip", "__type__": "VideoClip", "filters": [{"k": "EffectFilter", "v": "fx"}]},
        {"id": "asset", "__type__": "Asset", "type": 6, "ref_nodes": ["fx", "other"] if shared else ["fx"]},
        {"id": "fx", "__type__": "EffectFilter", "parent_id": "clip", "resource_asset": "asset",
         "effect_params": {"strength": .7}, "layer": 1},
        {"id": "bed", "__type__": "AudioBasicFilter", "volume": .12345678},
    ]}}


@pytest.mark.parametrize("shared", [True, False])
def test_effect_resource_guards_shared_references_and_raw_audio(shared):
    new = effect_doc(shared)
    old = effect_doc(shared)
    nodes = old["data"]["nodes"]
    nodes[1]["filters"] = []
    nodes.pop(3)
    if shared:
        nodes[2]["ref_nodes"] = ["other"]
    else:
        nodes.pop(2)
        nodes[0]["assets"] = ["main"]
    expected = effects.protected_nodes(old, "clip", "apply")
    assert effects.protected_nodes(new, "clip", "apply") == expected
    assert new == effect_doc(shared)
    new["data"]["nodes"][-1]["volume"] += 1e-8
    assert effects.protected_nodes(new, "clip", "apply") != expected
    new = effect_doc(shared)
    new["data"]["nodes"][2]["ref_nodes"].append("unexpected")
    assert effects.protected_nodes(new, "clip", "apply") != expected


@pytest.mark.parametrize("action,key,value", [("set", "effect_params", {"strength": .3}), ("disable", "disable", True)])
def test_effect_inspector_keeps_all_unrelated_raw_fields(action, key, value):
    expected = effects.protected_nodes(effect_doc(), "clip", action)
    doc = effect_doc()
    fx = doc["data"]["nodes"][3]
    fx[key] = value
    assert effects.protected_nodes(doc, "clip", action) == expected
    fx["layer"] = 2
    assert effects.protected_nodes(doc, "clip", action) != expected
    fx["parent_id"] = "other"
    with pytest.raises(gui.StudioError):
        effects.protected_nodes(doc, "clip", action)


def test_effect_rejects_duplicate_or_dangling_links():
    for field in ("duplicate", "dangling", "ambiguous"):
        doc = effect_doc()
        nodes = doc["data"]["nodes"]
        if field == "duplicate":
            nodes.append(nodes[-1])
        elif field == "dangling":
            nodes[2]["ref_nodes"] = []
        else:
            nodes[1]["filters"] *= 2
        with pytest.raises(gui.StudioError):
            effects.protected_nodes(doc, "clip", "apply")


@pytest.mark.parametrize("fault", [None, "suffix", "ambiguous", "position", "scale", "split", "short"])
def test_isolated_abbreviation_needs_unique_caption_and_two_scales(fault):
    from types import SimpleNamespace

    name = "Rolling film 02"
    items = [{"name": "Rolling film 01"}, {"name": name}]
    if fault == "ambiguous":
        items.append({"name": "Rolling extra film 02"})

    def ocr(area, zoom, image):
        if area != (321, 337, 414, 364):
            return []
        word = "Rollin...ilm02"
        if fault == "suffix" or fault == "scale" and zoom == 3:
            word = "Rollin...ilm01"
        if fault == "short":
            word = "Ro...02"
        x = 340 if fault == "position" else 325
        return [(word, (x, 344, 401, 354))] * (2 if fault == "split" else 1)

    st = SimpleNamespace(ocr=ocr)
    assert effects.confirm_caption(st, None, name, 325, 257, items) == (fault is None)
    assert not effects.confirm_caption(st, None, name, 325, 257)


@pytest.mark.parametrize("offset", [-3, 0, 3])
def test_tick_on_dark_film_border_needs_the_full_stroke(offset):
    image = Image.new("L", (80, 80), 90)
    draw = ImageDraw.Draw(image)
    draw.line([(8, 13), (12, 17), (19, 10)], fill=230, width=1)
    image.putpixel((8, 13), 158)
    assert not effects.checkmark(image, 0, offset)
    image.putpixel((8, 14), 192)
    assert effects.checkmark(image, 0, offset)
    image.putpixel((8, 13), 90)
    assert not effects.checkmark(image, 0, offset)
    image.putpixel((8, 13), 158)
    image.putpixel((17, 12), 100)
    assert not effects.checkmark(image, 0, offset)
