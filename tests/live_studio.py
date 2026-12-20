"""Manual smoke test. Edits the open disposable EditBench project through stdio."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters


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
            print(tool, params.get("command", params.get("setting", "")), flush=True)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        check(opened == [(pid, "EditBench")], "Open only the scratch project named EditBench")
        project = await call("dji_read_project", project_id=pid)
        tracks = [t["clips"] for t in project["tracks"] if t["clips"]]
        check(project["fps"] == [30, 1] and not project["markers"] and len(tracks) == 1,
              "Need one track at 30 fps without markers")
        clips = tracks[0]
        check([c["timeline"] for c in clips] == [[0, 3], [3, 9]], "Expected 3s and 6s shots")
        check(all(c.get("view_mode") == "free view" and c.get("speed") == 1 and not c.get("keyframe_groups")
                  and [k["t"] for k in c["keyframes"]] == [0] for c in clips), "Invalid fixture")

        async def move(cmd, expected, **kwargs):
            result = await call("dji_player", project_id=pid, command=cmd, **kwargs)
            check(not result["playing"] and result["frame"] == expected, "Unexpected frame")

        async def edit(cmd, frame, ranges):
            result = await call("dji_timeline", project_id=pid, command=cmd, expected_frame=frame)
            check(result["tracks"] == [ranges], "Unexpected clip ranges")
            return result

        await move("start", 0)
        await move("next_cut", 90)
        await move("end", 270)
        await move("step", 269, frame=-1)
        await move("previous_cut", 90)
        await move("seek", 30, seconds=1)
        for clip in reversed(clips):
            await call("dji_select_clip", project_id=pid, clip_id=clip["clip_id"])

        original = [[0, 90], [90, 270]]
        split = [[0, 30], [30, 90], [90, 270]]
        await edit("add_keyframe", 30, original)
        await edit("remove_keyframe", 30, original)
        marker = (await edit("add_marker", 30, original))["markers"][0]
        check(marker["scope"] == "clip" and marker["seconds"] == 1, "Unexpected marker")
        check(not (await edit("remove_marker", 30, original))["markers"], "Marker still present")
        await edit("split", 30, split)
        await edit("undo", 30, original)
        await edit("redo", 30, split)
        await edit("undo", 30, original)
        await edit("trim_right", 30, [[0, 30], [30, 210]])
        await edit("undo", 30, original)
        await edit("trim_left", 30, [[0, 60], [60, 240]])
        await edit("undo", 0, original)
        final = await call("dji_read_project", project_id=pid)
        check(final["tracks"] == project["tracks"] and not final["markers"], "Inspect the final draft")
        print("Studio timeline smoke test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    asyncio.run(run(parser.parse_args().edit_scratch_project))
