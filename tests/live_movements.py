"""Exercise native camera movements only on a disposable eight-second MotionBench fixture."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360.movement import CATEGORIES


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid, categories, presets, preview=False, at_frame=None):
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
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and not clip.get("keyframes") and not clip.get("keyframe_groups")
              and clip.get("speed") == 1, "Use an eight-second Free View shot without keys")
        state = await call("dji_player", project_id=pid)
        check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
        tested = set()
        for category in categories:
            params = {"project_id": pid, "category": category}
            entries = (await call("dji_camera_movement", **params))["presets"]
            for item in entries:
                preset = item["preset"]
                if preset in tested or (presets and preset not in presets):
                    continue
                print(category, preset, item["name"], flush=True)
                if preview:
                    origin = (CATEGORIES.index(category)+1)*25
                    seek = await call("dji_player", project_id=pid, command="seek", frame=origin)
                    check(seek["frame"] == origin and not seek["playing"], "Pause at the test frame")
                    response = await client.call_tool("dji_camera_movement", dict(**params, preset=preset, preview=True))
                    check(not response.is_error and len(response.content) == 2 and response.content[1].type == "image",
                          "Expected the movement sample and a captured frame")
                    info = json.loads(response.content[0].text)
                    player = await call("dji_player", project_id=pid)
                    saved = await call("dji_read_project", project_id=pid)
                    check(info["preset"] == preset and info["status"] == "verified" and info["sample_frame"] > 0
                          and info["timeline_frame"] == player["frame"] == origin and not player["playing"]
                          and saved["tracks"] == tracks and not saved["markers"], "Check the restored timeline")
                    home = await call("dji_player", project_id=pid, command="start")
                    check(home["frame"] == 0 and not home["playing"], "Check the original frame")
                    tested.add(preset)
                    if not presets:
                        break
                    continue
                options = {}
                if at_frame is not None:
                    check(0 <= at_frame <= 240-round(item["seconds"]*30), "Leave room for the entire template")
                    seek = await call("dji_player", project_id=pid, command="seek", frame=at_frame)
                    check(seek["frame"] == at_frame and not seek["playing"], "Pause at the test frame")
                    options["expected_frame"] = at_frame
                result = await call("dji_camera_movement", **params, clip_id=clip["clip_id"], preset=preset, **options)
                group = result["group"]
                check(group["movement"]["preset"] == preset and group["samples"] == item["samples"]
                      and abs(group["source_out"] - group["source_in"] - item["seconds"]) < .002,
                      "Saved movement differs from the selected template")
                offset = (at_frame or 0)/30
                times = [k["t"] for k in group["keyframes"]]
                check(len(times) == len(item["key_times"]) and all(
                    abs(t-offset-key) <= .002 for t, key in zip(times, item["key_times"])),
                    "Unexpected intermediate keyframe time")
                saved = await call("dji_read_project", project_id=pid)
                check(saved["tracks"][0]["clips"][0]["keyframe_groups"] == [group],
                      "Saved motion changed before undo")
                await call("dji_timeline", project_id=pid, command="undo", expected_frame=at_frame or 0)
                if at_frame is not None:
                    home = await call("dji_player", project_id=pid, command="start")
                    check(home["frame"] == 0 and not home["playing"], "Check the original frame")
                final = await call("dji_read_project", project_id=pid)
                check(final["tracks"] == tracks and not final["markers"], "Inspect the restored draft")
                tested.add(preset)
                print("Verified", preset, flush=True)
        check(tested and (not presets or tested == set(presets)), "Check category and preset IDs")
        print(f"Verified {len(tested)} camera movements and restored the original track")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--category", action="append", choices=CATEGORIES)
    parser.add_argument("--preset", action="append")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--at-frame", type=int, help="Press Add at this timeline frame instead of dragging")
    mode.add_argument("--preview", action="store_true", help="Preview one preset per category or the requested IDs")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.category or CATEGORIES, args.preset, args.preview, args.at_frame))
