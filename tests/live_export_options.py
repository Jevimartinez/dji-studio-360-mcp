"""Preview native advanced options on the disposable project. Never save or submit."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, export_catalog, export_presets, gui


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def run(pid, position):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            response = await client.call_tool(tool, dict(project_id=pid, **params))
            require(not response.is_error, response.content[0].text)
            return json.loads(response.content[0].text)

        async def read():
            return await call("dji_export_settings", include_advanced=True)

        require(draft.open_project_ids() == [pid] and gui.project_name(pid) == "EffectBench",
                "Open just the disposable EffectBench project")
        player = await call("dji_player")
        before = draft.summarize(draft.load(pid)[1])
        queue = gui.export_jobs(100)
        catalog = export_catalog.read()
        require(not player["playing"] and all(j["status"] == "done" for j in queue),
                "Pause the editor and wait for an idle export queue")
        baseline = await read()
        require(not baseline["panorama"] and gui.matches("custom", baseline["preset_text"] or ""),
                "Use the regular Custom profile")
        goal = dict(noise_reduction=True, noise_priority="quality", watermark=True, watermark_position=position)
        result = await call("dji_export_preset", action="save", name="PreviewOnly", **goal)
        require(result["status"] == "preview" and all(result["settings"][k] == v for k, v in goal.items()),
                "Studio did not preview the requested choices")
        export_presets.restored(baseline, await read())
        require(export_catalog.read() == catalog and gui.export_jobs(100) == queue
                and draft.summarize(draft.load(pid)[1]) == before
                and (await call("dji_player"))["frame"] == player["frame"],
                "Check the catalog, queue, saved project and playhead")
        print("Verified preset preview and restoration", position)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch-project", required=True, type=int)
    parser.add_argument("--position", default="top_left",
                        choices=("top_left", "top_right", "bottom_left", "bottom_right", "top", "bottom"))
    args = parser.parse_args()
    asyncio.run(run(args.scratch_project, args.position))
