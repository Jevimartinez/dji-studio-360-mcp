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
