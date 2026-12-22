"""Exercise blue Camera View handles on a disposable 30 fps OSV fixture."""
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
        check(opened == [(pid, "NativeCreateBench")], "Open only the scratch project named NativeCreateBench")
        original = await call("dji_read_project", project_id=pid)
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        groups = sorted(clip.get("keyframe_groups", []), key=lambda g: g["source_in"])
        check(clip.get("view_mode") == "camera view" and clip["timeline"] == [0, 31.733]
              and clip.get("speed") == 1 and not clip.get("keyframes")
              and [tracking_range.bounds(clip, group, 30) for group in groups] == [(0, 120), (210, 390)]
              and all(g["type"] == 3 for g in groups)
              and [[round(k["t"]*30) for k in g["keyframes"]] for g in groups] == [[30], [300, 315, 330]],
              "Check the two native regions and all four key times on the test timeline")
        nodes = native.originals(draft.load(pid)[1], groups)
        for index, edge, start, end in [(1, "end", 390, 360), (1, "start", 210, 240),
                                        (0, "end", 120, 150), (0, "start", 0, 15)]:
            for prev, frame in [(start, end), (end, start)]:
                result = await call("dji_region_range", project_id=pid, clip_id=clip["clip_id"],
                                    group_id=groups[index]["id"], edge=edge, expected_frame=prev, frame=frame)
                check(result["status"] == "verified" and result["group"]["keyframes"] == groups[index]["keyframes"],
                      "Inspect the saved region and its keys")
                print("Verified", index, edge, prev, frame, flush=True)
            saved = await call("dji_read_project", project_id=pid)
            check(saved["tracks"] == tracks and not saved["markers"]
                  and native.originals(draft.load(pid)[1], groups) == nodes, "Inspect the restored draft")

        for index, start, end in [(1, 315, 320), (1, 300, 285), (1, 330, 345), (0, 30, 45)]:
            for prev, frame in [(start, end), (end, start)]:
                result = await call("dji_move_keyframe", project_id=pid, clip_id=clip["clip_id"],
                                    group_id=groups[index]["id"], expected_frame=prev, frame=frame)
                check(result["status"] == "verified", "Check the saved key position")
                print("Verified key", index, prev, frame, flush=True)
            saved = await call("dji_read_project", project_id=pid)
            check(saved["tracks"] == tracks and not saved["markers"]
                  and native.originals(draft.load(pid)[1], groups) == nodes, "Inspect the restored draft")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    asyncio.run(run(parser.parse_args().edit_scratch_project))
