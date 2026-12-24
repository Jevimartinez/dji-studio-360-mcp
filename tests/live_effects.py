"""Exercise native Mosaic controls on a disposable eight-second EffectBench shot."""
import argparse
import asyncio
import json
import os
import sys
from copy import deepcopy

from mcp import Client, StdioServerParameters


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, dict(project_id=pid, **params))
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = await client.call_tool("dji_list_projects", {})
        check(not projects.is_error, "Cannot read Studio projects")
        opened = [(p["id"], p["name"]) for p in json.loads(projects.content[0].text)["projects"]
                  if p["open_in_studio"]]
        check(opened == [(pid, "EffectBench")], "Open only the scratch project named EffectBench")
        original = await call("dji_read_project")
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and clip.get("speed") == 1 and clip.get("effect", {}).get("preset") == "FT_Mosaic"
              and clip["effect"]["enabled"] and clip["effect"]["parameters"] == {"blur": 0},
              "Apply Mosaic at its default on an eight-second Free View shot")
        state = await call("dji_player")
        check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
        target = dict(clip_id=clip["clip_id"], effect_id=clip["effect"]["id"])
        for action, value, want in [("status", None, 0), ("set", .37, .37), ("increase", None, .38),
                                    ("decrease", None, .37), ("set", .6, .6), ("slider", .06, .06),
                                    ("set", .94, .94), ("slider", 1, 1), ("reset", None, 0)]:
            result = await call("dji_effect", action=action, value=value, **target)
            check(result["status"] == "verified" and result["control"]["parameter"] == "blur",
                  "Check the selected effect control")
            expected = deepcopy(tracks)
            expected[0]["clips"][0]["effect"]["parameters"]["blur"] = want
            saved = await call("dji_read_project")
            check(saved["tracks"] == expected and not saved["markers"], "Check the saved effect and timeline")
            print("Verified", action, want, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    asyncio.run(run(parser.parse_args().edit_scratch_project))
