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
    lines = [("Video data source", (1815, 410, 1963, 421)), ("Demo.fit", (1815, 493, 1879, 502))]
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


@pytest.mark.parametrize("top,expected", [(427, 421), (493, 487), (558, 552)])
def test_select_each_visible_row(top, expected):
    lines = [("Demo.fit", (1815, top, 1879, top+9))]
    assert source.choice(lines, 1978, "select", Path("Demo.fit")) == (1794, expected)
    with pytest.raises(gui.StudioError):
        source.choice(lines, 1978, "video", None)
    with pytest.raises(gui.StudioError):
        source.choice(lines, 1978, "select", Path("Demo-fit"))


def test_normalized_spaces_in_studio_ocr():
    lines = [("MyRide.fit", (1815, 557, 1879, 566))]
    assert source.listed_row(lines, 1978, Path("My Ride.fit")) == 551


def test_catalog_requires_unique_full_path_even_offscreen():
    rows = [("one/Demo.fit", "Demo.fit", "a", "1")]
    source.registered(rows, Path("one/Demo.fit"))
    source.registered(rows, Path("one/Ride.fit"), True)
    with pytest.raises(ValueError):
        source.registered(rows, Path("two/Demo.fit"))
    with pytest.raises(ValueError):
        source.registered(rows, Path("one/Demo.fit"), True)
    rows.append(("two/De-mo.fit", "De-mo.fit", "b", "2"))
    with pytest.raises(ValueError):
        source.registered(rows, Path("one/Demo.fit"))


@pytest.mark.parametrize("action,step", [("video", 8), ("select", -1)])
def test_scroll_to_data_source_and_reject_moving_catalog(monkeypatch, action, step):
    video = [("Video data source", (1815, 410, 1963, 421))]
    fit = [("Demo.fit", (1815, 557, 1879, 566))]
    state = object()
    entries = [("Demo.fit", "Demo.fit", "a", "1")]
    path = Path("Demo.fit") if action == "select" else None
    target = (1794, 423) if step > 0 else (1794, 551)

    class View:
        scrolled = False

        def wheel(self, x, y, steps):
            assert steps == step and (x, y) == (1900, 500)
            self.scrolled = True

    def page(st, *args):
        return state, video if st.scrolled == (action == "video") else fit

    monkeypatch.setattr(source, "popup", page)
    monkeypatch.setattr(source.ui, "identity", lambda st: state)
    monkeypatch.setattr(source.time, "sleep", lambda _: None)
    monkeypatch.setattr(source, "catalog", lambda: entries)
    monkeypatch.setattr(source, "row_button", lambda st, r, y: (2046, y))
    args = (None, {}, 1978, action, path)
    assert source.locate(View(), *args, entries) == (state, target)
    with pytest.raises(gui.StudioError):
        source.locate(View(), *args, [])


def test_select_rejects_missing_or_ambiguous_adjacent_control(monkeypatch):
    from types import SimpleNamespace
    button = ({"role": "Button", "enabled": True, "box": (2038, 545, 2054, 561)},
              SimpleNamespace(ClassName="QQuickImage"))
    controls = [button]
    monkeypatch.setattr(source.ui, "controls", lambda st: controls)
    assert source.row_button(None, 1978, 552) == (2046, 553)
    with pytest.raises(gui.StudioError):
        source.row_button(None, 1978, 487)
    controls.append(button)
    with pytest.raises(gui.StudioError):
        source.row_button(None, 1978, 552)
