"""Exercise tracking splits, handles, reframing or reset on a disposable eight-second test fixture."""
import argparse
import asyncio
import json
import math
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, gui, native, tracking_range


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def animation_cycle(call, pid, clip, groups, nodes):
    """Check the three possible curve owners around two manual keys."""
    player = await call("dji_player", project_id=pid)
    check(not player["playing"], "Pause before the test")
    args = dict(project_id=pid, clip_id=clip["clip_id"])
    manual = native.free_channel(draft.load(pid)[1], clip["clip_id"])
    summary = draft.summarize(draft.load(pid)[1])
    check([round(k["t"]*30) for k in clip["keyframes"]] == [100, 110]
          and all(k.get("e") == 3 for n in [manual, *nodes.values()] for k in n["keyframes"]),
          "Use two manual keys and Smooth on all recorded samples")
    await call("dji_select_clip", **args)

    async def curve(frame, command, scope, keys, samples):
        await call("dji_player", project_id=pid, command="seek", frame=frame)
        target = dict(**args, expected_frame=frame, command=command)
        plan = await call("dji_tracking_animation", **target)
        check(plan["status"] == "preview" and plan["scope"] == scope
              and (plan["manual_keys"], plan["recorded_samples"]) == (keys, samples), "Check the curve scope")
        changed = await call("dji_tracking_animation", **target, expected_revision=plan["expected_revision"],
                             confirm=True)
        check(changed["status"] == "verified", "Check the saved curve")
        print("Verified", frame, command, scope, flush=True)

    def check_restored():
        saved = draft.load(pid)[1]
        check(native.originals(saved, groups) == nodes and native.free_channel(saved, clip["clip_id"]) == manual
              and draft.summarize(saved) == summary, "The original keys or paths changed")

    for frame, scope, keys, samples in [(95, "tracking_group", 0, 120), (115, "manual_key", 1, 0),
                                         (105, "manual_key", 1, 0)]:
        await curve(frame, "linear", scope, keys, samples)
        if frame == 105:
            await curve(frame, "apply_all", "all_clips", 2, 240)
            saved = draft.load(pid)[1]
            channels = [native.free_channel(saved, clip["clip_id"]), *native.originals(saved, groups).values()]
            check(all(k.get("e") == 1 for n in channels for k in n["keyframes"]), "Check Apply to all")
            await call("dji_timeline", project_id=pid, command="undo", expected_frame=frame)
        await call("dji_timeline", project_id=pid, command="undo", expected_frame=frame)
        check_restored()
    await call("dji_player", project_id=pid, command="seek", frame=player["frame"])
    print("Verified the original curves, manual keys and tracking samples", flush=True)


async def gap_keys(call, pid, clip, groups, nodes, original):
    """Shorten the first path, edit two manual keys and restore the handle."""
    player = await call("dji_player", project_id=pid)
    check(not player["playing"], "Pause before the test")
    args = dict(project_id=pid, clip_id=clip["clip_id"])
    edge = dict(**args, group_id=groups[0]["id"], edge="end")
    result = await call("dji_tracking_range", **edge, expected_frame=120, frame=90)
    check(result["status"] == "verified", "Check the shortened tracking interval")
    trimmed = native.originals(draft.load(pid)[1], groups)
    snapshot = draft.summarize(draft.load(pid)[1])

    async def key(frame, action, **params):
        await call("dji_player", project_id=pid, command="seek", frame=frame)
        target = dict(**args, expected_frame=frame, action=action, **params)
        plan = await call("dji_tracking_keyframe", **target, preview=True)
        check(plan["status"] == "preview" and plan["gap"] == [90, 120], "Check the selected gap")
        changed = await call("dji_tracking_keyframe", **target)
        check(changed["status"] == "verified" and native.originals(draft.load(pid)[1], groups) == trimmed,
              "Inspect the manual key and both tracking paths")
        print("Verified", action, frame, params.get("setting", ""), flush=True)
        return changed["view"]

    await call("dji_select_clip", **args)
    left = await key(100, "add")
    await key(110, "add")
    yaw = round(left["yaw"] + (2 if left["yaw"] <= 178 else -2), 1)
    adjusted = await key(100, "adjust", setting="yaw", value=yaw)
    check(adjusted["yaw"] == yaw, "Check the first manual key")
    manual = native.free_channel(draft.load(pid)[1], clip["clip_id"])["keyframes"]
    check(len(manual) == 2, "Expected two manual keys")
    at_keys = draft.summarize(draft.load(pid)[1])
    await call("dji_player", project_id=pid, command="seek", frame=60)
    path_args = dict(**args, group_id=groups[0]["id"], expected_frame=60)
    view = (await call("dji_tracking_view", **path_args))["view"]
    target_yaw = round(view["yaw"] + (2 if view["yaw"] <= 178 else -2), 1)
    result = await call("dji_tracking_view", **path_args, setting="yaw", value=target_yaw)
    check(result["status"] == "verified" and native.free_channel(
        draft.load(pid)[1], clip["clip_id"])["keyframes"] == manual, "Check the neighboring keys")
    await call("dji_timeline", project_id=pid, command="undo", expected_frame=60)
    check(draft.summarize(draft.load(pid)[1]) == at_keys and native.originals(
        draft.load(pid)[1], groups) == trimmed, "Check paths after Undo")
    print("Verified path correction beside both keys", flush=True)
    for old_end, new_end in [(90, 60), (60, 90)]:
        result = await call("dji_tracking_range", **edge, expected_frame=old_end, frame=new_end)
        check(result["status"] == "verified" and native.free_channel(
            draft.load(pid)[1], clip["clip_id"])["keyframes"] == manual, "Check manual keys after trim")
        print("Verified tracking end", new_end, "beside both keys", flush=True)
    check(draft.summarize(draft.load(pid)[1]) == at_keys, "Check the restored range")
    await key(110, "remove")
    await key(100, "remove")
    check(draft.summarize(draft.load(pid)[1]) == snapshot, "Check the trimmed shot")
    result = await call("dji_tracking_range", **edge, expected_frame=90, frame=120)
    expected = {k: v for k, v in original.items() if k not in ("project", "draft")}
    check(result["status"] == "verified" and native.originals(draft.load(pid)[1], groups) == nodes
          and draft.summarize(draft.load(pid)[1]) == expected, "Inspect the restored draft")
    await call("dji_player", project_id=pid, command="seek", frame=player["frame"])
    print("Verified the original project and all tracking samples", flush=True)


async def preview_target(call, pid, original):
    """Use the tracking gap on the right of a split without starting another pass."""
    clips = original["tracks"][0]["clips"]
    check([c["timeline"] for c in clips] == [[0, 2], [2, 8]] and original["fps"] == [30, 1]
          and len(original["tracks"]) == 1 and not original["markers"], "Use the split test project")
    right = clips[1]
    groups = native.paths_on_track(original)
    paths = native.originals(draft.load(pid)[1], groups)
    jobs = gui.export_jobs(100)
    check(len(paths) == 3 and native.available_range(right, 60, 30) ==
          {"start_frame": 60, "end_frame": 120, "frames": 60}, "Leave only frames 60 through 119 open")
    await call("dji_player", project_id=pid, command="seek", frame=60)
    await call("dji_select_clip", project_id=pid, clip_id=right["clip_id"])
    args = dict(project_id=pid, clip_id=right["clip_id"], expected_frame=60, expected_end_frame=120,
                expected_groups=[g["id"] for g in right["keyframe_groups"]],
                box=[.422, .735, .507, .873], preview_box=True)
    initial = None
    for want in (True, False):
        result = await call("dji_smart_track", **args, speed_multiplier=want)
        if initial is None:
            initial = result["previous_speed_multiplier"]
        check(result["status"] == "preview" and result["cancelled"] and result["speed_multiplier"] is want
              and result["previous_speed_multiplier"] is initial and result["frame"] == 60,
              "Check speed multiplier and Cancel")
        check(await call("dji_read_project", project_id=pid) == original and gui.export_jobs(100) == jobs
              and native.originals(draft.load(pid)[1], groups) == paths, "Check the queue, project and paths")
        print("Verified target preview and Cancel", want, flush=True)


async def split_cycle(call, pid, clip, groups, nodes):
    player = await call("dji_player", project_id=pid)
    check(not player["playing"], "Pause before the test")
    original = draft.summarize(draft.load(pid)[1])

    def restored():
        doc = draft.load(pid)[1]
        return draft.summarize(doc) == original and native.originals(doc, groups) == nodes

    for frame in (61, 120, 180, 60):
        await call("dji_player", project_id=pid, command="seek", frame=frame)
        args = dict(project_id=pid, command="split", clip_id=clip["clip_id"], expected_frame=frame)
        preview = await call("dji_timeline", **args, preview=True)
        check(preview["status"] == "preview" and restored(), "Check split preview")
        result = await call("dji_timeline", **args)
        check(result["status"] == "verified" and result["tracks"] == [[[0, frame], [frame, 240]]],
              "Check split at requested frame")
        doc = draft.load(pid)[1]
        left, right = draft.summarize(doc)["tracks"][0]["clips"]
        copies = native.originals(doc, right["keyframe_groups"])
        check(native.originals(doc, left["keyframe_groups"]) == nodes and len(copies) == 2
              and copies.keys().isdisjoint(nodes), "Check the independent tracking groups")
        for item in result["tracking"]:
            old, new = nodes[item["group_id"]], copies[item["right_group_id"]]
            check(old["keyframes"] == new["keyframes"], "Tracking samples changed")
            start = 120*int(item["group_id"] == groups[1]["id"])
            left_range = [start, min(frame, start+120)] if start < frame else None
            right_range = [max(frame, start), start+120] if frame < start+120 else None
            check((item["left_range"], item["right_range"]) == (left_range, right_range),
                  "Check visible tracking ranges")
        await call("dji_timeline", project_id=pid, command="undo", expected_frame=frame)
        check(restored(), "Undo did not restore all tracking samples")
        print("Verified tracking split and Undo", frame, flush=True)
    await call("dji_player", project_id=pid, command="seek", frame=player["frame"])


async def numeric_join_cycle(call, pid, clip, groups, nodes):
    """Correct up to two axes at a shared boundary and compare saved samples independently."""
    def state():
        return {n["id"]: n for n in draft.load(pid)[1]["data"]["nodes"]}

    player = await call("dji_player", project_id=pid)
    initial = state()
    check(not player["playing"] and all(initial[k] == v for k, v in nodes.items()), "Pause on the original paths")
    await call("dji_player", project_id=pid, command="seek", frame=120)
    await call("dji_select_clip", project_id=pid, clip_id=clip["clip_id"])
    left, right = (g["id"] for g in groups)
    args = dict(project_id=pid, clip_id=clip["clip_id"], group_id=right, expected_frame=120, method="input")
    history = []
    for _ in range(2):
        before = state()
        plan = await call("dji_tracking_join", **args)
        check(plan["status"] == "preview" and state() == before, "Preview changed the test shot")
        if not plan["action"]:
            break
        check(plan["edits"] == len(plan["targets"]) in (1, 2), "Unexpected numeric plan")
        result = await call("dji_tracking_join", **args, confirm=True, expected_revision=plan["expected_revision"])
        after = state()
        check(result["status"] == "verified" and result["targets"] == plan["targets"]
              and after.keys() == before.keys() and [k for k in after if after[k] != before[k]] == [right],
              "Inspect the saved tracking edit")
        for i, axis in enumerate(("pitch", "yaw")):
            out = before[left]["keyframes"][-1]["v"][i]
            incoming = after[right]["keyframes"][0]["v"][i]
            actual = (math.degrees(incoming-out)+180) % 360-180
            check(abs(actual-result["residual"][axis]) < .0002, "Inspect the saved " + axis + " residual")
        history.append((before, result["edits"]))
        print("Verified", result["action"], result["residual"], flush=True)
    check(history, "Use a correctable join for this check")
    last = await call("dji_tracking_join", **args)
    check(last["action"] is None and last["edits"] == 0, "Inspect the remaining adjustment")
    for before, edits in reversed(history):
        for _ in range(edits):
            undo = await call("dji_timeline", project_id=pid, expected_frame=120, command="undo")
            check(undo["status"] == "verified", "Check Undo in Studio")
        check(state() == before, "Undo did not recover all original nodes")
    check(state() == initial, "Check the original project")
    await call("dji_player", project_id=pid, command="seek", frame=player["frame"])
    print("Verified numeric tracking join and Undo", flush=True)


async def join_cycle(call, pid, clip, groups, nodes):
    """Check a same-shot inspector edit and the automatic gesture across a real split."""
    def state():
        doc = draft.load(pid)[1]
        summary = draft.summarize(doc)
        return summary, native.originals(doc, native.paths_on_track(summary))

    player = await call("dji_player", project_id=pid)
    initial = state()
    check(not player["playing"] and initial[1] == nodes, "Pause on the unchanged test fixture")
    await call("dji_player", project_id=pid, command="seek", frame=120)
    cut = dict(project_id=pid, expected_frame=120)
    for method in ("inspector", "auto"):
        cid, gid = clip["clip_id"], groups[1]["id"]
        if method == "auto":
            split = await call("dji_timeline", **cut, command="split", clip_id=cid)
            check(split["status"] == "verified", "Check split at the tracking join")
            cid = split["clip_ids"][1]
            gid, = [g["right_group_id"] for g in split["tracking"] if g["group_id"] == gid]
        before = state()
        await call("dji_select_clip", project_id=pid, clip_id=cid)
        args = dict(**cut, clip_id=cid, group_id=gid, method=method)
        plan = await call("dji_tracking_join", **args)
        check(plan["status"] == "preview" and plan["action"] and state() == before,
              "Use a correctable join and inspect the preview")
        result = await call("dji_tracking_join", **args, confirm=True, expected_revision=plan["expected_revision"])
        after = state()[1]
        check(result["status"] == "verified" and result["action"] == plan["action"]
              and before[1].keys() == after.keys()
              and [key for key in after if after[key] != before[1][key]] == [gid]
              and sum(v*v for v in result["remaining_error"].values())
              < sum(v*v for v in plan["alignment_error"].values()), "Inspect the saved paths and alignment")
        # This fixture has two separate 120-sample groups. Measure both sides
        # directly from the saved poses, independently of the reported offset.
        outgoing = after[plan["previous_group"]]["keyframes"][-1]["v"]
        incoming = after[gid]["keyframes"][0]["v"]
        for index, axis in enumerate(("pitch", "yaw")):
            angle = math.degrees(incoming[index] - outgoing[index])
            if axis == "yaw":
                angle = (angle + 180) % 360 - 180
            check(abs(result["residual"][axis] - angle) < .0002, "Check the saved " + axis + " residual")
        await call("dji_timeline", **cut, command="undo")
        check(state() == before, "Inspect Undo of the join correction")
        if method == "auto":
            await call("dji_timeline", **cut, command="undo")
        check(state() == initial, "Check the restored project and all tracking samples")
        print("Verified", method, result["action"], result["residual"], "and Undo", flush=True)
    await call("dji_player", project_id=pid, command="seek", frame=player["frame"])


async def angle_cycle(call, pid, clip, groups, nodes):
    """Apply each of the four side views to a path and undo it separately."""
    player = await call("dji_player", project_id=pid)
    initial = draft.summarize(draft.load(pid)[1])

    def restored():
        doc = draft.load(pid)[1]
        return draft.summarize(doc) == initial and native.originals(doc, groups) == nodes

    check(not player["playing"] and not (await call("dji_multiview", project_id=pid))["enabled"],
          "Pause in single view before testing side angles")
    await call("dji_player", project_id=pid, command="seek", frame=120)
    cid, gid = clip["clip_id"], groups[1]["id"]
    for pane, yaw in enumerate((0, 180, -90, 90), 1):
        await call("dji_select_clip", project_id=pid, clip_id=cid)
        await call("dji_multiview", project_id=pid, enabled=True)
        args = dict(project_id=pid, expected_frame=120, clip_id=cid, group_id=gid, pane=pane)
        plan = await call("dji_multiview_angle", **args)
        check(plan["status"] == "preview" and plan["target"]["yaw"] == yaw and restored(),
              "Check the proposed angle and tracking path")
        if not plan["already_set"]:
            result = await call("dji_multiview_angle", **args, confirm=True,
                                expected_revision=plan["expected_revision"])
            saved = native.originals(draft.load(pid)[1], groups)
            check(result["status"] == "verified" and saved[groups[0]["id"]] == nodes[groups[0]["id"]]
                  and saved[gid] != nodes[gid], "Inspect the saved side view")
        await call("dji_multiview", project_id=pid, enabled=False)
        if not plan["already_set"]:
            await call("dji_timeline", project_id=pid, command="undo", expected_frame=120)
        check(restored(), "Check Undo and every tracking sample")
        print("Verified side view", pane, yaw, flush=True)
    await call("dji_player", project_id=pid, command="seek", frame=player["frame"])


async def snapshot_target(client, call, pid, clip, output):
    """Render a target image on an untracked fixture, draw a test box and cancel."""
    import base64
    from io import BytesIO

    from PIL import Image

    from dji360 import snapshot

    path = snapshot.destination(output)
    start = await call("dji_player", project_id=pid)
    before = draft.load(pid)[1]
    check(not start["playing"] and clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
          and clip.get("static_view") and clip.get("speed") == 1, "Pause on an unkeyed Free View OSV")
    check(not (await call("dji_multiview", project_id=pid))["enabled"], "Return to single view")
    key = clip["clip_id"]
    await call("dji_select_clip", project_id=pid, clip_id=key)
    position = await call("dji_player", project_id=pid, command="seek", frame=90)
    check(position["frame"] == 90 and draft.load(pid)[1] == before, "Check the paused frame")
    args = dict(project_id=pid, clip_id=key, expected_frame=90)
    result = await client.call_tool("dji_smart_track", dict(args, snapshot_output=str(path)))
    check(not result.is_error and len(result.content) == 2 and result.content[1].type == "image",
          "Check the native snapshot dialog and output folder before retrying")
    info = json.loads(result.content[0].text)
    check(info["preview_source"] == "snapshot" and info["snapshot"]["output"] == str(path)
          and info.get("expected_preview") and info["available_range"]["frames"] == 150
          and snapshot.verify_file(path, tuple(info["snapshot"]["size"])), "Check the saved reframed JPEG")
    with Image.open(BytesIO(base64.b64decode(result.content[1].data)), formats=["JPEG"]) as image:
        check(image.getbbox() and list(image.size) == info["preview_size"], "Check the preview pixels")
    check(draft.load(pid)[1] == before, "The preview changed the draft")
    args.update(box=[.4, .4, .6, .6], preview_box=True, expected_end_frame=240)
    stale = await client.call_tool("dji_smart_track", dict(args, expected_preview="expired"))
    check(stale.is_error and "expired" in stale.content[0].text and draft.load(pid)[1] == before,
          "The stale preview was not rejected")
    preview = await call("dji_smart_track", **args, expected_preview=info["expected_preview"])
    check(preview["cancelled"] and preview["box"] == args["box"] and draft.load(pid)[1] == before,
          "Check Cancel and the original shot")
    await call("dji_select_clip", project_id=pid, clip_ids=[])
    final = await call("dji_player", project_id=pid, command="seek", frame=start["frame"])
    check(final["frame"] == start["frame"] and not final["playing"] and draft.load(pid)[1] == before,
          "Verify the original playhead and draft")
    print("Verified native JPEG, preview token, box and Cancel", flush=True)


async def seek_cycle(client, call, pid, clip, groups, paths, all_curves):
    """Check exact and approximate seeks, skipped samples and rollback of each speed change."""
    from dji360.timeline import history_nodes

    def saved():
        return history_nodes(draft.load(pid)[1])

    original = saved()
    args = dict(project_id=pid, clip_id=clip["clip_id"])
    selection = await call("dji_select_clip", project_id=pid)
    check(not (await call("dji_player", project_id=pid))["playing"], "Pause before the test")
    cases = [(1, [(0, 119, 119), (1, 0, 120)]),
             (2, [(1, 61, None), (1, 60, 90)]),
             (.5, [(1, 30, 300)]),
             ("montage", [(1, 0, None), (0, 30, 30), (0, 45, 43), (1, 60, 150)])]
    if all_curves:
        cases.extend([("hero_moment", [(0, 60, 44)]), ("bullet_time", [(1, 60, 103)]),
                      ("fast_in", [(0, 60, 15)]), ("fast_out", [(1, 60, 128)]),
                      ("jump", [(0, 60, 113)]), ("custom", [(1, 60, 180)])])
    for mode, targets in cases:
        curve = isinstance(mode, str)
        check(saved() == original, "The fixture changed")
        await call("dji_player", project_id=pid, command="start")
        await call("dji_select_clip", **args)
        if curve:
            await call("dji_speed_curve", **args, preset=mode)
        elif mode != 1:
            await call("dji_speed", **args, rate=mode)
        retimed = saved()
        check(all(retimed[k] == v for k, v in paths.items()), "Check the recorded paths")
        frame = 0
        for index, sample, expected in targets:
            target = dict(**args, expected_frame=frame, group_id=groups[index]["id"], sample_index=sample)
            if expected is None:
                bad = await client.call_tool("dji_tracking_seek", target)
                reason = "clearly inside" if curve else "between timeline"
                check(bad.is_error and reason in bad.content[0].text, "Expected a sample refusal")
            else:
                result = await call("dji_tracking_seek", **target)
                frame = expected
                check(result["frame"] == frame and result["requested_sample_index"] == sample
                      and result["exact_sample"] == (not curve), "Check the sample position")
                if curve:
                    first, last = result["source_cursor"]["sample_window"]
                    check(first <= sample <= last and result["sample_index"] is None, "Check the source cursor")
                else:
                    check(result["sample_index"] == sample, "The recorded index changed")
            check(saved() == retimed and (await call("dji_player", project_id=pid))["frame"] == frame,
                  "Unexpected draft or playhead change")
            print("Verified", mode, "sample", sample, "at frame" if expected is not None else "refused at", frame,
                  flush=True)
        if mode != 1:
            await call("dji_player", project_id=pid, command="start")
            await call("dji_timeline", project_id=pid, command="undo", expected_frame=0)
            check(saved() == original, "Check Undo of the speed change")
    await call("dji_player", project_id=pid, command="seek", frame=selection["frame"])
    await call("dji_select_clip", project_id=pid, clip_ids=selection["clip_ids"])


async def curve_cycle(client, call, pid, clip, groups, paths):
    """Check Jump, a boundary refusal, wheel zoom and numeric yaw on two recorded paths."""
    from dji360.timeline import history_nodes

    def saved():
        return history_nodes(draft.load(pid)[1])

    original = saved()
    args = dict(project_id=pid, clip_id=clip["clip_id"])
    selection = await call("dji_select_clip", project_id=pid)
    check(not (await call("dji_player", project_id=pid))["playing"], "Pause before the test")
    await call("dji_player", project_id=pid, command="start")
    await call("dji_select_clip", **args)
    speed = await call("dji_speed_curve", **args, preset="jump")
    retimed = saved()
    check(speed["status"] == "verified" and speed["preset"] == "jump"
          and all(retimed[k] == v for k, v in paths.items()), "Check Jump and recorded paths")

    await call("dji_player", project_id=pid, command="seek", frame=141)
    boundary = dict(**args, expected_frame=141, group_id=groups[1]["id"])
    bad = await client.call_tool("dji_tracking_view", boundary)
    check(bad.is_error and "clearly inside" in bad.content[0].text and saved() == retimed,
          "The cursor must identify exactly one path")

    for index, frame, seconds in [(0, 60, 1.), (1, 150, 5.)]:
        await call("dji_player", project_id=pid, command="seek", frame=frame)
        point = dict(**args, expected_frame=frame, group_id=groups[index]["id"])
        view = await call("dji_tracking_view", **point)
        cursor = view["source_cursor"]
        check(view["sample_index"] is None and view["speed_preset"] == "jump"
              and abs(cursor["seconds"]-seconds) <= cursor["margin_seconds"] and saved() == retimed,
              "Check the paused frame and the native source cursor")
        if index == 0:
            result = await call("dji_player_zoom", **point, notches=1)
            check(result["saved"]["fov"] < result["previous"]["fov"], "Check the wheel direction")
        else:
            value = round(view["view"]["yaw"]+1, 1)
            edit = dict(**point, setting="yaw", value=value, via="input")
            preview = await call("dji_tracking_view", **edit, preview=True)
            check(preview["edits"] == 1 and saved() == retimed, "Use a one-step yaw correction")
            result = await call("dji_tracking_view", **edit)
            check(result["view"]["yaw"] == value, "Check the displayed yaw")
        other = groups[1-index]["id"]
        check(result["status"] == "verified" and saved()[other] == paths[other],
              "Check the edit and the other tracking path")
        await call("dji_timeline", project_id=pid, command="undo", expected_frame=frame)
        check(saved() == retimed, "Check Undo of the path correction")
        print("Verified Jump, source cursor, edit and Undo at frame", frame, flush=True)

    await call("dji_player", project_id=pid, command="start")
    await call("dji_timeline", project_id=pid, command="undo", expected_frame=0)
    check(saved() == original, "Check Undo of the speed curve")
    await call("dji_player", project_id=pid, command="seek", frame=selection["frame"])
    await call("dji_select_clip", project_id=pid, clip_ids=selection["clip_ids"])


async def retimed_cycle(client, call, pid, clip, groups, paths):
    """Edit a recorded pose at double speed and an interpolated pose at half speed."""
    from dji360.timeline import history_nodes

    def saved():
        return history_nodes(draft.load(pid)[1])

    original = saved()
    args = dict(project_id=pid, clip_id=clip["clip_id"])
    selection = await call("dji_select_clip", project_id=pid)
    check(not (await call("dji_player", project_id=pid))["playing"], "Pause before the test")
    for rate, frame, index in [(2, 90, 60), (.5, 300, 30)]:
        check(saved() == original, "The fixture changed")
        await call("dji_player", project_id=pid, command="start")
        await call("dji_select_clip", **args)
        speed = await call("dji_speed", **args, rate=rate)
        retimed = saved()
        check(speed["status"] == "verified" and speed["seconds"] == 8/rate
              and all(retimed[k] == v for k, v in paths.items()), "Check speed and recorded paths")
        point = dict(**args, expected_frame=frame, group_id=groups[1]["id"])
        if rate == .5:
            await call("dji_player", project_id=pid, command="seek", frame=239)
            bad = await client.call_tool("dji_tracking_view", dict(point, group_id=groups[0]["id"], expected_frame=239))
            check(bad.is_error and "interpolates" in bad.content[0].text and saved() == retimed,
                  "Interpolation must not cross a path boundary")
        await call("dji_player", project_id=pid, command="seek", frame=frame)
        view = await call("dji_tracking_view", **point)
        check(view["sample_index"] == index and view["visible_frames"] == 120/rate
              and view["source_time_us"] == paths[groups[1]["id"]]["keyframes"][index]["p"]
              and view["visible_samples"] == 120, "Check the underlying source sample")
        if rate == .5:
            frame += 1
            point["expected_frame"] = frame
            await call("dji_player", project_id=pid, command="seek", frame=frame)
            view = await call("dji_tracking_view", **point)
            check(view["sample_index"] is None and view["sample_indices"] == [index, index+1]
                  and view["fraction"] == .5 and view["interpolation"] == "smooth" and saved() == retimed,
                  "Use a smooth path with a fixed lens and check the interpolated position")
        value = round(view["view"]["yaw"] + (1 if view["view"]["yaw"] < 179 else -1), 1)
        edit = dict(**point, setting="yaw", value=value, via="input")
        preview = await call("dji_tracking_view", **edit, preview=True)
        check(preview["edits"] == 1 and saved() == retimed, "Use a one-step yaw correction")
        result = await call("dji_tracking_view", **edit)
        check(result["status"] == "verified" and result["view"]["yaw"] == value
              and saved()[groups[0]["id"]] == paths[groups[0]["id"]], "Inspect the second path")
        await call("dji_timeline", project_id=pid, command="undo", expected_frame=frame)
        check(saved() == retimed, "Check Undo of the path correction")
        await call("dji_player", project_id=pid, command="start")
        await call("dji_timeline", project_id=pid, command="undo", expected_frame=0)
        check(saved() == original, "Check Undo of the speed change")
        print("Verified speed, sample and both Undo steps", rate, index, flush=True)
    await call("dji_player", project_id=pid, command="seek", frame=selection["frame"])
    await call("dji_select_clip", project_id=pid, clip_ids=selection["clip_ids"])


async def run(pid, reframe=False, reset=False, gap=False, animation=False, split=False,
              preview_box=False, join=False, angles=False, snapshot_output=None, numeric_join=False,
              retimed=False, curve=False, seek=False, seek_all=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=220 if seek or seek_all else 120) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        name = "ResetBench" if reset or gap or animation else "MotionBench"
        if snapshot_output is not None:
            name = "EffectBench"
        elif split or preview_box or join or angles:
            name = "TrackCutBench"
        check(opened == [(pid, name)], f"Open only the scratch project named {name}")
        original = await call("dji_read_project", project_id=pid)
        if preview_box:
            await preview_target(call, pid, original)
            return
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        if snapshot_output is not None:
            await snapshot_target(client, call, pid, clip, snapshot_output)
            return
        groups = sorted(clip.get("keyframe_groups", []), key=lambda g: g["source_in"])
        if animation:
            check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8] and clip.get("speed") == 1
                  and [tracking_range.bounds(clip, g, 30) for g in groups] == [(0, 90), (120, 240)]
                  and all(g["type"] == 2 and g["samples"] == 120 for g in groups),
                  "Use a trimmed first path and two keys inside the 30-frame gap")
            await animation_cycle(call, pid, clip, groups, native.originals(draft.load(pid)[1], groups))
            return
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and clip.get("speed") == 1 and not clip.get("keyframes")
              and [tracking_range.bounds(clip, group, 30) for group in groups] == [(0, 120), (120, 240)]
              and all(g["type"] == 2 and g["samples"] == g["active_samples"] == 120 for g in groups),
              "Use two four-second tracked ranges on one normal-speed shot")
        nodes = native.originals(draft.load(pid)[1], groups)
        if angles:
            await angle_cycle(call, pid, clip, groups, nodes)
            return
        if seek or seek_all:
            await seek_cycle(client, call, pid, clip, groups, nodes, seek_all)
            return
        if curve:
            await curve_cycle(client, call, pid, clip, groups, nodes)
            return
        if retimed:
            await retimed_cycle(client, call, pid, clip, groups, nodes)
            return
        if numeric_join:
            await numeric_join_cycle(call, pid, clip, groups, nodes)
            return
        if join:
            await join_cycle(call, pid, clip, groups, nodes)
            return
        if split:
            await split_cycle(call, pid, clip, groups, nodes)
            return
        if gap:
            await gap_keys(call, pid, clip, groups, nodes, original)
            return
        if reframe or reset:
            player = await call("dji_player", project_id=pid)
            check(not player["playing"], "Pause before the test")
            await call("dji_select_clip", project_id=pid, clip_ids=[])
            await call("dji_player", project_id=pid, command="seek", frame=120)
            selected = await call("dji_select_clip", project_id=pid, clip_id=clip["clip_id"])
            check(selected["frame"] == 120, "Unexpected seek while selecting the shot")

            async def undo_at_join():
                undo = await call("dji_timeline", project_id=pid, command="undo", expected_frame=120)
                restored = await call("dji_read_project", project_id=pid)
                check(undo["status"] == "verified" and restored["tracks"] == tracks and not restored["markers"]
                      and native.originals(draft.load(pid)[1], groups) == nodes, "Inspect the restored paths")

            args = dict(project_id=pid, clip_id=clip["clip_id"], expected_frame=120)
            if reset:
                plan = await call("dji_reset_tracking", **args)
                check(plan["status"] == "preview" and plan["recorded_samples"] == 240
                      and {p["group_id"] for p in plan["groups"]} == nodes.keys()
                      and native.originals(draft.load(pid)[1], groups) == nodes, "Unexpected reset preview")
                result = await call("dji_reset_tracking", **args, expected_revision=plan["expected_revision"],
                                    confirm=True)
                check(result["status"] == "verified" and result["removed_groups"] == 2,
                      "Check the reset result before continuing")
                saved = draft.load(pid)[1]
                check(not any(n.get("id") in nodes for n in saved["data"]["nodes"]), "Found a residual group")
                await undo_at_join()
                await call("dji_player", project_id=pid, command="seek", frame=player["frame"])
                print("Verified reset and Undo at the join", flush=True)
                return
            args["group_id"] = groups[1]["id"]
            view = (await call("dji_tracking_view", **args))["view"]
            yaw = round(view["yaw"] + (2 if view["yaw"] <= 178 else -2), 1)
            change = dict(**args, setting="yaw", value=yaw)
            plan = await call("dji_tracking_view", **change, preview=True)
            check(plan["status"] == "preview" and native.originals(draft.load(pid)[1], groups) == nodes,
                  "Unexpected change during preview")
            for tool, params in [("dji_tracking_view", change),
                                 ("dji_player_drag", dict(**args, mode="reframe", dy=-4))]:
                result = await call(tool, **params)
                saved = native.originals(draft.load(pid)[1], groups)
                check(result["status"] == "verified" and saved[groups[0]["id"]] == nodes[groups[0]["id"]]
                      and saved[groups[1]["id"]] != nodes[groups[1]["id"]], "Inspect the changed path")
                await undo_at_join()
                print("Verified", tool, "and Undo at the join", flush=True)
            await call("dji_player", project_id=pid, command="seek", frame=player["frame"])
            return
        for index, edge, start, end in [(0, "start", 0, 30), (0, "end", 120, 90),
                                        (1, "start", 120, 150), (1, "end", 240, 210)]:
            for prev, frame, count in [(start, end, 90), (end, start, 120)]:
                result = await call("dji_tracking_range", project_id=pid, clip_id=clip["clip_id"],
                                    group_id=groups[index]["id"], edge=edge, expected_frame=prev, frame=frame)
                check(result["status"] == "verified" and result["group"]["active_samples"] == count,
                      "Inspect the active tracking interval")
                print("Verified", index, edge, prev, frame, flush=True)
            saved = await call("dji_read_project", project_id=pid)
            check(saved["tracks"] == tracks and not saved["markers"]
                  and native.originals(draft.load(pid)[1], groups) == nodes, "Inspect the restored draft")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--snapshot-output", help="Save a new local JPEG, preview a target and cancel on EffectBench")
    mode.add_argument("--preview-box", action="store_true", help="Test the tracking checkbox and Cancel")
    mode.add_argument("--angles", action="store_true", help="Apply all four side views and verify Undo")
    mode.add_argument("--seek-all", action="store_true", help="Include every speed preset in the seek test")
    mode.add_argument("--seek", action="store_true", help="Navigate Smart Tracking samples across four rates")
    mode.add_argument("--curve", action="store_true", help="Adjust tracking on the Jump curve and undo")
    mode.add_argument("--retimed", action="store_true", help="Adjust tracking at 2x and 0.5x and undo")
    mode.add_argument("--numeric-join", action="store_true", help="Verify absolute tracking corrections on MotionBench")
    mode.add_argument("--join", action="store_true", help="Reduce a tracking jump within a shot and across a cut")
    mode.add_argument("--split", action="store_true", help="Split through both paths and Undo after each cut")
    mode.add_argument("--animation", action="store_true", help="Test curves on a prepared gap with two keys")
    mode.add_argument("--gap", action="store_true", help="Exercise two manual keys between tracking groups")
    mode.add_argument("--reset", action="store_true", help="Reset both tracking paths and verify Undo")
    mode.add_argument("--reframe", action="store_true", help="Exercise inspector and player offsets at frame 120")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.reframe, args.reset, args.gap, args.animation, args.split,
                    args.preview_box, args.join, args.angles, args.snapshot_output, args.numeric_join,
                    args.retimed, args.curve, args.seek, args.seek_all))
