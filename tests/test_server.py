import asyncio
from importlib.metadata import version

from dji360 import server

TOOLS = {"dji_replace_clip", "dji_reveal_media", "dji_delete_clip", "dji_delete_clips", "dji_move_clip", "dji_move_layers", "dji_remove_layers", "dji_paste_properties", "dji_fullscreen", "dji_snapshot", "dji_multiview", "dji_multiview_angle", "dji_guides", "dji_player_drag", "dji_player_zoom", "dji_timeline_options", "dji_track_audio", "dji_extract_audio", "dji_remove_audio", "dji_audio_range", "dji_clip_audio", "dji_display", "dji_beauty", "dji_speed_graph", "dji_wheels", "dji_apply_color", "dji_hsl", "dji_hsl_sample", "dji_curves", "dji_color_panel", "dji_watermark", "dji_log_recovery", "dji_recovery_lut", "dji_adjust", "dji_transform", "dji_image", "dji_perspective", "dji_clear_view_keys", "dji_animation", "dji_zoom", "dji_timeline_scroll", "dji_timeline_height", "dji_select_clip", "dji_view", "dji_timeline", "dji_marker_menu", "dji_move_marker", "dji_player", "dji_settings", "dji_project_settings", "dji_cache_policy", "dji_storage_folder", "dji_global_settings", "dji_shortcuts", "dji_shortcut_binding", "dji_reset_shortcuts", "dji_inspector", "dji_speed_curve", "dji_insert_clip", "dji_import_media", "dji_media_library", "dji_music_library", "dji_import_audio", "dji_add_audio", "dji_media_favorite", "dji_library_favorite", "dji_transition", "dji_dashboard", "dji_dashboard_layout", "dji_dashboard_activities", "dji_dashboard_source", "dji_dashboard_alignment", "dji_filter_library", "dji_apply_filter", "dji_lut", "dji_filter", "dji_effect_library", "dji_effect", "dji_camera_movement", "dji_movement_range", "dji_remove_movement", "dji_reset_movements", "dji_title", "dji_title_range", "dji_title_font", "dji_title_format", "dji_inspect", "dji_control", "dji_panel", "dji_speed",
         "dji_compose", "dji_track_batch", "dji_finish_edit", "dji_music_beats", "dji_check_motion",
         "dji_doctor", "dji_verify_export", "dji_move_keyframe", "dji_region_keyframe", "dji_region_range", "dji_reset_regions", "dji_tracking_range", "dji_tracking_handoff", "dji_tracking_view", "dji_tracking_seek", "dji_tracking_join", "dji_tracking_animation", "dji_tracking_keyframe", "dji_reset_tracking", "dji_remove_tracking", "dji_smart_track", "list_footage", "panorama_sheet", "find_moments", "track_subject", "preview_views", "preview_path",
         "render_draft", "dji_list_projects", "dji_read_project", "dji_write_timeline", "dji_screenshot",
         "dji_home", "dji_recycle_project", "dji_restore_project", "dji_create_project", "dji_new_project", "dji_duplicate_project", "dji_recovery", "dji_update_prompt", "dji_open_project", "dji_close_project", "dji_export", "dji_export_preset", "dji_export_folder", "dji_export_settings", "dji_export_queue", "dji_export_status"}


def tools():
    return {t.name: t for t in asyncio.run(server.mcp.list_tools())}


def test_every_tool_is_there():
    assert set(tools()) == TOOLS


def test_follow_takes_styles_and_clips_take_transitions():
    schema = str(tools()["dji_write_timeline"].input_schema)
    for word in ("flyby", "reveal", "orbit", "whip", "planet", "bank"):
        assert word in schema


def test_the_server_reports_its_version():
    assert server.mcp.version == version("dji-avata360-mcp")


def test_doctor_counts_loaded_tools_and_flags_a_stale_process(monkeypatch):
    import json

    monkeypatch.setattr(server.diagnostics, "doctor", lambda: {"issues": []})
    for target, args, expected in [(server.studio, [], "studio"), (server.mcp, ["--extended"], "extended")]:
        monkeypatch.setattr(server.sys, "argv", ["server", *args])
        info = json.loads(server.dji_doctor())
        assert not info["issues"]
        assert info["connector"] == {
            "profile": expected, "tool_count": len(asyncio.run(target.list_tools())),
            "loaded_version": target.version, "installed_version": version("dji-avata360-mcp"),
        }
    monkeypatch.setattr(server, "version", lambda _: "new-install")
    assert "Reconnect" in json.loads(server.dji_doctor())["issues"][0]


def test_favorite_effects_allow_cached_preview_and_application(monkeypatch):
    import pytest
    from unittest.mock import Mock

    schema = tools()
    assert "favorites" in str(schema["dji_effect_library"].input_schema["properties"]["category"])
    assert "favorites" in str(schema["dji_effect"].input_schema["properties"]["category"])
    assert "favorites" in str(schema["dji_camera_movement"].input_schema["properties"]["category"])
    assert schema["dji_transition"].input_schema["properties"]["via"]["default"] == "basic"
    props = schema["dji_effect"].input_schema["properties"]
    assert props["preview"]["default"] is False
    assert "additionalProperties" in str(props["values"])
    parameters = str(props["parameter"])
    for key in ("style_factor", "strength", "speed", "blur", "blurSize", "horizon", "vertical", "all"):
        assert key in parameters
    studio = Mock()
    monkeypatch.setattr(server.gui, "studio", studio)
    for extra in ({"preview": True}, {"preset": "FT_Snow1"}, {"preset": "FT_Snow1", "download": True}):
        with pytest.raises(server.ToolError, match="panel inspection"):
            server.dji_effect_library(1, "favorites", **extra)
    for extra in ({}, {"preset": "FT_Snow1", "preview": True}):
        with pytest.raises(server.ToolError, match="To download"):
            server.dji_effect_library(1, "basic", download=True, **extra)
    studio.assert_not_called()


def test_timeline_shortcuts_are_opt_in_and_keep_the_existing_defaults(monkeypatch):
    import pytest
    from unittest.mock import Mock

    schema = tools()
    for tool, previous in [("dji_speed", "inspector"), ("dji_inspector", "tabs")]:
        via = schema[tool].input_schema["properties"]["via"]
        options = [previous, "timeline"] + (["more"] if tool == "dji_inspector" else [])
        assert via["default"] == previous and via["enum"] == options
    studio = Mock()
    monkeypatch.setattr(server.gui, "studio", studio)
    with pytest.raises(server.ToolError, match="slider_percent"):
        server.dji_speed(1, clip_id="test", via="timeline", slider_percent=30)
    with pytest.raises(server.ToolError, match="only for timeline"):
        server.dji_inspector(1, section="video", clip_id="test")
    studio.assert_not_called()
