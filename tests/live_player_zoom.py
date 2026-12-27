"""Exercise the native player wheel and Undo on a disposable paused test shot."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, gui, timeline


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def run(pid, notches):
    require(draft.open_project_ids() == [pid] and gui.project_name(pid) in
            {"EffectBench", "EditBench", "NativeCreateBench", "MotionBench"},
            "Open only the disposable wheel test project")
    require(notches and abs(notches) <= 24, "Choose one to 24 positive or negative notches")
    launcher = Path(sys.executable).with_name("dji-avata360-mcp.exe")
    params = StdioServerParameters(command=str(launcher), env={"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")})
    async with Client(params, read_timeout_seconds=180) as client:
        async def call(tool, **kw):
            result = await client.call_tool(tool, dict(project_id=pid, **kw))
            require(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        before = draft.load(pid)[1]
        nodes = timeline.history_nodes(before)
        state = await call("dji_player")
        frame, fps = state["frame"], state["fps"]
        require(not state["playing"] and nodes, "Pause on the selected OSV")
        _, clip, _, _ = timeline.clip_at(draft.summarize(before), frame, fps)
        selected = await call("dji_select_clip")
        require(clip["type"] == "PanoramaVideo" and selected["clip_ids"] == [clip["clip_id"]],
                "Select the single OSV under the playhead")
        args = dict(clip_id=clip["clip_id"], expected_frame=frame)
        for group in clip.get("keyframe_groups", []):
            left = round(clip["timeline"][0]*fps)
            start, end = [left+round((group[key]-clip["source_in"])*fps) for key in ("source_in", "source_out")]
            if start <= frame < end:
                args["group_id"] = group["id"]
        result = await call("dji_player_zoom", **args)
        require(result["status"] == "read" and draft.load(pid)[1] == before, "Read changed the project")
        print(result["scope"], result["samples"], result["previous"], flush=True)
        changed = await call("dji_player_zoom", notches=notches, **args)
        require(changed["status"] == "verified" and changed["scope"] == result["scope"]
                and changed["saved"] != result["previous"] and changed["samples"] == result["samples"]
                and all(abs(v-changed["saved"][k]) < .00004 for k, v in changed["requested"].items()),
                "Check the saved lens before using Undo")
        print("Saved", changed["saved"], flush=True)
        await call("dji_timeline", command="undo", expected_frame=frame)
        final = await call("dji_player")
        require(timeline.history_nodes(draft.load(pid)[1]) == nodes and final["frame"] == frame
                and not final["playing"], "Check the saved draft and player after Undo")
        print("Verified the original frame and all saved nodes", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch-project", required=True, type=int)
    parser.add_argument("--notches", type=int, default=1)
    args = parser.parse_args()
    asyncio.run(run(args.scratch_project, args.notches))
