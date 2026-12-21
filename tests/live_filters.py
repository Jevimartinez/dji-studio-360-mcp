"""Check native filters on one disposable eight-second EffectBench shot, undoing each edit."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360.filter_library import CATEGORIES, ROWS, match


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid, category, presets, download):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=240) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        check(opened == [(pid, "EffectBench")], "Open only the scratch project named EffectBench")
        original = await call("dji_read_project", project_id=pid)
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and not clip.get("filter") and not clip.get("keyframes") and not clip.get("keyframe_groups")
              and clip.get("speed") == 1, "Use an eight-second Free View shot without filters or keys")
        state = await call("dji_player", project_id=pid)
        check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
        check(all(code in ROWS[category] and code != "-" for code in presets), "Check the selected presets")
        for code in presets:
            params = dict(project_id=pid, category=category, preset=code)
            listing = await call("dji_filter_library", **params)
            check(code in [i["preset"] for i in listing["visible"]], "Missing caption")
            result = await call("dji_apply_filter", **params, clip_id=clip["clip_id"], download=download)
            check(result["status"] == "verified" and match(code, result["name_ocr"]), "Check the inspector")
            saved = await call("dji_read_project", project_id=pid)
            check(saved["tracks"][0]["clips"][0]["filter"] == result["filter"], "Check the saved filter")
            await call("dji_timeline", project_id=pid, command="undo", expected_frame=0)
            final = await call("dji_read_project", project_id=pid)
            check(final["tracks"] == tracks and not final["markers"], "Check the restored track")
            print("Verified", category, code, result["filter"]["resource"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--category", choices=CATEGORIES[:-1], default="aerial")
    parser.add_argument("--preset", action="append", required=True)
    parser.add_argument("--download", action="store_true", help="Allow Studio to download the chosen presets")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.category, args.preset, args.download))
