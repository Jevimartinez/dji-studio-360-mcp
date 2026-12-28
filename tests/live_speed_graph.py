"""Exercise every built-in speed graph on a disposable single-shot OSV project."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360 import draft, move_key, studio_ui as ui


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def seek_pass(pid, call):
    """Use a disposable eight-second Free View OSV at 0.5x/4x/0.5x on the stock Jump curve."""
    from dji360 import timeline

    initial = draft.load(pid)[1]
    summary = draft.summarize(initial)
    rows = timeline.tracks(summary)
    check(summary["fps"] == [30, 1] and len(rows) == 1 and len(rows[0]) == 1, "Use a single shot at 30 fps")
    clip = rows[0][0]
    check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 9.233]
          and clip.get("curve_type") == ui.PRESETS.index("jump") and clip["curve_speeds"] ==
          [dict(t=t, rate=r) for t, r in [(0, .5), (1.6, .5), (4, 4), (6.4, .5), (8, .5)]],
          "Select Jump on the eight-second EffectBench shot")
    args = dict(project_id=pid, clip_id=clip["clip_id"], expected_preset="jump")
    start = await call("dji_speed_graph", **args, action="status")
    check(start["zoom"] == 0 and start["frame"] == 0, "Start at frame zero with the graph zoomed out")

    async def verify(frame, expected_time, **kw):
        result = await call("dji_speed_graph", **args, action="seek", **kw)
        player = await call("dji_player", project_id=pid)
        pos = result["cursor"]
        check(result["frame"] == player["frame"] == frame and not player["playing"]
              and result["at_clip_end"] == (frame == 277)
              and abs(pos["source_seconds"]-expected_time) <= pos["pixel_tolerance_seconds"]+.000001
              and draft.load(pid)[1] == initial, "Check saved curve, graph cursor and playhead")
        print("Verified", kw, frame, result["highlighted_preset"], flush=True)

    for seconds, frame in [(1, 60), (3, 131), (5, 150), (7, 218)]:
        await verify(frame, seconds, seconds=seconds)
    await verify(141, 4, index=2)
    status = await call("dji_speed_graph", **args, action="status")
    check(status["highlighted_preset"] == "custom" and status["preset"] == "jump", "Check the selected handle")
    for index, seconds, frame in [(3, 6.4, 182), (1, 1.6, 96), (4, 8, 277), (0, 0, 0)]:
        await verify(frame, seconds, index=index)


async def run(pid, seek=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=120) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        if seek:
            check(opened == [(pid, "EffectBench")], "Open only the scratch project named EffectBench")
            return await seek_pass(pid, call)
        check(opened == [(pid, "NativeCreateBench")], "Open only the scratch project named NativeCreateBench")
        original = await call("dji_read_project", project_id=pid)
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        check(clip.get("view_mode") == "camera view" and clip["timeline"] == [0, 31.733]
              and clip.get("speed") == 1 and len(clip.get("keyframe_groups", [])) == 2,
              "Use the normal-speed two-region Camera View fixture")
        args = {"project_id": pid, "clip_id": clip["clip_id"]}
        nodes = move_key.nodes(draft.load(pid)[1])
        await call("dji_select_clip", **args)
        await call("dji_player", project_id=pid, command="start")
        for preset in ui.PRESETS[2:]:
            curve = await call("dji_speed_curve", **args, preset=preset)
            check(curve["status"] == "verified", "Check the selected curve")
            before = draft.summarize(draft.load(pid)[1])
            edited = await call("dji_speed_graph", **args, action="move", expected_preset=preset, index=2, rate=7)
            check(edited["previous_preset"] == preset and edited["preset"] == "custom"
                  and edited["points"][2]["rate"] == 7, "Inspect the edited graph")
            check(move_key.nodes(draft.load(pid)[1]) == nodes, "Framing keys changed")
            reset = await call("dji_speed_graph", **args, action="reset", expected_preset="custom")
            check(reset["preset"] == preset and draft.summarize(draft.load(pid)[1]) == before
                  and move_key.nodes(draft.load(pid)[1]) == nodes, "Inspect the restored curve")
            print(preset, curve["timeline"], edited["timeline"], reset["timeline"], flush=True)
        result = await call("dji_speed_curve", **args, preset="none")
        saved = await call("dji_read_project", project_id=pid)
        restored = saved["tracks"][0]["clips"][0]
        # None can leave a constant-speed flag on a previously untouched 1x shot.
        if clip.get("speed_type") == 0 and restored.get("speed_type") == 1 and restored.get("speed") == 1:
            print("Studio retained constant-speed mode at 1x")
            clip["speed_type"] = 1
        check(result["status"] == "verified" and saved["tracks"] == tracks and not saved["markers"]
              and move_key.nodes(draft.load(pid)[1]) == nodes, "Inspect the restored draft")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--seek", action="store_true", help="Navigate an eight-second EffectBench Jump curve")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.seek))
