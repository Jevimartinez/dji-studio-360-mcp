"""Exercise selection across two visible tracks on a disposable SoundBench project."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from dji360 import draft, gui, timeline


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid):
    def read():
        check(draft.open_project_ids() == [pid] and gui.project_name(pid) == "SoundBench",
              "Open only the disposable SoundBench project")
        return draft.summarize(draft.load(pid)[1])

    original = read()
    video, audio = timeline.tracks(original)
    check(original["fps"] == [30, 1] and not original["markers"]
          and [t["type"] for t in original["tracks"]] == [1, 2]
          and [c["timeline"] for c in video+audio] == [[0, 4.5], [4.5, 8.5], [3, 8]]
          and [Path(c["file"]).suffix.lower() for c in video+audio] == [".mp4", ".mov", ".wav"]
          and len(audio) == 1 and not audio[0]["audio"]["extracted"],
          "Use the two-shot 30 fps fixture with one independent WAV at [90, 240)")
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=120) as client:
        async def call(tool, **params):
            result = await client.call_tool("dji_"+tool, {"project_id": pid, **params})
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        async def select(doc, group):
            ids = [c["clip_id"] for row in timeline.tracks(doc) for c in row]
            keys = [ids[i] for i in group]
            check(read() == doc, "Fixture changed before selection")
            result = await call("select_clip", clip_ids=keys)
            check(result["frame"] == 150 and result["status"] == "verified"
                  and result["clip_ids"] == keys and read() == doc, "Check selection and draft")
            print("Verified", group, flush=True)

        initial = await call("select_clip")
        check(initial["frame"] == 150 and not initial["clip_ids"], "Pause at frame 150 and clear selection")
        for group in [[0, 2], [1, 2], [0, 1, 2], [2], []]:
            await select(original, group)
        result = await call("audio_range", clip_id=audio[0]["clip_id"], action="split",
                            expected_start=90, expected_end=240, frame=150)
        split = read()
        check(result["status"] == "verified" and len(timeline.tracks(split)[1]) == 2, "Check split")
        try:
            for group in [[2, 3], [0, 2], [1, 3], [0, 1, 2, 3], [3], []]:
                await select(split, group)
            failed = await client.call_tool("dji_select_clip", {"project_id": pid, "clip_ids": [
                video[0]["clip_id"], result["clip_ids"][1]]})
            check(failed.is_error and "one rectangle" in failed.content[0].text
                  and (await call("select_clip")) == initial, "Inaccessible group changed selection")
        finally:
            check(read() == split, "Project changed. Inspect before Undo.")
            await call("timeline", command="undo", expected_frame=150)
            check(read() == original, "Check the restored project")
            await select(original, [])
        print("Verified rejection and restored the original WAV")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    asyncio.run(run(parser.parse_args().edit_scratch_project))
