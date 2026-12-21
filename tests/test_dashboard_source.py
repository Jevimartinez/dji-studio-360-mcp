import json
from copy import deepcopy
from pathlib import Path

import pytest

from dji360 import dashboard_source as source, gui


def sample(size=12):
    return bytes([size, 16, 0, 0, 3, 0, 0, 0]) + b".FIT" + bytes(size-12) + b"abc00"


@pytest.mark.parametrize("size", [12, 14])
def test_fit_length_and_signature(size):
    data = sample(size)
    assert source.validate(data) == len(data)
    for wrong in (data[:-1], data+b"x", data.replace(b".FIT", b".XYZ"), b"", sample(13)):
        with pytest.raises(ValueError):
            source.validate(wrong)


@pytest.mark.parametrize("action,file", [("video", "demo.fit"), ("select", None), ("import", None), ("delete", None)])
def test_bad_arguments_never_open_dialog(action, file):
    with pytest.raises(ValueError):
        source.change(None, 1, "clip", "id", action, file)


def test_select_only_a_unique_listed_activity_and_never_its_delete_button():
    path = Path("Demo.fit")
    lines = [("Demo.fit", (1815, 493, 1879, 502))]
    assert source.choice(lines, 1978, "video", None) == (1794, 423)
    assert source.choice(lines, 1978, "select", path) == (1794, 487)
    with pytest.raises(ValueError):
        source.choice(lines, 1978, "import", path)
    for wrong in ([], lines*2, [("Other.fit", (1815, 493, 1879, 502))]):
        with pytest.raises(gui.StudioError):
            source.choice(wrong, 1978, "select", path)


def test_source_change_can_reset_metrics_but_not_other_properties():
    active = dict(id="id", linked=True, enabled=True, external_data=False, metrics=["date"])
    old = {"tracks": [{"clips": [{"clip_id": "clip", "dashboard": active}]}]}
    after = deepcopy(old)
    clip = after["tracks"][0]["clips"][0]
    clip["dashboard"].update(external_data=True, metrics=["speed"], offset_ms=0)
    assert source.verified(old, after, 0, True)
    assert not source.verified(old, after, 0, False)
    clip["filter"] = {}
    assert not source.verified(old, after, 0, True)


def test_saved_source_requires_exact_dashboard_id():
    node = {"id": "test", "__type__": "CustomRenderFilter", "custom_data": json.dumps({"fitDataPath": "videoSource"})}
    doc = {"data": {"nodes": [node]}}
    assert source.saved_source(doc, "test") == "videoSource"
    with pytest.raises(gui.StudioError):
        source.saved_source(doc, "other")
