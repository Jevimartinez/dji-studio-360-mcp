from copy import deepcopy

import pytest

from dji360 import gui, timeline, titles
from tests.test_local_audio import layered


def project():
    data = layered()
    caption = dict(clip_id="first", type="TextClip", timeline=[0, 3], text="Default text",
                   text_style=dict(bold=True))
    data["tracks"].insert(1, dict(id="lower", type=3, clips=[caption]))
    data["tracks"].append(dict(id="upper", type=3, clips=[dict(caption, clip_id="second")]))
    data["tracks"].append(dict(id="effects", type=2, clips=[
        dict(deepcopy(data["tracks"][2]["clips"][0]), clip_id="sound")]))
    for i, t in enumerate(data["tracks"]):
        t["track"] = i
    data["tracks"][0]["id"] = "video"
    return data


def test_creation_order_is_independent_of_physical_layer():
    before = project()
    assert [t["id"] for t in timeline.layer_rows(before, 2)] == ["video", "music", "effects"]
    assert [t["id"] for t in timeline.layer_rows(before, 3)] == ["video", "lower", "upper"]
    assert titles.insertion(before, "v", 30, 60, None) == (0, 60, 3)
    assert titles.insertion(before, "v", 30, 90, 2) == (0, 90, 2)
    assert titles.title(before, "second") is before["tracks"][3]["clips"][0]
    assert before == project()


def test_insertion_and_removal_preserve_interleaved_soundtracks():
    before = project()
    after = titles.without(before, "first")
    assert [t["id"] for t in after["tracks"]] == ["video", "music", "upper", "effects"]
    assert [t["track"] for t in after["tracks"]] == list(range(4))
    assert titles.inserted(after, before, 0, 1) == "first"
    assert titles.inserted(after, before, 0, 2) is None
    after["tracks"][1]["clips"][0]["audio"]["volume"] = 20
    assert titles.inserted(after, before, 0, 1) is None
    assert before == project()


@pytest.mark.parametrize("fault", ["extra", "video", "empty", "wrong", "extracted", "duplicate"])
def test_mixed_layers_reject_ambiguous_clips(fault):
    d = project()
    if fault == "extra":
        d["tracks"][3]["type"] = 4
    if fault == "video":
        d["tracks"][1]["type"] = 1
    if fault == "empty":
        d["tracks"][3]["clips"].clear()
    if fault == "wrong":
        d["tracks"][1]["clips"][0]["type"] = "AudioClip"
    if fault == "extracted":
        d["tracks"][2]["clips"][0]["audio"]["extracted"] = True
    if fault == "duplicate":
        d["tracks"][2]["clips"][0]["clip_id"] = "second"
    for kind in (2, 3):
        with pytest.raises(gui.StudioError):
            timeline.layer_rows(d, kind)
