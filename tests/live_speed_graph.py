"""Exercise every built-in speed graph on a disposable single-shot OSV project."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, move_key, studio_ui as ui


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
        check(clip.get("view_mode") == "camera view" and clip["timeline"] == [0, 31.733]
              and clip.get("speed") == 1 and len(clip.get("keyframe_groups", [])) == 2,
              "Use the normal-speed two-region Camera View fixture")
        args = {"project_id": pid, "clip_id": clip["clip_id"]}
        nodes = move_key.nodes(draft.load(pid)[1])
        await call("dji_select_clip", **args)
        await call("dji_player", project_id=pid, command="start")
        for preset in ui.PRESETS[2:]:
            curve = await call("dji_speed_curve", **args, preset=preset)
            check(curve["status"] == "verified", "Check the selected curve")
            before = draft.summarize(draft.load(pid)[1])
            edited = await call("dji_speed_graph", **args, action="move", expected_preset=preset, index=2, rate=7)
            check(edited["previous_preset"] == preset and edited["preset"] == "custom"
                  and edited["points"][2]["rate"] == 7, "Inspect the edited graph")
            check(move_key.nodes(draft.load(pid)[1]) == nodes, "Framing keys changed")
            reset = await call("dji_speed_graph", **args, action="reset", expected_preset="custom")
            check(reset["preset"] == preset and draft.summarize(draft.load(pid)[1]) == before
                  and move_key.nodes(draft.load(pid)[1]) == nodes, "Inspect the restored curve")
            print(preset, curve["timeline"], edited["timeline"], reset["timeline"], flush=True)
        result = await call("dji_speed_curve", **args, preset="none")
        saved = await call("dji_read_project", project_id=pid)
        restored = saved["tracks"][0]["clips"][0]
        # None can leave a constant-speed flag on a previously untouched 1x shot.
        if clip.get("speed_type") == 0 and restored.get("speed_type") == 1 and restored.get("speed") == 1:
            print("Studio retained constant-speed mode at 1x")
            clip["speed_type"] = 1
        check(result["status"] == "verified" and saved["tracks"] == tracks and not saved["markers"]
              and move_key.nodes(draft.load(pid)[1]) == nodes, "Inspect the restored draft")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    asyncio.run(run(parser.parse_args().edit_scratch_project))
