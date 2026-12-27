import pytest

from dji360 import gui, studio_ui as ui


def shot(key, start, end, rate=1):
    return {"clip_id": key, "type": "PanoramaVideo", "timeline": [start, end],
            "speed": rate, "source_in": 0, "source_out": 4}


def test_magnet_can_shift_the_following_shot():
    before = [shot("a", 0, 4), shot("b", 4, 8)]
    after = [shot("a", 0, 2, 2), shot("b", 2, 6)]
    assert ui.check_retime(before, after, 0) == after[0]
    after[1]["timeline"] = [4, 8]
    assert ui.check_retime(before, after, 0) == after[0]


@pytest.mark.parametrize("bad", [
    [shot("a", 0, 2, 2)],
    [shot("a", 1, 3, 2), shot("b", 3, 7)],
    [shot("a", 0, 2, 2), shot("b", 2, 7)],
    [shot("a", 0, 2, 2), shot("c", 2, 6)],
    [shot("a", 0, 2, 2), shot("b", 2, 6, 2)],
    [shot("a", 0, 2, 2), shot("b", 3, 7)],
    [dict(shot("a", 0, 2, 2), source_in=1), shot("b", 2, 6)]])
def test_reject_an_unexpected_edit(bad):
    with pytest.raises(gui.StudioError):
        ui.check_retime([shot("a", 0, 4), shot("b", 4, 8)], bad, 0)


def test_speed_badges_are_not_extra_clips():
    from dji360.framing import clip_headers

    def button(start, width, enabled=True):
        return {"box": (start, 1043, start+width, 1057), "enabled": enabled}

    items = [button(106, 58), button(167, 80), button(250, 173, False),
             button(182, 58), button(243, 173, False)]
    expected = [items[i]["box"] for i in (0, 3)]
    assert clip_headers(items, 2, 1) == expected
    assert clip_headers(items[:-1], 2, 1) == []
    assert clip_headers([button(80, 58), *items[1:]], 2, 1) == []
    assert clip_headers(items[:2]+items[3:], 2, 1) == []


def test_speed_grid_rejects_an_inactive_preset():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (200, 150), (48, 48, 48))
    draw = ImageDraw.Draw(image)
    draw.ellipse((41, 41, 59, 59), outline="white", width=2)
    draw.ellipse((101, 41, 119, 59), outline="#ed153c", width=2)
    assert not ui.preset_active(image, (50, 50), .4)
    assert ui.preset_active(image, (110, 50), .4)


def test_speed_badge_cannot_stand_in_for_an_offscreen_clip():
    from dji360.framing import clip_headers

    group = [{"box": (20, 50, 80, 65), "enabled": True},
             {"box": (83, 50, 163, 65), "enabled": True},
             {"box": (166, 50, 340, 65), "enabled": False}]
    assert clip_headers(group, 2, 1) == []


def test_truncated_video_header_keeps_click_and_outline_inside_clip():
    from dji360.framing import video_bands

    boxes = [(106, 1043, 185, 1057), (157, 1043, 244, 1057), (565, 1043, 615, 1057)]
    clips = [shot("a", 0, 4), shot("b", 4, 35.733), shot("c", 35.733, 38.733)]
    assert video_bands(boxes, clips)[-1] == (551, 1043, 563, 1057)
    for idx, left in ((0, 65), (1, 200)):
        changed = boxes.copy()
        changed[idx] = (left, *boxes[idx][1:])
        with pytest.raises(gui.StudioError):
            video_bands(changed, clips)
    clips[-1]["timeline"][1] = 36.0
    with pytest.raises(gui.StudioError):
        video_bands(boxes, clips)


def test_mixed_video_headers_require_one_source_per_clip_in_saved_order():
    from dji360.framing import video_headers

    flat = {"type": "VideoClip", "speed_type": 0}
    osv = {"type": "PanoramaVideo", "speed_type": 0}

    def button(start, width, enabled=False):
        return {"box": (start, 1043, start+width, 1057), "enabled": enabled}

    mov = button(106, 79)
    mp4 = button(795, 50)
    view = button(431, 99, True)
    source = button(533, 173)
    badge = button(106, 80, True)
    clips = [flat, osv, flat]
    expected = [mov["box"], view["box"], mp4["box"]]
    assert video_headers([mp4, view, source, mov], clips, 1) == expected
    assert video_headers([mov, mp4], [flat, flat], 1) == [mov["box"], mp4["box"]]
    assert video_headers([mov, view, source, mp4], clips, 1.25) == []
    assert video_headers([mov, view, source, mp4], [osv, flat, flat], 1) == []
    assert video_headers([mov, source, mp4], clips, 1) == []
    assert video_headers([mov, view, mp4], clips, 1) == []
    assert video_headers([mov, mp4, view], [flat, flat], 1) == []
    assert video_headers([badge, button(189, 79), mp4], [flat, flat], 1) == []
    assert video_headers([badge, button(189, 79), mp4], [dict(flat, speed=2), flat], 1) == [
        badge["box"], mp4["box"]]
    assert video_headers([mov, view, source, mp4], [flat, osv, {"type": "TextClip"}], 1) == []


def test_stacked_clip_badges_require_matching_features_and_a_source():
    from dji360.framing import video_headers

    group = [{"box": (left, 1043, right, 1057), "enabled": enabled} for left, right, enabled in
             [(106, 164, True), (167, 254, True), (257, 414, True), (417, 590, False)]]
    clip = {"type": "PanoramaVideo", "effect": {"linked": True}, "dashboard": {"linked": True}}
    assert video_headers(group, [clip], 1) == [group[0]["box"]]
    assert video_headers(group, [dict(clip, effect={"linked": False})], 1) == []
    assert video_headers(group[:-1], [clip], 1) == []
    assert video_headers(group, [clip, clip], 1) == []
    assert video_headers(group, [clip], 1.25) == []
    speed = {"box": (417, 1043, 500, 1057), "enabled": True}
    source = {"box": (503, 1043, 676, 1057), "enabled": False}
    assert video_headers(group[:3]+[speed, source], [clip], 1) == []
    assert video_headers(group[:3]+[speed, source], [dict(clip, speed=2)], 1) == [group[0]["box"]]
    styled = dict(clip, filter={"linked": True})
    assert video_headers(group[:3]+[speed, source], [styled], 1) == [group[0]["box"]]
    assert video_headers(group[:3]+[speed, source], [dict(clip, filter={"linked": False})], 1) == []
    assert video_headers(group, [dict(styled, effect={})], 1) == [group[0]["box"]]


def test_constant_speed_pair_requires_matching_field_and_slider():
    from types import SimpleNamespace

    field = ({"role": "Edit", "enabled": True, "box": (2199, 163, 2255, 187), "value": "1,5×"},
             SimpleNamespace(ClassName="TextField_QMLTYPE_184"))
    slider = ({"role": "Slider", "enabled": True, "box": (1999, 169, 2183, 181), "value": .30000000000000004},
              SimpleNamespace(ClassName="Slider_QMLTYPE_160"))
    area = (1978, 80, 2275, 774)
    assert ui.constant_controls([slider, field], area) == (slider[0]["box"], 30, 1.5)
    for items in ([field], [slider], [slider, field, field], [slider, slider, field]):
        with pytest.raises(gui.StudioError):
            ui.constant_controls(items, area)
    for bad in ({"box": (2199, 199, 2255, 223)}, {"value": "0x"}, {"value": "nanx"}, {"enabled": False}):
        with pytest.raises(gui.StudioError):
            ui.constant_controls([slider, (dict(field[0], **bad), field[1])], area)
    for bad in ({"box": (2003, 169, 2183, 181)}, {"value": 1.1}, {"value": None}):
        with pytest.raises(gui.StudioError):
            ui.constant_controls([(dict(slider[0], **bad), slider[1]), field], area)


@pytest.mark.parametrize("clip,percent", [(None, 50), ("a", True), ("a", -1), ("a", 101), ("a", 40.1)])
def test_bad_speed_slider_arguments(clip, percent):
    with pytest.raises(ValueError):
        ui.speed_slider(None, 1, clip, percent)


@pytest.mark.parametrize("rate,duration,ok", [(.6, 52.933, True), (.5, 52.933, False), (.6, 47, False)])
def test_slider_checks_actual_snapped_rate_and_duration(monkeypatch, rate, duration, ok):
    from unittest.mock import Mock

    clip = dict(shot("a", 4, 35.733), speed_type=1, source_out=31.765)
    target = Mock(before=clip)
    target.player.scale = 1
    target.player.fps = 30
    target.read.return_value = dict(clip, speed=rate, timeline=[4, 4+duration])
    st = Mock()
    st.rel.return_value = (435, 80, 1978, 774)
    st.shot.return_value.width = 2275
    monkeypatch.setattr(ui, "SpeedTarget", lambda *args: target)
    monkeypatch.setattr(ui, "_speed_mode", lambda *args: None)
    monkeypatch.setattr(ui, "controls", lambda st: [])
    monkeypatch.setattr(ui.draft, "backup", lambda pid: "backup")
    monkeypatch.setattr(ui.time, "sleep", lambda t: None)
    box = (1999, 169, 2183, 181)
    monkeypatch.setattr(ui, "constant_controls", lambda *args: (box, 11.1111, .6) if st.click.called else (box, 20, 1))
    assert ui.speed_slider(st, 1, "a", None)["rate"] == 1
    assert ui.speed_slider(st, 1, "a", 20)["status"] == "unchanged"
    assert not st.click.called
    if ok:
        result = ui.speed_slider(st, 1, "a", 10)
        assert result["rate"] == .6 and result["slider_percent"] == 11.1111 and result["requested_percent"] == 10
    else:
        with pytest.raises(gui.StudioError, match="Unconfirmed"):
            ui.speed_slider(st, 1, "a", 10)
    st.click.assert_called_once_with(2022, 175)


@pytest.mark.parametrize("rate", [64.01, 100, .09, 1.234])
def test_numeric_speed_rejects_clamped_values_before_contacting_studio(rate):
    with pytest.raises(ValueError):
        ui.speed(None, 1, rate)


def test_log_recovery_badge_can_exceed_the_visible_width_of_a_flat_clip():
    from dji360.framing import video_headers

    boxes = [(106, 779, 272, 793), (275, 779, 354, 793),
             (157, 779, 244, 793), (247, 779, 420, 793), (565, 779, 615, 793)]
    buttons = [dict(enabled=i in (0, 2), box=box) for i, box in enumerate(boxes)]
    flat = {"type": "VideoClip"}
    osv = {"type": "PanoramaVideo"}
    active = dict(flat, log_recovery={"linked": True})
    assert video_headers(buttons, [active, osv, flat], 1) == [boxes[i] for i in (0, 2, 4)]
    for other in (flat, dict(flat, log_recovery={"linked": False})):
        assert video_headers(buttons, [other, osv, active], 1) == []
    assert video_headers(buttons[1:], [flat, osv, flat], 1) == []


@pytest.mark.parametrize("kind", ["PanoramaKeyframeGroup", "PanoramaViewKeyframes", "PanoramaViewData"])
@pytest.mark.parametrize("explicit", [True, False])
def test_speed_detects_hidden_camera_changes_even_when_summary_matches(monkeypatch, kind, explicit):
    from copy import deepcopy
    from unittest.mock import Mock
    from dji360 import playback, framing

    clip = dict(shot("a", 0, 4), speed=1, type="PanoramaVideo")
    summary = {"tracks": [{"clips": [clip]}]}
    art = {"id": "p", "__type__": kind, "keyframes": [{"p": i, "v": [0.0]*5} for i in range(3)]}
    audio = {"id": "s", "__type__": "AudioBasicFilter", "parent_id": "a"}
    original = {"data": {"nodes": [art, audio]}}
    doc = deepcopy(original)
    monkeypatch.setattr(ui.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(ui.draft, "summarize", lambda _: deepcopy(summary))
    player = Mock()
    player.running.return_value = False
    monkeypatch.setattr(playback, "Player", lambda *_: player)
    monkeypatch.setattr(framing, "selection", lambda *a, **k: ([], [0]))
    target = ui.SpeedTarget(None, 1, "a" if explicit else None)
    target.check()
    assert target.initial_audio is False
    doc["data"]["nodes"][1]["disable"] = True
    assert target.read() == clip and target.saved_audio is True
    doc["data"]["nodes"][0]["keyframes"][1]["v"][0] = .01
    for operation in (target.check, target.read):
        with pytest.raises(gui.StudioError, match="tracking"):
            operation()
