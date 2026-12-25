from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, transitions as tr


def project(effect=False):
    a = {"type": "PanoramaVideo", "clip_id": "left", "timeline": [0, 3]}
    b = {"type": "PanoramaVideo", "clip_id": "right", "timeline": [3, 9]}
    if effect:
        a["transition_out"] = {"id": "T", "resource": "TR_ShotMoveUpN", "linked": True, "seconds": .9}
    return {"tracks": [{"clips": [a, b]}], "markers": []}


def test_only_exact_changes_to_requested_cut():
    old, new = project(), project(True)
    assert tr.confirmed(old, new, 0, "add", "slide_up")
    assert not tr.confirmed(old, new, 0, "add", "slide_left")
    assert tr.confirmed(new, old, 0, "remove")
    changed = deepcopy(new)
    effect = changed["tracks"][0]["clips"][0]["transition_out"]
    effect["seconds"] = .6
    assert tr.confirmed(new, changed, 0, "duration", seconds=.6)
    effect["id"] = "other"
    assert not tr.confirmed(new, changed, 0, "duration", seconds=.6)
    effect["linked"] = False
    assert not tr.confirmed(old, changed, 0, "add", "slide_up")
    old["markers"].append({"seconds": 2})
    assert not tr.confirmed(new, old, 0, "remove")
    old["tracks"][0]["clips"].pop()
    assert not tr.confirmed(new, old, 0, "remove")


def test_adjacent_clip_and_transition_identity():
    doc = project(True)
    assert tr.target(doc, "left", "right", "select", "T")[0] == 0
    for args in (("right", "left", "select", "T"), ("left", "right", "remove", "other"),
                 ("left", "right", "add", None), ("left", "right", "duration", None)):
        with pytest.raises(ValueError):
            tr.target(doc, *args)
    doc["tracks"][0]["clips"][1]["timeline"][0] = 4
    with pytest.raises(ValueError):
        tr.target(doc, "left", "right", "select", "T")
    doc["tracks"] *= 2
    with pytest.raises(gui.StudioError):
        tr.target(doc, "left", "right", "select", "T")


@pytest.mark.parametrize("seconds", [0, -.5, .15, 2, None, float("nan")])
def test_bad_duration_rejected_before_ui(seconds):
    with pytest.raises(ValueError):
        tr.change(None, 1, "duration", seconds=seconds)


@pytest.mark.parametrize("kw", [dict(download=True), dict(action="remove", preset="slide_left"),
                                dict(action="list", left="clip"), dict(action="add", preset="bad"),
                                dict(action="add", seconds=.4, preset="slide_up")])
def test_reject_unrelated_arguments(kw):
    with pytest.raises(ValueError):
        tr.change(None, 1, **kw)


def test_outline_requires_both_edges():
    im = Image.new("L", (200, 200))
    pen = ImageDraw.Draw(im)
    pen.line((100, 0, 100, 199), 255)
    pen.line((90, 47, 110, 47), 255)
    assert not tr.outlined(im, 100, 50)
    pen.line((90, 117, 110, 117), 255)
    assert tr.outlined(im, 100, 50)
    assert not tr.outlined(im, 55, 50)


def test_catalog_requires_known_labels_and_download_glyph():
    im = Image.new("L", (435, 600))
    lines = [("Básico", (141, 98))]
    lines.extend((label, (141+92*(i % 3), 215+112*(i // 3))) for i, label in enumerate(tr.LABELS))
    assert len(tr.catalog(lines, im)) == len(tr.RESOURCES) == 10
    pen = ImageDraw.Draw(im)
    pen.line((207, 189, 207, 196), 255, 2)
    pen.line((203, 198, 210, 198), 255, 2)
    tiles = tr.catalog(lines, im)
    assert not tiles["slide_left"]["ready"] and tiles["slide_up"]["ready"]
    pen.rectangle((199, 187, 214, 202), 255)
    with pytest.raises(gui.StudioError):
        tr.catalog(lines, im)
    with pytest.raises(gui.StudioError):
        tr.catalog(lines[:-1], im)


def three_shots():
    doc = project(True)
    clips = doc["tracks"][0]["clips"]
    clips.append({"type": "PanoramaVideo", "clip_id": "last", "timeline": [9, 12]})
    return doc, clips


def test_apply_all_needs_complete_ordered_ids():
    _, clips = three_shots()
    ids = ["left", "right", "last"]
    source = clips[0]["transition_out"]
    tr.validate_all(clips, ids, ["T"], source)
    for wrong in (None, ids[:-1], ids[::-1]):
        with pytest.raises(ValueError):
            tr.validate_all(clips, wrong, ["T"], source)
    clips[1]["transition_out"] = dict(source, id="B", seconds=.6)
    for wrong in (None, ["T"], ["B", "T"]):
        with pytest.raises(ValueError):
            tr.validate_all(clips, ids, wrong, source)
    tr.validate_all(clips, ids, ["T", "B"], source)
    clips[-1]["timeline"][0] += 1
    with pytest.raises(ValueError):
        tr.validate_all(clips, ids, ["T", "B"], source)


def test_apply_all_requires_exact_source_and_unique_copies():
    old, clips = three_shots()
    new, saved = three_shots()
    assert not tr.all_confirmed(old, new, 0)
    saved[1]["transition_out"] = copy = dict(clips[0]["transition_out"])
    assert not tr.all_confirmed(old, new, 0)
    copy["id"] = "new"
    assert tr.all_confirmed(old, new, 0)
    for k, v in (("linked", False), ("seconds", .7), ("resource", "other")):
        copy[k] = v
        assert not tr.all_confirmed(old, new, 0)
        copy[k] = clips[0]["transition_out"][k]
    saved[0]["transition_out"]["id"] = "changed"
    assert not tr.all_confirmed(old, new, 0)
    saved[0]["transition_out"]["id"] = "T"
    saved[2]["timeline"][1] = 11
    assert not tr.all_confirmed(old, new, 0)


def test_single_cut_rejects_bulk_confirmation():
    with pytest.raises(ValueError):
        tr.change(None, 1, "reset", clip_ids=["A", "B"])


NOTICE = ("Error de red, Reintentar", (215, 450, 349, 462))


def test_network_notice_is_optional_and_must_be_unique():
    lines = [("Basic", (141, 98))]
    assert tr.split_notice(lines) == (lines, None)
    clean, box = tr.split_notice(lines + [NOTICE])
    assert clean == lines and box == NOTICE[1]
    with pytest.raises(gui.StudioError):
        tr.catalog(clean, Image.new("L", (435, 600)))
    for bad in ([NOTICE, NOTICE], [(NOTICE[0], (215, 415, 349, 428))]):
        with pytest.raises(gui.StudioError):
            tr.split_notice(bad)


def test_retry_link_must_be_red_and_inside_the_message():
    image = Image.new("RGB", (435, 600))
    words = [("Reintentar", (296, 451, 349, 460))]
    screen = type("Screen", (), {"ocr": lambda *a, **kw: words})()
    with pytest.raises(gui.StudioError):
        tr.retry_point(screen, image, NOTICE[1])
    ImageDraw.Draw(image).rectangle(words[0][1], "red")
    assert tr.retry_point(screen, image, NOTICE[1]) == (322, 455)
    words *= 2
    with pytest.raises(gui.StudioError):
        tr.retry_point(screen, image, NOTICE[1])
    words[:] = [("Retry", (296, 451, 332, 460))]
    with pytest.raises(gui.StudioError):
        tr.retry_point(screen, image, NOTICE[1])


@pytest.mark.parametrize("action,kw", [
    ("retry", dict(transition_id="a")), ("favorites", dict(left="a")),
    ("retry", dict(download=True)), ("download", dict(preset="slide_left")),
    ("download", dict(download=True)), ("download", dict(preset="bad", download=True)),
    ("download", dict(preset="slide_left", download=True, right="b")),
])
def test_library_rejects_cut_arguments_and_implicit_downloads(action, kw):
    with pytest.raises(ValueError):
        tr.change(None, 1, action, **kw)


def test_download_requires_consistent_badge_and_cache(monkeypatch):
    item = {"ready": False, "download": (207, 195)}
    pending = {"slide_left": item}
    ready = {"slide_left": dict(item, ready=True)}
    clicks = []
    screen = type("Screen", (), {"click": lambda self, *xy: clicks.append(xy)})()
    player = type("Player", (), {"pid": 1})()
    monkeypatch.setattr(tr, "check", lambda *a: None)
    monkeypatch.setattr(tr.time, "sleep", lambda t: None)
    monkeypatch.setattr(tr, "open_basic", lambda *a: (pending, None, None))
    monkeypatch.setattr(tr, "library", lambda *a: ready)
    monkeypatch.setattr(tr, "cached", lambda name: bool(clicks))
    with pytest.raises(ValueError):
        tr.tile(screen, player, {}, "slide_left", False)
    with pytest.raises(gui.StudioError):
        tr.tile(screen, player, {}, "slide_left", True)
    assert not clicks
    monkeypatch.setattr(tr, "library", lambda *a: ready if clicks else pending)
    assert tr.tile(screen, player, {}, "slide_left", True)["ready"]
    assert clicks == [(207, 195)]
    monkeypatch.setattr(tr, "cached", lambda name: False)
    monkeypatch.setattr(tr, "open_basic", lambda *a: (ready, None, None))
    with pytest.raises(gui.StudioError):
        tr.tile(screen, player, {}, "slide_left", True)
    assert clicks == [(207, 195)]


def test_retry_checks_notice_again_before_click(monkeypatch):
    player = type("Player", (), {"pid": 1, "frame": lambda self: 42})()
    clicks = []
    screen = type("Screen", (), {"hwnd": 1, "_send": lambda self, h, *xy, **kw: clicks.append(xy)})()
    monkeypatch.setattr(tr.time, "sleep", lambda t: None)
    monkeypatch.setattr(tr, "check", lambda *a: None)
    monkeypatch.setattr(tr, "retry_point", lambda *a: (322, 455))
    offline, online = ({}, NOTICE[1], None), ({}, None, None)
    monkeypatch.setattr(tr, "open_basic", lambda *a: offline)
    monkeypatch.setattr(tr, "read_library", lambda *a: online)
    with pytest.raises(gui.StudioError):
        tr.browse(screen, player, {}, "retry")
    assert not clicks
    monkeypatch.setattr(tr, "read_library", lambda *a: online if clicks else offline)
    assert not tr.browse(screen, player, {}, "retry")["network_notice"]
    monkeypatch.setattr(tr, "open_basic", lambda *a: online)
    assert tr.browse(screen, player, {}, "retry")["status"] == "unchanged"
    assert clicks == [(322, 455)]


def test_preview_needs_empty_confirmed_cut_and_no_download():
    from unittest.mock import Mock

    for extra in (dict(download=True, preset="slide_left"), {}, dict(preset="slide_left", seconds=.2)):
        with pytest.raises(ValueError):
            tr.change(None, 1, "preview", **extra)
    with pytest.raises(ValueError):
        tr.target(project(True), "left", "right", "preview", None)
    with pytest.raises(ValueError):
        tr.target(project(), "left", "right", "preview", "T")
    player = Mock(fps=30)
    player.frame.return_value = 89
    with pytest.raises(ValueError):
        tr.preview(None, player, project(), 0, "slide_left")


@pytest.mark.parametrize("failure", [None, "capture", "changed"])
def test_preview_returns_to_same_timeline_only(monkeypatch, failure):
    from unittest.mock import Mock

    before = project()
    player = Mock(pid=1, state="editor", fps=30)
    player.frame.side_effect = [90, 90, 0, 7, 9, 90]
    player.running.return_value = True
    player.indicator.IsEnabled = False
    restored = Mock()
    st = Mock()
    st.rel.return_value = (233, 874, 242, 1259)
    image = Image.new("RGB", (2275, 1280), "gray")
    st.shot.return_value = image
    st.player.return_value = (None, image)
    if failure:
        st.player.side_effect = gui.StudioError("capture failed")
    item = {"center": (181, 168)}
    monkeypatch.setattr(tr, "Player", lambda *a: restored)
    monkeypatch.setattr(tr, "check", Mock())
    monkeypatch.setattr(tr, "cached", lambda name: True)
    monkeypatch.setattr(tr, "tile", lambda *a: item)
    monkeypatch.setattr(tr, "read_library", lambda *a: ({"slide_left": item}, None, image))
    monkeypatch.setattr(tr.effects, "selected_sample", Mock(side_effect=[False, True, True, True]))
    monkeypatch.setattr(tr.ui, "editor", lambda *a: "editor")
    monkeypatch.setattr(tr, "summary", lambda pid: project(failure == "changed"))
    monkeypatch.setattr(tr.time, "sleep", Mock())
    leave = Mock()
    monkeypatch.setattr(tr.playback, "return_to_timeline", leave)
    if failure:
        with pytest.raises(gui.StudioError, match="capture failed"):
            tr.preview(st, player, before, 0, "slide_left")
    else:
        report, sample = tr.preview(st, player, before, 0, "slide_left")
        assert sample is image and report["timeline_frame"] == 90 and report["sample_frame"] == 9
    if failure == "changed":
        leave.assert_not_called()
        restored.move.assert_not_called()
    else:
        leave.assert_called_once_with(st, 1)
        restored.move.assert_called_once_with(90)


def test_duration_buttons_and_slider_bounds():
    clips = project(True)["tracks"][0]["clips"]
    current = clips[0]["transition_out"]
    assert tr.duration_goal("increase", current, None, clips) == 1
    assert tr.duration_goal("decrease", current, None, clips) == .8
    for cmd, seconds in (("increase", 1.5), ("decrease", .1)):
        with pytest.raises(ValueError):
            tr.duration_goal(cmd, dict(current, seconds=seconds), None, clips)
        with pytest.raises(ValueError):
            tr.change(None, 1, cmd, seconds=.5)
    for bad in (.15, 2, None, float("nan")):
        with pytest.raises(ValueError):
            tr.change(None, 1, "slider", seconds=bad)
    clips[1]["timeline"] = [3, 3.8]
    assert tr.duration_goal("duration", current, .6, clips) == .6
    for cmd, value in (("slider", .6), ("duration", 1), ("reset", None)):
        with pytest.raises(ValueError):
            tr.duration_goal(cmd, current, value, clips)


def test_duration_slider_and_arrow_need_visual_confirmation():
    im = Image.new("L", (300, 210))
    pen = ImageDraw.Draw(im)
    pen.line((146, 172, 155, 172), 220)
    assert tr.duration_point(im, 0, "slider", .9, .6) == (131, 175)
    assert tr.slider_x(.1) == 96 and tr.slider_x(1.5) == 193
    with pytest.raises(gui.StudioError):
        tr.duration_point(im, 0, "slider", 1.1, .6)
    for method, tip, arm, point in (("increase", 168, 169, 169), ("decrease", 181, 180, 181)):
        with pytest.raises(gui.StudioError):
            tr.duration_point(im, 0, method, .9, .8)
        pen.point([(271, tip), (272, tip), (270, arm), (273, arm)], 220)
        assert tr.duration_point(im, 0, method, .9, .8) == (272, point)
        pen.point((271, arm), 220)
        with pytest.raises(gui.StudioError):
            tr.duration_point(im, 0, method, .9, .8)


@pytest.mark.parametrize("state", ["saved", "pending", "unchanged"])
def test_step_is_never_repeated_while_saving(monkeypatch, state):
    from unittest.mock import Mock

    screen, player = Mock(), Mock()
    screen.dialogs.return_value = screen.overlay.return_value = None
    screen.rel.return_value = (0, 0, 1000, 700)
    before = project(True)
    clips = before["tracks"][0]["clips"]
    monkeypatch.setattr(tr.time, "sleep", Mock())
    monkeypatch.setattr(tr, "check", Mock())
    monkeypatch.setattr(tr, "duration_point", lambda *a: (1272, 169))
    monkeypatch.setattr(tr, "summary", lambda pid: {} if state == "saved" else before)
    monkeypatch.setattr(tr, "inspector", lambda *a: None if state == "pending" else object())
    tr.press_duration(screen, clips, 0, player, clips[0]["transition_out"], before, "increase", 1)
    assert screen._send.call_count == (2 if state == "unchanged" else 1)


def test_narrow_transition_needs_more_zoom_before_clicking(monkeypatch):
    from unittest.mock import Mock

    clips = project(True)["tracks"][0]["clips"]
    player = Mock(scale=1)
    boxes = [(107, 100, 160, 120), (259, 100, 310, 120)]
    monkeypatch.setattr(tr.framing, "selection", lambda *a: (boxes, []))
    with pytest.raises(gui.StudioError, match="dji_zoom"):
        tr.cut(None, clips, 0, player, .1)
    assert tr.cut(None, clips, 0, player, .6) == (237, 100, [])
    boxes[1] = (726, 100, 778, 120)
    assert tr.cut(None, clips, 0, player, .1) == (704, 100, [])


def test_wide_transition_requires_two_sides_and_exact_extent():
    im = Image.new("L", (420, 120), 50)
    pen = ImageDraw.Draw(im)
    pen.rectangle((56, 31, 365, 101), outline=255, width=2)
    assert tr.wide_outline(im, 210, 34, 310)
    assert not tr.wide_outline(im, 210, 34, 295)
    assert not tr.wide_outline(im, 210, 34, 38)
    assert not tr.wide_outline(im, 210, 34, 420)
    pen.line((365, 31, 410, 31), fill=255)
    assert not tr.wide_outline(im, 210, 34, 310)
    pen.line((366, 31, 410, 31), fill=50)
    pen.rectangle((55, 37, 59, 90), fill=50)
    assert not tr.wide_outline(im, 210, 34, 310)
    im = Image.new("L", (420, 120), 50)
    ImageDraw.Draw(im).rectangle((210, 31, 415, 101), outline=255, width=2)
    assert not tr.wide_outline(im, 210, 34, 310)
