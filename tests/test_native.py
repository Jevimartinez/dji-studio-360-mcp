import pytest

from dji360 import draft, gui, native
from dji360.labels import matches


def test_normalized_player_box_uses_image_bounds():
    assert native.rectangle([0, 0, 1, 1], (100, 50, 900, 500)) == (100, 50, 899, 499)
    assert native.rectangle([0.25, 0.25, 0.75, 0.75], (0, 0, 801, 401)) == (200, 100, 600, 300)


@pytest.mark.parametrize("box", [[0, 0, 0, 1], [1, 1, 0, 0], [0, -1, 1, 1], [0, 0, 2, 1],
                                 [0, 0, 0.001, 1], [0, 0, float("nan"), 1], []])
def test_bad_box_cannot_click(box):
    with pytest.raises(ValueError):
        native.rectangle(box, (0, 0, 800, 450))


def test_never_select_delete():
    assert matches("smart", "@Seguimientointeligente")
    assert not matches("smart", "Eliminar seguimiento inteligente")
    assert not matches("smart", "Delete Smart Tracking")
    assert matches("start", "Iniciar se...")


def test_native_group_survives_summary(monkeypatch):
    spec = draft.ClipSpec("C:/dummy.OSV", 1, 2, [])
    cid, nodes = draft._clip_nodes(spec, "track", 0, 1000000, 1000000, 2000000, "asset", None)
    channel = next(n for n in nodes if n["id"] == nodes[-1]["freedom_kfs_id"])
    channel["group_refs"] = [{"g": "group", "ss": 1000000, "se": 2000000, "kt": 2}]
    nodes.extend([
        {"__type__": "Draft", "id": "draft", "tracks": ["track"]},
        {"__type__": "Track", "id": "track", "clips": [{"id": cid, "e": 1000000}]},
        {"__type__": "PanoramaKeyframeGroup", "id": "group", "type": 2, "parent_id": channel["id"],
         "keyframes": [{"p": 1000000}, {"p": 2000000}]},
    ])
    monkeypatch.setattr(draft, "load", lambda pid: (None, {"data": {"nodes": nodes}}))
    clip = native.single_clip(1)
    group = clip["keyframe_groups"][0]
    assert group["samples"] == 2 and group["last"]["t"] == 1
    assert group["source_in"] == 1 and group["source_out"] == 2
    assert "static_view" not in clip
    nodes[-2]["clips"].append({"id": cid, "e": 2000000})
    with pytest.raises(gui.StudioError, match="one Free View"):
        native.single_clip(1)


def test_camera_movement_needs_a_linked_template_asset():
    spec = draft.ClipSpec("C:/dummy.OSV", 1, 6, [])
    cid, nodes = draft._clip_nodes(spec, "track", 0, 5000000, 1000000, 6000000, "asset", None)
    channel = next(n for n in nodes if n["id"] == nodes[-1]["freedom_kfs_id"])
    channel["group_refs"] = [{"g": "group", "ss": 1000000, "se": 5000000, "kt": 1}]
    nodes.extend([
        {"__type__": "Draft", "id": "draft", "tracks": ["track"]},
        {"__type__": "Track", "id": "track", "clips": [{"id": cid, "e": 5000000}]},
        {"__type__": "PanoramaKeyframeGroup", "id": "group", "type": 1, "asset_id": "template",
         "keyframes": [{"p": 1000000}, {"p": 5000000}]},
        {"__type__": "Asset", "id": "template", "type": 15, "locator": "Camera_360_05",
         "name": "Push In", "ref_nodes": ["group"]},
    ])

    def group():
        return draft.summarize({"data": {"nodes": nodes}})["tracks"][0]["clips"][0]["keyframe_groups"][0]

    assert group()["movement"] == {"preset": "Camera_360_05", "name": "Push In"}
    assert [k["t"] for k in group()["keyframes"]] == [0, 4]
    nodes[-1]["ref_nodes"] = ["other"]
    assert "movement" not in group()


def two_shots():
    return {"tracks": [{"clips": [
        {"clip_id": name, "timeline": [n, n+1], "type": "PanoramaVideo",
         "view_mode": "free view", "keyframes": [{"t": 0}]} for n, name in enumerate("ab")]}]}


def test_tracking_selects_clip_after_cut():
    assert native.tracking_target(two_shots(), 30, 30, None, None, False)[0] == 1
    assert native.tracking_target(two_shots(), 30, 30, "b", 30, True)[0] == 1
    for target, frame in [(None, 30), ("b", None), (None, None)]:
        with pytest.raises(ValueError):
            native.tracking_target(two_shots(), 30, 30, target, frame, True)
    for target, frame in [("a", 30), ("b", 29)]:
        with pytest.raises(gui.StudioError):
            native.tracking_target(two_shots(), 30, 30, target, frame, True)


@pytest.mark.parametrize("fields", [
    {"keyframe_groups": [{"type": 2}]}, {"keyframes": [{}, {}]}, {"speed_type": 3},
    {"speed": 2}, {"view_mode": "camera view"}, {"type": "VideoClip"}])
def test_reject_unsafe_tracking_targets(fields):
    old = two_shots()
    old["tracks"][0]["clips"][0].update(fields)
    with pytest.raises(gui.StudioError):
        native.tracking_target(old, 0, 30, "a", 0, True)


def test_tracking_guard_compares_other_shots():
    old, new = two_shots(), two_shots()
    clips = new["tracks"][0]["clips"]
    groups = [{"type": 2, "samples": 90}]
    clips[1].update(keyframe_groups=groups, keyframes=[])
    assert native.tracked(old, new, 1) == groups
    assert native.tracked(old, new, 0) is None
    clips[0]["keyframes"] = []
    assert native.tracked(old, new, 1) is None


def test_track_protects_active_beauty_edits():
    old, new = two_shots(), two_shots()
    old["tracks"][0]["clips"][0]["beauty"] = draft.beauty_values({"smooth": .4})
    with pytest.raises(gui.StudioError, match="Beauty"):
        native.tracking_target(old, 0, 30, "a", 0, True)
    old["tracks"][0]["clips"][0]["beauty"] = draft.beauty_values({})
    groups = [{"type": 2, "samples": 30}]
    after = new["tracks"][0]["clips"][0]
    after.update(keyframe_groups=groups, beauty=draft.beauty_values({"disable": True}))
    assert native.tracked(old, new, 0) == groups
    assert not after["beauty"]["enabled"]
    after["beauty"]["smooth"] = 1
    assert native.tracked(old, new, 0) is None


def test_next_tracking_save_can_restore_empty_beauty_filter():
    old, new = two_shots(), two_shots()
    a, b = old["tracks"][0]["clips"]
    c, d = new["tracks"][0]["clips"]
    groups = [{"type": 2, "samples": 30}]
    a.update(keyframe_groups=groups, beauty=draft.beauty_values({"disable": True}))
    b.update(beauty=draft.beauty_values({}))
    c.update(keyframe_groups=groups, beauty=draft.beauty_values({}))
    d.update(keyframe_groups=groups, beauty=draft.beauty_values({"disable": True}))
    assert native.tracked(old, new, 1) == groups
    assert native.beauty_changes(old, new) == [{"clip_id": "a", "enabled": True}, {"clip_id": "b", "enabled": False}]
    c["beauty"]["tan"] = 1
    assert native.tracked(old, new, 1) is None


def test_removal_requires_single_matching_group():
    old, new = two_shots(), two_shots()
    clip = old["tracks"][0]["clips"][1]
    group = {"id": "test", "type": 2, "samples": 30}
    clip.update(keyframe_groups=[group], keyframes=[])
    assert native.removal_target(old, 30, 30, "b", "test") == (1, clip)
    for cid, gid in [("a", "test"), ("b", "wrong")]:
        with pytest.raises(gui.StudioError):
            native.removal_target(old, 30, 30, cid, gid)
    assert not native.removed(old, new, 1)
    new["tracks"][0]["clips"][1].update(static_view={"yaw": 40}, keyframes=[])
    assert native.removed(old, new, 1)
    new["tracks"][0]["clips"][0]["keyframes"] = []
    assert not native.removed(old, new, 1)
    clip["beauty"] = draft.beauty_values({"disable": True, "smooth": .4})
    with pytest.raises(gui.StudioError, match="Beauty"):
        native.removal_target(old, 30, 30, "b", "test")
    del clip["beauty"]
    clip["keyframe_groups"].append(group)
    with pytest.raises(gui.StudioError):
        native.removal_target(old, 30, 30, "b", "test")


def test_delete_button_distinct_from_start():
    assert matches("remove smart", "Eliminar seguimiento inteligente")
    assert not matches("remove smart", "Seguimiento inteligente")
    assert not matches("remove smart", "Smart Tracking")


def test_single_shot_tracking_opens_video_from_another_panel(monkeypatch):
    clips = [{"clip_id": "only"}]
    player = type("Player", (), {"pid": 42, "scale": 1})()
    calls = []
    monkeypatch.setattr(native.framing, "select", lambda st, pid, cid: calls.append((pid, cid)))
    monkeypatch.setattr(native.framing, "selection", lambda *args: ([], [0]))
    monkeypatch.setattr(native.ui, "inspector", lambda st, pid, tab: calls.append((pid, tab)))
    native.tracking_panel(None, player, clips, 0)
    assert calls == [(42, "only"), (42, "video")]


def test_multi_shot_tracking_requires_the_selected_shot(monkeypatch):
    player = type("Player", (), {"pid": 42, "scale": 1})()
    monkeypatch.setattr(native.framing, "selection", lambda *args: ([], [0]))
    with pytest.raises(gui.StudioError, match="Select"):
        native.tracking_panel(None, player, [{"clip_id": "a"}, {"clip_id": "b"}], 1)
