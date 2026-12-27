"""Preview native cache policies without changing settings or triggering cleanup."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import cache_policy, draft


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid):
    path = draft.DJI_ROOT / "setting.ini"
    before = cache_policy.saved(path)
    doc = draft.load(pid)[1]
    check(draft.open_project_ids() == [pid], "Open only the requested project")
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            result = await client.call_tool("dji_"+tool, dict(project_id=pid, **params))
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        player = await call("player")
        check(not player["playing"], "Pause the editor")
        for cache in ("resource", "system"):
            old = before[cache]
            for mode in ("off", "size", "age"):
                plan = await call("cache_policy", cache=cache, mode=mode)
                risk = mode != "off" and mode != old["mode"]
                check(plan["status"] == "preview" and plan["previous"] == old
                      and plan["requested"] == dict(old, mode=mode) and plan["policies"] == before
                      and plan["requires_cleanup_consent"] == risk and plan["expected_revision"],
                      "Check the proposed mode and automatic removal warning")
                check(cache_policy.saved(path) == before and draft.load(pid)[1] == doc,
                      "Inspect the saved policies and project")
                print("Verified preview", cache, mode, flush=True)
        final = await call("player")
        check(not final["playing"] and final["frame"] == player["frame"], "Check the playhead")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=int)
    asyncio.run(run(parser.parse_args().project))
