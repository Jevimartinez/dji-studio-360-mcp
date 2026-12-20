from copy import deepcopy

import pytest

from dji360 import clip_audio as audio, gui


def fixture():
    sound = dict(volume=100, muted=False, separated=False, extracted=False, fade_in=0, fade_out=0)
    video = dict(type="VideoClip", timeline=[0, 4.5], source_in=0, source_out=4.5, speed=1, speed_type=0,
                 file="test.mp4", clip_id="video", audio=sound)
    old = {"tracks": [{"type": 1, "clips": [video]}], "markers": []}
    new = deepcopy(old)
    new["tracks"][0]["clips"][0]["audio"].update(muted=True, separated=True)
    clip = dict(video, type="AudioClip", clip_id="audio", audio=dict(sound, extracted=True))
    new["tracks"].append(dict(type=2, volume=1, muted=False, clips=[clip]))
    return old, new


def test_separation_requires_muted_source_and_matching_file_and_range():
    before, after = fixture()
    assert audio.extracted(before, after)
    for key, value in (("timeline", [0, 5]), ("source_in", 2), ("file", "other.mp4"), ("clip_id", "video")):
        wrong = deepcopy(after)
        wrong["tracks"][1]["clips"][0][key] = value
        assert not audio.extracted(before, wrong)
    after["tracks"][0]["clips"][0]["audio"]["muted"] = False
    assert not audio.extracted(before, after)


def test_separated_clip_uses_own_id():
    before, after = fixture()
    assert audio.target(before, "video", True)["type"] == "VideoClip"
    assert audio.target(after, "audio")["type"] == "AudioClip"
    with pytest.raises(ValueError):
        audio.target(after, "video")
    with pytest.raises(gui.StudioError):
        audio.target(after, "video", True)
    audio.target(before, "video")["audio"]["volume"] = 42
    with pytest.raises(ValueError):
        audio.target(before, "video", True)


@pytest.mark.parametrize("setting,actual,want", [("volume", 0, 0), ("volume", 60, 60),
                                                  ("fade_in", 2, True), ("fade_out", 2, True)])
def test_mix_verifies_only_one_property(setting, actual, want):
    _, before = fixture()
    after = deepcopy(before)
    assert not audio.confirmed(before, after, setting, want)
    audio.target(after, "audio")["audio"][setting] = actual
    assert audio.confirmed(before, after, setting, want)
    after["markers"].append({"seconds": 0})
    assert not audio.confirmed(before, after, setting, want)


@pytest.mark.parametrize("setting,value,enabled", [
    ("volume", -1, None), ("volume", 101, None), ("volume", None, True),
    ("fade_in", 1, True), ("fade_out", None, None), ("unknown", None, None),
])
def test_bad_arguments_rejected_before_ui(setting, value, enabled):
    with pytest.raises(ValueError):
        audio.mix(None, 1, "test", setting, value, enabled)
