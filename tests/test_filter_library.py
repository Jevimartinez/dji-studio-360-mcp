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


def test_last_category_offset_with_visible_heading():
    class View:
        def ocr(self, box, zoom, image):
            if box[0] == 138:
                return [("Aéreo", (141, 91, 174, 102)), ("All", (141, 203, 161, 213)),
                        ("A14", (141, 315, 163, 325)), ("A02", (141, 427, 163, 437))]
            return []

    assert library.scroll_origin(View(), None, "aerial", 818) == 116


def test_hidden_food_category_is_above_visible_film_and_night_rows():
    class View:
        def ocr(self, box, zoom, image):
            if box[0] == 138:
                return [("D07", (141, 109, 164, 119)), ("M03", (141, 264, 166, 274)),
                        ("M06", (141, 376, 167, 386)), ("C04", (141, 643, 163, 653))]
            return []

    top = library.scroll_origin(View(), None, "food", 818)
    assert top == -426
    assert library.scroll_step(top, 818) == 2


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
    return {"tracks": [{"type": 1, "clips": [clip]}], "markers": []}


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


@pytest.mark.parametrize("category,preset", [("aerial", None), ("retro", "-"), ("lut", "A01"), ("aerial", "S01")])
def test_preview_needs_a_listed_preset(category, preset):
    with pytest.raises(ValueError):
        library.preview(None, 1, category, preset)


@pytest.fixture
def preview_setup(monkeypatch):
    from unittest.mock import Mock
    from PIL import Image

    st, player = Mock(), Mock(scale=1, pid=1)
    player.running.return_value = False
    player.frame.return_value = 73
    monkeypatch.setattr(library, "Player", lambda *args: player)
    monkeypatch.setattr(library, "check", Mock())
    monkeypatch.setattr(library.filters, "read", lambda pid: {})
    monkeypatch.setattr(library.ui, "panel", Mock())
    monkeypatch.setattr(library.time, "sleep", Mock())
    monkeypatch.setattr(library, "locate", Mock(return_value=((365, 268), {"FT_StyleAir08"})))
    monkeypatch.setattr(library, "cache", lambda: {"FT_StyleAir08"})
    monkeypatch.setattr(library, "tile", Mock(return_value="no_badge"))

    def selected(*args):
        return st._send.called and not library.ui.panel.called

    monkeypatch.setattr(library.effects, "selected_sample", selected)
    original = Image.new("RGB", (240, 160), (60, 120, 180))
    sample = Image.new("RGB", original.size, (85, 100, 170))
    st.player.side_effect = lambda: ("box", sample if selected() else original)
    return st, player, original, sample


def test_preview_checks_frame_and_exact_pixels(preview_setup):
    st, _, original, sample = preview_setup
    result, image = library.preview(st, 1, "aerial", "A01")
    assert result == {"category": "aerial", "preset": "A01", "timeline_frame": 73,
                      "status": "verified", "restored": True, "exact_pixels": True, "redrawn": False,
                      "max_channel_delta": 0, "max_mean_channel_delta": 0}
    assert image == sample and image != original
    st._send.assert_called_once_with(st.hwnd, 365, 268, hover=.15)
    assert [a.args[-1] for a in library.ui.panel.call_args_list] == ["media", "filters"]
    assert library.locate.call_args.args[-1] is False


def test_reject_unverified_or_stale_filter_preview(preview_setup):
    st, player, original, sample = preview_setup
    library.tile.return_value = "download"
    with pytest.raises(gui.StudioError):
        library.preview(st, 1, "aerial", "A01")
    st._send.assert_not_called()
    library.tile.return_value = "no_badge"
    player.frame.side_effect = lambda: 74 if st._send.called else 73
    with pytest.raises(gui.StudioError):
        library.preview(st, 1, "aerial", "A01")
    st._send.assert_called_once_with(st.hwnd, 365, 268, hover=.15)


def test_render_rounding_is_bounded_and_reported(preview_setup):
    st, _, original, sample = preview_setup
    residual = original.copy()
    residual.putpixel((3, 5), (62, 120, 180))
    st.player.side_effect = [("box", original), ("box", sample)]+[("box", residual)]*12
    result, _ = library.preview(st, 1, "aerial", "A01")
    assert result["restored"] and not result["exact_pixels"]
    assert result["max_channel_delta"] == 2 and 0 < result["max_mean_channel_delta"] < .01
    assert not library.same_render(1, .011)
    assert not library.same_render(3, .0001)


def test_preview_requires_change_and_full_restoration(preview_setup):
    st, _, original, sample = preview_setup
    st.player.side_effect = lambda: ("box", original)
    with pytest.raises(gui.StudioError, match="visible filter preview"):
        library.preview(st, 1, "aerial", "A01")
    assert library.ui.panel.call_count == 2
    st._send.reset_mock()
    library.ui.panel.reset_mock()
    residual = original.copy()
    residual.putpixel((3, 5), (63, 120, 180))
    st.player.side_effect = [("box", original), ("box", sample)]+[("box", residual)]*12
    with pytest.raises(gui.StudioError, match="after leaving"):
        library.preview(st, 1, "aerial", "A01")
    assert library.ui.panel.call_count == 2


@pytest.mark.parametrize("category,preset", [("lut", "A01"), ("aerial", None), ("retro", "-"), ("urban", "A01")])
def test_download_requires_one_known_filter(category, preset):
    with pytest.raises(ValueError):
        library.download_filter(None, 1, category, preset)


@pytest.mark.parametrize("stale", ["badge", "cache", "frame", "multiple", "removed", "unknown", None])
def test_standalone_download_checks_cache_and_timeline(monkeypatch, stale):
    from unittest.mock import Mock
    from PIL import Image

    st, player = Mock(), Mock(scale=1, pid=42)
    player.running.return_value = False
    player.frame.side_effect = [0, 1 if stale == "frame" else 0]
    st.rel.return_value = (434, 0, 1978, 774)
    st.shot.return_value = Image.new("RGB", (440, 824))
    monkeypatch.setattr(library, "Player", lambda *args: player)
    monkeypatch.setattr(library.filters, "read", lambda pid: project())
    monkeypatch.setattr(library, "check", Mock())
    monkeypatch.setattr(library.time, "sleep", Mock())
    item = {"preset": "BW01", "center": [181, 317], "badge": "download"}
    monkeypatch.setattr(library, "browse", lambda *a: ({"visible": [item]}, None))
    assets = {"FT_A"}
    after = {"FT_B"} if stale == "removed" else assets | {"FT_B"}
    if stale == "multiple":
        after.add("FT_C")
    monkeypatch.setattr(library, "cache", Mock(side_effect=[
        assets, assets, after if stale == "cache" else assets, after, after]))
    monkeypatch.setattr(library, "tile", Mock(side_effect=[
        "no_badge" if stale == "badge" else "download", "no_badge", "unknown" if stale == "unknown" else "no_badge"]))
    if stale:
        with pytest.raises(gui.StudioError):
            library.download_filter(st, 42, "black_white", "BW01")
    else:
        info, image = library.download_filter(st, 42, "black_white", "BW01")
        assert info == {"category": "black_white", "preset": "BW01", "timeline_frame": 0,
                        "resource": "FT_B", "status": "verified"}
        assert image.size == (426, 742)
    if stale in ("cache", "badge"):
        st._send.assert_not_called()
    else:
        st._send.assert_called_once_with(st.hwnd, 207, 344, hover=.15)


def test_repeat_download_does_not_infer_a_resource_id(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), Mock(scale=1, pid=42)
    player.running.return_value = False
    player.frame.return_value = 61
    st.rel.return_value = (434, 0, 1978, 774)
    monkeypatch.setattr(library, "Player", lambda *args: player)
    monkeypatch.setattr(library.filters, "read", lambda pid: project())
    monkeypatch.setattr(library, "check", Mock())
    monkeypatch.setattr(library, "cache", lambda: {"FT_A", "FT_B"})
    monkeypatch.setattr(library, "tile", lambda *a: "no_badge")
    item = {"preset": "BW01", "center": [181, 317], "badge": "no_badge"}
    monkeypatch.setattr(library, "browse", lambda *a: ({"visible": [item]}, None))
    info, _ = library.download_filter(st, 42, "black_white", "BW01")
    assert info["status"] == "unchanged" and "resource" not in info
    st._send.assert_not_called()


def test_neutral_table_preview_requires_selection_and_stable_pixels(preview_setup):
    st, player, original, _ = preview_setup
    st.player.side_effect = lambda: ("box", original)
    info, image = library.preview_tile(st, player, {}, 73, (365, 268), neutral=True)
    assert info["restored"] and info["exact_pixels"] and image == original
    assert st._send.call_count == 1
    assert library.ui.panel.call_count == 2


def test_neutral_table_rejects_a_large_change(preview_setup):
    st, player, _, _ = preview_setup
    with pytest.raises(gui.StudioError, match="visible filter preview"):
        library.preview_tile(st, player, {}, 73, (365, 268), neutral=True)
    assert library.ui.panel.call_count == 2


@pytest.mark.parametrize("origin,neighbor", [(0, 1), (73, 72)])
def test_retained_preview_redraws_once_and_returns_to_origin(preview_setup, origin, neighbor):
    st, player, original, sample = preview_setup
    player.edges = [0, 240]
    player.frame.return_value = origin
    player.move.side_effect = lambda frame: setattr(player.frame, "return_value", frame)
    st.player.side_effect = [("box", original)]+[("box", sample)]*4+[("box", original)]
    report, image = library.preview_tile(st, player, {}, origin, (365, 268))
    assert report["redrawn"] and report["restored"] and report["timeline_frame"] == origin
    assert image == sample and player.frame() == origin
    assert [a.args[0] for a in player.move.call_args_list] == [neighbor, origin]


def test_redraw_does_not_override_an_intervening_seek(preview_setup):
    st, player, _, _ = preview_setup
    player.edges = [0, 240]
    player.frame.side_effect = [73, 55]
    with pytest.raises(gui.StudioError):
        library.redraw(st, player, {}, 73)
    player.move.assert_called_once_with(72)


def test_mixed_filter_target_and_readback_preserve_independent_soundtrack():
    from copy import deepcopy
    from dji360 import filters, framing

    before = project()
    track = before["tracks"][0]
    track.update(type=1, id="video")
    track["clips"].append({"clip_id": "flat", "type": "VideoClip", "timeline": [8, 11]})
    sound = {"clip_id": "sound", "type": "AudioClip", "audio": {"extracted": False}}
    before["tracks"].append({"id": "bed", "type": 2, "clips": [sound]})
    assert library.target(before, "flat", None) == (1, None)
    assert framing.video_drop(before, (480, 720)) == (490, 755)
    assert framing.video_drop(project(), (106, 720)) == (136, 755)
    with pytest.raises(ValueError):
        library.target(before, "sound", None)
    after = deepcopy(before)
    active = project("FT_A")["tracks"][0]["clips"][0]["filter"]
    after["tracks"][0]["clips"][1]["filter"] = active
    assert library.verified(before, after, 1, {"FT_A"})
    assert filters.target(after, "flat", "strength", "style", 10) == (1, active)
    assert not library.verified(before, after, 0, {"FT_A"})
    after["tracks"][1]["clips"][0]["audio"]["extracted"] = True
    assert not library.verified(before, after, 1, {"FT_A"})
    with pytest.raises(gui.StudioError):
        library.target(after, "flat", "style")


@pytest.mark.parametrize("resource,readings,expected", [
    ("FT_StyleStyle", ["", "BW01", "BWOI", "BWOI", ""], ("black_white", "BW01")),
    ("FT_StyleAir08", ["AOI", "", "A01", "A01", ""], ("aerial", "A01")),
    ("FT_StyleAir06", ["AO2", "", "A02", "", ""], ("aerial", "A02")),
    ("FT_Test", ["Vista Pro", "", "", "VistaPro", ""], ("pro", "Vista Pro")),
    ("FT_Test", ["N01", "N01", "N02", "N01", ""], None),
    ("FT_StyleAir08", ["A02"]*5, None),
    ("FT_Other", ["BW01"]*5, None),
    ("FT_StyleStyle", ["BW01"]+[""]*4, None),
    ("FT_StyleStyle", ["U02"]*5, None),
    ("FT_Test", ["W03"]*5, None),
    ("0c26a014-c88e-431e-9965-5f7276cfab55", ["A01"], None),
])
def test_identify_preset_only_for_consistent_native_captions(resource, readings, expected):
    from unittest.mock import Mock

    st = Mock()
    st.ocr.side_effect = [[(value, ())] if value else [] for value in readings]
    name, preset = library.inspector_caption(st, 100, resource)
    assert st.shot.call_count == 1
    assert all(c.kwargs["image"] is st.shot.return_value for c in st.ocr.call_args_list)
    if expected:
        assert preset == dict(category=expected[0], preset=expected[1])
        assert library.match(preset["preset"], name)
    else:
        assert preset is None
        assert name == next((s for s in readings if s), "")


@pytest.mark.parametrize("offset", [-3, -1, 0, 1, 3])
def test_library_checkmark_with_caption_rounding(offset):
    from PIL import Image, ImageDraw

    image = Image.new("L", (80, 80), 210)
    draw = ImageDraw.Draw(image)
    draw.rectangle((4, 4, 23, 23), 100)
    assert not library.effects.checkmark(image, 0, offset)
    draw.line([(8, 13), (12, 17), (19, 10)], fill=230, width=1)
    assert library.effects.checkmark(image, 0, offset)
    draw.rectangle((16, 8, 19, 14), 90)
    assert not library.effects.checkmark(image, 0, offset)


@pytest.mark.parametrize("level", [0, 100, 175, 255])
def test_blank_tile_has_no_checkmark(level):
    from PIL import Image

    assert not library.effects.checkmark(Image.new("L", (80, 80), level), 0, 0)
