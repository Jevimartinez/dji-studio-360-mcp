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
