"""Exercise native side panes on disposable EffectBench and EditBench projects."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, gui


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def snapshot(pid):
    doc = draft.load(pid)[1]
    doc.pop("signature", None)
    doc["data"]["nodes"].sort(key=lambda node: node["id"])
    return doc


async def check_movement(client, call, pid, panes):
    """Check linked and manual diamonds one frame apart on the second shot."""
    check(draft.open_project_ids() == [pid] and gui.project_name(pid) == "EditBench",
          "Open only the disposable EditBench project")
    start = snapshot(pid)
    summary = draft.summarize(start)
    tracks = summary["tracks"]
    check(summary["fps"] == [30, 1] and len(tracks) == 1 and len(tracks[0]["clips"]) == 2,
          "Use two 30 fps OSVs")
    clip = tracks[0]["clips"][1]
    check(clip.get("view_mode") == "free view" and clip["timeline"] == [3, 9] and clip["speed"] == 1
          and [k["t"] for k in clip["keyframes"]] == [0] and len(clip["keyframe_groups"]) == 1,
          "Use a six-second Free View shot with a separate manual key at frame 90")
    group = clip["keyframe_groups"][0]
    check(group["type"] == 1 and [round(k["t"]*30) for k in group["keyframes"]] == [1, 121],
          "Use a two-key movement from frame 91 to 211")
    player = await call("player")
    check(not player["playing"] and not (await call("multiview"))["enabled"]
          and not (await call("select_clip"))["clip_ids"], "Pause in single view with no selection")

    async def open_panes(frame):
        check(snapshot(pid) == start, "The original draft changed")
        check((await call("player", command="seek", frame=frame))["frame"] == frame, "Check the playhead")
        await call("select_clip", clip_id=clip["clip_id"])
        check((await call("multiview", enabled=True))["enabled"], "Check the four panes")
        return dict(clip_id=clip["clip_id"], expected_frame=frame)

    async def reject(**args):
        r = await client.call_tool("dji_multiview_angle", dict(project_id=pid, **args))
        check(r.is_error and snapshot(pid) == start, "Expected rejection with the entire draft unchanged")

    gap = await open_panes(135)
    preview = await call("multiview_angle", **gap, pane=3)
    check(not preview["can_apply"] and "expected_revision" not in preview
          and (preview["previous_key_frame"], preview["next_key_frame"]) == (91, 211)
          and preview["previous_group_id"] == preview["next_group_id"] == group["id"], "Check neighboring keys")
    await reject(**gap, pane=3, confirm=True)
    check(not (await call("multiview", enabled=False))["enabled"], "Check single view")
    print("Verified read-only preview between movement keys", flush=True)

    for pane in panes:
        frame = (91, 211, 91, 90)[pane-1]
        args = await open_panes(frame)
        await reject(**args, pane=pane, group_id=group["id"] if frame == 90 else None)
        if frame != 90:
            args["group_id"] = group["id"]
        plan = await call("multiview_angle", **args, pane=pane)
        check(plan["scope"] == ("manual_key" if frame == 90 else "movement_key")
              and not plan["already_set"] and snapshot(pid) == start, "Check the selected key and pose")
        args.update(confirm=True, expected_revision=plan["expected_revision"])
        await reject(**args, pane=pane % 4+1)
        result = await call("multiview_angle", **args, pane=pane)
        current = snapshot(pid)
        saved = draft.summarize(current)["tracks"][0]["clips"][1]
        movement = saved["keyframe_groups"][0]
        if frame == 90:
            pose = saved["keyframes"][0]
            check(movement == group, "The neighboring movement changed")
        else:
            index = int(frame == 211)
            pose = movement["keyframes"][index]
            check(saved["keyframes"] == clip["keyframes"]
                  and movement["keyframes"][1-index] == group["keyframes"][1-index], "A neighboring key changed")
        check(result["status"] == "verified" and (pose["yaw"]-(0, 180, -90, 90)[pane-1]) % 360 == 0
              and pose["pitch"] == pose["roll"] == 0 and pose["fov"] == 60 and pose["distortion"] == .6,
              "Inspect the saved framing")
        check(not (await call("multiview", enabled=False))["enabled"] and snapshot(pid) == current,
              "Check single view and the draft before Undo")
        await call("timeline", command="undo", expected_frame=frame)
        check(snapshot(pid) == start, "Inspect the original nodes after Undo")
        print("Verified frame", frame, "pane", pane, "black thumbnail", bool(plan.get("preview_warning")), flush=True)
    await call("select_clip", clip_ids=[])
    check((await call("player", command="seek", frame=player["frame"]))["frame"] == player["frame"]
          and snapshot(pid) == start, "Check the original draft and playhead")


async def run(pid, panes, movement=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            result = await client.call_tool("dji_"+tool, dict(project_id=pid, **params))
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        if movement:
            return await check_movement(client, call, pid, panes)

        check(draft.open_project_ids() == [pid] and gui.project_name(pid) == "EffectBench",
              "Open only the disposable EffectBench project")
        start = snapshot(pid)
        summary = draft.summarize(start)
        tracks = summary["tracks"]
        check(summary["fps"] == [30, 1] and len(tracks) == 1 and len(tracks[0]["clips"]) == 1,
              "Use one 30 fps OSV shot")
        clip, = tracks[0]["clips"]
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and clip.get("static_view") and clip["speed"] == 1, "Use an unkeyed eight-second Free View OSV")
        player = await call("player")
        check(not player["playing"] and not (await call("multiview"))["enabled"], "Pause in single view")
        key = clip["clip_id"]
        frame = 90
        history = []
        check((await call("player", command="seek", frame=frame))["frame"] == frame, "Pause on frame 90")
        await call("select_clip", clip_id=key)
        check((await call("multiview", enabled=True))["enabled"] and snapshot(pid) == start, "Check the layout")
        for pane in panes:
            before = snapshot(pid)
            args = dict(clip_id=key, expected_frame=frame, pane=pane)
            plan = await call("multiview_angle", **args)
            check(plan["scope"] == "whole_shot" and plan["timeline"] == [0, 8] and snapshot(pid) == before,
                  "Verify the whole-shot preview")
            result = await call("multiview_angle", **args, confirm=True, expected_revision=plan["expected_revision"])
            if plan["already_set"]:
                check(result["status"] == "unchanged" and snapshot(pid) == before, "Check the unchanged angle")
                continue
            history.append(before)
            updated = draft.summarize(snapshot(pid))["tracks"][0]["clips"][0]
            pose = updated["static_view"]
            yaw = (0, 180, -90, 90)[pane-1]
            check(result["status"] == "verified" and not updated["keyframes"]
                  and (pose["yaw"]-yaw) % 360 == 0 and pose["distortion"] == .6 and pose["fov"] == 60,
                  "Check the saved angle and Wide lens")
            print("Verified pane", pane, "black thumbnail", bool(plan.get("preview_warning")), flush=True)
        check(not (await call("multiview", enabled=False))["enabled"], "Check single view")
        for before in reversed(history):
            await call("timeline", command="undo", expected_frame=frame)
            check(snapshot(pid) == before, "Inspect the saved nodes before any further Undo")
        await call("select_clip", clip_ids=[])
        check((await call("player", command="seek", frame=player["frame"]))["frame"] == player["frame"]
              and snapshot(pid) == start, "Check the original draft and playhead")
        print("Original framing restored", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--panes", type=int, nargs="+", choices=(1, 2, 3, 4), default=[1, 2, 3, 4])
    parser.add_argument("--movement", action="store_true", help="Test EditBench movement and manual keys")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.panes, args.movement))
