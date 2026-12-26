import pytest

from dji360 import apply_color


def video(key):
    return {"clip_id": key, "type": "PanoramaVideo", "hsl": {"enabled": True}}


@pytest.mark.parametrize("ids", [[], ["a"], ["b", "a"], ["a", "a"], ["a", "b", "c"]])
def test_apply_all_requires_the_exact_track(ids):
    with pytest.raises(ValueError):
        apply_color.plan([video("a"), video("b")], ids, 0, "hsl")


def test_only_allow_enabled_section_on_multiple_video_clips():
    clips = [video("a"), video("b")]
    ids = ["a", "b"]
    clips[0]["hsl"]["enabled"] = False
    assert apply_color.plan(clips, ids, 1, "hsl") == clips[1]["hsl"]
    with pytest.raises(ValueError):
        apply_color.plan(clips, ids, 0, "hsl")
    with pytest.raises(ValueError):
        apply_color.plan(clips[1:], ids[1:], 0, "hsl")
    clips[0]["type"] = "VideoClip"
    assert apply_color.plan(clips, ids, 1, "hsl") == clips[1]["hsl"]
    clips[0]["type"] = "AudioClip"
    with pytest.raises(ValueError):
        apply_color.plan(clips, ids, 1, "hsl")


def test_verify_full_filter_including_hidden_settings():
    nodes = [{"id": name, "filters": [{"k": "HslFilter", "v": name+"f"}]} for name in "ab"]
    nodes.extend({"id": key+"f", "parent_id": key, "presets": [{"selection": {"h": {"range": .5}}}]}
                 for key in "ab")

    def saved():
        return apply_color.payloads({"data": {"nodes": nodes}}, [video("a"), video("b")], "hsl")

    assert saved()[0] == saved()[1]
    nodes[-1]["presets"][0]["selection"]["h"]["range"] = .25
    assert saved()[0] != saved()[1]
    nodes[0]["filters"] *= 2
    with pytest.raises(apply_color.gui.StudioError):
        saved()


def test_check_style_resource_and_strength_in_saved_payload():
    nodes = []
    for key in ("a", "b"):
        nodes.extend([
            {"id": key, "filters": [{"k": "StyleFilter", "v": key+"f"}]},
            {"id": key+"f", "parent_id": key, "resource_asset": key+"r", "factor": .75},
            {"id": key+"r", "type": 7, "locator": "FT_Test", "ref_nodes": [key+"f"]},
        ])

    def saved():
        return apply_color.payloads({"data": {"nodes": nodes}}, [video("a"), video("b")], "filter")

    assert saved()[0] == saved()[1]
    nodes[-1]["locator"] = "FT_Other"
    assert saved()[0] != saved()[1]
    nodes[-1]["ref_nodes"] = []
    with pytest.raises(apply_color.gui.StudioError):
        saved()


def test_verify_style_allows_new_unique_ids_including_the_source():
    from copy import deepcopy

    a, b = video("a"), video("b")
    old = {"tracks": [{"clips": [a, b]}], "markers": []}
    with pytest.raises(ValueError):
        apply_color.plan([a, b], ["a", "b"], 0, "filter")
    a["filter"] = {"id": "style", "resource": "FT_Test", "linked": True, "enabled": True, "strength": 80}
    assert apply_color.plan([a, b], ["a", "b"], 0, "filter") == a["filter"]
    new = deepcopy(old)
    dest = new["tracks"][0]["clips"][1]
    dest["filter"] = a["filter"].copy()
    assert not apply_color.verified(old, new, "filter", 0)
    dest["filter"]["id"] = "another"
    assert apply_color.verified(old, new, "filter", 0)
    new["tracks"][0]["clips"][0]["filter"]["id"] = "new-source"
    assert apply_color.verified(old, new, "filter", 0)
    dest["filter"]["strength"] = 79
    assert not apply_color.verified(old, new, "filter", 0)
    dest["filter"]["strength"] = 80
    new["markers"].append("new")
    assert not apply_color.verified(old, new, "filter", 0)
    assert "filter" not in b


def test_basic_preview_reports_only_differing_video_ids_without_backup_or_click(monkeypatch):
    from unittest.mock import Mock

    ids = ["a", "b", "c"]
    clips = [dict(video(k), basic=dict(enabled=True, contrast=11 if k != "b" else 0)) for k in ids]
    clips[1]["type"] = "VideoClip"
    sound = {"clip_id": "bed", "type": "AudioClip", "audio": {"extracted": False}}
    summary = {"tracks": [{"id": "v", "type": 1, "clips": clips}, {"id": "a", "type": 2, "clips": [sound]}]}
    nodes = [dict(id=c["clip_id"], __type__=c["type"], filters=[]) for c in clips]
    for i in (0, 2):
        fid = ids[i]+"filter"
        nodes[i]["filters"].append(dict(k="ColorAdjustFilter", v=fid))
        nodes.append(dict(id=fid, parent_id=ids[i], __type__="ColorAdjustFilter", contrast=.11))
    doc = {"data": {"nodes": nodes}}
    player = Mock(scale=1)
    player.running.return_value = False
    player.frame.return_value = 120
    st, backup = Mock(), Mock()
    monkeypatch.setattr(apply_color.draft, "load", lambda _: (None, doc))
    monkeypatch.setattr(apply_color.draft, "summarize", lambda _: summary)
    monkeypatch.setattr(apply_color.draft, "backup", backup)
    monkeypatch.setattr(apply_color.image_controls, "image_panel", lambda *a, **k: (player, summary, clips, 0))
    monkeypatch.setattr(apply_color.image_controls, "scroll_image", Mock())
    monkeypatch.setattr(apply_color.image_controls, "read_levels", lambda _: clips[0]["basic"])
    monkeypatch.setattr(apply_color.curves, "tab", Mock())
    monkeypatch.setattr(apply_color.framing, "video_selection", lambda *a: ([], [0]))
    result = apply_color.apply(st, 1, "a", ids, "basic", preview=True)
    assert result["status"] == "preview" and result["different_clip_ids"] == ["b"]
    assert result["source"] == clips[0]["basic"]
    with pytest.raises(ValueError):
        apply_color.apply(st, 1, "a", ids+["bed"], "basic", preview=True)
    with pytest.raises(ValueError):
        apply_color.apply(st, 1, "a", ids[:2], "basic")
    player.frame.side_effect = [120, 121]
    with pytest.raises(apply_color.gui.StudioError):
        apply_color.apply(st, 1, "a", ids, "basic", preview=True)
    backup.assert_not_called()
    st._send.assert_not_called()


def test_basic_apply_preserves_all_other_adjustments_and_soundtrack():
    from copy import deepcopy

    a, b = video("a"), video("b")
    a.update(basic={"contrast": 11, "enabled": True})
    b.update(type="VideoClip", basic={"contrast": 0, "enabled": True})
    sound = {"clip_id": "bed", "timeline": [3, 8]}
    before = {"tracks": [{"clips": [a, b]}, {"clips": [sound]}]}
    after = deepcopy(before)
    after["tracks"][0]["clips"][1]["basic"]["contrast"] = 11
    assert apply_color.verified(before, after, "basic", 0)
    after["tracks"][1]["clips"][0]["timeline"][1] = 7
    assert not apply_color.verified(before, after, "basic", 0)
    after["tracks"][1]["clips"][0]["timeline"][1] = 8
    after["tracks"][0]["clips"][1]["hsl"]["enabled"] = False
    assert not apply_color.verified(before, after, "basic", 0)


def test_wheel_copy_checks_both_modes_and_new_log_resource():
    from copy import deepcopy

    ids = ["a", "b"]
    clips = [video(key) for key in ids]
    root = dict(id="root", __type__="Draft", assets=["src"])
    nodes = [root] + [dict(id=key, __type__="PanoramaVideo", filters=[]) for key in ids]
    nodes[1]["filters"].append(dict(k="PrimaryWheelsFilter", v="w1"))
    fx = dict(id="w1", __type__="PrimaryWheelsFilter", parent_id="a", lift_r=.11)
    nodes.append(fx)
    original = {"data": {"nodes": nodes}}
    after = deepcopy(original)
    new = after["data"]["nodes"]
    new[0]["assets"].append("log")
    new[2]["filters"] = [dict(k="PrimaryWheelsFilter", v="w2"), dict(k="LogWheelsFilter", v="other")]
    name = "FT_LogWheel"
    new.extend([dict(fx, id="w2", parent_id="b"),
                dict(id="log", __type__="Asset", type=7, scheme=5, name=name, locator=name),
                dict(id="other", __type__="LogWheelsFilter", parent_id="b", layer=-1, local_range=[0, 0])])
    a, b = apply_color.payloads(after, clips, "wheels")
    assert a == b
    assert apply_color.preserved(original, after, ids, "wheels")
    new[-1]["unexpected_level"] = .01
    assert apply_color.payloads(after, clips, "wheels")[1] != a
    new[-2]["name"] = "different"
    assert not apply_color.preserved(original, after, ids, "wheels")


def test_basic_uses_the_footer_and_requires_the_correct_checkbox(monkeypatch):
    from unittest.mock import Mock

    st = Mock()
    st.rel.return_value = (440, 40, 1409, 568)
    check = dict(role="CheckBox", enabled=True, checked=True, name="Basic correction", box=(1430, 215, 1546, 243))
    monkeypatch.setattr(apply_color.ui, "controls", lambda _: [(check, None)])
    st.ocr.return_value = [("Apply to all", (1608, 602, 1689, 616))]
    assert apply_color.button(st, 1, "basic") == (1648, 609)
    st.ocr.assert_called_once_with((1581, 593, 1691, 626), 3)
    check["checked"] = False
    with pytest.raises(apply_color.gui.StudioError):
        apply_color.button(st, 1, "basic")


def test_wheels_copy_verifies_log_only_source_and_independent_offset():
    from copy import deepcopy
    from dji360 import draft

    clips = [dict(video(k), wheels=draft.wheel_values({}),
                  log_wheels=draft.wheel_values({"offset_b": level}, draft.LOG_WHEELS))
             for k, level in zip("ab", (.04, -.11))]
    before = {"tracks": [{"clips": clips}]}
    after = deepcopy(before)
    assert not apply_color.verified(before, after, "wheels", 1)
    target = after["tracks"][0]["clips"][0]
    target["log_wheels"]["offset"]["b"] = -.11
    assert apply_color.verified(before, after, "wheels", 1)
    target["wheels"]["offset"]["b"] = -.11
    assert not apply_color.verified(before, after, "wheels", 1)


def test_empty_primary_created_on_log_copy_does_not_hide_unexpected_primary_edits():
    clips = [video(k) for k in "ab"]
    rows = []
    for key in "ab":
        rows.extend([dict(id=key, filters=[dict(k="LogWheelsFilter", v="log"+key)]),
                     dict(id="log"+key, __type__="LogWheelsFilter", parent_id=key, shadow_r=.12)])
    doc = {"data": {"nodes": rows}}
    rows[0]["filters"].append(dict(k="PrimaryWheelsFilter", v="empty"))
    rows.append(dict(id="empty", __type__="PrimaryWheelsFilter", parent_id="a"))
    left, right = apply_color.payloads(doc, clips, "wheels")
    assert left == right == {"log_wheels": {"shadow_r": .12}}
    rows[-1]["lift_y"] = .001
    assert apply_color.payloads(doc, clips, "wheels")[0] != right


def test_explicit_reset_can_clear_other_shots_without_treating_a_new_clip_as_a_source():
    clips = [video(k) for k in "ab"]
    rows = [dict(id="a", filters=[dict(k="PrimaryWheelsFilter", v="w")]), dict(id="b", filters=[]),
            dict(id="w", __type__="PrimaryWheelsFilter", parent_id="a")]
    doc = {"data": {"nodes": rows}}
    assert apply_color.payloads(doc, clips, "wheels") == [{}, {}]
    assert apply_color.has_saved_wheels(doc, "a")
    assert not apply_color.has_saved_wheels(doc, "b")
