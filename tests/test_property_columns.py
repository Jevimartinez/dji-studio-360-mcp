import json
from copy import deepcopy

import pytest

from dji360 import draft, gui, properties


def project():
    return {"data": {"nodes": [
        {"__type__": "Draft", "id": "d", "tracks": ["t"]},
        {"__type__": "Track", "id": "t", "clips": [{"id": "a", "e": 3_000_000},
                                                  {"id": "b", "s": 3_000_000, "e": 7_000_000}]},
        {"__type__": "PanoramaVideo", "id": "a", "view_type": 1, "dir_lock_kfs_id": "l"},
        {"__type__": "PanoramaVideo", "id": "b", "freedom_kfs_id": "f"},
        {"__type__": "PanoramaViewKeyframes", "id": "l", "keyframes": [draft._kf_in({"yaw": 20}, 0)]},
        {"__type__": "PanoramaViewKeyframes", "id": "f", "keyframes": [draft._kf_in({"yaw": 35}, 0)]},
    ]}}


@pytest.mark.parametrize("mode, name", [(0, "free view"), (1, "direction lock"), (2, "camera view")])
def test_select_destination_channel(mode, name):
    doc = project()
    doc["data"]["nodes"][2]["view_type"] = mode
    doc["data"]["nodes"][3]["view_type"] = 1 if mode == 0 else 0
    before = deepcopy(doc)
    old = draft.summarize(doc)
    after = properties.plan(old, "a", "b", ["perspective"], doc=doc)
    source, target = after["tracks"][0]["clips"]
    assert doc == before and source == old["tracks"][0]["clips"][0]
    assert target["view_mode"] == name
    assert [k["yaw"] for k in target["keyframes"]] == ([35] if mode == 0 else [])
    assert target.get("static_view") == (draft._kf_out({}, 0) if mode == 1 else None)
    assert properties.plan(after, "a", "b", ["perspective"], doc=doc) == after


def test_reject_inactive_key_changes():
    doc = project()
    saved = deepcopy(doc)
    saved["data"]["nodes"][3]["view_type"] = 1
    assert properties.channels_preserved(doc, saved)
    saved["data"]["nodes"][3]["freedom_kfs_id"] = "l"
    assert not properties.channels_preserved(doc, saved)
    saved["data"]["nodes"][3]["freedom_kfs_id"] = "f"
    saved["data"]["nodes"][-1]["keyframes"].clear()
    assert not properties.channels_preserved(doc, saved)


def add_panel(doc, clip_id, panel_id, *, x=48, width=258, unit=0, **options):
    nodes = doc["data"]["nodes"]
    shot, = [n for n in nodes if n["id"] == clip_id]
    shot["filters"] = [{"k": "CustomRenderFilter", "v": panel_id}]
    data = {"category": "general", "enabled": True, "fitDataPath": "videoSource",
            "stickers": [{"type": "altitude", "x": x, "y": 190, "width": width, "height": 156,
                          "xAlignment": 0, "yAlignment": 0, "graphicRatio": 0,
                          "units": ["m", "ft"], "unitOption": unit}], **options}
    nodes.append({"__type__": "CustomRenderFilter", "parent_id": clip_id,
                  "id": panel_id, "custom_data": json.dumps(data)})


def test_panel_preview_includes_layout_and_no_telemetry(monkeypatch):
    doc = project()
    add_panel(doc, "a", "source", x=75, timerValue=1234567)
    add_panel(doc, "b", "target", unit=1)
    original = deepcopy(doc)
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(draft, "backup", lambda _: pytest.fail("unexpected edit"))
    result = properties.paste(None, 1, "a", "b", ["dashboard"], preview=True)
    assert result["changes"] == {} and result["unavailable"] == ["dashboard"]
    comparison = result["existing_dashboard"]
    assert comparison["current"]["altitude"]["unit"] == "ft"
    assert comparison["source"]["altitude"]["x"] == 75
    assert comparison["source"]["altitude"]["unit"] == "m"
    assert properties.paste(None, 1, "a", "b", ["dashboard"])["status"] == "unchanged"
    assert "1234567" not in str(result) and doc == original


@pytest.mark.parametrize("clip_id", ["a", "b"])
@pytest.mark.parametrize("options", [{"fitDataPath": "private.fit"}, {"offsetTimeEnabled": True},
                                    {"enabled": False}, {"category": "unknown"}, {"stickers": []}])
def test_panel_rejects_external_or_inactive_data(monkeypatch, clip_id, options):
    doc = project()
    for key in ("a", "b"):
        add_panel(doc, key, key+"-filter", **(options if key == clip_id else {}))
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(draft, "backup", lambda _: pytest.fail("unexpected edit"))
    with pytest.raises(ValueError, match="General"):
        properties.paste(None, 1, "a", "b", ["dashboard"])


def test_absent_panel_does_not_clear_and_reflow_is_unchanged(monkeypatch):
    doc = project()
    add_panel(doc, "a", "source", width=128.25)
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(draft, "backup", lambda _: pytest.fail("unexpected edit"))
    result = properties.paste(None, 1, "b", "a", ["dashboard"])
    assert result["status"] == "unchanged" and result["unavailable"] == ["dashboard"]
    preview = properties.paste(None, 1, "a", "b", ["dashboard"], preview=True)
    assert preview["changes"]["dashboard"]["before"] is None
    assert preview["changes"]["dashboard"]["after"]["altitude"]["unit"] == "m"
    add_panel(doc, "b", "target", fitDataPath="")
    assert properties.paste(None, 1, "a", "b", ["dashboard"])["status"] == "unchanged"


@pytest.mark.parametrize("issue", [None, "parent", "x", "unit", "shared", "other", "external", "alias"])
def test_verify_new_filter_and_preserve_others(issue):
    doc = project()
    add_panel(doc, "a", "source", width=128.25)
    old = draft.summarize(doc)
    expected = properties.plan(old, "a", "b", ["dashboard"], doc=doc)
    source = old["tracks"][0]["clips"][0]
    layout = properties.panel_layout(doc, source)
    saved = deepcopy(doc)
    add_panel(saved, "b", "target", fitDataPath="private.fit" if issue == "external" else "",
              x=49 if issue == "x" else 48, unit=1 if issue == "unit" else 0)
    nodes = saved["data"]["nodes"]
    if issue == "parent":
        nodes[-1]["parent_id"] = "a"
    if issue == "shared":
        nodes[3]["filters"][0]["v"] = "source"
    if issue == "other":
        nodes[-2]["custom_data"] += " "
    if issue == "alias":
        nodes[-1]["id"] = nodes[3]["filters"][0]["v"] = "l"
    assert properties.panels_verified(doc, saved, expected, 1, layout) == (issue is None)
