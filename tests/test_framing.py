import pytest
from dji360 import gui, framing as f


def test_native_field_steps():
    assert f.delta("distortion", .35, .50) == -15
    assert f.delta("pitch", -37, 0) == -37
    assert f.delta("roll", 1, 0) == 1
    assert f.delta("yaw", 29.5, 23.5) == 6


@pytest.mark.parametrize("setting,value", [
    ("distortion", 1.15), ("distortion", .004), ("yaw", float("inf")), ("pitch", -100),
    ("roll", 1.2), ("fov", 16), ("fov", None), ("pitch", True)])
def test_bad_values(setting, value):
    with pytest.raises(ValueError):
        f.delta(setting, value, 0)


def test_preset_requires_saved_view_parameters():
    clip = {"keyframes": [{"t": 1.001, "yaw": 11, "pitch": -90, "fov": 138, "distortion": 1}]}
    assert f.verified(clip, 30, 30, "asteroid", None)
    assert not f.verified(clip, 30, 30, "ultra_wide", None)
    assert f.verified(clip, 30, 30, "yaw", 11)
    assert not f.verified(clip, 30, 30, "yaw", 12)
    with pytest.raises(gui.StudioError):
        f.key_at(clip, 31, 30)
    for attr in ({"speed": 2}, {"speed_type": 3}, {"keyframe_groups": [{"id": "test"}]}):
        with pytest.raises(gui.StudioError):
            f.key_at({**clip, **attr}, 30, 30)


def test_selection_requires_matching_visible_headers(monkeypatch):
    from types import SimpleNamespace
    from PIL import Image, ImageDraw

    image = Image.new("L", (640, 480), 25)
    ImageDraw.Draw(image).line((235, 294, 380, 294), fill=238)
    st = SimpleNamespace(shot=lambda: image, rel=lambda item: (0, 0, 400, 200), by_id=lambda name: None)
    headers = [({"box": (x, 297, x+70, 315), "enabled": True, "role": "Button"},
                SimpleNamespace(ClassName="IconTextButton_QML")) for x in (106, 256)]
    monkeypatch.setattr(f.ui, "controls", lambda st: headers)
    clips = [{"type": "PanoramaVideo"}]*2
    assert f.selection(st, clips, 1)[1] == [1]
    with pytest.raises(gui.StudioError):
        f.selection(st, clips[:1], 1)
    with pytest.raises(gui.StudioError):
        f.selection(st, [clips[0], {"type": "VideoClip"}], 1)
