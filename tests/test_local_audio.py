import sqlite3
from copy import deepcopy
from types import SimpleNamespace

import pytest

from dji360 import clip_audio, gui, local_audio as audio


def asset():
    return audio.Asset("23", "Extract audio_23", 135000, "track.m4a", "source.mp4")


def test_catalog_is_read_only_and_ignores_invalid_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.draft, "DJI_ROOT", tmp_path)
    assert audio.catalog() == []
    db = tmp_path / "localAudios" / "localAudios.db"
    db.parent.mkdir()
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE localAudioAssetInfo_v1 (audioId, songName, mk_duration, filePath, originalPath)")
    con.execute("INSERT INTO localAudioAssetInfo_v1 VALUES ('23','Extract audio_23',135000,'track.m4a','source.mp4')")
    con.execute("INSERT INTO localAudioAssetInfo_v1 VALUES ('24','second',0,'track.m4a','source.mp4')")
    con.commit()
    con.close()
    original = db.read_bytes()
    assert audio.catalog() == [asset()]
    assert db.read_bytes() == original
    assert asset().info()["seconds"] == 4.5


def test_only_unique_visible_rows_with_paired_buttons():
    boxes = [(137, 132, 426, 196), (394, 154, 414, 174)]
    lines = [("Extractaudio23", (205, 149, 312, 159)), ("00:05", (205, 170, 234, 179))]
    assert audio.match_rows([asset()], boxes, lines) == {asset(): (404, 164)}
    assert not audio.match_rows([asset()], boxes[1:], lines)
    assert not audio.match_rows([asset(), asset()], boxes, lines)
    assert not audio.match_rows([asset()], boxes, [("Extractaudio22", lines[0][1])])
    assert not audio.match_rows([asset()], boxes, [("Extractaudio23", lines[1][1])])


@pytest.mark.parametrize("output,code", [("video", 0), ("audio", 1), ("", 0)])
def test_stream_check_before_opening_picker(monkeypatch, output, code):
    monkeypatch.setattr(audio.media, "source", lambda *_: "file.mp4")
    def probe(cmd, timeout):
        assert "file" in cmd and "mov" in cmd and "a:0" in cmd and timeout == 30
        return SimpleNamespace(returncode=code, stdout=output)
    monkeypatch.setattr(audio.media, "run", probe)
    with pytest.raises(ValueError):
        audio.add_asset(None, 1, "file.mp4")


def example():
    old = {"markers": [], "tracks": [{"type": 1, "clips": [{"type": "PanoramaVideo"}]*2}]}
    new = deepcopy(old)
    clip = dict(type="AudioClip", clip_id="id", timeline=[3, 7.5], source_in=0, source_out=4.5,
                speed=1, file="track.m4a", audio=dict(muted=False, separated=False, extracted=False,
                                                   volume=100, fade_in=0, fade_out=0))
    new["tracks"].append(dict(type=2, volume=1, muted=False, clips=[clip]))
    return old, new


@pytest.mark.parametrize("key,wrong", [("file", "other.m4a"), ("timeline", [0, 4.5]),
                                        ("timeline", [3, 6]), ("source_out", 2), ("source_in", 1)])
def test_insertion_verifies_source_time_and_unchanged_video(key, wrong):
    old, new = example()
    assert audio.inserted(old, new, asset(), 90, 30)
    bad = deepcopy(new)
    bad["tracks"][1]["clips"][0][key] = wrong
    assert not audio.inserted(old, bad, asset(), 90, 30)
    new["tracks"][0]["clips"].pop()
    assert not audio.inserted(old, new, asset(), 90, 30)


def test_separate_soundtrack_must_be_unique_and_long_enough(monkeypatch):
    _, data = example()
    assert clip_audio.target(data, "id")["type"] == "AudioClip"
    with pytest.raises(ValueError):
        clip_audio.target(data, "other")
    monkeypatch.setattr(clip_audio, "read", lambda pid: data)
    data["tracks"][1]["clips"][0]["timeline"] = [5, 6]
    with pytest.raises(ValueError, match="four seconds"):
        clip_audio.mix(None, 1, "id", "fade_in", enabled=True)
    data["tracks"].append(data["tracks"][1])
    with pytest.raises(gui.StudioError):
        clip_audio.target(data, "id")


def layered():
    _, data = example()
    data["tracks"][0]["clips"] = [dict(type="PanoramaVideo", clip_id="v", timeline=[0, 30])]
    data["tracks"][1]["id"] = "music"
    return data


@pytest.mark.parametrize("start,overlap", [(0, True), (90, True), (224, True), (225, False), (500, False)])
def test_check_occupied_intervals_before_add(start, overlap):
    before = layered()
    if overlap:
        with pytest.raises(ValueError, match="allow_overlap"):
            audio.placement(before, start, 30, asset(), False)
    end, occupied = audio.placement(before, start, 30, asset(), overlap)
    assert end == start+135 and occupied == (["music"] if overlap else [])


def test_refuse_extracted_audio_and_beyond_end():
    before = layered()
    with pytest.raises(ValueError, match="fit"):
        audio.placement(before, 766, 30, asset(), True)
    before["tracks"][1]["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError, match="independent"):
        audio.placement(before, 300, 30, asset(), True)


@pytest.mark.parametrize("same_row", [True, False])
@pytest.mark.parametrize("reason", ["ok", "changed", "duplicate", "moved", "muted", "extra"])
def test_verify_one_new_clip_and_every_other_sound(same_row, reason):
    before = layered()
    data = deepcopy(before)
    row = data["tracks"][1]
    clip = dict(row["clips"][0], clip_id="second", timeline=[10, 14.5])
    if same_row:
        row["clips"].append(clip)
    else:
        data["tracks"].append(dict(row, id="effects", clips=[clip]))
    if reason == "changed":
        row["clips"][0]["timeline"] = [2, 6.5]
    elif reason == "duplicate":
        clip["clip_id"] = "v"
    elif reason == "moved":
        clip["timeline"] = [5, 9.5]
    elif reason == "muted":
        data["tracks"][-1]["muted"] = True
    elif reason == "extra":
        row["clips"].append(dict(clip, clip_id="third"))
    assert audio.inserted(before, data, asset(), 300, 30) is (reason == "ok")


def test_return_inserted_clip_when_placed_before_existing_one():
    before = layered()
    before["tracks"][1]["clips"][0]["timeline"] = [11, 15.5]
    data = deepcopy(before)
    row = data["tracks"][1]
    added = dict(row["clips"][0], clip_id="earlier", timeline=[3, 7.5])
    row["clips"].insert(0, added)
    assert audio.inserted(before, data, asset(), 90, 30)
    assert audio.addition(before, data) == (row, added)
