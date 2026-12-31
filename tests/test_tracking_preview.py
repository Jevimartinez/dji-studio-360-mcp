"""Smart Tracking preview images and guards, without opening Studio."""
from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import gui, native, snapshot

FRAME = (48, 80, 916, 568)
RECEIPT = {"panorama": False, "frame": 90, "status": "saved", "output": "private.jpg"}


def setup_preview(monkeypatch, color="green"):
    st = Mock()
    image = Image.new("RGB", (868, 488))
    st.player.return_value = (FRAME, image)
    player = Mock(pid=22)
    player.frame.return_value = 90
    player.running.return_value = False
    doc = {"data": {"nodes": [{"id": "test", "volume": .500001}]}}
    monkeypatch.setattr(native.draft, "load", lambda pid: (None, doc))
    capture = Mock(return_value=(RECEIPT, Image.new("RGB", (1920, 1080), color)))
    monkeypatch.setattr(snapshot, "capture", capture)
    return (st, player, doc, "shot", 90, FRAME, image), capture


def test_window_preview_never_writes_or_issues_a_token_for_a_black_capture(monkeypatch):
    args, capture = setup_preview(monkeypatch)
    info, image = native.tracking_preview(*args, None)
    assert info["preview_source"] == "player" and info["preview_size"] == (868, 488)
    assert "preview_warning" in info and "expected_preview" not in info
    image.putpixel((0, 0), (1, 0, 0))
    info, _ = native.tracking_preview(*args, None)
    assert info["expected_preview"] and "preview_warning" not in info
    capture.assert_not_called()


def test_explicit_reframed_snapshot_uses_the_same_frame_and_untouched_player_size(monkeypatch):
    args, capture = setup_preview(monkeypatch)
    info, image = native.tracking_preview(*args, "private.jpg")
    capture.assert_called_once_with(args[0], 22, 90, False, "1080P", "private.jpg", include_image=True)
    assert info["player_size"] == (868, 488) and info["preview_size"] == image.size == (1920, 1080)
    assert info["snapshot"] == RECEIPT and info["preview_source"] == "snapshot"
    assert info["expected_preview"] and "preview_warning" not in info
    args[2]["data"]["nodes"][0]["volume"] += .000001
    another, _ = native.tracking_preview(*args, "private2.jpg")
    assert another["expected_preview"] != info["expected_preview"]


@pytest.mark.parametrize("change", ["frame", "draft", "viewer", "playing", "panorama", "ratio", "wrong_frame"])
def test_failed_native_preview_cannot_return_a_target(monkeypatch, change):
    args, capture = setup_preview(monkeypatch)
    st, player, doc = args[:3]
    if change == "frame":
        player.frame.side_effect = [90, 91]
    elif change == "draft":
        monkeypatch.setattr(native.draft, "load", Mock(side_effect=[(None, doc), (None, {})]))
    elif change == "viewer":
        st.player.side_effect = [(FRAME, None), ((0, 0, 868, 488), None)]
    elif change == "playing":
        player.running.side_effect = [False, True]
    else:
        changes = {"panorama": {"panorama": True}, "wrong_frame": {"frame": 91}, "ratio": {}}
        size = (1920, 960) if change == "ratio" else (1920, 1080)
        capture.return_value = dict(RECEIPT, **changes[change]), Image.new("RGB", size)
    with pytest.raises(gui.StudioError):
        native.tracking_preview(*args, "private.jpg")


def test_black_native_jpeg_is_flagged_even_when_the_file_was_saved(monkeypatch):
    args, _ = setup_preview(monkeypatch, color="black")
    info, _ = native.tracking_preview(*args, "private.jpg")
    assert "black" in info["preview_warning"] and "expected_preview" not in info


@pytest.mark.parametrize("args", [
    {"snapshot_output": "private.jpg"},
    {"snapshot_output": "private.jpg", "clip_id": "id"},
    {"snapshot_output": "private.jpg", "clip_id": "id", "expected_frame": 9, "box": [.1, .2, .5, .6]},
    {"expected_preview": "revision", "clip_id": "id", "expected_frame": 9},
    {"expected_preview": "revision", "box": [.1, .2, .5, .6]},
])
def test_snapshot_and_revision_options_checked_before_ui(args):
    with pytest.raises(ValueError):
        native.smart_track(None, 1, **args)


@pytest.mark.parametrize("change", ["pose", "viewer", "frame", "project"])
def test_stale_box_is_rejected_before_selecting_a_shot(monkeypatch, change):
    from dji360 import tracking_reset

    args, _ = setup_preview(monkeypatch)
    st, player, doc = args[:3]
    player.fps = 30
    clip = dict(clip_id="shot", type="PanoramaVideo", timeline=[0, 8], view_mode="free view",
                speed=1, keyframes=[], static_view={"yaw": 5})
    summary = {"tracks": [{"type": 1, "id": "video", "clips": [clip]}]}
    monkeypatch.setattr(native, "Player", lambda *a: player)
    monkeypatch.setattr(native.draft, "summarize", lambda _: summary)
    panel = Mock()
    monkeypatch.setattr(native, "tracking_panel", panel)
    revision = tracking_reset.revision(22, "shot", 90, doc, FRAME)
    if change == "pose":
        doc["data"]["nodes"][0]["view_offset"] = [0, .000001, 0, 0, 0]
    elif change == "viewer":
        st.player.return_value = (49, 80, 917, 568), args[-1]
    position = 91 if change == "frame" else 90
    player.frame.return_value = position
    with pytest.raises(gui.StudioError, match="expired"):
        native.smart_track(st, 23 if change == "project" else 22, box=[.1, .2, .4, .5],
                           clip_id="shot", expected_frame=position, expected_preview=revision)
    panel.assert_not_called()
