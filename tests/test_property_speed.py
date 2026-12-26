"""Regression cases for native Paste Properties speed changes."""
from copy import deepcopy

import pytest

from dji360 import draft, properties, property_speed


def project():
    nodes = [{"id": "draft", "__type__": "Draft", "tracks": ["track"], "draft_settings": "settings"},
             {"id": "settings", "__type__": "DraftSettings", "fps": [30, 1]},
             {"id": "track", "__type__": "Track", "type": 1, "clips": []}]
    cuts = [0, 2666667, 34400000, 37400000]
    for i, key in enumerate(("a", "b", "c")):
        start, end = cuts[i:i+2]
        nodes[2]["clips"].append({"id": key, "s": start, "e": end})
        speed = {"__type__": "SourceRangeFilter", "id": "s"+key, "parent_id": key,
                 "source_range": [0, [4000000, 31765067, 3000000][i]], "speed": 1.5 if i == 0 else 1.0}
        audio = {"__type__": "AudioBasicFilter", "id": "v"+key, "parent_id": key, "volume": .8}
        if i != 1:
            speed["speed_type"] = 1
        if not i:
            audio["disable"] = True
        nodes.extend([{"id": key, "__type__": "PanoramaVideo" if i == 1 else "VideoClip",
                       "time_range": [start, end], "parent_id": "track",
                       "filters": [{"k": n["__type__"], "v": n["id"]} for n in (speed, audio)]}, speed, audio])
    return {"data": {"nodes": nodes}}


def by_id(doc):
    return {n["id"]: n for n in doc["data"]["nodes"]}


def pasted(doc):
    result = deepcopy(doc)
    nodes = by_id(result)
    nodes["sb"].update(speed_type=1, speed=1.5)
    nodes["vb"]["disable"] = True
    nodes["track"]["clips"][1]["e"] = 23833334
    nodes["track"]["clips"][2].update(s=23833334, e=26833334)
    nodes["b"]["time_range"] = [2666667, 23833334]
    nodes["c"]["time_range"] = [23833334, 26833334]
    return result


@pytest.mark.parametrize("section", ["speed", "speed_group", "all"])
def test_preview_frame_quantization_audio_and_downstream_shifts(section, monkeypatch):
    doc = project()
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    preview = properties.paste(None, 1, "a", "b", [section], preview=True)
    assert preview["changes"] == {"speed": {"before": 1, "after": 1.5}}
    assert preview["requires_magnet"] and preview["retiming"] == {
        "rate": 1.5, "frames": 635, "audio_filter_disabled": {"before": False, "after": True},
        "timeline": [{"clip_id": "b", "before": [2.667, 34.4], "after": [2.667, 23.833]},
                     {"clip_id": "c", "before": [34.4, 37.4], "after": [23.833, 26.833]}]}
    if section == "all":
        assert preview["requires_confirm_speed"]
        with pytest.raises(ValueError, match="confirm_speed"):
            properties.paste(None, 1, "a", "b", [section])
    assert doc == project()


def test_speed_repeat_omitted_and_overlap(monkeypatch):
    doc = pasted(project())
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    assert properties.paste(None, 1, "a", "b", ["speed"])["status"] == "unchanged"
    assert properties.paste(None, 1, "c", "a", ["speed_group"])["unavailable"] == ["speed"]
    for names in (["speed", "speed_group"], ["all", "speed"]):
        with pytest.raises(ValueError, match="parent"):
            properties.paste(None, 1, "a", "b", names)
    preview = properties.paste(None, 1, "b", "c", ["speed"], preview=True)
    assert not preview["requires_magnet"] and preview["retiming"]["frames"] == 60
    assert preview["retiming"]["timeline"] == [{"clip_id": "c", "before": [23.833, 26.833],
                                               "after": [23.833, 25.833]}]


@pytest.mark.parametrize("only", [False, True])
def test_speed_requires_exact_audio_filter_track_and_source_ranges(only):
    doc = project()
    old = draft.summarize(doc)
    summary, prediction = properties.prepare(old, "a", "b", ["speed"], doc=doc)
    saved = pasted(doc)
    assert old == draft.summarize(doc) and summary == draft.summarize(saved)
    assert property_speed.verified(doc, saved, prediction, only_speed=only)
    for key, field in [("vb", "disable"), ("va", "volume"), ("sb", "source_range"),
                       ("sa", "speed"), ("track", "clips"), ("c", "time_range")]:
        broken = deepcopy(saved)
        del by_id(broken)[key][field]
        assert not property_speed.verified(doc, broken, prediction, only_speed=only)
    by_id(saved)["a"]["extra"] = True
    assert property_speed.verified(doc, saved, prediction, only_speed=only) is not only


@pytest.mark.parametrize("problem", ["gap", "marker", "transition", "speed_curve", "stored_curve", "link",
                                     "duration", "timing", "group", "audio", "duplicate"])
def test_reject_ambiguous_speed_paste(problem):
    doc = project()
    nodes = by_id(doc)
    old = draft.summarize(doc)
    source, target, _ = old["tracks"][0]["clips"]
    if problem == "gap":
        nodes["track"]["clips"][2]["s"] += 1
    elif problem == "marker":
        old["markers"].append({})
    elif problem == "transition":
        target["transition_out"] = {"id": "effect"}
    elif problem == "speed_curve":
        source["speed_type"] = 3
    elif problem == "stored_curve":
        nodes["sb"]["curve_speeds"] = [{"speed": 1}]
    elif problem == "link":
        nodes["sb"]["parent_id"] = "a"
    elif problem == "duration":
        nodes["sb"]["source_range"] = [0, 200]
    elif problem == "timing":
        nodes["b"]["time_range"][0] += 1
    elif problem == "group":
        target["keyframe_groups"] = [{}]
    elif problem == "audio":
        nodes["b"]["filters"].pop()
    else:
        doc["data"]["nodes"].append(nodes["sa"])
    with pytest.raises(ValueError):
        properties.plan(old, "a", "b", ["speed"], doc=doc)


def test_slow_motion_moves_source_and_intervening_shot_without_changing_their_durations():
    doc = project()
    nodes = by_id(doc)
    nodes["sc"].update(speed=.75)
    nodes["c"]["time_range"][1] = nodes["track"]["clips"][2]["e"] = 38400000
    old = draft.summarize(doc)
    new, prediction = properties.prepare(old, "c", "a", ["speed_group"], doc=doc)
    assert prediction["changes"]["frames"] == 160
    assert prediction["ranges"] == {"a": [0, 5333333], "b": [5333333, 37066666], "c": [37066666, 41066666]}
    assert prediction["changes"]["audio_filter_disabled"] == {"before": True, "after": True}
    assert [c["speed"] for c in new["tracks"][0]["clips"]] == [.75, 1, .75]
    assert draft.summarize(doc) == old
