from types import SimpleNamespace

import numpy as np
import pytest

from dji360 import batch, compose, draft, gui, native, timing
from dji360.compose import Shot


def shot(**kwargs):
    return Shot(file="C:/film.OSV", in_=1, out=3, **kwargs)


def test_matching_short_clip_label():
    assert native._clip_label("VistalibreDJI202611211604290001D.os", "C:/DJI_20261121160429_0001_D.OSV")
    assert not native._clip_label("VistalibreDJI20261121", "C:/DJI_20251015_D.OSV")


def test_multi_subject_seam(monkeypatch):
    def samples(pid, clip):
        return np.linspace(1, 3, 5), np.tile([0, np.radians(179*pid), 0, 60, 0.3], (5, 1))
    monkeypatch.setattr(batch, "read_track", samples)
    clip = shot(track_projects=[1, 2])
    with pytest.raises(ValueError, match="opposite"):
        batch.group_path(clip, "16:9")
    clip = shot(track_projects=[1, 3])
    path = batch.group_path(clip, "16:9")
    assert abs(abs(path[0].view.yaw)-178) < 0.01
    assert path[0].t == 0 and path[-1].t == 2


def test_track_conflicts():
    with pytest.raises(ValueError):
        shot(track_projects=[1, 1])
    with pytest.raises(ValueError):
        shot(track_projects=[1], keyframes=[{"t": 0}])


def stub_media(monkeypatch):
    monkeypatch.setattr(compose.media, "probe", lambda f: SimpleNamespace(path=f, duration=4, video_streams=2))
    monkeypatch.setattr(timing, "beats", lambda *args: {"duration": 12, "accents": [1.5, 3]})


def test_dry_run_never_opens_studio(monkeypatch):
    stub_media(monkeypatch)
    monkeypatch.setattr(gui, "studio", lambda: pytest.fail("unexpected GUI access"))
    clips = [shot(), shot(keyframes=[{"t": 0}, {"t": 1.1}, {"t": 2}])]
    plan = compose.compose(clips, "Park", None, [timing.Speed(t=0, rate=2)], "music.wav", 0, 0.1, 30, True)
    assert plan["final_seconds"] == 2
    assert plan["final_cuts"] == [1]
    assert plan["synced_keys"][0]["to"] == 1.5
    assert not plan["studio_music"]
    assert plan["finish_args"]["music"] == "music.wav"
    assert clips[1].keyframes[1].t == 1.1


def test_vertical_widens_without_stretch(monkeypatch):
    stub_media(monkeypatch)
    versions = compose.variants([shot(keyframes=[{"yaw": 15, "fov": 55}])])
    wide, tall = [specs[0].keyframes[0] for specs, _ in versions.values()]
    assert tall["yaw"] == wide["yaw"] == 15
    assert 55 < tall["fov"] < 95


def test_audio_roundtrip(monkeypatch):
    monkeypatch.setattr(draft.media, "source", lambda path, types: path)
    root = {"__type__": "Draft", "id": "d", "assets": [], "tracks": []}
    nodes = [root]
    track = draft.Soundtrack("C:/music.wav", 1.5, 6)
    draft._add_music(nodes, root, track, 3000000)
    clips = draft.summarize({"data": {"nodes": nodes}})["tracks"][0]["clips"]
    assert clips[0]["source_in"] == 1.5
    assert clips[0]["source_out"] == 4.5
    assert clips[0]["timeline"] == [0, 3]
    with pytest.raises(ValueError):
        draft._add_music(nodes, root, track, 5000000)


def test_copy_suffix_survives_partial_ocr(monkeypatch):
    projects = [SimpleNamespace(id=1, name="Template"), SimpleNamespace(id=2, name="Template" + gui.COPY_SUFFIX)]
    monkeypatch.setattr(draft, "list_projects", lambda: projects)
    def ocr(box, zoom):
        return [("Template-abc" if zoom > 1 else "Template", (400, 400, 500, 410)),
                ("Template", (600, 400, 700, 410))]
    st = SimpleNamespace(ocr=ocr, rect=lambda: (0, 0, 1800, 1280), s=0.4)
    assert [pid for pid, _, _ in gui._cards(st)] == [2, 1]


def test_batch_runs_each_box_then_next_shot(monkeypatch):
    stub_media(monkeypatch)
    st = SimpleNamespace(tabs=lambda: [])
    monkeypatch.setattr(batch.time, "sleep", lambda _: None)
    monkeypatch.setattr(draft, "open_project_ids", lambda: [])
    monkeypatch.setattr(draft, "list_projects", lambda: [])
    ids = iter([8, 9, 10])
    monkeypatch.setattr(gui, "new_project", lambda *args: next(ids))
    monkeypatch.setattr(gui, "open_project", lambda *args: None)
    closed = []
    monkeypatch.setattr(gui, "close_project", lambda st, pid: closed.append(pid))
    monkeypatch.setattr(draft, "write_timeline", lambda *args, **kwargs: None)
    monkeypatch.setattr(native, "smart_track", lambda *args: ({"status": "saved"}, None))
    groups = [{"type": 2, "source_in": 0, "source_out": 4}]
    monkeypatch.setattr(native, "single_clip", lambda pid: {"keyframe_groups": groups})
    first = batch.Selection(file="C:/film.OSV", in_=0, out=2, framing={},
                            boxes=[[0.2, 0.3, 0.5, 0.6], [0.6, 0.6, 0.8, 0.8]])
    second = batch.Selection(file="C:/film.OSV", in_=2, out=4, framing={}, boxes=first.boxes[:1])
    result = batch.track(st, [first, second], "A", None)
    assert result["status"] == "saved" and closed == [8, 9, 10]
    assert [c["track_projects"] for c in result["clips"]] == [[8, 9], [10]]


def test_track_requires_coverage_and_same_file(monkeypatch):
    item = {"file": "C:/film.OSV", "view_mode": "free view", "stabilize": True, "horizon_correct": True,
            "keyframe_groups": [{"type": 2, "source_in": 1, "source_out": 2}]}
    monkeypatch.setattr(draft, "load", lambda pid: (None, {}))
    monkeypatch.setattr(draft, "summarize", lambda doc: {"tracks": [{"clips": [item]}]})
    with pytest.raises(ValueError, match="continuous"):
        batch.read_track(1, shot())
    item["file"] = "C:/different.OSV"
    with pytest.raises(ValueError, match="Source"):
        batch.read_track(1, shot())
