import math

import pytest

from dji360 import gui, tracking_view as view
from dji360.tracking_time import TrackingTime


def fixture(speed=2):
    # Offset the clip by three seconds and the source by sixteen.
    groups, paths = [], {}
    for key, start in (("a", 16), ("b", 20)):
        samples = [{"p": round((start+i/30)*1e6), "v": [0, math.radians(i), 0, 60., .5]}
                   for i in range(120)]
        groups.append(dict(type=2, id=key, source_in=start, source_out=start+4, samples=120, active_samples=120))
        paths[key] = dict(id=key, keyframes=samples)
    shot = dict(clip_id="osv", type="PanoramaVideo", timeline=[3., 3.+8/speed], speed=speed, speed_type=1,
                source_in=16., source_out=24., view_mode="free view", keyframes=[], keyframe_groups=groups)
    summary = {"tracks": [{"type": 1, "id": "v", "clips": [shot]}]}
    node = dict(id="osv", __type__="PanoramaVideo", filters=[dict(k="SourceRangeFilter", v="rate")])
    rate = dict(id="rate", parent_id="osv", __type__="SourceRangeFilter", source_range=[16000000, 24000000],
                speed_type=1, speed=speed)
    return {"data": {"nodes": [node, rate]}}, shot, summary, paths


@pytest.mark.parametrize("rate,frames,offset,index", [
    (2, 60, 30, 60), (.5, 240, 60, 30), (1.5, 80, 10, 15), (1.25, 96, 8, 10),
    (4, 30, 29, 116), (.1, 1200, 200, 20)
])
def test_exact_source_sample_and_shared_boundary(rate, frames, offset, index):
    doc, clip, summary, paths = fixture(rate)
    clock = TrackingTime(doc, clip, 30)
    split = 90+frames
    assert clock.bounds(clip["keyframe_groups"][1]) == (split, split+frames)
    assert view.target(summary, paths, "osv", "b", split, 30, clock=clock)[3] == 0
    assert view.target(summary, paths, "osv", "b", split+offset, 30, clock=clock)[3] == index
    for gid, frame in [("a", split), ("b", split-1), ("b", split+frames)]:
        with pytest.raises(gui.StudioError):
            view.target(summary, paths, "osv", gid, frame, 30, clock=clock)
    with pytest.raises(gui.StudioError):
        view.target(summary, paths, "osv", "b", split, 30)


def test_speedup_join_uses_last_displayed_pose_instead_of_skipped_sample():
    doc, clip, _, paths = fixture()
    clock = TrackingTime(doc, clip, 30)
    join, = clock.joins(paths)
    assert join["timeline_frame"] == 150
    assert join["delta"]["yaw"] == -118
    paths["a"]["keyframes"][118]["p"] += 500
    assert clock.joins(paths) == []


@pytest.mark.parametrize("frame,suggestions", [(391, "[390, 392]"), (569, "[568]")])
def test_interpolated_sample_reports_only_exact_frames_within_path(frame, suggestions):
    doc, clip, summary, paths = fixture(.5)
    clock = TrackingTime(doc, clip, 30)
    with pytest.raises(gui.StudioError, match="interpolates") as error:
        view.target(summary, paths, "osv", "b", frame, 30, clock=clock)
    assert suggestions in str(error.value)
    assert clock.joins(paths) == []


@pytest.mark.parametrize("change", ["speed", "curve", "origin", "duration", "owner", "duplicate"])
def test_reject_inconsistent_saved_timing(change):
    doc, clip, _, _ = fixture()
    node, rate = doc["data"]["nodes"]
    if change == "speed":
        rate["speed"] = 1.5
    elif change == "curve":
        clip["speed_type"] = 3
    elif change == "origin":
        rate["source_range"][0] += 50000
    elif change == "duration":
        clip["timeline"][1] -= .1
    elif change == "owner":
        rate["parent_id"] = "other"
    else:
        doc["data"]["nodes"].append(node)
    with pytest.raises((gui.StudioError, ValueError)):
        TrackingTime(doc, clip, 30)


def test_reject_unaligned_timestamp_that_still_rounds_to_the_same_frame():
    doc, clip, summary, paths = fixture()
    clock = TrackingTime(doc, clip, 30)
    paths["b"]["keyframes"][60]["p"] += 500
    with pytest.raises(gui.StudioError, match="timestamp"):
        view.target(summary, paths, "osv", "b", 180, 30, clock=clock)


@pytest.mark.parametrize("rate", [2, 4, .5, 1.5])
def test_join_plan_checks_both_displayed_samples(rate):
    from dji360 import tracking_join as join

    doc, clip, summary, paths = fixture(rate)
    frame = 90+int(120/rate)
    # Large values on skipped samples must not influence the correction.
    for i, sample in enumerate(paths["a"]["keyframes"]):
        sample["v"][1] = math.radians(i-116)
    args = (1, summary, paths, "osv", "b", frame, 30, (0, 0, 949, 534), "input")
    if rate in (.5, 1.5):
        with pytest.raises(gui.StudioError, match="interpolates"):
            join.plan(*args, doc=doc)
        return
    result = join.plan(*args, doc=doc)
    assert result["previous_sample_index"] == 120-rate
    assert result["sample_index"] == 0
    assert result["before"]["yaw"] == pytest.approx(rate-4)
    if rate == 2:
        assert result["targets"] == [2]
    else:
        assert result["action"] is None
    clip["keyframe_groups"][0]["source_out"] -= 1/30
    with pytest.raises(gui.StudioError):
        join.plan(*args, doc=doc)
