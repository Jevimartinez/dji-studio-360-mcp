from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import title_fonts as fonts


def documents():
    before = {"data": {"nodes": [
        dict(id="root", __type__="Draft", tracks=["v", "t"], assets=["video", "old"]),
        dict(id="video", __type__="Asset", name="clip"),
        dict(id="old", __type__="Asset", type=8, scheme=13, locator="Segoe UI", name="Segoe UI", ref_nodes=["t"]),
        dict(id="t", __type__="TextClip", resource_asset="old", text="Hello"),
    ]}}
    after = deepcopy(before)
    nodes = after["data"]["nodes"]
    nodes[0]["assets"].append("new")
    del nodes[2]["ref_nodes"]
    nodes[3]["resource_asset"] = "new"
    nodes.append(dict(id="new", __type__="Asset", type=8, scheme=13, locator="Arial", name="Arial", ref_nodes=["t"]))
    return before, after


def test_font_asset_links_are_checked_for_both_new_and_cached_families():
    old, new = documents()
    assert fonts.verified(old, new, "t", "Arial")
    cached = deepcopy(new)
    nodes = cached["data"]["nodes"]
    nodes[-1].pop("ref_nodes")
    nodes[2]["ref_nodes"] = ["t"]
    nodes[3]["resource_asset"] = "old"
    assert fonts.verified(cached, new, "t", "Arial")
    assert fonts.verified(new, cached, "t", "Segoe UI")


@pytest.mark.parametrize("event", ["wrong", "text", "video", "refs", "removed", "duplicate", "asset", "old"])
def test_verify_only_a_font_relink(event):
    old, new = documents()
    nodes = new["data"]["nodes"]
    if event == "text":
        nodes[3]["text"] = "Different"
    if event == "video":
        nodes[1]["name"] = "Another"
    if event == "refs":
        nodes[-1]["ref_nodes"].append("extra")
    if event == "removed":
        del nodes[2]
    if event == "duplicate":
        nodes.append(nodes[-1])
    if event == "asset":
        nodes[-1]["scheme"] = 1
    if event == "old":
        nodes[2]["ref_nodes"] = ["t"]
    assert not fonts.verified(old, new, "t", "Courier New" if event == "wrong" else "Arial")


def test_only_unique_installed_names_and_system_are_recognized():
    names = fonts.families({"Arial", "AB C", "A BC", "System"})
    assert names["arial"] == "Arial"
    assert names["abc"] is None
    assert names["sistema"] == names["system"] == "System"


@pytest.mark.parametrize("fault", [None, "missing", "partial", "moved", "heart", "ambiguous", "conflict"])
def test_read_fonts_requires_matching_labels_and_favorite_icons(monkeypatch, fault):
    st = Mock()
    row = ("Arial", (140, 123, 170, 134))
    other = row
    if fault == "partial":
        other = ("Arial...", row[1])
    if fault == "moved":
        other = ("Arial", (140, 129, 170, 140))
    hits = [] if fault == "missing" else [other]
    if fault == "conflict":
        hits.append(("Arial", (140, 200, 170, 211)))
    st.ocr.side_effect = [[row], hits]
    monkeypatch.setattr(fonts, "heart", lambda im, x, y: None if fault == "heart" else y > 150)
    names = fonts.families({"Arial", "A rial"} if fault == "ambiguous" else {"Arial"})
    result = fonts.rows(st, (100, 100, 356, 524), names)
    assert result == ({} if fault else {"Arial": (128, False)})


@pytest.mark.parametrize("action,family,offset", [
    ("list", "Arial", 0), ("select", None, 0), ("favorite", "Arial", -1),
    ("unfavorite", "Arial", 161), ("unknown", "Arial", 0), ("list", None, True),
])
def test_bad_request_stops_before_font_enumeration(action, family, offset):
    with pytest.raises(ValueError):
        fonts.change(None, 1, "id", action, family, offset)


@pytest.mark.parametrize("moving", [False, True])
def test_wait_for_list_inertia_before_using_coordinates(monkeypatch, moving):
    heights = range(500, 508) if moving else [633, 557, 557]
    read = Mock(side_effect=[{"System": (y, False)} for y in heights])
    guard = Mock()
    monkeypatch.setattr(fonts, "rows", read)
    monkeypatch.setattr(fonts.time, "sleep", lambda _: None)
    if moving:
        with pytest.raises(fonts.gui.StudioError, match="moving"):
            fonts.settled(None, (), {}, guard)
    else:
        assert fonts.settled(None, (), {}, guard) == {"System": (557, False)}
    assert guard.call_count == read.call_count == len(heights)
