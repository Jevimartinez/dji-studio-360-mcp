from copy import deepcopy
from types import SimpleNamespace

import pytest

from dji360 import gui, timeline as tl


def timeline(*spans):
    return {"tracks": [{"clips": [{"timeline": [a, b], "type": "PanoramaVideo", "clip_id": str(i),
                                    "view_mode": "free view", "keyframes": [{"t": 0.0}]}
                                   for i, (a, b) in enumerate(spans)]}], "markers": []}


@pytest.mark.parametrize("cmd,spans", [
    ("split", [(0, 1), (1, 3), (3, 9)]),
    ("trim_left", [(0, 2), (2, 8)]),
    ("trim_left", [(1, 3), (3, 9)]),
    ("trim_right", [(0, 1), (1, 7)]),
    ("trim_right", [(0, 1), (3, 9)])])
def test_check_all_edges(cmd, spans):
    old = timeline((0, 3), (3, 9))
    tl.validate(cmd, old, 30, 30)
    assert tl.confirmed(cmd, old, timeline(*spans), 30, 30)
    assert not tl.confirmed(cmd, old, timeline(*spans[:-1], (3, 7)), 30, 30)
    with pytest.raises(ValueError):
        tl.validate(cmd, old, 90, 30)
    with pytest.raises(gui.StudioError):
        tl.validate(cmd, old, 270, 30)
    old["tracks"] *= 2
    with pytest.raises(gui.StudioError):
        tl.validate(cmd, old, 30, 30)


def test_toggles_require_expected_state_and_frame():
    for kind in ("marker", "keyframe"):
        old = timeline((0, 3))
        new = deepcopy(old)
        if kind == "marker":
            new["markers"].append({"seconds": 1})
        else:
            tl.tracks(new)[0][0]["keyframes"].append({"t": 1})
        for action, before, after in (("add_", old, new), ("remove_", new, old)):
            cmd = action+kind
            tl.validate(cmd, before, 30, 30)
            assert tl.confirmed(cmd, before, after, 30, 30)
            with pytest.raises(ValueError):
                tl.validate(cmd, after, 30, 30)
        assert not tl.confirmed("add_"+kind, old, new, 40, 30)


def test_toolbar_requires_known_anchors():
    row = [({"role": "Button", "box": (20+48*i, 841, 44+48*i, 865), "enabled": True},
            SimpleNamespace(ClassName="TrackToolsButton_QML")) for i in range(6)]
    with pytest.raises(gui.StudioError):
        tl.button(row, "split")
    row[4][0]["id"] = "trackToolsBar.trackDockCutToRight"
    row[5][0]["id"] = "trackToolsBar.markPointButton"
    assert tl.button(row, "split") == (128, 853)
    assert tl.button(row, "add_keyframe") == (320, 853)
    row[3][0]["box"] = (170, 863, 190, 888)
    with pytest.raises(gui.StudioError):
        tl.button(row, "split")


def test_zoom_bounds_and_argument_validation():
    assert tl.zoom_target("status", None, 19.62) == 19.62
    assert tl.zoom_target("set", 23, 100) == 23
    assert tl.zoom_target("in", None, 96) == 100
    assert tl.zoom_target("out", None, 4) == 0
    assert tl.zoom_target("in", None, 19.62) == 30
    for cmd, level in [("in", 1), ("set", None), ("set", 101), ("set", -1), ("set", 0.1)]:
        with pytest.raises(ValueError):
            tl.zoom_target(cmd, level, 0)
