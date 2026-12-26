from types import SimpleNamespace

import pytest

from dji360 import diagnostics, export_controls, gui


@pytest.mark.parametrize("name", ["", " ", ".mp4", "..", "aux.mp4", "CON.MP4", "Com1.bak",
                                  "COM¹", "a:b", "a/b", r"a\b", "name.", "x\n", "a"*236])
def test_export_name_rejects_ambiguous_destinations(name):
    with pytest.raises(ValueError):
        gui.export_name(name, [])


def test_separate_preferences_and_queued_names(tmp_path, monkeypatch):
    normal, pano = tmp_path / "normal", tmp_path / "360"
    normal.mkdir()
    pano.mkdir()
    monkeypatch.setattr(gui.draft, "DJI_ROOT", tmp_path)
    (tmp_path / "setting.ini").write_text(
        f'key_export_folder={normal}\nkey_export_pano_folder="{pano}"\n', encoding="utf-8")
    assert gui.export_folder() == normal
    assert gui.export_folder(panorama=True) == pano
    (pano / "Cámara.mp4").touch()
    (normal / "Cámara (2).mp4").mkdir()
    queued = [normal / "CÁMARA (3).mp4"]
    assert gui.export_name("Cámara.MP4", [normal, pano], queued) == "Cámara (4)"


def test_submit_once_even_on_timeout(monkeypatch):
    calls = []
    st = SimpleNamespace(_target=lambda: 55, _send=lambda *a: calls.append(a), rel=lambda c: (30, 60, 40, 70), dialogs=lambda: [1])
    monkeypatch.setattr(gui, "_export_surface", lambda s: (55, SimpleNamespace(IsEnabled=True)))
    monkeypatch.setattr(gui, "_export_open", lambda s: True)
    monkeypatch.setattr(gui.time, "sleep", lambda t: None)
    with pytest.raises(gui.StudioError, match="unconfirmed"):
        gui._submit_export(st)
    assert calls == [(55, 35, 65)]


def test_cancel_refuses_another_popup(monkeypatch):
    st = SimpleNamespace(overlay=lambda: 42, dialogs=lambda: [1, 2])
    monkeypatch.setattr(gui, "_confirm", lambda s: (1, 2))
    with pytest.raises(gui.StudioError, match="one export"):
        gui.cancel_export_dialog(st)


def test_cancel_fallback_only_messages_studio_overlay(monkeypatch):
    events = []
    st = SimpleNamespace(hwnd=55, dialogs=lambda: [1] if len(events) < 7 else [], overlay=lambda: None)
    monkeypatch.setattr(gui, "_export_open", lambda s: True)
    monkeypatch.setattr(gui, "_export_surface", lambda s: (42, 1))
    monkeypatch.setattr(gui, "_user32", SimpleNamespace(PostMessageW=lambda *a: events.append(a)))
    monkeypatch.setattr(gui.time, "sleep", lambda t: None)
    gui.cancel_export_dialog(st)
    assert [(h, msg) for h, msg, *_ in events] == [(42, m) for m in (256, 257, 7, 256, 257, 256, 257)]


@pytest.mark.parametrize("values,selected", [
    (["Cronología completa", "Un único clip"], True),
    (["Varios clips individuales"], False),
    (["Partial timeline", "Multiple individual clips"], False),
    (["Single clip"], True),
    ([], False),
])
def test_export_scope_must_match_selection(values, selected):
    with pytest.raises(gui.StudioError, match="range and method"):
        export_controls.scope(values, selected)


def test_native_export_scope_ocr():
    assert export_controls.scope(["Cronologíacompleta", "Unúnicoclip"], False) == ("timeline", "single_clip")
    assert export_controls.scope(["Variosclipsindividuales"], True) == ("selected_clip", "individual_clips")
    assert export_controls.scope(["Multiple individual clips"], True)[0] == "selected_clip"


@pytest.mark.parametrize("states,resolution", [
    ((0, 1), "1080P-1920x1080"), ((0, 1), "4K"), ((1, 1), "4K-3840x1920"),
    ((0, 0), "8K-7680x3840"), ((1, 0), "4K-3840x1920"),
])
def test_panorama_guard_refuses_ambiguous_types_or_dimensions(states, resolution):
    with pytest.raises(gui.StudioError):
        gui.check_export_type(*states, True, resolution)


def test_native_export_ratio_and_type():
    gui.check_export_type(0, 1, True, "4K - 3840 × 1920")
    gui.check_export_type(0, 1, True, "8K-7776x3888")
    gui.check_export_type(1, 0, False, "1080P-1920x1080")


def test_switch_guard_rejects_an_unrelated_change(monkeypatch):
    state = [1, 0, 1, 0, 0]

    def change(*_):
        state[2] = 0
        state[3] = 1

    switch = SimpleNamespace(IsEnabled=True)
    st = SimpleNamespace(s=.4, rel=lambda item: (20, 30, 44, 44) if item is switch else (0, 0, 100, 100),
                         _send=change)
    monkeypatch.setattr(gui, "_activate_export", lambda s: None)
    monkeypatch.setattr(gui, "_form", lambda s: (None, {}))
    monkeypatch.setattr(export_controls, "_scroll", lambda *args: None)
    monkeypatch.setattr(gui, "_export_surface", lambda s: (55, None))
    monkeypatch.setattr(export_controls, "switches", lambda s: ([switch]*5, state.copy()))
    monkeypatch.setattr(gui.time, "sleep", lambda t: None)
    with pytest.raises(gui.StudioError, match="confirm"):
        export_controls.configure(st, False, None)


@pytest.mark.parametrize("kwargs", [
    {"job": 0}, {"job": -1}, {"job": "1 or 1=1"}, {"job": True}, {"job": 2**63},
    {"limit": 101}, {"limit": 0}, {"limit": "10"},
])
def test_export_query_rejects_invalid_input(kwargs):
    with pytest.raises(ValueError):
        gui.export_jobs(**kwargs)


def test_historical_job_and_file_are_independent(tmp_path, monkeypatch):
    file = tmp_path / "example.mp4"
    sql = []
    def query(statement):
        sql.append(statement)
        if statement.startswith("pragma"):
            return []
        return [(7, str(file), 2, 0, 0, 0)]
    monkeypatch.setattr(gui.draft, "_db_rows", query)
    missing = gui.wait_export(7, 0)
    assert missing["status"] == "done" and not missing["local_file_available"]
    assert "where id=7 " in sql[-1]
    file.write_bytes(b"")
    assert gui.export_jobs(job=7)[0]["local_file_available"]


def test_queue_avoids_relative_and_unc_files(monkeypatch):
    rows = [(1, r"\\server\share\output.mp4", 1, 0), (2, "relative.mp4", 99, 0)]
    monkeypatch.setattr(gui.draft, "_db_rows", lambda q: [] if q.startswith("pragma") else [(*r, 0, 0) for r in rows])
    monkeypatch.setattr(gui.Path, "is_file", lambda p: pytest.fail("unexpected path probe"))
    first, second = gui.export_jobs()
    assert first["status"] == "exporting" and second["status"] == "state 99"
    assert not first["local_file_available"] and not second["local_file_available"]


def test_selected_output_is_a_folder_with_one_clip(tmp_path, monkeypatch):
    folder = tmp_path / "View"
    folder.mkdir()
    file = folder / "View_clip1.mp4"
    file.touch()
    assert gui.export_name("View", [tmp_path]) == "View (2)"

    def query(statement):
        if statement.startswith("pragma"):
            return [(1, "isMultiFragment"), (2, "fragmentCount")]
        return [(9, str(folder), 2, 0, 1, 1), (8, str(folder), 2, 0, 1, 2)]

    monkeypatch.setattr(gui.draft, "_db_rows", query)
    single, multi = gui.export_jobs()
    assert single["output"] == str(file) and single["local_file_available"]
    assert single["output_folder"] == str(folder) and single["fragment_count"] == 1
    assert multi["output"] == str(folder) and not multi["local_file_available"]


def test_filter_only_the_known_task_panel_on_the_original_overlay():
    marker = SimpleNamespace(AutomationId="globalExportButtonEntrance", ControlTypeName="TabItemControl")
    bar = SimpleNamespace(ControlTypeName="TabControl", GetChildren=lambda: [marker])
    panel = SimpleNamespace(ClassName="QQuickPopupItem", GetChildren=lambda: [bar])
    other = SimpleNamespace(ClassName="QQuickPopupItem", GetChildren=lambda: [])
    st = SimpleNamespace(_export_queue=9, overlay=lambda: 9, dialogs=lambda: [panel, other])
    assert gui._export_dialogs(st) == [other]
    st._export_queue = 8
    assert gui._export_dialogs(st) == [panel, other]
    st._export_queue = 9
    marker.AutomationId = "unexpected"
    assert gui._export_dialogs(st) == [panel, other]


def test_reject_unverified_clip_panorama():
    with pytest.raises(ValueError, match="regular video"):
        gui.start_export(None, 1, None, True, None, None, None, clip_id="example")


def test_watermark_requires_regular_export():
    with pytest.raises(ValueError, match="watermark"):
        gui.start_export(None, 1, None, False, None, None, None, clip_id="test", watermark=True)
    with pytest.raises(ValueError, match="watermark"):
        gui.start_export(None, 1, None, True, None, None, None, watermark=True)
    with pytest.raises(ValueError, match="watermark"):
        export_controls.inspect(None, 1, None, watermark=True, panorama=True)


def test_native_switch_clicks_are_bound_to_the_visible_form(monkeypatch):
    state = [1, 0, 1, 0, 0]
    target = SimpleNamespace(IsEnabled=True)
    monkeypatch.setattr(gui, "_activate_export", lambda s: None)
    st = SimpleNamespace(s=.4, rel=lambda item: (120, 230, 144, 244) if item is target else (0, 0, 100, 100))
    monkeypatch.setattr(gui, "_export_surface", lambda s: (55, None))
    monkeypatch.setattr(gui, "_form", lambda s: (None, {}))
    monkeypatch.setattr(export_controls, "_scroll", lambda *args: None)
    monkeypatch.setattr(export_controls, "switches", lambda s: ([target]*5, state.copy()))
    with pytest.raises(gui.StudioError, match="moved"):
        export_controls.configure(st, None, None, True)
    assert state == [1, 0, 1, 0, 0]


def test_remembered_batch_method_is_distinct_from_selected_shot():
    assert export_controls.scope(["Cronologíacompleta", "Variosclipsindividuales"], False) == (
        "timeline", "individual_clips")


@pytest.mark.parametrize("fmt,want,ok", [
    ("yuv420p10le", True, True), ("yuv420p", False, True), ("yuv420p", True, False),
    ("yuv420p10le", False, False), ("", False, False), ("p010le", True, True),
])
def test_export_bit_depth_from_the_actual_stream(fmt, want, ok):
    stream = {"pix_fmt": fmt, "duration": "3", "r_frame_rate": "30/1"}
    assert bool(diagnostics.check_video(stream, False, 3, want)["issues"]) != ok


@pytest.mark.parametrize("args", [
    (False, None, "quality", None),
    (True, None, "high", None),
    (True, False, "speed", "top"),
    (None, True, None, "invalid"),
])
def test_export_submenus_require_enabled_parents(args):
    with pytest.raises(ValueError):
        export_controls.validate_options(*args)


def test_export_choices_have_unambiguous_labels():
    from dji360.labels import LABELS
    for options in (export_controls.POSITIONS, export_controls.PRIORITIES):
        for value in options:
            for label in LABELS[f"export {value}"]:
                assert export_controls._identify(options, label) == value
        with pytest.raises(gui.StudioError, match="Unrecognized"):
            export_controls._identify(options, "unknown")


def test_preview_restores_both_submenus(monkeypatch):
    state = {export_controls.PRIORITIES: "speed", export_controls.POSITIONS: "bottom_right"}
    before = state.copy()
    monkeypatch.setattr(gui, "_export_surface", lambda s: (55, None))
    monkeypatch.setattr(export_controls, "_scroll", lambda *args: None)
    monkeypatch.setattr(export_controls, "_choice", lambda s, options: (state[options], None))
    monkeypatch.setattr(export_controls, "_select", lambda s, options, value: state.update({options: value}))
    assert export_controls.advanced(None, "quality", "top_left", preview=True) == {
        "noise_priority": "quality", "watermark_position": "top_left"}
    assert state == before


def test_export_waits_for_a_transient_dialog_without_dismissing_it(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(gui.draft, "open_project_ids", lambda: [9])
    monkeypatch.setattr(gui.time, "sleep", lambda _: None)
    dialogs = Mock(side_effect=[[object()], [object()], [], []])
    gui._wait_export_ready(SimpleNamespace(dialogs=dialogs), 9)
    assert dialogs.call_count == 4
    with pytest.raises(gui.StudioError, match="dialog"):
        gui._wait_export_ready(SimpleNamespace(dialogs=lambda: [object()]), 9)
    with pytest.raises(gui.StudioError, match="other project"):
        gui._wait_export_ready(None, 12)
    monkeypatch.setattr(gui.draft, "open_project_ids", Mock(side_effect=[[9], [10]]))
    with pytest.raises(gui.StudioError, match="changed"):
        gui._wait_export_ready(SimpleNamespace(dialogs=lambda: []), 9)


@pytest.mark.parametrize("index,seconds", [(0, 4), (1, 31.733), (2, 3)])
def test_preview_preserves_mixed_track_and_identifies_one_clip(monkeypatch, index, seconds):
    from unittest.mock import Mock

    clips = [{"type": kind, "clip_id": str(i), "timeline": span} for i, (kind, span) in enumerate([
        ("VideoClip", [0, 4]), ("PanoramaVideo", [4, 35.733]), ("VideoClip", [35.733, 38.733])])]
    old = {"tracks": [{"clips": clips}]}
    state = (1, 2, None, (9,))
    monkeypatch.setattr(export_controls, "Player", lambda *args: SimpleNamespace(running=lambda: False, state=state))
    monkeypatch.setattr(gui.draft, "load", lambda pid: (None, old))
    monkeypatch.setattr(gui.draft, "summarize", lambda doc: doc)
    invoke, cancel = Mock(), Mock()
    monkeypatch.setattr(export_controls.clip_menu, "invoke", invoke)
    monkeypatch.setattr(export_controls.ui, "identity", lambda st: state)
    monkeypatch.setattr(export_controls.ui, "editor", lambda *args: state)
    monkeypatch.setattr(export_controls, "switches", lambda st: ([], [1, 0, 1, 0, 0]))
    monkeypatch.setattr(export_controls, "configure", lambda *args: None)
    monkeypatch.setattr(export_controls, "read", lambda st, selected, **kw: {"selected": selected})
    monkeypatch.setattr(gui, "cancel_export_dialog", cancel)
    result = export_controls.inspect(None, 9, str(index))
    assert result["selected"] and result["timeline_seconds"] == seconds
    invoke.assert_called_once_with(None, 9, old, str(index), "export selected clips")
    cancel.assert_called_once_with(None)


@pytest.mark.parametrize("clip_id,panorama,watermark", [
    ("abc", False, False), (None, True, None), (None, False, True),
])
def test_batch_rejects_conflicting_options_before_opening_studio(clip_id, panorama, watermark):
    with pytest.raises(ValueError):
        gui.start_export(None, 1, None, panorama, None, None, None, clip_id=clip_id,
                         individual_clips=True, watermark=watermark)
    with pytest.raises(ValueError):
        export_controls.inspect(None, 1, clip_id, individual_clips=True, panorama=panorama, watermark=watermark)


def test_batch_preserves_order_and_checks_track():
    first = {"clip_id": "A", "type": "PanoramaVideo", "timeline": [0, 3.333]}
    second = {"clip_id": "B", "type": "VideoClip", "timeline": [3.333, 7.5]}
    def plan(*tracks):
        return export_controls.batch_plan({"tracks": [{"clips": clips} for clips in tracks]})

    assert plan([first, second], []) == [
        {"clip_id": "A", "expected_seconds": 3.333}, {"clip_id": "B", "expected_seconds": 4.167}]
    for rows in [([],), ([first], [second]), ([second, first],), ([first, dict(second, clip_id="A")],),
                 ([dict(first, type="AudioClip")],), ([first]*(export_controls.MAX_BATCH+1),)]:
        with pytest.raises(gui.StudioError):
            plan(*rows)


def test_pending_batch_reserves_the_entire_folder_name():
    assert gui.export_name("Draft.v2", [], ["Draft.v2"]) == "Draft.v2 (2)"


def test_batch_status_tracks_each_expected_file(tmp_path, monkeypatch):
    folder = tmp_path / "View"
    folder.mkdir()
    outputs = [folder / f"View_clip{i}.mp4" for i in range(1, 4)]
    def query(statement):
        if statement.startswith("pragma"):
            return [(1, "isMultiFragment"), (2, "fragmentCount")]
        return [(8, str(folder), 2, 0, 1, 3)]

    monkeypatch.setattr(gui.draft, "_db_rows", query)
    for path in (outputs[0], outputs[2], folder / "unrelated.mp4"):
        path.write_bytes(b"a"*40000)
    item = gui.export_jobs(job=8)[0]
    assert not item["local_file_available"] and item["status"] == "done"
    assert item["outputs"] == [str(path) for path in outputs]
    outputs[1].write_bytes(b"a"*40000)
    item = gui.export_jobs(job=8)[0]
    assert item["local_file_available"] and item["size_mb"] == 0.1
    assert "outputs" not in gui.export_jobs()[0]


@pytest.mark.parametrize("count", [-1, 0, 101, 2**40, None, "1"])
def test_malformed_batch_does_not_probe_paths(count, monkeypatch):
    monkeypatch.setattr(gui.draft, "_db_rows", lambda q: [] if q.startswith("pragma") else [
        (9, "C:/sample", 2, 0, 1, count)])
    monkeypatch.setattr(gui, "_output_size", lambda p: pytest.fail("unexpected path probe"))
    assert not gui.export_jobs(job=9)[0]["local_file_available"]


def test_batch_verification_reports_each_issue_and_continues(monkeypatch):
    calls = []
    def verify(path, panorama, seconds, ten_bit):
        calls.append((path, panorama, seconds, ten_bit))
        if path == "file2":
            raise ValueError("Unreadable")
        return {"issues": ["Short"] if path == "file1" else []}

    monkeypatch.setattr(diagnostics, "verify", verify)
    job = {"output_folder": "batch", "fragment_count": 3, "outputs": ["file1", "file2", "file3"],
           "clips": [{"clip_id": str(i), "expected_seconds": i} for i in range(1, 4)]}
    result = diagnostics.verify_job(job, False, True)
    assert calls == [(f"file{i}", False, i, True) for i in range(1, 4)]
    assert result["issues"] == ["Clip 1: Short", "Clip 2: Could not verify output: Unreadable"]
    assert result["clips"][2]["clip_id"] == "3" and not result["clips"][2]["issues"]
    with pytest.raises(ValueError, match="count"):
        diagnostics.verify_job(dict(job, outputs=["file1"]))


@pytest.mark.parametrize("rate,mbps", [
    ("custom", None), ("high", 12), (None, 0), (None, -1), (None, True), (None, 2.5), ("Export", None),
])
def test_bitrate_validation_precedes_ui(rate, mbps):
    with pytest.raises(ValueError):
        gui.start_export(None, 1, None, False, None, None, rate, bitrate_mbps=mbps)
    with pytest.raises(ValueError):
        export_controls.inspect(None, 1, None, bitrate=rate, bitrate_mbps=mbps)


@pytest.mark.parametrize("text,mode", [
    ("Alta", "high"), ("High", "high"), ("Recomendada", "recommended"),
    ("Baja", "low"), ("Custom", "custom"),
])
def test_bitrate_names(text, mode):
    assert export_controls.bitrate_mode(text) == mode


@pytest.mark.parametrize("target", [1, 18, 30, 50, 51])
def test_slider_confirms_exact_value_or_stops(monkeypatch, target):
    value, points = [30], []
    def send(over, x, y):
        assert over == 81 and 100 < x < 238 and y == 46
        points.append(x)
        value[0] = 1 + round(max(0, min(1, (x-105)/128))*49)

    monkeypatch.setattr(gui, "choose", lambda *args: "Custom")
    monkeypatch.setattr(gui, "_export_surface", lambda st: (81, None))
    monkeypatch.setattr(gui.time, "sleep", lambda _: None)
    monkeypatch.setattr(export_controls, "bitrate_slider", lambda st: (value[0], (100, 40, 238, 52)))
    st = SimpleNamespace(_send=send)
    if target > 50:
        with pytest.raises(gui.StudioError, match="could not select"):
            export_controls.set_bitrate(st, None, target)
    else:
        export_controls.set_bitrate(st, None, target)
        assert value[0] == target
    assert len(set(points)) == len(points) <= 8


@pytest.mark.parametrize("size,fps", [
    ("27K", 30), ("Export", None), ("1080P", 29), (None, 0), (None, True), ("8K", 60.0),
])
def test_export_format_rejects_ambiguous_values_before_opening_studio(size, fps):
    with pytest.raises(ValueError):
        gui.start_export(None, 1, None, False, size, fps, None)
    with pytest.raises(ValueError):
        export_controls.inspect(None, 1, None, resolution=size, fps=fps)


def test_combined_settings_must_match_after_other_selections():
    fields = {"resolution": "2.7K-2688x1512", "frame rate": "50fps"}
    export_controls.check_format(fields, "2.7k", 50)
    with pytest.raises(gui.StudioError, match="resolution"):
        export_controls.check_format(fields, "4K", 50)
    with pytest.raises(gui.StudioError, match="frame rate"):
        export_controls.check_format(fields, "2.7K", 60)


@pytest.mark.parametrize("batch", [True, False])
def test_finished_export_compares_stream_against_dialog(monkeypatch, batch):
    stream = {"width": 1920, "height": 1080, "r_frame_rate": "30/1"}
    monkeypatch.setattr(diagnostics, "verify", lambda *args: {"stream": stream, "issues": []})
    job = {"output": "test", "settings": {"resolution": "2.7K-2688x1512", "frame rate": "50fps"}}
    if batch:
        job.update(output_folder="test", fragment_count=2, outputs=["one", "two"])
    report = diagnostics.verify_job(job)
    assert len(report["issues"]) == (4 if batch else 2)
    assert "Dimensions" in report["issues"][0] and "Frame rate" in report["issues"][1]
    job["settings"] = {"resolution": "1080P-1920x1080", "frame rate": "30fps"}
    assert not diagnostics.verify_job(job)["issues"]


@pytest.mark.parametrize("ids,kwargs", [
    ([], {}), (["a"], {}), (["a"]*101, {}), (["a", "b"], {"individual_clips": True}),
    (["a", "b"], {"panorama": True}), (["a", "b"], {"watermark": True}),
])
def test_selection_export_rejects_mixed_modes(ids, kwargs):
    with pytest.raises(ValueError):
        export_controls.inspect(None, 1, None, clip_ids=ids, **kwargs)
    with pytest.raises(ValueError):
        gui.start_export(None, 1, None, kwargs.pop("panorama", False), None, None, None, clip_ids=ids, **kwargs)
    with pytest.raises(ValueError):
        export_controls.inspect(None, 1, "a", clip_ids=ids)


def test_group_export_plans_only_the_confirmed_range(monkeypatch):
    from unittest.mock import Mock

    clips = [{"type": kind, "clip_id": str(i), "timeline": span} for i, (kind, span) in enumerate([
        ("VideoClip", [0, 4]), ("PanoramaVideo", [4, 35.733]), ("VideoClip", [35.733, 38.733])])]
    old = {"tracks": [{"clips": clips}]}
    invoke = Mock()
    monkeypatch.setattr(export_controls.clip_menu, "invoke", invoke)
    for ids in (["1", "0"], ["0", "2"], ["1", "1"], ["2", "3"]):
        with pytest.raises(ValueError):
            export_controls.open_scope(None, 9, old, None, ids, False)
    invoke.assert_not_called()
    selected = export_controls.open_scope(None, 9, old, None, ["1", "2"], False)
    assert selected == {"range": "selected_clips", "clips": [
        {"clip_id": "1", "expected_seconds": 31.733}, {"clip_id": "2", "expected_seconds": 3.0}]}
    invoke.assert_called_once_with(None, 9, old, "2", "export selected clips", clip_ids=["1", "2"])
