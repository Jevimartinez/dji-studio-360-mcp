from copy import deepcopy

import pytest

from dji360 import draft, filters


def summary():
    nodes = [
        {"id": "root", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "type": 1, "clips": [{"id": "clip", "e": 5000000}]},
        {"id": "clip", "__type__": "PanoramaVideo", "filters": [{"k": "StyleFilter", "v": "style"}]},
        {"id": "style", "__type__": "StyleFilter", "parent_id": "clip", "resource_asset": "resource",
         "factor": .8},
        {"id": "resource", "__type__": "Asset", "type": 7, "locator": "FT_StyleAir08", "ref_nodes": ["style"]},
    ]
    return draft.summarize({"data": {"nodes": nodes}})


def test_native_filter_readback():
    idx, current = filters.target(summary(), "clip", "status", None, None)
    assert idx == 0
    assert current == {"id": "style", "enabled": True, "strength": 80, "resource": "FT_StyleAir08", "linked": True}


@pytest.mark.parametrize("action,identifier,value", [
    ("strength", None, 50), ("strength", "other", 50), ("strength", "style", 101),
    ("strength", "style", -1), ("strength", "style", True), ("reset", "style", 75),
    ("unknown", "style", None), ("enable", None, None), ("disable", "other", None),
])
def test_bad_request_stops_before_ui(action, identifier, value):
    with pytest.raises(ValueError):
        filters.target(summary(), "clip", action, identifier, value)


def test_disable_keeps_filter_and_strength():
    before = summary()
    after = deepcopy(before)
    current = after["tracks"][0]["clips"][0]["filter"]
    current["enabled"] = False
    assert filters.verify(before, after, 0, "disable", False)
    with pytest.raises(ValueError):
        filters.target(after, "clip", "strength", "style", 40)
    current["strength"] = 0
    assert not filters.verify(before, after, 0, "disable", False)


def test_strength_preserves_all_other_fields():
    before = summary()
    after = deepcopy(before)
    current = after["tracks"][0]["clips"][0]["filter"]
    current["strength"] = 0
    assert filters.verify(before, after, 0, "strength", 0)
    current["resource"] = "other"
    assert not filters.verify(before, after, 0, "strength", 0)


@pytest.mark.parametrize("action,key,value", [("strength", "factor", .41), ("reset", "factor", .8),
                                               ("disable", "disable", True)])
def test_style_filter_edits_keep_raw_effect_and_audio(action, key, value):
    from dji360 import effects

    def mixed():
        shot = dict(id="clip", __type__="VideoClip",
                    filters=[{"k": "StyleFilter", "v": "style"}, {"k": "EffectFilter", "v": "fx"}])
        style = dict(id="style", __type__="StyleFilter", parent_id="clip", factor=.5)
        fx = dict(id="fx", __type__="EffectFilter", parent_id="clip", effect_params={"strength": .5})
        audio = dict(id="audio", __type__="AudioBasicFilter", volume=.12345678)
        return {"data": {"nodes": [shot, style, fx, audio]}}

    expected = effects.protected_nodes(mixed(), "clip", action, style=True)
    doc = mixed()
    _, style, fx, audio = doc["data"]["nodes"]
    style[key] = value
    assert effects.protected_nodes(doc, "clip", action, style=True) == expected
    fx["effect_params"]["strength"] = .7
    assert effects.protected_nodes(doc, "clip", action, style=True) != expected
    fx["effect_params"]["strength"] = .5
    audio["volume"] += 1e-8
    assert effects.protected_nodes(doc, "clip", action, style=True) != expected


def test_style_application_does_not_ignore_existing_video_effect():
    from dji360 import effects, gui

    shot = dict(id="clip", __type__="VideoClip", filters=[{"k": "EffectFilter", "v": "fx"}])
    root = dict(id="draft", __type__="Draft", assets=["existing"])
    original = {"data": {"nodes": [root, shot]}}
    updated = deepcopy(original)
    nodes = updated["data"]["nodes"]
    nodes[0]["assets"].append("air")
    nodes[1]["filters"].append({"k": "StyleFilter", "v": "style"})
    nodes.extend([dict(id="style", __type__="StyleFilter", resource_asset="air", parent_id="clip"),
                  dict(id="air", __type__="Asset", type=7, ref_nodes=["style"])])
    expected = effects.protected_nodes(original, "clip", "apply", style=True)
    assert effects.protected_nodes(updated, "clip", "apply", style=True) == expected
    nodes[1]["filters"].pop(0)
    assert effects.protected_nodes(updated, "clip", "apply", style=True) != expected
    nodes[-1]["type"] = 6
    with pytest.raises(gui.StudioError):
        effects.protected_nodes(updated, "clip", "apply", style=True)


def test_retained_filter_asset_keeps_exact_metadata_and_catalog_position():
    from dji360 import effects

    shot = dict(id="clip", __type__="VideoClip", filters=[{"k": "StyleFilter", "v": "style"}])
    root = dict(id="draft", __type__="Draft", assets=["existing", "air"])
    style = dict(id="style", __type__="StyleFilter", resource_asset="air", parent_id="clip")
    asset = dict(id="air", __type__="Asset", type=7, locator="FT_A", ref_nodes=["style"])
    original = {"data": {"nodes": [root, shot, style, asset]}}
    updated = deepcopy(original)
    nodes = updated["data"]["nodes"]
    nodes[0]["assets"].append("night")
    nodes[2]["resource_asset"] = "night"
    del nodes[3]["ref_nodes"]
    nodes.append(dict(asset, id="night", locator="FT_B"))
    assert effects.application_verified(original, updated, "clip", style=True)
    assert effects.application_verified(updated, original, "clip", style=True)
    for field, value in [("locator", "FT_C"), ("ref_nodes", ["style"]), ("type", 6)]:
        stale = deepcopy(updated)
        stale["data"]["nodes"][3][field] = value
        assert not effects.application_verified(original, stale, "clip", style=True)
        assert not effects.application_verified(stale, original, "clip", style=True)
    nodes[0]["assets"] = ["air", "existing", "night"]
    assert not effects.application_verified(original, updated, "clip", style=True)


@pytest.fixture
def filter_panel(monkeypatch):
    from unittest.mock import Mock
    from dji360 import filter_library as library

    st, player = Mock(), Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 10
    st.ocr.return_value = [("Strength", ())]
    from PIL import Image, ImageDraw

    icon = Image.new("L", (19, 19), 32)
    draw = ImageDraw.Draw(icon)
    draw.arc((3, 2, 15, 15), 200, 520, fill=170, width=2)
    draw.rectangle((3, 3, 6, 6), fill=170)
    st.shot().crop.return_value = icon
    doc = {"summary": summary()}
    monkeypatch.setattr(draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(draft, "summarize", lambda d: d["summary"])
    monkeypatch.setattr(draft, "backup", Mock(side_effect=AssertionError))
    monkeypatch.setattr(filters.effects, "protected_nodes", Mock())
    monkeypatch.setattr(filters.timeline, "select_layer", Mock())
    monkeypatch.setattr(filters.framing, "layer_selection", lambda *a: ([], [0]))
    monkeypatch.setattr(filters.curves, "tab", Mock())
    monkeypatch.setattr(filters, "Player", lambda *args: player)
    monkeypatch.setattr(filters, "controls", Mock(return_value=(200, True, 80)))
    monkeypatch.setattr(library, "Player", lambda *args: player)
    monkeypatch.setattr(library, "inspector_caption", Mock(return_value=(
        "A01", {"category": "aerial", "preset": "A01"})))
    return st, player, doc


@pytest.fixture
def inspector(filter_panel):
    yield filter_panel
    st, _, _ = filter_panel
    st._send.assert_not_called()
    draft.backup.assert_not_called()


@pytest.mark.parametrize("action,value,level,enabled,edits", [
    ("strength", 0, 0, True, 1), ("strength", 80, 80, True, 0), ("reset", None, None, True, 1),
    ("enable", None, 80, True, 0), ("disable", None, 80, False, 1)])
def test_filter_edit_preview(inspector, action, value, level, enabled, edits):
    st, _, _ = inspector
    result = filters.change(st, 1, "clip", action, "style", value, preview=True)
    assert result["status"] == "preview" and result["edits"] == edits
    assert result["target"] == dict(result["filter"], strength=level, enabled=enabled)
    assert result["filter"]["strength"] == 80 and result["filter"]["enabled"]


def test_filter_preview_requires_unchanged_control(inspector):
    st, _, _ = inspector
    filters.controls.side_effect = [(200, True, 80), (200, True, 60)]
    with pytest.raises(filters.gui.StudioError):
        filters.change(st, 1, "clip", "disable", "style", preview=True)


@pytest.mark.parametrize("operation", ["apply", "replace", "unchanged"])
def test_apply_preview_requires_an_installed_tile(inspector, operation, monkeypatch):
    from unittest.mock import Mock
    from dji360 import filter_library as library

    st, _, doc = inspector
    code = "A02" if operation == "replace" else "A01"
    if operation == "apply":
        del doc["summary"]["tracks"][0]["clips"][0]["filter"]
    assets = {library.KNOWN_RESOURCES[code]}
    monkeypatch.setattr(library, "check", Mock())
    monkeypatch.setattr(library, "drag", Mock(side_effect=AssertionError))
    monkeypatch.setattr(library, "tile", Mock(return_value="no_badge"))
    monkeypatch.setattr(library, "cache", Mock(return_value=assets))
    monkeypatch.setattr(library, "locate", Mock(return_value=((20, 50), assets)))
    args = (st, 1, "clip", "aerial", code, None if operation == "apply" else "style")
    result = library.apply(*args, preview=True)
    assert result["status"] == "preview" and result["operation"] == operation
    assert result["edits"] == int(operation != "unchanged")
    if operation == "unchanged":
        library.locate.assert_not_called()
    else:
        assert library.locate.call_args.args[-1] is False
        library.tile.return_value = "download"
        with pytest.raises(filters.gui.StudioError):
            library.apply(*args, preview=True)


def test_filter_preview_rejects_download_and_read_only_action():
    from dji360 import filter_library

    with pytest.raises(ValueError, match="download"):
        filter_library.apply(None, 1, "clip", "aerial", "A01", download=True, preview=True)
    with pytest.raises(ValueError, match="status"):
        filters.change(None, 1, "clip", preview=True)


@pytest.mark.parametrize("action", ["disable", "reset"])
def test_slow_inspector_never_repeats_a_press(filter_panel, monkeypatch, action):
    from unittest.mock import Mock

    st, _, _ = filter_panel
    monkeypatch.setattr(draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(filters.time, "sleep", Mock())
    with pytest.raises(filters.gui.StudioError, match="before retrying"):
        filters.change(st, 1, "clip", action, "style")
    st._send.assert_called_once()
    draft.backup.assert_called_once_with(1)


@pytest.mark.parametrize("preview", [True, False])
def test_bright_non_arrow_never_counts_as_filter_reset(inspector, preview):
    from PIL import Image

    st, _, _ = inspector
    st.shot().crop.return_value = Image.new("L", (19, 19), 220)
    with pytest.raises(filters.gui.StudioError, match="Reset is unavailable"):
        filters.change(st, 1, "clip", "reset", "style", preview=preview)
