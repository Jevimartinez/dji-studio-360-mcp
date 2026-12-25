"""Exercise one new synthetic table in Studio's shared LUT catalog on EffectBench."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile

from mcp import Client, StdioServerParameters

from dji360 import luts


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid, path):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, dict(project_id=pid, **params))
            check(not result.is_error, result.content[0].text)
            if tool == "dji_filter_library":
                check(len(result.content) == 2 and result.content[1].type == "image", "Missing preview image")
            return json.loads(result.content[0].text)

        projects = await client.call_tool("dji_list_projects", {})
        check(not projects.is_error, "Cannot read projects")
        opened = [(p["id"], p["name"]) for p in json.loads(projects.content[0].text)["projects"]
                  if p["open_in_studio"]]
        check(opened == [(pid, "EffectBench")], "Open only the scratch project named EffectBench")
        original = await call("dji_read_project")
        state = await call("dji_player")
        check(not state["playing"] and state["frame"] == 0 and state["end_frame"] == 240,
              "Pause at frame zero on the eight-second test shot")
        before = luts.catalog()
        data = path.read_bytes()
        new_name = "TestSky.cube"
        check(not luts.existing(before, path, data), "A matching table is already installed")
        check(new_name not in before.values(), "The test name is in use")
        added = await call("dji_lut", action="import", file=str(path))
        key = added["lut_id"]

        def own(name):
            return (key not in before and luts.catalog() == {**before, key: name}
                    and path.read_bytes() == luts.content(key) == data)

        check(added["status"] == "verified" and own(path.name), "Expected one new test table")
        sample = await call("dji_filter_library", category="lut", preview=True, lut_id=key)
        check(sample["restored"] and sample["lut_id"] == key and not sample["identity_table"]
              and own(path.name), "Unexpected LUT preview")
        print("Verified import and preview, redrawn", sample["redrawn"], flush=True)
        for old, new in [(path.name, new_name), (new_name, new_name), (new_name, path.name)]:
            check(own(old), "The test table changed")
            renamed = await call("dji_lut", action="rename", lut_id=key, expected_name=old, name=new)
            check(renamed["status"] == ("unchanged" if old == new else "verified") and own(new),
                  "Check the renamed test table")
        print("Verified rename, repeat and restore", flush=True)
        target = dict(action="delete", lut_id=key, expected_name=path.name)
        info = await call("dji_lut", **target)
        check(info["status"] == "preview" and not info["referencing_projects"] and own(path.name),
              "Cannot verify the unused test table")
        removed = await call("dji_lut", **target, confirm=True)
        check(removed["status"] == "verified" and Path(removed["backup"]).read_bytes() == data
              and path.read_bytes() == data and luts.catalog() == before, "Check the catalog and backup")
        final = await call("dji_read_project")
        player = await call("dji_player")
        check(final["tracks"] == original["tracks"] and final["markers"] == original["markers"]
              and not player["playing"] and player["frame"] == 0, "Check the timeline")
        print("Verified removal, backup and unchanged timeline", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--manage-test-lut", required=True, action="store_true",
                        help="Import, preview, rename and delete one new synthetic LUT")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "TestM.cube"
        rows = [f"{r/16*.87:.6f} {g/16*.94:.6f} {b/16:.6f}" for b in range(17)
                for g in range(17) for r in range(17)]
        path.write_text("LUT_3D_SIZE 17\n"+"\n".join(rows)+"\n", encoding="ascii", newline="\n")
        asyncio.run(run(args.edit_scratch_project, path))
