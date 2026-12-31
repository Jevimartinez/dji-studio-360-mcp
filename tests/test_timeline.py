from copy import deepcopy
from types import SimpleNamespace

import pytest

from dji360 import gui, timeline as tl


def timeline(*spans):
    return {"tracks": [{"clips": [{"timeline": [a, b], "type": "PanoramaVideo", "clip_id": str(i),
                                    "view_mode": "free view", "keyframes": [{"t": 0.0}]}
                                   for i, (a, b) in enumerate(spans)]}], "markers": []}


@pytest.mark.parametrize("cmd,spans", [
    ("split", [(0, 1), (1, 3), (3, 9)]),
    ("trim_left", [(0, 2), (2, 8)]),
    ("trim_left", [(1, 3), (3, 9)]),
    ("trim_right", [(0, 1), (1, 7)]),
    ("trim_right", [(0, 1), (3, 9)])])
def test_check_all_edges(cmd, spans):
    old = timeline((0, 3), (3, 9))
    tl.validate(cmd, old, 30, 30)
    assert tl.confirmed(cmd, old, timeline(*spans), 30, 30)
    assert not tl.confirmed(cmd, old, timeline(*spans[:-1], (3, 7)), 30, 30)
    with pytest.raises(ValueError):
        tl.validate(cmd, old, 90, 30)
    with pytest.raises(gui.StudioError):
        tl.validate(cmd, old, 270, 30)
    old["tracks"] *= 2
    with pytest.raises(gui.StudioError):
        tl.validate(cmd, old, 30, 30)


def test_toggles_require_expected_state_and_frame():
    for kind in ("marker", "keyframe"):
        old = timeline((0, 3))
        new = deepcopy(old)
        if kind == "marker":
            new["markers"].append({"seconds": 1})
        else:
            tl.tracks(new)[0][0]["keyframes"].append({"t": 1})
        for action, before, after in (("add_", old, new), ("remove_", new, old)):
            cmd = action+kind
            tl.validate(cmd, before, 30, 30)
            assert tl.confirmed(cmd, before, after, 30, 30)
            with pytest.raises(ValueError):
                tl.validate(cmd, after, 30, 30)
        assert not tl.confirmed("add_"+kind, old, new, 40, 30)


def test_toolbar_requires_known_anchors():
    row = [({"role": "Button", "box": (20+48*i, 841, 44+48*i, 865), "enabled": True},
            SimpleNamespace(ClassName="TrackToolsButton_QML")) for i in range(6)]
    with pytest.raises(gui.StudioError):
        tl.button(row, "split")
    row[4][0]["id"] = "trackToolsBar.trackDockCutToRight"
    row[5][0]["id"] = "trackToolsBar.markPointButton"
    assert tl.button(row, "split") == (128, 853)
    assert tl.button(row, "add_keyframe") == (320, 853)
    row[3][0]["box"] = (170, 863, 190, 888)
    with pytest.raises(gui.StudioError):
        tl.button(row, "split")


def test_zoom_bounds_and_argument_validation():
    assert tl.zoom_target("status", None, 19.62) == 19.62
    assert tl.zoom_target("set", 23, 100) == 23
    assert tl.zoom_target("in", None, 96) == 100
    assert tl.zoom_target("out", None, 4) == 0
    assert tl.zoom_target("in", None, 19.62) == 30
    for cmd, level in [("in", 1), ("set", None), ("set", 101), ("set", -1), ("set", 0.1)]:
        with pytest.raises(ValueError):
            tl.zoom_target(cmd, level, 0)


@pytest.mark.parametrize("goal", range(101))
def test_zoom_reaches_every_integer_without_keyboard_events(goal):
    pixel, start, steps = tl.zoom_path(52, goal)
    assert 0 <= pixel <= 52
    assert start == round(100*pixel/52)
    assert abs(steps) <= 2 and start + steps*10 == goal
    if goal == 18:
        assert (pixel, start, steps) == (4, 8, 1)


def test_zoom_rejects_unreachable_level_before_clicking():
    with pytest.raises(gui.StudioError):
        tl.zoom_path(20, 1)


def test_zoom_uses_checked_button_steps_and_detects_missed_clicks(monkeypatch):
    pattern = SimpleNamespace(Value=17.0)
    box = (100, 8, 176, 32)
    slider = SimpleNamespace(ClassName="LightSlider_QML", IsEnabled=True, IsOffscreen=False,
                             GetRangeValuePattern=lambda: pattern)
    calls = []

    def click(x, y):
        calls.append((x, y))
        if x == 191:
            pattern.Value += 10
        elif x == 85:
            pattern.Value -= 10
        else:
            pattern.Value = round((x-112)*100/52)

    st = SimpleNamespace(rel=lambda c: box, click=click, shot=lambda: SimpleNamespace(size=(300, 200)))
    monkeypatch.setattr(tl.ui, "editor", lambda *args: ())
    monkeypatch.setattr(tl.ui, "controls", lambda st: [({"role": "Slider", "enabled": True, "box": box}, slider)])
    monkeypatch.setattr(tl, "button", lambda *args: (10, 20))
    monkeypatch.setattr(tl.time, "sleep", lambda t: None)
    assert tl.zoom(st, 1, "status", None)["level"] == 17 and not calls
    assert tl.zoom(st, 1, "set", 18)["level"] == 18
    assert calls == [(116, 20), (191, 20)]
    assert tl.zoom(st, 1, "set", 1)["level"] == 1
    assert calls[-3:] == [(123, 20), (85, 20), (85, 20)]
    pattern.Value = 0.9999999999999999
    calls.clear()
    assert tl.zoom(st, 1, "set", 1)["level"] == 1 and not calls
    def miss_first_button(x, y):
        if x == 191 and len(calls) == 1:
            calls.append((x, y))
        else:
            click(x, y)

    st.click = miss_first_button
    assert tl.zoom(st, 1, "set", 18)["level"] == 18
    assert calls == [(116, 20), (191, 20), (191, 20)]
    calls.clear()
    pattern.Value = 1
    st.click = lambda x, y: calls.append((x, y))
    with pytest.raises(gui.StudioError, match="not confirmed"):
        tl.zoom(st, 1, "set", 18)
    assert calls == [(116, 20)]


def test_mute_requires_confirming_the_entire_video_track():
    project = timeline((0, 3), (3, 9))
    track = project["tracks"][0]
    track.update(id="main", type=1, muted=True, volume=.8)
    assert tl.audio_track(project, "main") == track
    with pytest.raises(gui.StudioError):
        tl.audio_track(project, "other")
    with pytest.raises(gui.StudioError):
        tl.audio_track({"tracks": [track, track]}, "main")
    track["clips"][1]["type"] = "VideoClip"
    assert tl.audio_track(project, "main") == track
    track["clips"][0]["type"] = "VideoClip"
    assert tl.audio_track(project, "main") == track
    track["clips"][1]["type"] = "AudioClip"
    with pytest.raises(gui.StudioError):
        tl.audio_track(project, "main")


def test_read_native_mute_and_volume():
    nodes = [{"id": "d", "__type__": "Draft", "tracks": ["t"]},
             {"id": "t", "__type__": "Track", "type": 1, "is_muted": True, "volume": .75}]
    track = tl.draft.summarize({"data": {"nodes": nodes}})["tracks"][0]
    assert track["muted"] and track["volume"] == .75


def test_switches_require_clear_active_or_inactive_colors():
    from PIL import Image, ImageDraw

    icons = Image.new("RGB", (88, 20), "#2c2d2e")
    draw = ImageDraw.Draw(icons)
    draw.rectangle((7, 7, 13, 13), fill="#dd2244")
    draw.rectangle((27, 7, 33, 13), fill="#dbdbdb")
    draw.rectangle((47, 7, 53, 13), fill="#dd2244")
    draw.point((50, 10), fill="white")
    assert tl.switch_state(icons, (10, 10), 1)
    assert not tl.switch_state(icons, (30, 10), 1)
    for x in (50, 70):
        with pytest.raises(gui.StudioError):
            tl.switch_state(icons, (x, 10), 1)


def test_partial_toolbar_request_is_never_a_click():
    with pytest.raises(ValueError):
        tl.options(None, 1, None, False)
    with pytest.raises(ValueError):
        tl.options(None, 1, "magnet", None)


def test_audio_track_with_independent_soundtrack():
    project = timeline((0, 3), (3, 9))
    video = project["tracks"][0]
    video.update(id="main", type=1, muted=False, volume=1)
    audio = {"id": "music", "type": 2, "clips": [{"type": "AudioClip"}], "muted": True, "volume": .75}
    project["tracks"].append(audio)
    assert tl.audio_track(project, "main") is video
    assert tl.audio_track(project, "music") is audio
    for other in (dict(audio, clips=[]), dict(audio, id="main"), dict(audio, type=3),
                  dict(audio, clips=[{"type": "VideoClip"}])):
        with pytest.raises(gui.StudioError):
            tl.audio_track({"tracks": [video, other]}, "main")
    with pytest.raises(gui.StudioError):
        tl.audio_track({"tracks": [video, audio, audio]}, "music")


def test_paired_speakers_require_both_icons_and_the_note():
    from PIL import Image, ImageDraw

    image = Image.new("L", (240, 280), 25)
    draw = ImageDraw.Draw(image)
    for y in (133, 209):
        draw.line((56, y-4, 56, y+3), fill=130)
        draw.line((50, y-3, 50, y+1), fill=130)
    with pytest.raises(gui.StudioError, match="header"):
        tl.paired_speakers(image, 100, 1)
    for x, y in ((26, 207), (33, 207), (23, 211), (29, 211)):
        draw.point((x, y), fill=60)
    assert tl.paired_speakers(image, 100, 1) == {1: (56, 133), 2: (56, 209)}
    for top, scale in ((100, 1.25), (104, 1), (270, 1)):
        with pytest.raises(gui.StudioError):
            tl.paired_speakers(image, top, scale)
    draw.line((50, 206, 50, 210), fill=25)
    with pytest.raises(gui.StudioError, match="speaker"):
        tl.paired_speakers(image, 100, 1)


@pytest.mark.parametrize("muted", [True, False])
@pytest.mark.parametrize("brightness", [153, 238])
def test_speaker_state_ignores_hover_brightness(muted, brightness):
    from PIL import Image

    image = Image.new("L", (32, 32), 25)
    with pytest.raises(gui.StudioError, match="distinguish"):
        tl.speaker_muted(image, (12, 12))
    image.putpixel((12, 12), brightness)
    if muted:
        image.putpixel((16, 11), brightness-5)
    else:
        for y in (9, 14):
            image.putpixel((16, y), brightness-27)
        image.putpixel((16, 11), brightness//2)
    assert tl.speaker_muted(image, (12, 12)) is muted
    image.putpixel((16, 9), (brightness+25)//2)
    with pytest.raises(gui.StudioError, match="distinguish"):
        tl.speaker_muted(image, (12, 12))


def test_paired_speakers_reject_a_stale_sibling(monkeypatch):
    points = {1: (56, 100), 2: (56, 176)}
    monkeypatch.setattr(tl, "paired_speakers", lambda *args: points)
    monkeypatch.setattr(tl, "speaker_muted", lambda image, pt: pt == points[2])
    rows = [{"type": 1, "muted": False}, {"type": 2, "muted": True}]
    assert tl.check_pair(None, 67, 1, rows) == points
    rows[1]["muted"] = False
    with pytest.raises(gui.StudioError, match="saved"):
        tl.check_pair(None, 67, 1, rows)


def scored_project():
    data = timeline((0, 4.5), (4.5, 8.5))
    video = data["tracks"][0]
    video.update(id="main", type=1, muted=False)
    for i, c in enumerate(video["clips"]):
        c.update(file=f"shot{i}.osv", source_in=2, source_out=6.5-i*.5, keyframes=[], speed=1,
                 speed_type=0, audio={"separated": False})
    data["tracks"].append({"id": "music", "type": 2, "muted": False, "clips": [
        {"clip_id": "sound", "type": "AudioClip", "timeline": [3, 8], "audio": {"extracted": False}}]})
    return data


@pytest.mark.parametrize("cmd,magnet,i,frame,spans,source", [
    ("split", True, 0, 105, [(0, 105), (105, 135), (135, 255)], [(2, 5.5), (5.5, 6.5), (2, 6)]),
    ("trim_left", False, 1, 150, [(0, 135), (150, 255)], [(2, 6.5), (2.5, 6)]),
    ("trim_left", True, 1, 150, [(0, 135), (135, 240)], [(2, 6.5), (2.5, 6)]),
    ("trim_right", False, 0, 120, [(0, 120), (135, 255)], [(2, 6), (2, 6)]),
    ("trim_right", True, 0, 120, [(0, 120), (120, 240)], [(2, 6), (2, 6)]),
])
def test_video_edit_respects_magnet_but_never_moves_music(cmd, magnet, i, frame, spans, source):
    before = scored_project()
    expected, index = tl.video_plan(before, cmd, str(i), frame, 30, magnet)
    assert before == scored_project() and index == i
    shots, music = tl.tracks(expected)
    assert music == tl.tracks(before)[1]
    assert tl.ranges(shots, 30) == spans
    assert [(c["source_in"], c["source_out"]) for c in shots] == source
    actual = deepcopy(expected)
    if cmd == "split":
        assert not tl.video_verified(expected, actual, 30)
        tl.tracks(actual)[0][1]["clip_id"] = "sound"
        assert not tl.video_verified(expected, actual, 30)
        tl.tracks(actual)[0][1]["clip_id"] = "new"
    assert tl.video_verified(expected, actual, 30)
    for key, value in (("source_in", 2.1), ("file", "other.osv"), ("speed", 2)):
        changed = deepcopy(actual)
        tl.tracks(changed)[0][0][key] = value
        assert not tl.video_verified(expected, changed, 30)
    tl.tracks(actual)[1][0]["timeline"][1] -= 1/30
    assert not tl.video_verified(expected, actual, 30)


def test_scoped_edits_require_unambiguous_identity_and_an_interior_cut():
    for cmd, clip_id, frame in [("split", "0", 135), ("split", "1", 135), ("split", "sound", 105),
                                 ("trim_left", "0", 90.5), ("undo", "0", 120), ("trim_right", "", 120)]:
        with pytest.raises(ValueError):
            tl.video_plan(scored_project(), cmd, clip_id, frame, 30, False)
    for setting, value in (("keyframes", [{"t": 2}]), ("speed", 2), ("effect", {"id": 2}),
                           ("audio", {"separated": True}), ("transition_out", {"id": 3})):
        before = scored_project()
        tl.tracks(before)[0][0][setting] = value
        with pytest.raises(ValueError):
            tl.video_plan(before, "split", "0", 105, 30, True)
    before = scored_project()
    tl.tracks(before)[1][0]["audio"]["extracted"] = True
    with pytest.raises(ValueError):
        tl.video_plan(before, "split", "0", 105, 30, True)


def test_scoped_preview_and_stale_magnet_do_not_select_or_edit(monkeypatch):
    from unittest.mock import Mock
    from dji360 import framing

    data = scored_project()
    player = SimpleNamespace(frame=lambda: 120, running=lambda: False, fps=30, scale=1)
    select = Mock()
    backup = Mock()
    monkeypatch.setattr(tl, "Player", lambda st, pid: player)
    monkeypatch.setattr(tl.draft, "load", lambda pid: (None, data))
    monkeypatch.setattr(tl.draft, "summarize", lambda value: value)
    monkeypatch.setattr(tl, "switches", lambda *a: (None, {"magnet": False}))
    monkeypatch.setattr(framing, "select_ids", select)
    monkeypatch.setattr(tl.draft, "backup", backup)
    preview = tl.edit(None, 1, "trim_right", 120, clip_id="0", preview=True)
    assert preview["tracks"] == [[(0, 120), (135, 255)], [(90, 240)]]
    assert preview["magnet"] is False
    with pytest.raises(gui.StudioError, match="magnet"):
        tl.edit(None, 1, "trim_right", 120, clip_id="0", expected_magnet=True)
    with pytest.raises(ValueError):
        tl.edit(None, 1, "split", 120, expected_magnet=True)
    with pytest.raises(ValueError):
        tl.edit(None, 1, "undo", 120, preview=True)
    for scope, owner in (("timeline", None), ("clip", "0")):
        result = tl.edit(None, 1, "add_marker", 120, clip_id=owner, marker_scope=scope, preview=True)
        assert result["marker_scope"] == scope and result["clip_id"] == owner
        assert result["status"] == "preview" and result["markers"] == []
    with pytest.raises(ValueError):
        tl.edit(None, 1, "undo", 120, marker_scope="timeline")
    select.assert_not_called()
    backup.assert_not_called()


def test_keyframes_over_music_require_the_exact_pose_and_unchanged_sound():
    before = scored_project()
    old = tl.tracks(before)[0][1]
    old["static_view"] = {"yaw": 22}
    index, positions = tl.key_plan(before, "add_keyframe", "1", 150, 30)
    assert (index, positions) == (1, [150])
    first = deepcopy(before)
    pose = tl.tracks(first)[0][1]
    pose.pop("static_view")
    pose["keyframes"] = [{"t": .5, "yaw": 22}]
    assert tl.keys_verified(before, first, 1, [150], 30)
    assert tl.key_plan(first, "remove_keyframe", "1", 150, 30) == (1, [])
    assert tl.keys_verified(first, before, 1, [], 30)
    second = deepcopy(first)
    next_pose = tl.tracks(second)[0][1]
    next_pose["keyframes"].append({"t": 1.5, "yaw": 20})
    assert tl.keys_verified(first, second, 1, [150, 180], 30)
    assert not tl.keys_verified(first, second, 1, [150, 181], 30)
    next_pose["keyframes"][0]["yaw"] += 1
    assert not tl.keys_verified(first, second, 1, [150, 180], 30)
    next_pose["keyframes"][0]["yaw"] -= 1
    second["tracks"][1]["muted"] = True
    assert not tl.keys_verified(first, second, 1, [150, 180], 30)
    with pytest.raises(ValueError):
        tl.key_plan(first, "add_keyframe", "0", 180, 30)
    with pytest.raises(ValueError):
        tl.key_plan(first, "remove_keyframe", "1", 180, 30)


@pytest.mark.parametrize("scope,owner", [("timeline", None), ("clip", "0"), ("clip", "sound")])
def test_marker_identity_and_full_saved_summary(scope, owner):
    before = scored_project()
    before["markers"] = [{"id": "other", "scope": "timeline", "seconds": 2}]
    assert tl.marker_plan(before, "add_marker", scope, owner, 120, 30) == ([owner] if owner else [])
    after = deepcopy(before)
    marker = {"id": "new", "scope": scope, "seconds": 4}
    if owner:
        marker["clip_id"] = owner
    after["markers"].append(marker)
    assert tl.marker_plan(after, "remove_marker", scope, owner, 120, 30) == ([owner] if owner else [])
    assert tl.marker_verified("add_marker", before, after, 120, 30, scope, owner)
    assert tl.marker_verified("remove_marker", after, before, 120, 30, scope, owner)
    assert not tl.marker_verified("remove_marker", before, after, 120, 30)
    assert not tl.marker_verified("add_marker", before, after, 120, 30, "clip", "1")
    changed = deepcopy(after)
    changed["markers"][0]["id"] = "replaced"
    assert not tl.marker_verified("add_marker", before, changed, 120, 30)
    changed = deepcopy(after)
    tl.tracks(changed)[1][0]["timeline"][1] = 7
    assert not tl.confirmed("add_marker", before, changed, 120, 30)
    after["markers"].append(dict(marker, id="duplicate"))
    assert not tl.marker_verified("add_marker", before, after, 120, 30)
    with pytest.raises(ValueError, match="Overlapping"):
        tl.validate("remove_marker", after, 120, 30)


def test_marker_scope_rejects_stale_or_conflicting_selection():
    data = scored_project()
    for scope, owner in (("clip", ""), ("clip", None), ("timeline", "0"), ("clip", "1"), ("clip", "other")):
        with pytest.raises(ValueError):
            tl.marker_plan(data, "add_marker", scope, owner, 120, 30)
    data["markers"] = [{"scope": "clip", "clip_id": "0", "seconds": 4}]
    for scope, owner in (("clip", "sound"), ("timeline", None)):
        with pytest.raises(ValueError, match="different target"):
            tl.marker_plan(data, "remove_marker", scope, owner, 120, 30)
    data["markers"][0]["seconds"] = None
    with pytest.raises(gui.StudioError, match="speed curve"):
        tl.marker_plan(data, "add_marker", "timeline", None, 100, 30)


def gesture_docs():
    before = {"data": {"nodes": [
        {"id": "settings", "__type__": "DraftSettings", "ratio": [16, 9]},
        {"id": "clip", "__type__": "PanoramaVideo", "view_type": 1},
    ]}}
    after = deepcopy(before)
    after["data"]["nodes"][0]["panorama_gesture_mode"] = 1
    return before, after


@pytest.mark.parametrize("explicit", [True, False])
def test_globe_mode_history_in_either_direction(explicit):
    before, after = gesture_docs()
    if explicit:
        before["data"]["nodes"][0]["panorama_gesture_mode"] = 0
    after["data"]["nodes"].reverse()
    assert tl.gesture_history(before, after) == dict(history_change="player_drag_mode", track_changed=False,
                                                     previous_mode="reframe", mode="translate")
    assert tl.gesture_history(after, before) == dict(history_change="player_drag_mode", track_changed=False,
                                                     previous_mode="translate", mode="reframe")


@pytest.mark.parametrize("change", ["clip", "ratio", "duplicate", "another", "missing", "unknown", "boolean", "same"])
def test_globe_history_rejects_ambiguous_or_unrelated_changes(change):
    before, after = gesture_docs()
    rows = after["data"]["nodes"]
    if change == "clip":
        rows[1]["view_type"] = 2
    elif change == "ratio":
        rows[0]["ratio"].reverse()
    elif change == "duplicate":
        rows.append(rows[1])
    elif change == "another":
        for doc in (before, after):
            doc["data"]["nodes"].append(dict(id="other", __type__="DraftSettings"))
    elif change == "missing":
        rows.pop()
    else:
        rows[0]["panorama_gesture_mode"] = {"unknown": 2, "boolean": True, "same": 0}[change]
    assert tl.gesture_history(before, after) is None
    assert tl.gesture_history(after, before) is None


@pytest.mark.parametrize("outcome", ["ready", "timeout", "new_save", "new_editor"])
def test_delayed_undo_rechecks_editor_and_save_without_clicking_again(monkeypatch, outcome):
    from unittest.mock import Mock
    from PIL import Image

    old, new = timeline((0, 3)), timeline((0, 3), (3, 5))
    st = Mock()
    st.shot.return_value = Image.new("RGB", (50, 50), "white")
    player = Mock(state="original", fps=30, scale=1)
    player.running.return_value = False
    player.frame.return_value = 30
    monkeypatch.setattr(tl, "Player", lambda *_: player)
    monkeypatch.setattr(tl.ui, "controls", lambda *_: [])
    monkeypatch.setattr(tl, "button", lambda *_: (25, 25))
    monkeypatch.setattr(tl.draft, "dashboard_controls", lambda *a, **kw: [])
    monkeypatch.setattr(tl.draft, "summarize", lambda value: value)
    monkeypatch.setattr(tl.draft, "backup", lambda pid: "before-undo")
    docs = [old, old, new, old if outcome == "new_save" else new]
    monkeypatch.setattr(tl.draft, "load", Mock(side_effect=[(None, d) for d in docs]))
    monkeypatch.setattr(tl.time, "sleep", lambda *_: None)
    monkeypatch.setattr(tl.time, "monotonic", Mock(side_effect=[0, 1, 17 if outcome == "timeout" else 3]))
    editor = Mock(side_effect=[gui.StudioNotResponding(), "other" if outcome == "new_editor" else "original"])
    monkeypatch.setattr(tl.ui, "editor", editor)
    if outcome == "ready":
        assert tl.edit(st, 1, "undo", 30)["status"] == "verified"
    else:
        with pytest.raises(gui.StudioError, match="draft changed after undo.*before-undo"):
            tl.edit(st, 1, "undo", 30)
    assert editor.call_count == (1 if outcome == "timeout" else 2)
    st.click.assert_called_once_with(25, 25)


@pytest.mark.parametrize("fault", [None, "sibling", "truncated", "speaker", "note", "wrong_type"])
def test_layer_speakers_identify_each_visible_track(fault):
    from PIL import Image, ImageDraw

    image = Image.new("L", (240, 420), 25)
    draw = ImageDraw.Draw(image)
    rows = []
    for i, y in enumerate((133, 209, 277, 345)):
        rows.append(dict(type=2 if i else 1, muted=i == 2))
        draw.line((56, y-4, 56, y+3), fill=153)
        draw.line((50, y-3, 50, y+1), fill=153)
        if i:
            for x, dy in ((26, -2), (33, -2), (23, 2), (29, 2)):
                draw.point((x, y+dy), fill=60)
        if i == 2:
            draw.point((60, y-1), fill=150)
        else:
            draw.point((60, y-3), fill=150)
            draw.point((60, y+2), fill=150)
    if fault == "sibling":
        rows[2]["muted"] = False
    elif fault == "truncated":
        image = image.crop((0, 0, 240, 363))
    elif fault == "speaker":
        draw.line((50, 342, 50, 346), fill=25)
    elif fault == "note":
        draw.point((33, 343), fill=25)
    elif fault == "wrong_type":
        rows[3]["type"] = 1
    if fault:
        with pytest.raises(gui.StudioError):
            tl.layer_speakers(image, 100, 1, rows)
    else:
        assert tl.layer_speakers(image, 100, 1, rows) == [(56, 133), (56, 209), (56, 277), (56, 345)]


@pytest.mark.parametrize("command", ["split", "trim_left", "trim_right"])
def test_cut_video_over_multiple_independent_sounds(command):
    before = scored_project()
    layer = deepcopy(before["tracks"][1])
    layer["id"] = "effects"
    layer["clips"][0]["clip_id"] = "second"
    before["tracks"].append(layer)
    expected, _ = tl.video_plan(before, command, "0", 120, 30, True)
    assert expected["tracks"][1:] == before["tracks"][1:]
    saved = deepcopy(expected)
    if command == "split":
        saved["tracks"][0]["clips"][1]["clip_id"] = "split"
    assert tl.video_verified(expected, saved, 30)
    saved["tracks"][2]["clips"][0]["timeline"][0] += .001
    assert not tl.video_verified(expected, saved, 30)
    layer["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(ValueError):
        tl.video_plan(before, command, "0", 120, 30, True)
