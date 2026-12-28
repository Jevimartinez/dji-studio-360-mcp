from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import clip_badges as cb, gui


def scene(monkeypatch, *, flat=False, speed=.5):
    st = Mock()
    st.shot.return_value = Image.new("RGB", (1920, 1032))
    monkeypatch.setattr(cb.effects, "catalog", lambda _: [dict(name="Videotape", preset="FT_OldVhs")])
    clip = dict(type="VideoClip" if flat else "PanoramaVideo", view_mode="free view", speed_type=1,
                speed=speed, effect=dict(enabled=True, linked=True, preset="FT_OldVhs"),
                dashboard=dict(enabled=True, linked=True, template="general"))
    buttons = [dict(enabled=i != 4, box=(106+100*i, 839, 203+100*i, 853))
               for i in range(int(flat), 5)]
    return st, clip, buttons


def read(st, clip, buttons):
    return cb.locate(st, buttons, [clip], 0, [buttons[0]["box"]])


@pytest.mark.parametrize("flat", [True, False])
def test_badges_use_each_shots_own_labels(monkeypatch, flat):
    st, clip, buttons = scene(monkeypatch, flat=flat)
    words = ["Vista libre", "EfectosVideotape", "PaneldeinstrumentosGeneral", "Velocidad05x"]
    st.ocr.side_effect = [[(word, ())] for word in words[int(flat):]]
    result = read(st, clip, buttons)
    assert list(result) == ["video", "effects", "dashboard", "speed"][int(flat):]
    assert result["effects"] == (buttons[int(not flat)]["box"], False)
    assert st.ocr.call_count == len(buttons)-1


def test_do_not_guess_a_clipped_name_or_disabled_effect(monkeypatch):
    st, clip, buttons = scene(monkeypatch)
    clip["effect"]["enabled"] = False
    st.ocr.side_effect = [[(word, ())] for word in ["Free View", "Effects Videotape", "Dashboard G...", "Speed 5x"]]
    assert list(read(st, clip, buttons)) == ["video"]


def test_duplicate_labels_wrong_clip_and_missing_terminator(monkeypatch):
    st, clip, buttons = scene(monkeypatch)
    st.ocr.return_value = [("Effects Videotape", ())]
    with pytest.raises(gui.StudioError, match="Ambiguous"):
        read(st, clip, buttons)
    with pytest.raises(gui.StudioError, match="match timeline"):
        read(st, clip, buttons[:-1])
    with pytest.raises(gui.StudioError, match="match timeline"):
        cb.locate(st, buttons, [clip], 0, [buttons[1]["box"]])


def test_moved_badge_never_receives_click():
    obj = Mock()
    obj.read.side_effect = [dict(video=((106, 839, 165, 853), False)), {}]
    with pytest.raises(gui.StudioError, match="Studio changed"):
        cb.Badges.open(obj, "video")
    obj.st._send.assert_not_called()


@pytest.mark.parametrize("code,label", [
    (1, "Personalizado"), (2, "Montaje"), (3, "Momento heroico"), (4, "Tiempo bala"),
    (5, "Saltar"), (6, "Entrada rápida"), (7, "Salida rápida")
])
def test_variable_speed_badge_matches_full_preset_or_selected_handle(monkeypatch, code, label):
    st, clip, buttons = scene(monkeypatch)
    clip.update(speed_type=3, curve_type=code, curve_speeds=[dict(t=0, rate=1), dict(t=8, rate=1)])
    for name in (label, "Personalizado"):
        st.ocr.side_effect = [[], [], [], [("Velocidadvariable"+name, ())]]
        assert list(read(st, clip, buttons)) == ["speed"]
    st.ocr.side_effect = [[], [], [], [("Velocidadvariable"+label[:3]+"...", ())]]
    assert read(st, clip, buttons) == {}


@pytest.mark.parametrize("choices,expected", [
    ([True, False], "jump"), ([False, True], "custom"), ([True, True], None), ([False, False], None)
])
def test_saved_preset_is_distinct_from_highlighted_tile(monkeypatch, choices, expected):
    from dji360 import speed_graph

    monkeypatch.setattr(cb.ui, "_preset_point", Mock(return_value=(123, 123)))
    monkeypatch.setattr(cb.ui, "preset_active", Mock(side_effect=choices))
    if expected is None:
        with pytest.raises(gui.StudioError):
            speed_graph.highlighted_preset(None, [], "jump", .4)
    else:
        assert speed_graph.highlighted_preset(None, [], "jump", .4) == expected
