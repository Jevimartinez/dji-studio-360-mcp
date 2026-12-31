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


def test_remove_soundtrack_requires_the_short_audio_menu():
    lines = [("Copiarpropiedades", (10, 10, 140, 20)), ("Pegarpropiedades", (10, 42, 140, 52)),
             ("Eliminarclip", (10, 74, 120, 84)), ("Alt", (172, 12, 190, 18))]
    assert audio.removal_item(lines) == lines[2][1]
    swapped = [(lines[0][0], lines[1][1]), (lines[1][0], lines[0][1]), *lines[2:]]
    for wrong in (lines[1:], swapped, lines+[lines[2]], lines+[("Sustituirclip", (10, 90, 150, 100))]):
        with pytest.raises(gui.StudioError, match="menu"):
            audio.removal_item(wrong)


def test_audio_removal_preview_requires_both_ids_and_independent_track(monkeypatch):
    from unittest.mock import Mock

    _, before = fixture()
    before["tracks"][0]["id"] = "main"
    track = before["tracks"][1]
    track["id"] = "sound"
    backup = Mock()
    monkeypatch.setattr(audio, "read", lambda pid: before)
    monkeypatch.setattr(audio, "Player", lambda *args: None)
    monkeypatch.setattr(audio, "check", lambda *args: None)
    monkeypatch.setattr(audio.draft, "backup", backup)
    with pytest.raises(ValueError, match="independent"):
        audio.remove(None, 1, "sound", "audio")
    track["clips"][0]["audio"]["extracted"] = False
    for tid, cid in (("main", "audio"), ("wrong", "audio"), ("sound", "video")):
        with pytest.raises((ValueError, gui.StudioError)):
            audio.remove(None, 1, tid, cid, True)
    preview = audio.remove(None, 1, "sound", "audio")
    assert preview["status"] == "preview" and preview["timeline"] == [0, 4.5]
    before["markers"].append({"seconds": 1})
    with pytest.raises(ValueError):
        audio.remove(None, 1, "sound", "audio", True)
    backup.assert_not_called()


def test_mix_matches_a_specific_embedded_clip_and_ignores_no_other_changes():
    _, before = fixture()
    video = before["tracks"][0]["clips"][0]
    video["audio"].update(muted=False, separated=False)
    sound = before["tracks"][1]["clips"][0]
    sound["audio"]["extracted"] = False
    second = deepcopy(video)
    second.update(clip_id="second", timeline=[4.5, 9.0])
    before["tracks"][0]["clips"].append(second)
    assert audio.target(before, "second") == second
    assert audio.target(before, "audio") == sound
    assert audio.target(before, "video") == video
    after = deepcopy(before)
    audio.target(after, "second")["audio"]["volume"] = 40
    assert audio.confirmed(before, after, "volume", 40, "second")
    assert not audio.confirmed(before, after, "volume", 40, "video")
    audio.target(after, "audio")["audio"]["volume"] = 40
    assert not audio.confirmed(before, after, "volume", 40, "second")
    with pytest.raises(gui.StudioError):
        audio.target(before, "second", extract=True)
    second["speed"] = 2
    with pytest.raises(gui.StudioError):
        audio.target(before, "second")


def layered():
    _, data = fixture()
    video, audio_row = data["tracks"]
    video["clips"][0]["audio"].update(muted=False, separated=False)
    audio_row["clips"][0]["audio"]["extracted"] = False
    data["tracks"].append(deepcopy(audio_row))
    data["tracks"][2]["clips"][0]["clip_id"] = "other"
    for i, t in enumerate(data["tracks"]):
        t.update(id=f"row{i}", track=i)
    return data


def test_mix_on_a_specific_row_with_identical_files_and_intervals():
    before = layered()
    with pytest.raises(gui.StudioError):
        audio.target(before, "other", segments=True)
    after = deepcopy(before)
    target = audio.target(after, "other", segments=True, layers=True)
    target["audio"]["volume"] = 43
    assert audio.confirmed(before, after, "volume", 43, "other")
    assert not audio.confirmed(before, after, "volume", 43, "audio")
    after["tracks"][1]["clips"][0]["audio"]["volume"] = 42
    assert not audio.confirmed(before, after, "volume", 43, "other")


def test_layer_removal_closes_only_empty_row_and_preserves_surviving_id():
    data = layered()
    result = audio.without_audio(data, 1, 0)
    assert len(result["tracks"]) == 2 and result["tracks"][1] == dict(data["tracks"][2], track=1)
    assert data == layered()
    data["tracks"][1]["clips"].append(dict(data["tracks"][1]["clips"][0], clip_id="b"))
    assert audio.without_audio(data, 1, 1) == layered()


@pytest.mark.parametrize("event", ["closed", "ignored", "saved", "moved", "outline", "frame", "playing", "menu"])
def test_removal_retries_only_for_unchanged_popup_and_selection(monkeypatch, event):
    from unittest.mock import Mock

    from PIL import Image

    st, player = Mock(), Mock()
    area = (180, 400, 391, 500)
    state = (1, 2, None, (1,), (0, 0, 800, 600), (area,))
    player.state = (*state[:-1], ())
    player.frame.side_effect = [5, 6 if event == "frame" else 5]
    player.running.side_effect = [False, event == "playing"]
    popup = Mock(ClassName="QQuickPopupItem")
    st.dialogs.side_effect = [[popup], [popup], [] if event == "closed" else [popup], [popup]]
    st.rel.side_effect = [area, area, (182, 400, 393, 500) if event == "moved" else area]
    image = Image.new("RGB", (800, 600), "white")
    second = image.copy()
    if event == "outline":
        second.putpixel((150, 372), (0, 0, 0))
    st.shot.side_effect = [image, second]
    lines = [("Copy properties", (190, 410, 300, 420)), ("Paste properties", (190, 440, 300, 450)),
             ("Delete clip", (190, 474, 260, 484))]
    st.ocr.side_effect = [lines, lines[:-1] if event == "menu" else lines]
    monkeypatch.setattr(audio.ui, "identity", lambda st: state)
    monkeypatch.setattr(audio, "read", Mock(side_effect=[{}, {"saved": True} if event == "saved" else {}, {}]))
    monkeypatch.setattr(audio.time, "sleep", lambda _: None)
    if event in ("closed", "ignored", "saved"):
        audio.confirm_removal(st, player, {}, 5, (180, 400))
    else:
        with pytest.raises(gui.StudioError):
            audio.confirm_removal(st, player, {}, 5, (180, 400))
    assert st._send.call_count == (2 if event == "ignored" else 1)
    assert all(call.args == (st.hwnd, 225, 479) for call in st._send.call_args_list)
