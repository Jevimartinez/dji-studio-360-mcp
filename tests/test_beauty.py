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
