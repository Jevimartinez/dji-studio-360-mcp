from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import framing, gui, perspective_badge as badge


BOX = (106, 1043, 176, 1057)
POPUP = (180, 1000, 354, 1100)


def menu(active="free view"):
    image = Image.new("RGB", (550, 1140), (20, 20, 20))
    draw = ImageDraw.Draw(image)
    for i, mode in enumerate(badge.ORDER):
        if mode == active:
            draw.rectangle((195, 1016+32*i, 199, 1019+32*i), fill="white")
    st = Mock()
    st.shot.return_value = image
    st.ocr.return_value = [(label, (211, 1012+32*i, 320, 1022+32*i))
                           for i, label in enumerate(["Vista libre", "Vista de cámara", "Bloqueo de dirección"])]
    return st


@pytest.mark.parametrize("current", badge.ORDER)
def test_all_three_modes_require_matching_checkmark(current):
    st = menu(current)
    targets = badge.choices(st, POPUP, BOX, current)
    assert list(targets) == list(badge.ORDER)
    assert targets["camera view"] == (265, 1049)
    st._send.assert_not_called()


@pytest.mark.parametrize("case", ["missing", "extra", "reordered", "wrong", "twice", "no_tick",
                                  "two_ticks", "shift", "another_popup"])
def test_unrecognized_menu_blocks_selection(case):
    st = menu(None if case == "no_tick" else "free view")
    lines = st.ocr.return_value
    if case == "missing":
        lines.pop()
    elif case == "extra":
        lines.append(("Unknown", (201, 1110, 320, 1120)))
    elif case == "reordered":
        lines[0], lines[1] = (lines[1][0], lines[0][1]), (lines[0][0], lines[1][1])
    elif case == "twice":
        lines[0] = (lines[1][0], lines[0][1])
    elif case == "two_ticks":
        ImageDraw.Draw(st.shot.return_value).rectangle((195, 1048, 199, 1051), fill="white")
    elif case == "shift":
        lines[2] = (lines[2][0], (225, 1076, 335, 1086))
    popup = (190, 1000, 364, 1100) if case == "another_popup" else POPUP
    with pytest.raises(gui.StudioError):
        badge.choices(st, popup, BOX, "camera view" if case == "wrong" else "free view")
    st._send.assert_not_called()


def test_expansion_arrow_has_a_narrowing_tip_and_clear_background():
    image = Image.new("RGB", (550, 1140), "black")
    assert not badge.arrow(image, BOX)
    draw = ImageDraw.Draw(image)
    draw.line((167, 1049, 169, 1049), fill="white")
    draw.point((168, 1050), fill="white")
    assert badge.arrow(image, BOX)
    draw.line((167, 1052, 169, 1052), fill="white")
    assert not badge.arrow(image, BOX)
    assert not badge.arrow(image, (106, 1043, 176, 1060))


@pytest.mark.parametrize("issue", ["duplicate", "clipped", "wrong_mode", "disabled", "valid"])
def test_badge_uses_selected_shot_anchor_and_exact_caption(monkeypatch, issue):
    st = menu()
    st.ocr.return_value = [("Vista libre", (109, 1045, 159, 1054))]
    item = dict(role="Button", enabled=issue != "disabled", box=BOX)
    buttons = [(item, SimpleNamespace(ClassName="IconTextButton_QMLTYPE_57"))]
    monkeypatch.setattr(badge.ui, "controls", lambda _: buttons*(2 if issue == "duplicate" else 1))
    clips = [{"type": "PanoramaVideo"}]*2
    boxes = [BOX, (192 if issue == "clipped" else 300, 1043, 400, 1057)]
    if issue == "valid":
        assert badge.badge(st, boxes, clips, 0, "free view") == (BOX, False)
    else:
        with pytest.raises(gui.StudioError):
            badge.badge(st, boxes, clips, 0, "direction lock" if issue == "wrong_mode" else "free view")


def test_timeline_does_not_propagate_perspective_to_other_clips():
    with pytest.raises(ValueError, match="requires the inspector"):
        framing.perspective(None, 1, "shot", "free_view", True, "timeline")
    with pytest.raises(ValueError):
        framing.perspective(None, 1, "shot", "camera_view", False, "unknown")


@pytest.mark.parametrize("case", ["changed", "moved", "popup", "option", "stale", "valid", "title", "gain", "layered"])
def test_verify_selection_menu_and_original_project_before_choice(monkeypatch, case):
    st = menu()
    st.hwnd = 1
    st.dialogs.return_value = [SimpleNamespace(ClassName="QQuickPopupItem")]
    st.overlay.return_value = None
    state = (1, 2, None, (1,), (0, 0, 1280, 1200), ())
    player = Mock(pid=1, scale=1, state=state)
    player.running.return_value = False
    player.frame.return_value = 10
    clip = dict(clip_id="clip", view_mode="free view", type="PanoramaVideo")
    old = {"tracks": [{"id": "video", "type": 1, "clips": [clip]}]}
    after = {"tracks": [{"id": "video", "type": 1, "clips": [dict(clip, view_mode="camera view")]}]}
    if case in ("title", "gain", "layered"):
        for doc in (old, after):
            doc["tracks"].extend([
                dict(id="text", type=3, clips=[dict(clip_id="caption", type="TextClip")]),
                dict(id="music", type=2, clips=[dict(clip_id="sound", type="AudioClip", audio={"extracted": False})]),
            ])
            doc["data"] = dict(nodes=[
                dict(id="text", __type__="Track"), dict(id="music", __type__="Track"),
                dict(id="caption", __type__="TextClip", parent_id="text", opacity=1.),
                dict(id="sound", __type__="AudioClip", parent_id="music", gain=.1),
            ])
        if case == "title":
            after["data"]["nodes"][2]["opacity"] -= .00001
        if case == "gain":
            after["data"]["nodes"][3]["gain"] += .00001
        monkeypatch.setattr(badge.framing, "layer_selection", lambda *_: ([BOX], [0]))
    modes = Mock(side_effect=[(BOX, True), (BOX if case != "moved" else (110, 1043, 180, 1057), True),
                              (BOX, True)])
    monkeypatch.setattr(badge, "badge", modes)
    monkeypatch.setattr(badge.move_key, "nodes", lambda _: {})
    monkeypatch.setattr(badge.draft, "load", lambda _: (None, after if st._send.call_count == 2 else old))
    monkeypatch.setattr(badge.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(badge.draft, "backup", Mock(return_value="backup"))
    monkeypatch.setattr(badge.framing, "video_selection", lambda *_: ([BOX], [] if case == "changed" else [0]))
    popup = state[:-1]+((POPUP,),)
    monkeypatch.setattr(badge.ui, "identity", Mock(return_value=popup))
    monkeypatch.setattr(badge.time, "sleep", Mock())
    if case == "popup":
        st.dialogs.return_value = [SimpleNamespace(ClassName="OtherWindow")]
    if case == "stale":
        badge.ui.identity.side_effect = [popup, state]
    if case == "option":
        monkeypatch.setattr(badge, "choices", Mock(side_effect=[{"camera view": (234, 1049)},
                                                               {"camera view": (235, 1049)}]))

    def send(*args, **kwargs):
        if st._send.call_count == 2:
            st.dialogs.return_value = []

    st._send.side_effect = send
    if case in ("valid", "layered"):
        report = badge.change(st, player, old, 0, "camera view")
        assert report["status"] == "verified" and report["via"] == "timeline"
        assert [c.args for c in st._send.call_args_list] == [(1, 168, 1050), (1, 265, 1049)]
        badge.draft.backup.assert_called_once()
    elif case in ("title", "gain"):
        with pytest.raises(gui.StudioError, match="Unconfirmed perspective"):
            badge.change(st, player, old, 0, "camera view")
        assert st._send.call_count == 2
    else:
        with pytest.raises(gui.StudioError):
            badge.change(st, player, old, 0, "camera view")
        assert st._send.call_count == (0 if case in ("moved", "changed") else 1)


@pytest.mark.parametrize("via", ["inspector", "timeline"])
@pytest.mark.parametrize("frame", [0, 239, 1005])
def test_perspective_requires_playhead_inside_selected_shot_before_opening(monkeypatch, via, frame):
    from types import SimpleNamespace
    from dji360 import framing

    shot = {"clip_id": "b", "type": "PanoramaVideo", "view_mode": "free view", "timeline": [8, 33.5]}
    summary = {"tracks": [{"id": "vid", "type": 1, "clips": [dict(shot, clip_id="a", timeline=[0, 8]), shot]}]}
    player = SimpleNamespace(scale=1, fps=30, frame=lambda: frame, running=lambda: False)
    monkeypatch.setattr(framing, "Player", lambda *args: player)
    monkeypatch.setattr(framing.draft, "load", lambda _: (None, summary))
    monkeypatch.setattr(framing.draft, "summarize", lambda doc: doc)
    monkeypatch.setattr(framing, "video_selection", lambda *args: ([], [1]))
    with pytest.raises(gui.StudioError, match="240 through 1004"):
        framing.perspective(None, 1, "b", "direction_lock", False, via)
    assert framing.perspective(None, 1, "b", "free_view", False, via)["status"] == "unchanged"


@pytest.mark.parametrize("case", ["ok", "missing", "extra", "short", "wrong", "two_labels", "unreadable"])
def test_occluded_badge_requires_one_playhead_and_full_mode_match(case):
    image = Image.new("RGB", (300, 180), "#172840")
    box = (106, 81, 215, 95)
    broken = [("Vistadeclmara", (110, 82, 188, 94))]
    good = [("Vista de cámara", (110, 82, 188, 94))]
    if case == "two_labels":
        broken *= 2
    if case != "missing":
        ImageDraw.Draw(image).line((159, 81, 159, 93 if case == "short" else 94), fill="#dddddd")
    if case == "extra":
        ImageDraw.Draw(image).line((122, 81, 122, 94), fill="#ffffff")
    st = Mock()
    st.ocr.side_effect = [broken, [("Vista libre", box)] if case == "wrong" else broken,
                          broken if case == "unreadable" else good]
    if case == "ok":
        assert badge.read_label(st, image, box, "camera view") == good[0][1]
        clean = st.ocr.call_args.kwargs["image"]
        assert clean.getpixel((159, 89)) == image.getpixel((160, 89))
        assert image.getpixel((159, 89)) == (221, 221, 221)
    else:
        with pytest.raises(gui.StudioError):
            badge.read_label(st, image, box, "camera view")
    st._send.assert_not_called()
