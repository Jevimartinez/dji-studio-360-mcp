"""Exercise native side panes on a disposable eight-second EffectBench shot."""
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


async def run(pid, panes):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            result = await client.call_tool("dji_"+tool, dict(project_id=pid, **params))
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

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
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.panes))
