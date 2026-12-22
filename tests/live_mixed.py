"""Verify native selection and speed on a disposable mixed video track."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from dji360 import draft, studio_ui as ui


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid, zoom_only):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=120) as client:
        async def call(tool, **params):
            result = await client.call_tool("dji_"+tool, {"project_id": pid, **params})
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = draft.list_projects()
        check(draft.open_project_ids() == [pid] and any(p.id == pid and p.name == "InsertBench" for p in projects),
              "Open only the scratch project named InsertBench")
        original = draft.summarize(draft.load(pid)[1])
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 3, "Use three test videos on one track at 30 fps")
        clips = tracks[0]["clips"]
        check([Path(c["file"]).suffix.lower() for c in clips] == [".mov", ".osv", ".mp4"]
              and [c["timeline"] for c in clips] == [[0, 4], [4, 35.733], [35.733, 38.733]]
              and all(c.get("speed") == 1 and not c.get("transition_out") for c in clips),
              "Use the normal-speed MOV, OSV and MP4 fixture")
        if zoom_only:
            frame = (await call("player"))["frame"]
            previous = (await call("zoom"))["level"]
            check(previous == int(previous), "Start from an integer zoom level")
            for level in [*range(101), int(previous)]:
                result = await call("zoom", command="set", level=level)
                check(result["level"] == level, "Incorrect timeline zoom")
                check((await call("player"))["frame"] == frame, "Zoom moved the playhead")
                check(draft.summarize(draft.load(pid)[1]) == original, "Zoom changed the project")
            print("Verified levels 0 through 100 and restored", previous)
            return
        for idx, rate in [(1, 2), (0, 2), (2, 1.5)]:
            check(draft.summarize(draft.load(pid)[1]) == original, "The fixture changed")
            key = clips[idx]["clip_id"]
            await call("select_clip", clip_id=key)
            result = await call("speed", clip_id=key, rate=rate)
            check(result["status"] == "verified", "Check the selected shot and timeline")
            saved = (await call("read_project"))["tracks"][0]["clips"]
            check(ui.check_retime(clips, saved, idx)["speed"] == rate, "Check the saved rate")
            await call("select_clip", clip_id=clips[(idx+1) % len(clips)]["clip_id"])
            await call("select_clip", clip_id=key)
            player = await call("player")
            await call("timeline", command="undo", expected_frame=player["frame"])
            check(draft.summarize(draft.load(pid)[1]) == original, "Undo did not restore the timeline")
            print("Verified", idx, rate, [c["timeline"] for c in saved], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--zoom-only", action="store_true", help="Check all zoom levels without retiming")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.zoom_only))
