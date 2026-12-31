"""Selection and saved-node checks for native inspector edits over audio."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import gui, image_controls as image


def project():
    clips = [{"type": "PanoramaVideo", "clip_id": "left"}, {"type": "VideoClip", "clip_id": "right"}]
    audio = {"type": "AudioClip", "clip_id": "bed", "audio": {"extracted": False}}
    return {"tracks": [{"id": "v", "type": 1, "clips": clips}, {"id": "a", "type": 2, "clips": [audio]}]}


def nodes():
    return {"data": {"nodes": [
        dict(id="left", __type__="PanoramaVideo", filters=[]),
        dict(id="right", __type__="VideoClip", filters=[]),
        dict(id="bed", __type__="AudioClip"),
        dict(id="audio", __type__="AudioBasicFilter", parent_id="bed", volume=.123456789),
        dict(id="root", __type__="Draft", assets=["src"]),
    ]}}


def attach(doc, key, field, fid="fx"):
    kind = image.FILTER_TYPES[field]
    rows = doc["data"]["nodes"]
    shot = next(n for n in rows if n["id"] == key)
    shot["filters"].append(dict(k=kind, v=fid))
    rows.append(dict(id=fid, __type__=kind, parent_id=key))
    fx = rows[-1]
    if field == "beauty":
        fx["resource_asset"] = "asset"
        asset = next((n for n in rows if n["id"] == "asset"), None)
        if not asset:
            name = "FT_ImageBeauty"
            asset = dict(id="asset", __type__="Asset", type=7, scheme=5, locator=name, name=name, ref_nodes=[])
            rows.append(asset)
            next(n for n in rows if n["id"] == "root")["assets"].append("asset")
        asset["ref_nodes"].append(fid)
    return fx


@pytest.mark.parametrize("section", image.FILTER_TYPES)
def test_inspector_keeps_audio_and_other_shots_to_full_precision(section):
    doc = nodes()
    keep = image.protected_nodes(nodes(), ["right"], section)
    fx = attach(doc, "right", section)
    fx["level"] = .7
    assert image.protected_nodes(doc, ["right"], section) == keep
    doc["data"]["nodes"][3]["volume"] += 1e-10
    assert image.protected_nodes(doc, ["right"], section) != keep
    doc["data"]["nodes"][3]["volume"] = .123456789
    attach(doc, "left", section, "second")
    assert image.protected_nodes(doc, ["right"], section) != keep
    assert image.protected_nodes(doc, ["left", "right"], section) == keep
    fx["parent_id"] = "left"
    with pytest.raises(gui.StudioError):
        image.protected_nodes(doc, ["right"], section)


def test_one_exact_wheel_resource_can_be_registered():
    keep = image.protected_nodes(nodes(), ["right"], "wheels")
    after = deepcopy(keep)
    after["root"]["assets"].append("extra")
    name = "FT_PrimaryWheel"
    after["extra"] = dict(id="extra", __type__="Asset", type=7, scheme=5, name=name, locator=name)
    assert image.preserved(keep, after, "wheels")
    assert not image.preserved(keep, after, "curves")
    for field, value in (("ref_nodes", ["other"]), ("locator", "Other"), ("type", 6), ("scheme", 4)):
        stale = deepcopy(after)
        stale["extra"][field] = value
        assert not image.preserved(keep, stale, "wheels")
    after["audio"]["volume"] = .4
    assert not image.preserved(keep, after, "wheels")


def test_curve_accepts_only_its_own_channel_metadata():
    doc = nodes()
    keep = image.protected_nodes(nodes(), ["right"], "curves")
    attach(doc, "right", "curves")["metadata_id"] = "meta"
    meta = dict(id="meta", __type__="Metadata", parent_id="fx", entries={"filter.curveColorChannel": 3})
    doc["data"]["nodes"].append(meta)
    assert image.protected_nodes(doc, ["right"], "curves") == keep
    for extra in (dict(parent_id="right"), dict(entries={"filter.curveColorChannel": 9}),
                  dict(entries={"filter.curveColorChannel": 3, "extra": True})):
        stale = deepcopy(doc)
        stale["data"]["nodes"][-1].update(extra)
        with pytest.raises(gui.StudioError):
            image.protected_nodes(stale, ["right"], "curves")


def test_selection_rechecks_audio_and_frame_before_edit(monkeypatch):
    state = project()
    player = Mock(scale=1, pid=1)
    player.running.return_value = False
    player.frame.return_value = 183
    doc = nodes()
    monkeypatch.setattr(image, "Player", lambda *_: player)
    monkeypatch.setattr(image.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(image.draft, "summarize", lambda _: state)
    monkeypatch.setattr(image.ui, "inspector", Mock())
    monkeypatch.setattr(image.framing, "selection", lambda *a, **k: ([(106, 720, 140, 734)], [1]))
    monkeypatch.setattr(image.timeline, "check_pair", Mock())
    bands = Mock(return_value=[((120, 830), False)])
    monkeypatch.setattr(image.framing, "audio_bands", bands)
    st = Mock()
    assert image.image_panel(st, 1, "right", "adjust", allow_flat=True)[3] == 1
    edit = image.PictureEdit(st, player, state, 1, "hsl")
    edit.check()
    player.frame.return_value += 1
    with pytest.raises(gui.StudioError):
        edit.check()
    player.frame.return_value -= 1
    bands.return_value = [((120, 830), True)]
    with pytest.raises(gui.StudioError):
        edit.check()
    with pytest.raises(gui.StudioError):
        image.image_panel(st, 1, "right", "adjust", allow_flat=True)
    state["tracks"][1]["clips"][0]["audio"]["extracted"] = True
    with pytest.raises(gui.StudioError):
        image.image_panel(st, 1, "right", "adjust", allow_flat=True)
    image.ui.inspector.assert_called_once()


def panorama(doc):
    rows = doc["data"]["nodes"]
    rows[0]["filters"].append({"k": "PanoramaFilter", "v": "pf"})
    rows.append(dict(id="pf", __type__="PanoramaFilter", parent_id="left",
                     base_mode=-1, stabilize_inter_frame=1, de_distortion=1))
    return rows[-1]


@pytest.mark.parametrize("setting,field", image.PANORAMA_FIELDS.items())
def test_panorama_checks_only_allow_one_native_attribute(setting, field):
    doc = nodes()
    pf = panorama(doc)
    before = deepcopy(doc)
    keep = image.protected_nodes(doc, ["left"], setting)
    assert doc == before
    pf[field] = "calibration" if setting == "composition_correction" else 0
    assert image.protected_nodes(doc, ["left"], setting) == keep
    for other in ("base_mode", "stabilize_inter_frame", "unrecognized"):
        stale = deepcopy(doc)
        stale["data"]["nodes"][-1][other] = 77
        assert image.protected_nodes(stale, ["left"], setting) != keep
    with pytest.raises(gui.StudioError, match="panorama video"):
        image.protected_nodes(doc, ["right"], setting)
    with pytest.raises(gui.StudioError, match="Missing"):
        image.protected_nodes(nodes(), ["left"], setting)
    pf["parent_id"] = "right"
    with pytest.raises(gui.StudioError, match="ownership"):
        image.protected_nodes(doc, ["left"], setting)


def test_deflicker_filter_can_appear_or_disappear_but_must_belong_to_the_osv():
    doc = nodes()
    pf = panorama(doc)
    keep = image.protected_nodes(deepcopy(doc), ["left"], "deflicker")
    rows = doc["data"]["nodes"]
    rows[0]["filters"].append(dict(k="DeflickerFilter", v="df"))
    rows.append(dict(id="df", __type__="DeflickerFilter", parent_id="left", high_level=1))
    assert image.protected_nodes(doc, ["left"], "deflicker") == keep
    pf["base_mode"] = 1
    assert image.protected_nodes(doc, ["left"], "deflicker") != keep
    rows[-1]["parent_id"] = "right"
    with pytest.raises(gui.StudioError, match="ownership"):
        image.protected_nodes(doc, ["left"], "deflicker")


@pytest.mark.parametrize("problem", [None, "flat", "deselected", "volume", "frame", "mismatch"])
def test_read_native_image_above_audio_never_edits(monkeypatch, problem):
    state, doc = project(), nodes()
    panorama(doc)
    clips = state["tracks"][0]["clips"]
    clips[0]["image"] = dict(spherical_correction=True)
    player = Mock(scale=1, pid=1)
    player.running.return_value = False
    player.frame.return_value = 183
    st, backup, opened = Mock(), Mock(), Mock()
    monkeypatch.setattr(image, "Player", lambda *args: player)
    monkeypatch.setattr(image.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(image.draft, "summarize", lambda _: deepcopy(state))
    monkeypatch.setattr(image.draft, "backup", backup)
    monkeypatch.setattr(image.ui, "inspector", opened)
    idx = int(problem == "flat")
    selected = [idx]
    monkeypatch.setattr(image.framing, "video_selection", lambda *args: ([], selected))
    monkeypatch.setattr(image, "group", lambda *_: ({}, {"spherical_correction": {"checked": problem != "mismatch"}}))

    def scroll(*args, **kwargs):
        if problem == "deselected":
            selected.clear()
        if problem == "volume":
            doc["data"]["nodes"][3]["volume"] += 1e-10
        if problem == "frame":
            player.frame.return_value += 1

    monkeypatch.setattr(image, "scroll_image", scroll)
    args = (st, 1, clips[idx]["clip_id"], "spherical_correction")
    if problem:
        with pytest.raises(ValueError if problem == "flat" else gui.StudioError):
            image.change(*args, "status")
        if problem == "flat":
            opened.assert_not_called()
    else:
        assert image.change(*args, "status") == {"status": "verified", "clip_id": "left", "image": clips[0]["image"]}
        assert image.change(*args, True)["status"] == "unchanged"
    assert not st.mock_calls
    backup.assert_not_called()


@pytest.mark.parametrize("stale", ["identity", "selection", "frame", "settings", None])
def test_deflicker_rechecks_the_project_with_the_native_menu_open(monkeypatch, stale):
    old, doc = project(), nodes()
    panorama(doc)
    current = deepcopy(old)
    player = Mock(pid=1, scale=1, state=(91, 22, None, (1,), (0, 0, 800, 600), ()))
    player.running.return_value = False
    player.frame.return_value = 183
    st, menu = Mock(), Mock(ClassName="QQuickPopupItem")
    st.overlay.return_value = None
    st.dialogs.side_effect = [[menu], [menu], [menu], []]
    st.rel.return_value = (110, 125, 210, 230)
    monkeypatch.setattr(image.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(image.draft, "summarize", lambda _: deepcopy(current))
    monkeypatch.setattr(image.draft, "open_project_ids", lambda: [1])
    monkeypatch.setattr(image.time, "sleep", lambda _: None)
    monkeypatch.setattr(image.ui, "identity", lambda _: (92 if stale == "identity" else 91, *player.state[1:-1],
                                                         (st.rel.return_value,)))
    monkeypatch.setattr(image.framing, "video_selection", lambda *_: ([], [] if stale == "selection" else [0]))
    monkeypatch.setattr(image.framing, "mode_label", Mock(side_effect=[
        (145, y, 195, y+20) for y in (130, 165, 200)]))
    edit = image.PictureEdit(st, player, old, 0, "deflicker")
    if stale == "frame":
        player.frame.return_value += 1
    if stale == "settings":
        current["tracks"][0]["clips"][0]["image"] = {"deflicker": "default"}
    args = (st, 1, {"box": (110, 100, 210, 125)}, "high", 1, edit)
    if stale:
        with pytest.raises(gui.StudioError):
            image.choose_level(*args)
        st._send.assert_not_called()
    else:
        image.choose_level(*args)
        st._send.assert_called_once_with(st.hwnd, 170, 210, hover=.03)


@pytest.mark.parametrize("problem", [None, "selected", "extracted", "volume"])
def test_picture_edit_checks_every_audio_layer(monkeypatch, problem):
    from dji360 import audio_layers

    state, doc = project(), nodes()
    sound = dict(type="AudioClip", clip_id="other", audio={"extracted": problem == "extracted"})
    state["tracks"].append(dict(id="b", type=2, clips=[sound]))
    doc["data"]["nodes"].extend([
        dict(id="other", __type__="AudioClip"),
        dict(id="other-mix", __type__="AudioBasicFilter", parent_id="other", volume=.25),
    ])
    st, player = Mock(), Mock(scale=1, pid=1)
    player.running.return_value = False
    player.frame.return_value = 345
    boxes = [(92, 40, 104, 54), (210, 40, 222, 54)]
    monkeypatch.setattr(image.draft, "load", lambda _: (None, deepcopy(doc)))
    monkeypatch.setattr(image.draft, "summarize", lambda _: deepcopy(state))
    monkeypatch.setattr(image.framing, "selection", lambda *a, **k: (boxes, [0]))
    bands = [((150, 150), False), ((300, 218), problem == "selected")]
    inspect = Mock(return_value=(bands, 32))
    monkeypatch.setattr(audio_layers, "inspect", inspect)
    if problem == "extracted":
        with pytest.raises(gui.StudioError, match="independent"):
            image.PictureEdit(st, player, state, 0, "basic")
        inspect.assert_not_called()
        return
    edit = image.PictureEdit(st, player, state, 0, "basic")
    if problem == "volume":
        doc["data"]["nodes"][-1]["volume"] += 1e-10
    if problem:
        with pytest.raises(gui.StudioError):
            edit.check()
    else:
        assert edit.check() == state
    inspect.assert_called_once_with(st.shot.return_value, boxes, state["tracks"], 1)


def test_picture_edit_rejects_an_empty_intervening_row():
    state = project()
    state["tracks"].insert(1, dict(id="blank", type=2, clips=[]))
    with pytest.raises(gui.StudioError, match="populated"):
        image.framing.video_selection(None, state, 1)
