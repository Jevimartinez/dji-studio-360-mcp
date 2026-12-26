import json
import zlib

import pytest

from dji360 import draft


def test_signature_matches_what_load_checks():
    text = draft.dump_signed({"nodes": [{"id": "a", "name": "Lighthouse ⚓"}]})
    doc = json.loads(text)
    body = text[text.index('"data":') + len('"data":'):text.rindex("}")].strip()
    assert format(zlib.crc32(body.encode("utf-8")), "08x") == doc["signature"]
    assert doc["signature_method"] == "crc32"


@pytest.mark.parametrize("k", [{"t": 1.5, "yaw": 30, "pitch": -10, "roll": 5, "fov": 80, "distortion": 0.5, "ease": 1},
                               {"t": 0, "yaw": -170, "pitch": 0, "roll": 0, "fov": 60, "distortion": 1, "ease": 0}])
def test_keyframes_survive_a_round_trip(k):
    back = draft._kf_out(draft._kf_in(k, 2_000_000), 2_000_000)
    for name in ("t", "yaw", "pitch", "roll", "fov", "distortion", "ease"):
        assert back[name] == pytest.approx(k[name], abs=0.01)


def test_unwrap_takes_the_short_way():
    out = draft.unwrap_yaw([{"t": 0, "yaw": 170}, {"t": 1, "yaw": -170}, {"t": 2, "yaw": -100}])
    assert [k["yaw"] for k in out] == [170, 190, 260]


def test_written_clip_reads_back():
    spec = draft.ClipSpec("C:/x.OSV", 10, 14, [{"t": 0, "yaw": 0, "fov": 70, "ease": 1},
                                                {"t": 4, "yaw": 350, "pitch": 10, "fov": 90}])
    cid, nodes = draft._clip_nodes(spec, "track", 0, 4_000_000, 10_000_000, 14_000_000, "asset", "lut")
    doc = {"data": {"nodes": [
        {"__type__": "Draft", "id": "d", "tracks": ["track"], "draft_settings": "s"},
        {"__type__": "DraftSettings", "id": "s", "fps": [30, 1], "ratio": [9, 16]},
        {"__type__": "Track", "id": "track", "type": 1, "clips": [{"id": cid, "s": 0, "e": 4_000_000}]},
        {"__type__": "Asset", "id": "asset", "locator": "C:/x.OSV"}, *nodes]}}
    s = draft.summarize(doc)
    assert s["ratio"] == [9, 16]
    clip = next(n for n in nodes if n["id"] == cid)
    ref = next(f["v"] for f in clip["filters"] if f["k"] == "TransformFilter")
    transform = next(n for n in nodes if n["id"] == ref)
    assert transform["parent_id"] == cid
    assert transform["scale_x"] == transform["scale_y"] == 1
    c = s["tracks"][0]["clips"][0]
    assert c["source_in"] == 10 and c["source_out"] == 14 and c["dlogm_lut"]
    assert [k["yaw"] for k in c["keyframes"]] == [0, -10]  # the short way round
    assert [k["ease"] for k in c["keyframes"]] == [1, 3]
    assert c["log_wheels"] == draft.wheel_values({}, draft.LOG_WHEELS)
    for name, changes in (("PrimaryWheelsFilter", dict(offset_r=.25)),
                          ("LogWheelsFilter", dict(shadow_r=.109999999, midtone_g=-.12, highlights_b=.13,
                                                   offset_r=-.14, shadow_s=.03, midtone_y=-.04))):
        clip["filters"].append({"k": name, "v": name})
        doc["data"]["nodes"].append(dict(id=name, __type__=name, parent_id=cid, **changes))
    updated = draft.summarize(doc)["tracks"][0]["clips"][0]
    assert updated["wheels"]["offset"]["r"] == .25
    log = updated["log_wheels"]
    assert log["offset"]["r"] == -.14 and log["shadow"]["r"] == .11
    assert log["midtone"]["g"] == -.12 and log["highlights"]["b"] == .13
    assert log["shadow"]["s"] == .03 and log["midtone"]["y"] == -.04


class FakeProcess:
    def __init__(self, pid, name, cmdline):
        self.pid, self.info, self.args = pid, {"name": name}, cmdline

    def cmdline(self):
        assert self.info["name"] == "DJI Studio.exe"
        return self.args


def test_helpers_do_not_count_as_dji_studio(monkeypatch):
    exe = "D:/DJI Studio/1.2/DJI Studio.exe"
    procs = [FakeProcess(1, "DJI Studio.exe", [exe, "--type=quicklook"]), FakeProcess(2, "explorer.exe", ["explorer.exe"])]
    monkeypatch.setattr(draft.psutil, "process_iter", lambda attrs=None: iter(procs))
    assert not draft.studio_running()
    procs.append(FakeProcess(3, "DJI Studio.exe", [exe]))
    assert [p.pid for p in draft.studio_processes()] == [3]


def test_clip_and_timeline_markers_use_different_clocks():
    doc = {"data": {"nodes": [
        {"__type__": "Draft", "id": "d", "tracks": ["t"], "marks_id": "m"},
        {"__type__": "Track", "id": "t", "clips": [{"id": "c", "s": 3_000_000, "e": 9_000_000}]},
        {"__type__": "VideoClip", "id": "c", "marks_id": "mc", "filters": [{"k": "SourceRangeFilter", "v": "r"}]},
        {"__type__": "SourceRangeFilter", "id": "r", "source_range": [13_000_000, 19_000_000]},
        {"__type__": "Marks", "id": "m", "marks": [{"id": "a", "n": "one"}]},
        {"__type__": "Marks", "id": "mc", "marks": [{"id": "b", "p": 14_000_000}]}
    ]}}
    first, second = draft.summarize(doc)["markers"]
    assert first["scope"] == "timeline" and first["seconds"] == 0
    assert second["clip_id"] == "c" and second["source_seconds"] == 14 and second["seconds"] == 4
    doc["data"]["nodes"][3]["speed_type"] = 3
    assert draft.summarize(doc)["markers"][1]["seconds"] is None


@pytest.mark.parametrize("mode,name,yaw", [(0, "free view", 20), (1, "direction lock", 35),
                                            (2, "camera view", None), (99, "unknown", None)])
def test_perspective_selects_its_own_channel(mode, name, yaw):
    doc = {"data": {"nodes": [
        {"__type__": "Draft", "id": "d", "tracks": ["t"]},
        {"__type__": "Track", "id": "t", "clips": [{"id": "c", "e": 3_000_000}]},
        {"__type__": "PanoramaVideo", "id": "c", "view_type": mode, "freedom_kfs_id": "f",
         "dir_lock_kfs_id": "l", "viewing_view_id": "v"},
        {"__type__": "PanoramaViewKeyframes", "id": "f", "keyframes": [draft._kf_in({"yaw": 20}, 0)]},
        {"__type__": "PanoramaViewKeyframes", "id": "l", "keyframes": [draft._kf_in({"yaw": 35}, 0)]},
        {"__type__": "PanoramaViewData", "id": "v", "view_param": [0, 0, 0, 60, 1]}
    ]}}
    clip = draft.summarize(doc)["tracks"][0]["clips"][0]
    assert clip["view_mode"] == name
    assert [k["yaw"] for k in clip["keyframes"]] == ([] if yaw is None else [yaw])
    assert "static_view" not in clip


@pytest.mark.parametrize("level", ["off", "default", "high"])
def test_image_inspector_filters(level):
    filters = [{"k": "PanoramaFilter", "v": "pf"}]
    if level != "off":
        filters.append({"k": "DeflickerFilter", "v": "df"})
    doc = {"data": {"nodes": [
        {"__type__": "Draft", "id": "d", "tracks": ["t"]},
        {"__type__": "Track", "id": "t", "clips": [{"id": "c", "e": 3_000_000}]},
        {"__type__": "PanoramaVideo", "id": "c", "filters": filters},
        {"__type__": "PanoramaFilter", "id": "pf", "stitcher_color_adjust": 1, "stitcher_precise": 1,
         "de_distortion": 0, "eis_intrinsic_extrinsic": "private lens data"},
        {"__type__": "DeflickerFilter", "id": "df", "high_level": int(level == "high")}
    ]}}
    result = draft.summarize(doc)
    assert result["tracks"][0]["clips"][0]["image"] == {
        "chromatic_correction": True, "stitching": "high_precision", "composition_correction": True,
        "spherical_correction": False, "deflicker": level}
    assert "private lens data" not in str(result)


def test_process_scan_limits_metadata_and_protects_inaccessible_editors(monkeypatch):
    process = FakeProcess(3, "DJI Studio.exe", [])

    def scan(attrs):
        assert attrs == ["name"]
        return iter([FakeProcess(1, "other.exe", []), process])

    def denied():
        raise draft.psutil.AccessDenied(3)

    monkeypatch.setattr(draft.psutil, "process_iter", scan)
    monkeypatch.setattr(process, "cmdline", denied)
    assert draft.studio_running()

    def gone():
        raise draft.psutil.NoSuchProcess(3)

    monkeypatch.setattr(process, "cmdline", gone)
    assert not draft.studio_running()


def test_outgoing_transition_belongs_to_the_track():
    nodes = [
        {"id": "draft", "__type__": "Draft", "tracks": ["track"]},
        {"id": "track", "__type__": "Track", "clips": [{"id": "a", "e": 3000000},
                                                         {"id": "b", "s": 3000000, "e": 9000000}]},
        {"id": "a", "__type__": "PanoramaVideo", "right_trans": "transition"},
        {"id": "b", "__type__": "PanoramaVideo"},
        {"id": "transition", "__type__": "TransitionClip", "parent_id": "track", "duration": 900000,
         "left_clip": "a", "resource_asset": "resource"},
        {"id": "resource", "__type__": "Asset", "locator": "TR_ShotZoomOutN"},
        {"id": "other", "__type__": "TransitionClip", "parent_id": "other-track"},
    ]
    doc = {"data": {"nodes": nodes}}
    a, b = draft.summarize(doc)["tracks"][0]["clips"]
    assert a["transition_out"] == {"id": "transition", "resource": "TR_ShotZoomOutN",
                                    "seconds": .9, "linked": True}
    assert "transition_out" not in b
    assert draft._outgoing_transitions(nodes, "track", {"a", "b"}) == {"transition"}
    nodes[4]["left_clip"] = "b"
    assert not draft.summarize(doc)["tracks"][0]["clips"][0]["transition_out"]["linked"]
    with pytest.raises(ValueError, match="transition links"):
        draft._outgoing_transitions(nodes, "track", {"a", "b"})


def test_native_titles_have_text_style_and_font_instead_of_a_video_path():
    nodes = [
        {"id": "d", "__type__": "Draft", "tracks": ["track"]},
        {"id": "track", "__type__": "Track", "type": 3, "clips": [{"id": "title", "e": 3000000}]},
        {"id": "title", "__type__": "TextClip", "resource_asset": "family", "text": "Aéreo 360°",
         "filters": [{"k": "TextBasicFilter", "v": "text"}]},
        {"id": "family", "__type__": "Asset", "locator": "Segoe UI"},
        {"id": "text", "__type__": "TextBasicFilter", "parent_id": "title", "font_size": 90,
         "align": 1, "color": [1, 1, 1], "stroke_color": [0, 0, 0, 1]},
    ]
    title = draft.summarize({"data": {"nodes": nodes}})["tracks"][0]["clips"][0]
    assert title["text"] == "Aéreo 360°" and title["timeline"] == [0, 3]
    assert title["font"] == "Segoe UI" and title["file"] is None
    assert title["text_style"] == {"font_size": 90, "align": 1, "color": [1, 1, 1],
                                   "stroke_color": [0, 0, 0, 1]}


def test_separated_audio_uses_percent_and_fades_in_seconds():
    nodes = [
        {"id": "d", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "type": 2, "clips": [{"id": "a", "e": 4500000}]},
        {"id": "a", "__type__": "AudioClip", "metadata_id": "m",
         "filters": [{"k": "AudioBasicFilter", "v": "v"}, {"k": "FadeFilter", "v": "f"}]},
        {"id": "m", "__type__": "Metadata", "entries": {"clip.audioIsFormSeparation": "1"}},
        {"id": "v", "__type__": "AudioBasicFilter", "volume": .75},
        {"id": "f", "__type__": "FadeFilter", "fade_in": 2000000, "fade_out": 1500000},
    ]
    doc = {"data": {"nodes": nodes}}
    audio = draft.summarize(doc)["tracks"][0]["clips"][0]["audio"]
    assert audio == {"muted": False, "volume": 75, "fade_in": 2, "fade_out": 1.5,
                     "separated": False, "extracted": True}
    nodes[4].pop("volume")
    nodes[4]["is_muted"] = True
    audio = draft.summarize(doc)["tracks"][0]["clips"][0]["audio"]
    assert audio["volume"] == 0 and audio["muted"]


def test_autosave_waits_for_newest_file_and_complete_json(tmp_path, monkeypatch):
    monkeypatch.setattr(draft, "draft_dir", lambda pid: tmp_path)
    for n in ("10", "11"):
        (tmp_path / n).mkdir()
    (tmp_path / "10/draft.json").write_text('{"outdated":true}')
    target = tmp_path / "11/draft.json"
    writes = iter(['{"new":', '{"new":true}'])
    monkeypatch.setattr(draft.time, "sleep", lambda delay: target.write_text(next(writes)))
    assert draft.load(42) == (target, {"new": True})


def test_autosave_does_not_fall_back_to_older_generation(tmp_path, monkeypatch):
    monkeypatch.setattr(draft, "draft_dir", lambda pid: tmp_path)
    monkeypatch.setattr(draft.time, "sleep", lambda delay: None)
    for n in ("1", "2"):
        (tmp_path / n).mkdir()
    (tmp_path / "1/draft.json").write_text("{}")
    with pytest.raises(FileNotFoundError):
        draft.load(42)
    (tmp_path / "2/draft.json").write_text("{")
    with pytest.raises(json.JSONDecodeError):
        draft.load(42)


def test_draft_changes_during_read(tmp_path, monkeypatch):
    a, b = tmp_path / "1.json", tmp_path / "2.json"
    a.write_text("{}")
    b.write_text('{"latest":true}')
    reads = iter([a, b, b, b])
    monkeypatch.setattr(draft, "latest_generation", lambda pid: next(reads))
    monkeypatch.setattr(draft.time, "sleep", lambda delay: None)
    assert draft.load(1) == (b, {"latest": True})


def static_clip(offset=None, *, mode=0, keys=False):
    view = {"__type__": "PanoramaViewData", "id": "v", "view_param": [0.1, 0.2, 0, 68, 0.7]}
    if offset is not None:
        view["view_offset"] = offset
    doc = {"data": {"nodes": [
        {"__type__": "Draft", "id": "d", "tracks": ["t"]},
        {"__type__": "Track", "id": "t", "clips": [{"id": "c", "e": 3_000_000}]},
        {"__type__": "PanoramaVideo", "id": "c", "view_type": mode, "freedom_view_id": "v",
         "dir_lock_view_id": "v", "viewing_view_id": "v", "freedom_kfs_id": "k"},
        view,
        {"__type__": "PanoramaViewKeyframes", "id": "k",
         "keyframes": [draft._kf_in({"yaw": 11}, 0)] if keys else []},
    ]}}
    return draft.summarize(doc)["tracks"][0]["clips"][0]


@pytest.mark.parametrize("mode", [0, 1])
def test_static_view_combines_offsets_in_studio_units(mode):
    pose = static_clip([-0.3, 0.1, 0.157079637, 3, 0.10000001], mode=mode)["static_view"]
    assert pose == {"t": 0, "pitch": -11.46, "yaw": 17.19, "roll": 9,
                    "fov": 71, "distortion": 0.8, "ease": 0}
    assert static_clip(mode=mode)["static_view"]["fov"] == 68


def test_keyframes_and_camera_view_do_not_inherit_static_offsets():
    offset = [-0.3, 0.1, 0, 3, 0.1]
    clip = static_clip(offset, keys=True)
    assert clip["keyframes"][0]["yaw"] == 11 and "static_view" not in clip
    assert "static_view" not in static_clip(offset, mode=2)


@pytest.mark.parametrize("offset", [[0, 1], [1, 2, 3, 4, "0.5"], [0, 0, 0, float("nan"), 0], 5])
def test_invalid_static_offsets_cannot_be_used_as_poses(offset):
    assert "static_view" not in static_clip(offset)


@pytest.mark.parametrize("kind", ["VideoClip", "PanoramaVideo"])
def test_color_recovery_is_visible_for_all_video_clips_without_disclosing_files(kind):
    nodes = [
        {"id": "p", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "type": 1, "clips": [{"id": "c", "e": 1000000}]},
        {"id": "c", "__type__": kind, "metadata_id": "m", "filters": []},
        {"id": "m", "__type__": "Metadata", "parent_id": "c", "entries": {"clip.colorRestoreManual": True}},
        {"id": "f", "__type__": "LutRecoveryFilter", "parent_id": "c", "resource_asset": "l",
         "factor": 1.0, "recovery_type": 3},
        {"id": "l", "__type__": "Asset", "type": 17, "scheme": 3,
         "locator": "LOG_CUSTOM/Private.cube", "ref_nodes": ["f"]},
    ]

    def shot():
        return draft.summarize({"data": {"nodes": nodes}})["tracks"][0]["clips"][0]

    assert not shot()["dlogm_lut"] and "log_recovery" not in shot()
    nodes[2]["filters"].append({"k": "LutRecoveryFilter", "v": "f"})
    saved = shot()
    assert saved["dlogm_lut"] and saved["log_recovery"]["custom_id"] == draft.recovery_id(nodes[-1]["locator"])
    assert saved["log_recovery"]["manual"] and saved["log_recovery"]["linked"]
    assert "Private" not in repr(saved)
    nodes[-1].update(scheme=5, locator="LOG_Avata360_DLogM")
    assert shot()["log_recovery"]["profile"] == "LOG_Avata360_DLogM"
    nodes[-1]["ref_nodes"] = []
    assert not shot()["log_recovery"]["linked"]
