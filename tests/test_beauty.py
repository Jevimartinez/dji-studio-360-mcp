import pytest

from dji360 import beauty, draft


def test_native_beauty_levels_and_signed_fields():
    fields = {key: (i+11)*(-1 if i in (2, 7, 9) else 1) for i, key in enumerate(draft.BEAUTY)}
    node = {draft.BEAUTY[key]: v/100 for key, v in fields.items()}
    saved = draft.beauty_values(node)
    assert saved == {**fields, "enabled": True}
    assert saved["mouth"] == -18 and saved["head"] == 25
    assert beauty.target(draft.beauty_values({}), "set", fields) == saved
    disabled = beauty.target(saved, "disable", None)
    assert beauty.target(disabled, "enable", None) == saved
    with pytest.raises(ValueError):
        beauty.target(disabled, "minimum", None)
    assert beauty.target(saved, "reset", None) == draft.beauty_values({})


@pytest.mark.parametrize("name", beauty.PRESETS)
def test_presets_use_all_fifteen_fields(name):
    values = beauty.PRESETS[name]
    assert len(values) == len(draft.BEAUTY) == 15
    saved = beauty.target(draft.beauty_values({}), name, None)
    assert [saved[k] for k in draft.BEAUTY] == values


@pytest.mark.parametrize("values", [{}, {"smooth": -1}, {"mouth": -101}, {"teeth": 101},
                                     {"unknown": 1}, {"chin": .5}, {"tan": True}])
def test_bad_beauty_levels(values):
    with pytest.raises(ValueError):
        beauty.target(draft.beauty_values({}), "set", values)


@pytest.mark.parametrize("offset", [0, -242])
def test_read_clipped_beauty_rows_without_timeline_zoom(monkeypatch, offset):
    from types import SimpleNamespace
    from dji360 import gui

    def slider(y, kind, v):
        return ({"role": "Slider", "box": (1559, y, 1650, y+12), "enabled": True, "value": v},
                SimpleNamespace(ClassName=kind+"_QML"))

    controls = [slider(635, "LightSlider", 35)]
    y = 297+offset
    for i, key in enumerate(draft.BEAUTY):
        if i:
            y += 67 if i in (3, 10, 13) else 28
        kind = "LightCenterSlider" if key in ("tan", "mouth", "chin") else "LightBaseSlider"
        controls.append(slider(y, kind, i))
    st = SimpleNamespace(by_id=lambda _: None, rel=lambda _: (435, 80, 1409, 568))
    monkeypatch.setattr(beauty.ui, "controls", lambda _: controls)
    assert beauty.read(st, 1) == {"enabled": True, **dict(zip(draft.BEAUTY, range(15)))}
    controls[-1] = slider(y+8, "LightBaseSlider", 14)
    with pytest.raises(gui.StudioError, match="spacing"):
        beauty.read(st, 1)
    controls.pop()
    with pytest.raises(gui.StudioError, match="fifteen"):
        beauty.read(st, 1)


def tiles(active=()):
    from PIL import Image

    image = Image.new("RGB", (300, 180), (32, 32, 32))
    for i, name in enumerate(beauty.PRESETS):
        x = 20+27+67*i
        color = (238, 31, 53) if name in active else (236,)*3
        image.paste(color, (x-6, 90, x+6, 102))
    return image


@pytest.mark.parametrize("name", [*beauty.PRESETS, None])
def test_highlight_and_saved_levels_must_agree(name):
    from unittest.mock import Mock
    from dji360 import gui

    st = Mock()
    st.shot.return_value = tiles([name])
    check = {"box": (20, 2, 95, 30)}
    before = draft.beauty_values({})
    if name:
        with pytest.raises(gui.StudioError, match="differs"):
            beauty.inspect(st, check, before, 1)
        before = beauty.target(before, name, None)
    assert beauty.inspect(st, check, before, 1) == name
    assert beauty.inspect(st, check, dict(before, enabled=False), 1) is None
    st.shot.return_value = tiles()
    assert beauty.inspect(st, check, before, 1) is None


def test_reject_ambiguous_or_occluded_tiles():
    from dji360 import gui

    check = {"box": (20, 2, 95, 30)}
    with pytest.raises(gui.StudioError, match="Ambiguous"):
        beauty.preset(tiles(["minimum", "medium"]), check, 1)
    hidden = tiles()
    hidden.paste((50,)*3, (20, 78, 70, 116))
    with pytest.raises(gui.StudioError, match="icons"):
        beauty.preset(hidden, check, 1)


@pytest.mark.parametrize("action,options,fields", [
    ("status", {}, None), ("set", {"values": {"smooth": 20, "mouth": -10}}, ["mouth"]),
    ("reset_field", {"field": "smooth"}, ["smooth"]),
    ("slider", {"field": "tan", "slider_percent": 25}, ["tan"]),
    ("disable", {}, ["enabled"]), ("default", {}, []),
])
def test_preview_and_status_keep_the_saved_filter(monkeypatch, action, options, fields):
    from unittest.mock import Mock
    from dji360 import gui

    before = beauty.target(draft.beauty_values({}), "default", None)
    clip = {"clip_id": "clip", "beauty": before.copy()}
    old = {"tracks": [{"type": 1, "clips": [clip]}]}
    edit = Mock()
    edit.check.return_value = old
    st = Mock()
    st.shot.return_value = tiles(["default"])
    check = {"box": (20, 2, 95, 30), "enabled": True}
    monkeypatch.setattr(beauty.image_controls, "image_panel", Mock(return_value=(Mock(scale=1), old, [clip], 0)))
    monkeypatch.setattr(beauty.image_controls, "PictureEdit", Mock(return_value=edit))
    monkeypatch.setattr(beauty, "panel", Mock(return_value=(check, {})))
    monkeypatch.setattr(beauty, "scroll", Mock(return_value=(check, {})))
    monkeypatch.setattr(beauty, "read", Mock(return_value=before))
    monkeypatch.setattr(beauty.draft, "backup", Mock(side_effect=AssertionError))

    def run():
        opts = {"values": None, **options}
        return beauty.change(st, 1, "clip", action, preview=fields is not None, **opts)

    r = run()
    assert r["beauty"] == before == clip["beauty"]
    assert r["preset"] == "default"
    assert r["status"] == ("verified" if fields is None else "preview")
    assert r.get("changed_fields") == fields
    st.click.assert_not_called()
    st._send.assert_not_called()
    edit.check.return_value = {}
    with pytest.raises(gui.StudioError):
        run()


@pytest.mark.parametrize("options", [{"preview": True}, {"values": {}}, {"field": "tan"}, {"slider_percent": 0}])
def test_status_is_read_only(options):
    with pytest.raises(ValueError):
        beauty.change(None, 1, "clip", "status", **{"values": None, **options})
