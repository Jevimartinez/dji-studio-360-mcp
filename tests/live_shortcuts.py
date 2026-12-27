"""Probe all custom fields and optionally stage one key on the disposable EffectBench project."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from dji360 import draft, gui, shortcuts


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid, key):
    profile = shortcuts.saved()
    require(profile in ("custom_1", "custom_2"), "Select a custom keyboard profile first")
    require(draft.open_project_ids() == [pid] and gui.project_name(pid) == "EffectBench",
            "Open just the disposable EffectBench project")
    before = draft.load(pid)[1]
    launcher = Path(sys.executable).with_name("dji-avata360-mcp.exe")
    require(launcher.is_file(), "Run with the installed Windows connector environment")
    server = StdioServerParameters(command=str(launcher), env={"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")})
    async with Client(server, read_timeout_seconds=240) as client:
        async def call(tool, **params):
            response = await client.call_tool(tool, dict(project_id=pid, **params))
            require(not response.is_error, response.content[0].text)
            require(shortcuts.saved() == profile and draft.load(pid)[1] == before,
                    "Check the profile and project before continuing")
            return json.loads(response.content[0].text)

        player = await call("dji_player")
        require(not player["playing"], "Pause the project")
        for page in shortcuts.PAGES:
            result = await call("dji_shortcuts", page=page, check_editable=True)
            rows = result["bindings"]
            require(result["profile"] == profile and not result["changed"]
                    and [r["slot"] for r in rows] == list(dict(shortcuts.slots(page)))
                    and all(type(r["editable"]) is bool for r in rows), "Check the keyboard layout")
            print(page, len(rows), "fields, locked", [r["slot"] for r in rows if not r["editable"]], flush=True)

        if key:
            result = await call("dji_shortcut_binding", page="player", slot="left_1",
                                expected_profile=profile, key=key)
            require(not result["changed"] and result["status"] in ("unchanged", "preview", "conflict", "locked"),
                    "Inspect the keyboard dialog")
            print("Play/Pause", result["status"], flush=True)
        after = await call("dji_player")
        require(not after["playing"] and after["frame"] == player["frame"], "Check the playhead")
        print("Verified project, keyboard profile and playhead", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch-project", required=True, type=int)
    parser.add_argument("--preview-key", help="Stage then discard a Play/Pause binding after the focus checks")
    args = parser.parse_args()
    asyncio.run(run(args.scratch_project, args.preview_key))
