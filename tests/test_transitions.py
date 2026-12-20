from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import gui, transitions as tr


def project(effect=False):
    a = {"type": "PanoramaVideo", "clip_id": "left", "timeline": [0, 3]}
    b = {"type": "PanoramaVideo", "clip_id": "right", "timeline": [3, 9]}
    if effect:
        a["transition_out"] = {"id": "T", "resource": "TR_ShotMoveUpN", "linked": True, "seconds": .9}
    return {"tracks": [{"clips": [a, b]}], "markers": []}


def test_only_exact_changes_to_requested_cut():
    old, new = project(), project(True)
    assert tr.confirmed(old, new, 0, "add", "slide_up")
    assert not tr.confirmed(old, new, 0, "add", "slide_left")
    assert tr.confirmed(new, old, 0, "remove")
    changed = deepcopy(new)
    effect = changed["tracks"][0]["clips"][0]["transition_out"]
    effect["seconds"] = .6
    assert tr.confirmed(new, changed, 0, "duration", seconds=.6)
    effect["id"] = "other"
    assert not tr.confirmed(new, changed, 0, "duration", seconds=.6)
    effect["linked"] = False
    assert not tr.confirmed(old, changed, 0, "add", "slide_up")
    old["markers"].append({"seconds": 2})
    assert not tr.confirmed(new, old, 0, "remove")
    old["tracks"][0]["clips"].pop()
    assert not tr.confirmed(new, old, 0, "remove")


def test_adjacent_clip_and_transition_identity():
    doc = project(True)
    assert tr.target(doc, "left", "right", "select", "T")[0] == 0
    for args in (("right", "left", "select", "T"), ("left", "right", "remove", "other"),
                 ("left", "right", "add", None), ("left", "right", "duration", None)):
        with pytest.raises(ValueError):
            tr.target(doc, *args)
    doc["tracks"][0]["clips"][1]["timeline"][0] = 4
    with pytest.raises(ValueError):
        tr.target(doc, "left", "right", "select", "T")
    doc["tracks"] *= 2
    with pytest.raises(gui.StudioError):
        tr.target(doc, "left", "right", "select", "T")


@pytest.mark.parametrize("seconds", [0, -.5, .15, 2, None, float("nan")])
def test_bad_duration_rejected_before_ui(seconds):
    with pytest.raises(ValueError):
        tr.change(None, 1, "duration", seconds=seconds)


@pytest.mark.parametrize("kw", [dict(download=True), dict(action="remove", preset="slide_left"),
                                dict(action="list", left="clip"), dict(action="add", preset="bad"),
                                dict(action="add", seconds=.4, preset="slide_up")])
def test_reject_unrelated_arguments(kw):
    with pytest.raises(ValueError):
        tr.change(None, 1, **kw)


def test_outline_requires_both_edges():
    im = Image.new("L", (200, 200))
    pen = ImageDraw.Draw(im)
    pen.line((100, 0, 100, 199), 255)
    pen.line((90, 47, 110, 47), 255)
    assert not tr.outlined(im, 100, 50)
    pen.line((90, 117, 110, 117), 255)
    assert tr.outlined(im, 100, 50)
    assert not tr.outlined(im, 55, 50)


def test_catalog_requires_known_labels_and_download_glyph():
    im = Image.new("L", (435, 600))
    lines = [("Básico", (141, 98))]
    lines.extend((label, (141+92*(i % 3), 215+112*(i // 3))) for i, label in enumerate(tr.LABELS))
    assert len(tr.catalog(lines, im)) == len(tr.RESOURCES) == 10
    pen = ImageDraw.Draw(im)
    pen.line((207, 189, 207, 196), 255, 2)
    pen.line((203, 198, 210, 198), 255, 2)
    tiles = tr.catalog(lines, im)
    assert not tiles["slide_left"]["ready"] and tiles["slide_up"]["ready"]
    pen.rectangle((199, 187, 214, 202), 255)
    with pytest.raises(gui.StudioError):
        tr.catalog(lines, im)
    with pytest.raises(gui.StudioError):
        tr.catalog(lines[:-1], im)


def three_shots():
    doc = project(True)
    clips = doc["tracks"][0]["clips"]
    clips.append({"type": "PanoramaVideo", "clip_id": "last", "timeline": [9, 12]})
    return doc, clips


def test_apply_all_needs_complete_ordered_ids():
    _, clips = three_shots()
    ids = ["left", "right", "last"]
    source = clips[0]["transition_out"]
    tr.validate_all(clips, ids, ["T"], source)
    for wrong in (None, ids[:-1], ids[::-1]):
        with pytest.raises(ValueError):
            tr.validate_all(clips, wrong, ["T"], source)
    clips[1]["transition_out"] = dict(source, id="B", seconds=.6)
    for wrong in (None, ["T"], ["B", "T"]):
        with pytest.raises(ValueError):
            tr.validate_all(clips, ids, wrong, source)
    tr.validate_all(clips, ids, ["T", "B"], source)
    clips[-1]["timeline"][0] += 1
    with pytest.raises(ValueError):
        tr.validate_all(clips, ids, ["T", "B"], source)


def test_apply_all_requires_exact_source_and_unique_copies():
    old, clips = three_shots()
    new, saved = three_shots()
    assert not tr.all_confirmed(old, new, 0)
    saved[1]["transition_out"] = copy = dict(clips[0]["transition_out"])
    assert not tr.all_confirmed(old, new, 0)
    copy["id"] = "new"
    assert tr.all_confirmed(old, new, 0)
    for k, v in (("linked", False), ("seconds", .7), ("resource", "other")):
        copy[k] = v
        assert not tr.all_confirmed(old, new, 0)
        copy[k] = clips[0]["transition_out"][k]
    saved[0]["transition_out"]["id"] = "changed"
    assert not tr.all_confirmed(old, new, 0)
    saved[0]["transition_out"]["id"] = "T"
    saved[2]["timeline"][1] = 11
    assert not tr.all_confirmed(old, new, 0)


def test_single_cut_rejects_bulk_confirmation():
    with pytest.raises(ValueError):
        tr.change(None, 1, "reset", clip_ids=["A", "B"])
