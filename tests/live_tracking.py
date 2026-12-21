"""Exercise four tracking handles on a disposable eight-second MotionBench fixture."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, native, tracking_range


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=120) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        check(opened == [(pid, "MotionBench")], "Open only the scratch project named MotionBench")
        original = await call("dji_read_project", project_id=pid)
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        groups = sorted(clip.get("keyframe_groups", []), key=lambda g: g["source_in"])
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and clip.get("speed") == 1 and not clip.get("keyframes")
              and [tracking_range.bounds(clip, group, 30) for group in groups] == [(0, 120), (120, 240)]
              and all(g["type"] == 2 and g["samples"] == g["active_samples"] == 120 for g in groups),
              "Use two four-second tracked ranges on one normal-speed shot")
        nodes = native.originals(draft.load(pid)[1], groups)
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
    asyncio.run(run(parser.parse_args().edit_scratch_project))
