import pytest
from PIL import Image, ImageDraw

from dji360 import gui, playback


def test_timeline_edges_use_all_tracks_and_rational_fps():
    fps, edges = playback.timing({"fps": [30000, 1001], "tracks": [
        {"clips": [{"timeline": [0, 3.003]}, {"timeline": [3.003, 9.009]}]},
        {"clips": [{"timeline": [1.001, 3.003]}]}]})
    assert edges == [0, 30, 90, 270]
    assert playback.target("next_cut", None, None, 30, fps, edges) == 90
    assert playback.target("previous_cut", None, None, 90, fps, edges) == 30
    assert playback.target("seek", None, 9.009, 0, fps, edges) == 270
    assert playback.target("step", -10, None, 270, fps, edges) == 260


@pytest.mark.parametrize("command,frame,seconds", [
    ("seek", None, None), ("seek", 5, 1), ("seek", 271, None), ("step", -1, None),
    ("pause", 1, None), ("play", None, 0), ("seek", None, float("nan")), ("unknown", None, None)])
def test_invalid_motion(command, frame, seconds):
    with pytest.raises(ValueError):
        playback.target(command, frame, seconds, 0, 30, [0, 270])


def test_button_identification():
    im = Image.new("L", (24, 24), 30)
    draw = ImageDraw.Draw(im)
    with pytest.raises(gui.StudioError):
        playback.playing(im, (12, 12), 1)
    draw.rectangle((6, 4, 9, 20), fill=240)
    draw.rectangle((14, 4, 17, 20), fill=240)
    assert playback.playing(im, (12, 12), 1)
    draw.polygon([(5, 3), (20, 12), (5, 21)], fill=240)
    assert not playback.playing(im, (12, 12), 1)


@pytest.mark.parametrize("enabled,box,count", [
    (True, (80, 874, 89, 1259), 1), (False, (80, 874, 89, 1259), 2),
    (False, (80, 874, 89, 1259), 0), (False, (80, 874, 89, 1259), 1),
    (False, (80, 874, 98, 1259), 1), (False, (81, 80, 90, 500), 1),
    (False, (2, 874, 11, 1259), 1)])
def test_source_preview_requires_one_disabled_visible_playhead(enabled, box, count):
    from types import SimpleNamespace
    control = SimpleNamespace(ClassName="FrameIndicator_QML")
    items = [({"role": "Button", "enabled": enabled, "box": box}, control)]*count
    if not enabled and count == 1 and box == (80, 874, 89, 1259):
        assert playback.ruler_point(items, (2275, 1280)) == (84, 879)
    else:
        with pytest.raises(gui.StudioError):
            playback.ruler_point(items, (2275, 1280))


def test_library_preview_reuses_editor_but_has_inactive_playhead(monkeypatch):
    from unittest.mock import Mock

    st, player = Mock(), playback.Player.__new__(playback.Player)
    player.st, player.pid, player.state = st, 22, "editor"
    player.box, player.slider = (0, 0, 300, 10), Mock(IsEnabled=True, IsOffscreen=False)
    player.indicator = Mock(IsEnabled=False)
    st.rel.return_value = player.box
    monkeypatch.setattr(playback.ui, "editor", Mock(return_value="editor"))
    monkeypatch.setattr(playback, "visible_players", Mock(return_value=["editor_render"]))
    with pytest.raises(gui.StudioError, match="library preview"):
        player.check()
    player.indicator.IsEnabled = True
    player.check()


def test_return_waits_for_playhead_to_be_enabled_in_same_render_window(monkeypatch):
    from unittest.mock import Mock

    st = Mock(s=.4)
    st.shot.return_value.size = (2275, 1280)
    monkeypatch.setattr(playback.ui, "editor", Mock(return_value="same"))
    monkeypatch.setattr(playback, "visible_players", Mock(return_value=["editor_render"]))
    monkeypatch.setattr(playback.draft, "load", Mock(return_value=(None, None)))
    monkeypatch.setattr(playback.draft, "summarize", Mock(return_value={}))
    monkeypatch.setattr(playback, "timing", Mock())
    monkeypatch.setattr(playback.time, "sleep", Mock())

    def playhead(enabled):
        handle = Mock(ClassName="FrameIndicator_QML", IsEnabled=enabled)
        return [({"role": "Button", "enabled": enabled, "box": (180, 874, 189, 1259)}, handle)]

    controls = Mock(side_effect=[playhead(False)]*4+[playhead(True)]*2)
    monkeypatch.setattr(playback.ui, "controls", controls)
    playback.return_to_timeline(st, 22)
    assert controls.call_count == 5
    playback.return_to_timeline(st, 22)
    st.click.assert_called_once_with(184, 879)
    with pytest.raises(gui.StudioError):
        playback.indicator(playhead(True)+playhead(False))


def test_return_to_timeline_requires_unchanged_source_and_editor(monkeypatch):
    from unittest.mock import Mock
    st = Mock(s=.4)
    monkeypatch.setattr(playback.ui, "editor", Mock(return_value="unchanged"))
    monkeypatch.setattr(playback, "visible_players", Mock(side_effect=[["mediaPreview_render"], ["editor_render"]]))
    monkeypatch.setattr(playback.draft, "load", Mock(return_value=(None, None)))
    monkeypatch.setattr(playback.draft, "summarize", Mock(return_value={}))
    monkeypatch.setattr(playback, "timing", Mock())
    monkeypatch.setattr(playback.ui, "controls", Mock())
    monkeypatch.setattr(playback, "ruler_point", Mock(return_value=(84, 879)))
    with pytest.raises(gui.StudioError):
        playback.return_to_timeline(st, 7)
    with pytest.raises(ValueError):
        playback.playback(st, 7, "timeline", frame=0)
    st.click.assert_not_called()
