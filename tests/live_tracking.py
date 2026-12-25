"""Exercise tracking splits, handles, reframing or reset on a disposable eight-second test fixture."""
import argparse
import asyncio
import json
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


async def run(pid, reframe=False, reset=False, gap=False, animation=False, split=False, preview_box=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=120) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        name = "ResetBench" if reset or gap or animation else "MotionBench"
        if split or preview_box:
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
    mode.add_argument("--preview-box", action="store_true", help="Test the tracking checkbox and Cancel")
    mode.add_argument("--split", action="store_true", help="Split through both paths and Undo after each cut")
    mode.add_argument("--animation", action="store_true", help="Test curves on a prepared gap with two keys")
    mode.add_argument("--gap", action="store_true", help="Exercise two manual keys between tracking groups")
    mode.add_argument("--reset", action="store_true", help="Reset both tracking paths and verify Undo")
    mode.add_argument("--reframe", action="store_true", help="Exercise inspector and player offsets at frame 120")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.reframe, args.reset, args.gap, args.animation, args.split, args.preview_box))
