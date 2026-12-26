"""Exercise native camera movements only on a disposable MotionBench fixture."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360.movement import CATEGORIES


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def check_chain(client, call, pid, clip, tracks):
    snapshots = [tracks]
    common = dict(project_id=pid, category="classic", clip_id=clip["clip_id"])

    async def current():
        saved = await call("dji_read_project", project_id=pid)
        check(not saved["markers"], "Unexpected markers")
        return saved["tracks"]

    async def seek(frame):
        state = await call("dji_player", project_id=pid, command="seek", frame=frame)
        check(state["frame"] == frame and not state["playing"], "Pause at the test frame")
        check(await current() == snapshots[-1], "The saved track changed")

    async def add(frame, preset, **options):
        await seek(frame)
        report = await call("dji_camera_movement", **common, preset=preset, expected_frame=frame, **options)
        result = await current()
        check(report["status"] == "verified" and report["group"] in result[0]["clips"][0]["keyframe_groups"],
              "Inspect the saved movement before continuing")
        snapshots.append(result)
        return report

    first = (await add(30, "Camera_360_05"))["group"]
    await seek(150)
    rejected = await client.call_tool("dji_camera_movement", dict(**common, expected_frame=150,
                                      preset="Camera_360_06", expected_groups=[first["id"]]))
    check(rejected.is_error and "overlap" in rejected.content[0].text and await current() == snapshots[-1],
          "Inspect the last key of the first movement")
    second = await add(151, "Camera_360_06", expected_groups=[first["id"]])
    check(second["preserved_groups"] == [first["id"]] and second["joins"][0]["gap_frames"] == 0,
          "The first movement or the join changed")
    await seek(90)
    previous = await call("dji_animation", project_id=pid, expected_frame=90, command="previous")
    check(previous["frame"] == 30 and previous["movement_id"] == first["id"], "Check the first key")
    await seek(150)
    pose = dict(project_id=pid, expected_frame=150, setting="yaw", value=12)
    rejected = await client.call_tool("dji_view", dict(**pose, group_id=second["group"]["id"]))
    check(rejected.is_error and await current() == snapshots[-1], "Wrong movement ID must leave both groups intact")
    changed = await call("dji_view", **pose, group_id=first["id"])
    saved = (await current())[0]["clips"][0]["keyframe_groups"]
    check(changed["status"] == "verified" and changed["movement_id"] == first["id"]
          and changed["view"]["yaw"] == saved[0]["last"]["yaw"] == 12
          and saved[0]["first"] == first["first"] and saved[1] == second["group"]
          and changed["joins"][0]["gap_frames"] == 0, "Inspect both poses at the join")
    await call("dji_timeline", project_id=pid, command="undo", expected_frame=150)
    check(await current() == snapshots[-1], "Verify both movements after undoing the pose edit")
    await seek(90)
    handle = dict(project_id=pid, clip_id=clip["clip_id"], group_id=first["id"], edge="end", expected_frame=150)
    rejected = await client.call_tool("dji_movement_range", dict(**handle, frame=151))
    check(rejected.is_error and "overlap" in rejected.content[0].text and await current() == snapshots[-1],
          "Check the neighboring movement before moving the end handle")
    preview = await call("dji_movement_range", **handle, frame=120, preview=True)
    check(preview["previous_keys"] == [30, 150] and await current() == snapshots[-1], "Inspect the range preview")
    resized = await call("dji_movement_range", **handle, frame=120)
    saved = (await current())[0]["clips"][0]["keyframe_groups"]
    check(resized["key_frames"] == [30, 120] and resized["joins"][0]["gap_frames"] == 30
          and saved[1] == second["group"], "Verify the shortened movement and its neighbor")
    await call("dji_timeline", project_id=pid, command="undo", expected_frame=resized["playhead"])
    check(await current() == snapshots[-1], "Verify both movements after undoing the handle drag")
    await seek(90)
    request = dict(project_id=pid, clip_id=clip["clip_id"], group_id=first["id"], expected_frame=90)
    preview = await call("dji_remove_movement", **request)
    check(preview["key_frames"] == [30, 150] and preview["preserved_groups"] == [second["group"]["id"]]
          and await current() == snapshots[-1], "Inspect the movement removal preview")
    removed = await call("dji_remove_movement", **request, expected_revision=preview["expected_revision"], confirm=True)
    dropped = await current()
    check(removed["removed_group"] == first["id"] and dropped[0]["clips"][0]["keyframe_groups"] == [second["group"]],
          "Check the surviving movement")
    undo = await call("dji_timeline", project_id=pid, command="undo", expected_frame=90)
    if undo.get("history_change") == "movement_asset":
        check(undo["asset_action"] == "restored" and undo["preset"] == "Camera_360_05"
              and not undo["track_changed"] and await current() == dropped, "Unexpected template history step")
        await call("dji_timeline", project_id=pid, command="undo", expected_frame=90)
    check(await current() == snapshots[-1], "Verify both movements after Undo")
    groups = snapshots[-1][0]["clips"][0]["keyframe_groups"]
    reset = dict(project_id=pid, clip_id=clip["clip_id"], expected_frame=90)
    preview = await call("dji_reset_movements", **reset)
    check([g["group_id"] for g in preview["groups"]] == [first["id"], second["group"]["id"]]
          and not preview["manual_frames"] and await current() == snapshots[-1], "Inspect the shot reset preview")
    cleared = await call("dji_reset_movements", **reset, expected_revision=preview["expected_revision"], confirm=True)
    shot = (await current())[0]["clips"][0]
    check(cleared["removed_groups"] == 2 and not shot.get("keyframe_groups") and not shot["keyframes"]
          and shot.get("static_view") == cleared["static_view"], "Check the reset view")
    await call("dji_timeline", project_id=pid, command="undo", expected_frame=90)
    check(await current() == snapshots[-1], "Verify both movements after undoing the reset")
    replacement = await add(151, "Camera_360_05", expected_groups=[g["id"] for g in groups],
                            replace_group_id=second["group"]["id"])
    check(replacement["replaced_group"] == second["group"]["id"]
          and replacement["preserved_groups"] == [first["id"]], "Unexpected movement replacement")
    for frame in (151, 151, 30):
        await seek(frame)
        await call("dji_timeline", project_id=pid, command="undo", expected_frame=frame)
        snapshots.pop()
        check(await current() == snapshots[-1], "Inspect the saved track after Undo")
    await seek(0)
    print("Verified navigation, linked pose editing, handle timing, adjacent movements, selective removal, reset, explicit replacement and history")


async def run(pid, categories, presets, preview=False, at_frame=None, chain=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=120) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        check(opened == [(pid, "MotionBench")], "Open only the scratch project named MotionBench")
        original = await call("dji_read_project", project_id=pid)
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        duration_ok = (clip["timeline"][0] == 0 and clip["timeline"][1] >= 10 if chain
                       else clip["timeline"] == [0, 8])
        check(clip.get("view_mode") == "free view" and duration_ok
              and not clip.get("keyframes") and not clip.get("keyframe_groups")
              and clip.get("speed") == 1, "Use a keyless Free View shot of 8 seconds or at least 10 for --chain")
        state = await call("dji_player", project_id=pid)
        check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
        if chain:
            return await check_chain(client, call, pid, clip, tracks)
        tested = set()
        for category in categories:
            params = {"project_id": pid, "category": category}
            entries = (await call("dji_camera_movement", **params))["presets"]
            for item in entries:
                preset = item["preset"]
                if preset in tested or (presets and preset not in presets):
                    continue
                print(category, preset, item["name"], flush=True)
                if preview:
                    origin = (CATEGORIES.index(category)+1)*25
                    seek = await call("dji_player", project_id=pid, command="seek", frame=origin)
                    check(seek["frame"] == origin and not seek["playing"], "Pause at the test frame")
                    response = await client.call_tool("dji_camera_movement", dict(**params, preset=preset, preview=True))
                    check(not response.is_error and len(response.content) == 2 and response.content[1].type == "image",
                          "Expected the movement sample and a captured frame")
                    info = json.loads(response.content[0].text)
                    player = await call("dji_player", project_id=pid)
                    saved = await call("dji_read_project", project_id=pid)
                    check(info["preset"] == preset and info["status"] == "verified" and info["sample_frame"] > 0
                          and info["timeline_frame"] == player["frame"] == origin and not player["playing"]
                          and saved["tracks"] == tracks and not saved["markers"], "Check the restored timeline")
                    home = await call("dji_player", project_id=pid, command="start")
                    check(home["frame"] == 0 and not home["playing"], "Check the original frame")
                    tested.add(preset)
                    if not presets:
                        break
                    continue
                options = {}
                if at_frame is not None:
                    check(0 <= at_frame <= 240-round(item["seconds"]*30), "Leave room for the entire template")
                    seek = await call("dji_player", project_id=pid, command="seek", frame=at_frame)
                    check(seek["frame"] == at_frame and not seek["playing"], "Pause at the test frame")
                    options["expected_frame"] = at_frame
                result = await call("dji_camera_movement", **params, clip_id=clip["clip_id"], preset=preset, **options)
                group = result["group"]
                check(group["movement"]["preset"] == preset and group["samples"] == item["samples"]
                      and abs(group["source_out"] - group["source_in"] - item["seconds"]) < .002,
                      "Saved movement differs from the selected template")
                offset = (at_frame or 0)/30
                times = [k["t"] for k in group["keyframes"]]
                check(len(times) == len(item["key_times"]) and all(
                    abs(t-offset-key) <= .002 for t, key in zip(times, item["key_times"])),
                    "Unexpected intermediate keyframe time")
                saved = await call("dji_read_project", project_id=pid)
                check(saved["tracks"][0]["clips"][0]["keyframe_groups"] == [group],
                      "Saved motion changed before undo")
                await call("dji_timeline", project_id=pid, command="undo", expected_frame=at_frame or 0)
                if at_frame is not None:
                    home = await call("dji_player", project_id=pid, command="start")
                    check(home["frame"] == 0 and not home["playing"], "Check the original frame")
                final = await call("dji_read_project", project_id=pid)
                check(final["tracks"] == tracks and not final["markers"], "Inspect the restored draft")
                tested.add(preset)
                print("Verified", preset, flush=True)
        check(tested and (not presets or tested == set(presets)), "Check category and preset IDs")
        print(f"Verified {len(tested)} camera movements and restored the original track")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--category", action="append", choices=CATEGORIES)
    parser.add_argument("--preset", action="append")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--chain", action="store_true", help="Test adjacent movements on a 10+ second shot")
    mode.add_argument("--at-frame", type=int, help="Press Add at this timeline frame instead of dragging")
    mode.add_argument("--preview", action="store_true", help="Preview one preset per category or the requested IDs")
    args = parser.parse_args()
    if args.chain and (args.category or args.preset):
        parser.error("--chain uses its own presets")
    asyncio.run(run(args.edit_scratch_project, args.category or CATEGORIES, args.preset, args.preview, args.at_frame, args.chain))
