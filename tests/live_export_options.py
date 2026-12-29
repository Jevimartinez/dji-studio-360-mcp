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


def all_designs(st, pid):
    """Use short previews and recheck the project between them."""
    from dji360 import export_controls as controls, export_mark as mark

    def capture(settings):
        require(settings["watermark"] and settings["method"] == "single_clip", "Use a single regular file")
        controls._scroll(st, -12)
        original = None
        try:
            original = mark.read(st)
            for name in batch:
                mark.select(st, name)
                print("Verified", name, flush=True)
        finally:
            if original is not None:
                mark.select(st, original)
                require(mark.read(st) == original, "Check the initial export watermark design")
            controls._scroll(st, 12)

    before = draft.summarize(draft.load(pid)[1])
    for start in range(0, len(mark.icons.DESIGNS), 9):
        batch = mark.icons.DESIGNS[start:start+9]
        require(draft.open_project_ids() == [pid] and draft.summarize(draft.load(pid)[1]) == before,
                "The active project changed between previews")
        controls.inspect(st, pid, None, panorama=False, individual_clips=False, watermark=True, capture=capture)


async def run(pid, position, design=None, every=False):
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
        if every:
            with gui.studio(launch=False) as st:
                all_designs(st, pid)
        else:
            if design:
                goal["watermark_design"] = design
            result = await call("dji_export_preset", action="save", name="PreviewOnly", **goal)
            require(result["status"] == "preview" and all(result["settings"][k] == v for k, v in goal.items()),
                    "Studio did not preview the requested choices")
        export_presets.restored(baseline, await read())
        require(export_catalog.read() == catalog and gui.export_jobs(100) == queue
                and draft.summarize(draft.load(pid)[1]) == before
                and (await call("dji_player"))["frame"] == player["frame"],
                "Check the catalog, queue, saved project and playhead")
        print("Verified export preview and restoration", position)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch-project", required=True, type=int)
    parser.add_argument("--position", default="top_left",
                        choices=("top_left", "top_right", "bottom_left", "bottom_right", "top", "bottom"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--design", help="Include a built-in logo such as avata_360_2 in the save preview")
    mode.add_argument("--all-designs", action="store_true", help="Check all export watermark icons without saving")
    args = parser.parse_args()
    asyncio.run(run(args.scratch_project, args.position, args.design, args.all_designs))
