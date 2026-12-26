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


def variable_project():
    doc = project()
    nodes = by_id(doc)
    nodes["sa"].update(speed_type=3, speed=1, curve_type=1,
                       curve_speeds=[{"speed": 1}, {"speed": 1, "position": 1000000},
                                     {"speed": 2.17, "position": 1796875},
                                     {"speed": 1, "position": 3000000}, {"speed": 1, "position": 4000000}])
    del nodes["va"]["disable"]
    cuts = [0, 3300000, 35033333, 38033333]
    for i, row in enumerate(nodes["track"]["clips"]):
        row.update(s=cuts[i], e=cuts[i+1])
        nodes[row["id"]]["time_range"] = cuts[i:i+2]
    return doc


def curve_pasted(doc):
    result = deepcopy(doc)
    nodes = by_id(result)
    nodes["sb"].update(speed_type=3, curve_type=1,
                       curve_speeds=[{"speed": 1}, {"speed": 1, "position": 7941266},
                                     {"speed": 2.17, "position": 14269463},
                                     {"speed": 1, "position": 23823800}, {"speed": 1, "position": 31765067}])
    nodes["track"]["clips"][1]["e"] = 29600000
    nodes["track"]["clips"][2].update(s=29600000, e=32600000)
    nodes["b"]["time_range"] = [3300000, 29600000]
    nodes["c"]["time_range"] = [29600000, 32600000]
    return result


@pytest.mark.parametrize("section", ["speed", "speed_group", "all"])
def test_custom_speed_preview_separates_estimates_from_actual_cuts(section, monkeypatch):
    doc = variable_project()
    old = draft.summarize(doc)
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    preview = properties.paste(None, 1, "a", "b", [section], preview=True)
    view = preview["retiming"]
    assert view["preset"] == "custom" and view["estimated_frames"] == 786
    assert view["frame_range"] == [777, 795] and "frames" not in view and "timeline" not in view
    assert view["audio_filter_disabled"] == {"before": False, "after": False}
    assert view["estimated_timeline"][1]["after"] == [29.5, 32.5]
    assert view["points"][2] == {"t": 14.269463, "rate": 2.17}
    assert preview["changes"]["speed"] == {"before": 1, "after": view["points"]}
    assert doc == variable_project()
    saved = curve_pasted(doc)
    estimate, plan = properties.prepare(old, "a", "b", [section], doc=doc)
    actual, confirmed = property_speed.resolve(doc, saved, old, estimate, 1, plan)
    assert confirmed["changes"]["frames"] == 789
    assert confirmed["changes"]["timeline"][1]["after"] == [29.6, 32.6]
    assert actual == draft.summarize(saved) and old == draft.summarize(doc)
    assert property_speed.verified(doc, saved, confirmed, only_speed=True)
    assert "frames" not in plan["changes"]
    monkeypatch.setattr(draft, "load", lambda _: (None, saved))
    assert properties.paste(None, 1, "a", "b", [section])["status"] == "unchanged"


@pytest.mark.parametrize("field", ["speed", "position", "curve_type", "audio", "next", "source", "range"])
def test_curve_verification_rejects_timing_filter_or_audio_drift(field):
    doc = variable_project()
    old = draft.summarize(doc)
    saved = curve_pasted(doc)
    estimate, plan = properties.prepare(old, "a", "b", ["speed"], doc=doc)
    rows = by_id(saved)
    if field in ("speed", "position"):
        rows["sb"]["curve_speeds"][2][field] += 1
    elif field == "curve_type":
        rows["sb"]["curve_type"] = 2
    elif field == "audio":
        rows["vb"]["disable"] = True
    elif field == "next":
        rows["c"]["time_range"][0] += 1
    elif field == "source":
        rows["sa"]["curve_speeds"][1]["position"] += 1
    else:
        rows["sb"]["source_range"][0] += 1
    _, bound = property_speed.resolve(doc, saved, old, estimate, 1, plan)
    assert not property_speed.verified(doc, saved, bound, only_speed=False)


@pytest.mark.parametrize("end", [29600001, 29833333, 29000000, 3300000])
def test_curve_duration_must_be_frame_aligned_and_within_preview_bounds(end):
    doc = variable_project()
    old = draft.summarize(doc)
    saved = curve_pasted(doc)
    by_id(saved)["b"]["time_range"][1] = end
    estimate, plan = properties.prepare(old, "a", "b", ["speed"], doc=doc)
    assert property_speed.resolve(doc, saved, old, estimate, 1, plan) == (None, None)


def test_trimmed_source_and_destination_scale_in_source_time():
    source = {"source_range": [50, 150], "curve_speeds": [
        {"speed": 1, "position": 50}, {"speed": .5, "position": 80}, {"speed": 2, "position": 150}]}
    assert property_speed.scaled_curve(source, {"source_range": [100, 255]}) == [
        {"speed": 1, "position": 100}, {"speed": .5, "position": 146}, {"speed": 2, "position": 255}]
    with pytest.raises(ValueError):
        property_speed.scaled_curve(source, {"source_range": [100, 101]})


@pytest.mark.parametrize("problem", ["start", "end", "missing", "unknown", "negative", "nan", "overlap"])
def test_invalid_curve_rejected_before_paste(problem):
    doc = variable_project()
    node = by_id(doc)["sa"]
    points = node["curve_speeds"]
    if problem == "missing":
        node["curve_speeds"] = []
    elif problem == "unknown":
        node["curve_type"] = 8
    elif problem in ("start", "end"):
        points[0 if problem == "start" else -1]["position"] = 7
    elif problem == "overlap":
        points[2]["position"] = points[1]["position"]
    else:
        points[1]["speed"] = -1 if problem == "negative" else float("nan")
    with pytest.raises(ValueError):
        properties.plan(draft.summarize(doc), "a", "b", ["speed"], doc=doc)


@pytest.mark.parametrize("preset", ["custom", "montage", "hero_moment", "bullet_time", "jump", "fast_in", "fast_out"])
def test_all_speed_presets_keep_each_rate_and_rescale_times(preset):
    from dji360 import speed_graph, studio_ui

    doc = variable_project()
    nodes = by_id(doc)
    times, rates = speed_graph.DEFAULTS[preset]
    nodes["sa"].update(curve_type=studio_ui.PRESETS.index(preset),
                       curve_speeds=[{"position": t*40000, "speed": r} for t, r in zip(times, rates, strict=True)])
    old = draft.summarize(doc)
    expected, plan = properties.prepare(old, "a", "c", ["speed"], doc=doc)
    target = expected["tracks"][0]["clips"][2]
    assert "speed" not in target and target["speed_type"] == 3
    assert target["curve_type"] == nodes["sa"]["curve_type"]
    assert plan["changes"]["preset"] == preset
    assert target["curve_speeds"] == [{"t": t*3/100, "rate": r} for t, r in zip(times, rates, strict=True)]
    assert plan["filters"]["sc"]["curve_speeds"][0] == {"speed": rates[0]}
    assert draft.summarize(doc) == old


def test_curve_over_constant_retains_inactive_multiplier_and_restores_audio(monkeypatch):
    doc = variable_project()
    nodes = by_id(doc)
    nodes["sc"]["speed"] = 1.5
    nodes["vc"]["disable"] = True
    nodes["track"]["clips"][2]["e"] = nodes["c"]["time_range"][1] = 37033333
    original = deepcopy(doc)
    old = draft.summarize(doc)
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    preview = properties.paste(None, 1, "a", "c", ["speed"], preview=True)
    assert preview["changes"]["speed"]["before"] == 1.5
    assert preview["retiming"]["audio_filter_disabled"] == {"before": True, "after": False}
    projected, plan = properties.prepare(old, "a", "c", ["speed"], doc=doc)
    assert "speed" not in projected["tracks"][0]["clips"][2]
    assert plan["filters"]["sc"]["speed"] == 1.5
    assert "disable" not in plan["filters"]["vc"]
    assert doc == original
    assert nodes["vc"]["disable"] and nodes["sc"]["speed_type"] == 1


def test_constant_paste_keeps_the_receivers_dormant_curve(monkeypatch):
    doc = project()
    nodes = by_id(doc)
    rows = [{"speed": .5}, {"speed": 2, "position": 1500000}, {"speed": 1, "position": 3000000}]
    nodes["sc"].update(speed_type=3, curve_type=1, curve_speeds=rows)
    old = draft.summarize(doc)
    monkeypatch.setattr(draft, "load", lambda _: (None, doc))
    preview = properties.paste(None, 1, "a", "c", ["speed"], preview=True)
    assert preview["changes"]["speed"] == {"before": old["tracks"][0]["clips"][2]["curve_speeds"], "after": 1.5}
    expected, plan = properties.prepare(old, "a", "c", ["speed"], doc=doc)
    target = expected["tracks"][0]["clips"][2]
    assert target["speed_type"] == 1 and target["speed"] == 1.5
    assert "curve_speeds" not in target and "curve_type" not in target
    assert plan["filters"]["sc"]["curve_speeds"] == rows
    assert plan["filters"]["sc"]["curve_type"] == 1 and plan["filters"]["vc"]["disable"]
    assert draft.summarize(doc) == old


def test_pasting_a_second_curve_preserves_the_original_speed_track():
    doc = variable_project()
    nodes = by_id(doc)
    nodes["sc"].update(speed_type=3, curve_type=5, curve_speeds=[
        {"speed": .5}, {"position": 1500000, "speed": 4}, {"position": 3000000, "speed": .5}])
    old = draft.summarize(doc)
    expected, plan = properties.prepare(old, "a", "c", ["speed"], doc=doc)
    assert plan["filters"]["sc"]["curve_type"] == 1
    assert plan["filters"]["sc"]["curve_speeds"][2] == {"position": 1347656, "speed": 2.17}
    assert expected["tracks"][0]["clips"][0] == old["tracks"][0]["clips"][0]
    assert draft.summarize(doc) == old
