"""Preview the official presets on a disposable OSV project and check that no jobs were added."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, export_presets, gui


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def run(pid):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            response = await client.call_tool(tool, dict(project_id=pid, **params))
            require(not response.is_error, response.content[0].text)
            return json.loads(response.content[0].text)

        require(draft.open_project_ids() == [pid] and gui.project_name(pid) == "EffectBench",
                "Open just the disposable EffectBench project")
        player = await call("dji_player")
        before = draft.summarize(draft.load(pid)[1])
        rows = before["tracks"]
        require(not player["playing"] and len(rows) == 1 and len(rows[0]["clips"]) == 1,
                "Pause on one fully visible OSV shot")
        shot = rows[0]["clips"][0]
        require(shot["type"] == "PanoramaVideo", "Choose a panoramic source")
        queue = gui.export_jobs(100)
        require(all(item["status"] == "done" for item in queue), "Wait for Studio to finish its queue")
        for panorama in (False, True):
            choices = export_presets.choices(panorama)
            for preset in choices:
                report = await call("dji_export_settings", panorama=panorama, preset=preset)
                require(report["status"] == "preview" and report["restored"]
                        and report["available_presets"] == choices and report["preset"] == preset,
                        "Check the menu and the reopened export settings")
                require(draft.summarize(draft.load(pid)[1]) == before and gui.export_jobs(100) == queue
                        and (await call("dji_player"))["frame"] == player["frame"],
                        "Check the queue, project and frame")
                print(preset, report["resolution"], report["frame rate"], report["bitrate"],
                      "10-bit" if report["ten_bit"] else "8-bit", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch-project", required=True, type=int)
    asyncio.run(run(parser.parse_args().scratch_project))
