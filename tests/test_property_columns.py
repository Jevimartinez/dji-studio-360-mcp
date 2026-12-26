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
