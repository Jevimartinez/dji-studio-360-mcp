import pytest

from dji360 import dashboard_alignment as alignment


@pytest.mark.parametrize("index,unit,scale", [
    (0, "100ms", 100), (1, "1s", 1000), (2, "10s", 10000), (3, "1min", 60000),
    (4, "10min", 600000), (5, "60min", 3600000),
])
def test_one_confirmed_relative_step(index, unit, scale):
    active = dict(external_data=True, time_alignment=True, offset_ms=-100, unit_index=3)
    for step in (-1, 0, 1):
        assert alignment.plan(active, unit, step, -100) == (index, -100+step*scale)


@pytest.mark.parametrize("field,value", [
    ("external_data", False), ("time_alignment", False), ("unit_index", -1),
    ("unit_index", 6), ("unit_index", True), ("offset_ms", None), ("offset_ms", 400),
])
def test_source_and_offset_must_be_current(field, value):
    active = dict(external_data=True, time_alignment=True, offset_ms=200, unit_index=3)
    active[field] = value
    with pytest.raises(ValueError):
        alignment.plan(active, "100ms", 1, 200)


@pytest.mark.parametrize("unit,step", [("2min", 0), ("1s", True), ("1s", 2), ("1s", -2)])
def test_invalid_requests_never_press_a_button(unit, step):
    active = dict(external_data=True, time_alignment=True, offset_ms=0, unit_index=0)
    with pytest.raises(ValueError):
        alignment.plan(active, unit, step, 0)


@pytest.mark.parametrize("text,unit", [("100 ms", "100ms"), ("Is", "1s"), ("IOS", "10s"),
                                       ("I min", "1min"), ("10 min", "10min"), ("60 min", "60min")])
def test_native_unit_ocr(text, unit):
    assert alignment.unit_caption(text) == unit


def test_step_changes_only_offset_and_checks_backup(monkeypatch):
    from copy import deepcopy
    from types import SimpleNamespace

    active = dict(external_data=True, time_alignment=True, offset_ms=0, unit_index=0)
    before = {"tracks": [{"clips": [{"dashboard": active}]}]}
    saved = deepcopy(before)
    player = SimpleNamespace(pid=42, state="editor")
    clicks = []

    def press(x, y):
        clicks.append((x, y))
        if (x, y) == (249, 287):
            saved["tracks"][0]["clips"][0]["dashboard"]["offset_ms"] += 100

    monkeypatch.setattr(alignment.source, "prepare", lambda *args: (player, before, 0, active, 0))
    monkeypatch.setattr(alignment.draft, "backup", lambda pid: "backup")
    monkeypatch.setattr(alignment.source, "open_button", lambda *args, **kwargs: None)
    monkeypatch.setattr(alignment.filters, "read", lambda pid: saved)
    monkeypatch.setattr(alignment.time, "sleep", lambda _: None)
    monkeypatch.setattr(alignment.ui, "identity", lambda st: "editor")
    monkeypatch.setattr(alignment, "popup", lambda *args: None)
    monkeypatch.setattr(alignment, "buttons", lambda *args: ((220, 239), (51, 287), (249, 287)))
    result = alignment.change(SimpleNamespace(click=press), 42, "clip", "id", "100ms", 0, 1)
    assert result["status"] == "verified" and result["backup"] == "backup"
    assert result["dashboard"]["offset_ms"] == 100
    assert clicks == [(249, 287), (80, 137)]
    assert active["offset_ms"] == 0


def test_ten_minutes_uses_verified_row_above_popup_boundary(monkeypatch):
    class View:
        def shot(self):
            return None

        def ocr(self, box, zoom, image):
            index = (box[1]+13-273)//32
            return [(alignment.UNITS[index], box)]

    monkeypatch.setattr(alignment, "popup", lambda *args: None)
    x, y = alignment.option(View(), None, 1978, 4)
    assert 2153 < x < 2243 and 388 < y < 400
