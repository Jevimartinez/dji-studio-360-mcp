"""Verify native selection, zoom, inspector settings and speed on a disposable mixed video track."""
import argparse
import asyncio
import json
import os
import sys
from copy import deepcopy
from pathlib import Path

from mcp import Client, StdioServerParameters

from dji360 import clip_menu, draft, gui, studio_ui as ui


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def normalized(pid):
    doc = draft.load(pid)[1]
    doc.pop("signature", None)
    doc["data"]["nodes"].sort(key=lambda node: node["id"])
    return doc


async def check_canvases(call, pid, original):
    """Check all aspect menus, player translations and vertical inspector units on InsertBench."""
    baseline = normalized(pid)
    clips = original["tracks"][0]["clips"]
    check(all(c["transform"]["translate_x"] == c["transform"]["translate_y"] == 0 for c in clips),
          "Start with centered clips")
    if len(original["tracks"]) == 2:
        sounds = original["tracks"][1]["clips"]
        check(len(sounds) == 1 and sounds[0]["type"] == "AudioClip" and not sounds[0]["audio"]["extracted"],
              "Use one independent soundtrack")
    initial = await call("player")
    check(not initial["playing"], "Pause the timeline")
    selected = (await call("select_clip"))["clip_ids"]
    start = ":".join(map(str, original["ratio"]))
    ratios = ("3:4", "4:3", "1:1", "16:9", "9:16")
    check(start in ratios, "Use a native aspect ratio")

    def expected(ratio):
        doc = deepcopy(baseline)
        settings, = [n for n in doc["data"]["nodes"] if n["__type__"] == "DraftSettings"]
        settings["ratio"] = list(map(int, ratio.split(":")))
        return doc

    async def set_ratio(ratio):
        result = await call("display", ratio=ratio)
        check(result["status"] in ("unchanged", "verified") and normalized(pid) == expected(ratio),
              "Check the canvas and every saved node")

    async def undo(frame, target):
        result = await call("timeline", command="undo", expected_frame=frame)
        check(result["status"] == "verified" and normalized(pid) == target, "Check the restored project")

    key = clips[0]["clip_id"]
    check((await call("player", command="seek", frame=60))["frame"] == 60, "Check the MOV frame")
    await call("select_clip", clip_id=key)
    for ratio in ratios:
        await set_ratio(ratio)
        args = dict(clip_id=key, mode="translate", expected_frame=60, dx=78, dy=-115)
        result = await call("player_drag", **args)
        shot = draft.summarize(draft.load(pid)[1])["tracks"][0]["clips"][0]
        transform = shot["transform"]
        check(result["status"] == "verified" and not result["globe"] and result["saved"] == transform
              and result["ratio"] == list(map(int, ratio.split(":"))), "Verify the MOV transform and canvas")
        for axis, pixels, dimension in [("x", 78, "width"), ("y", -115, "height")]:
            value = transform["translate_"+axis]
            check(abs(value-result["translation_delta"][axis]) < .00001
                  and abs(value*result[dimension]/2-pixels) < .41, "Unexpected saved drag distance")
        print(ratio, result["width"], result["height"], result["translation_delta"], flush=True)
        await undo(60, expected(ratio))

    check((await call("player", command="seek", frame=165))["frame"] == 165, "Check the OSV frame")
    key = clips[1]["clip_id"]
    await call("select_clip", clip_id=key)
    for axis, value, offset in [("x", -384, -.2), ("y", 270, -.25)]:
        result = await call("transform", clip_id=key, action=axis, value=value)
        actual = draft.summarize(draft.load(pid)[1])["tracks"][0]["clips"][1]["transform"]
        check(result["status"] == "verified" and result["transform"] == actual
              and abs(actual["translate_"+axis]-offset) < .00001, "Verify vertical inspector units")
        await undo(165, expected("9:16"))
        print("Verified 9:16 OSV", axis, value, offset, flush=True)
    await set_ratio(start)
    await call("select_clip", clip_ids=selected)
    final = await call("player", command="seek", frame=initial["frame"])
    check(final["frame"] == initial["frame"] and not final["playing"] and normalized(pid) == baseline,
          "Check the initial project and frame")


async def check_image(call, pid, original):
    """Use the OSV between two flat shots. Check the entire saved project after each Undo."""
    baseline = normalized(pid)
    shot = original["tracks"][0]["clips"][1]
    key = shot["clip_id"]
    cases = [("chromatic_correction", False), ("spherical_correction", False),
             ("composition_correction", True), ("stitching", "high_precision"),
             ("deflicker", "default"), ("deflicker", "high")]
    check(shot["type"] == "PanoramaVideo" and shot["view_mode"] == "camera view"
          and all(shot["image"][setting] != value for setting, value in cases),
          "Start with the Camera View OSV at default Image settings")
    start = await call("player")
    check(not start["playing"], "Pause the timeline")
    frame = 165
    if len(original["tracks"]) == 2:
        track = original["tracks"][1]
        check(track["type"] == 2 and len(track["clips"]) == 1, "Use a single independent WAV")
        sound = track["clips"][0]
        check(sound["type"] == "AudioClip" and not sound["audio"]["extracted"],
              "Use a single independent WAV")
        frame = max(frame, round(sound["timeline"][0]*30)+1)
        check(frame < min(round(c["timeline"][1]*30) for c in (shot, sound)), "Overlap the OSV and WAV")
    check((await call("player", command="seek", frame=frame))["frame"] == frame, "Check the paused playhead")
    for setting, value in cases:
        check(normalized(pid) == baseline, "The fixture changed")
        await call("select_clip", clip_id=key)
        params = dict(clip_id=key, setting=setting)
        read = await call("image", **params, value="status")
        check(read["status"] == "verified" and read["image"] == shot["image"] and normalized(pid) == baseline,
              "Reading the setting changed the fixture")
        result = await call("image", **params, value=value)
        expected = deepcopy(original)
        expected["tracks"][0]["clips"][1]["image"][setting] = value
        edited = normalized(pid)
        check(result["status"] == "verified" and draft.summarize(edited) == expected,
              "Check the Image setting and unrelated tracks")
        repeat = await call("image", **params, value=value)
        check(repeat["status"] == "unchanged" and normalized(pid) == edited, "Repeated setting changed the project")
        await call("timeline", command="undo", expected_frame=frame)
        check(normalized(pid) == baseline, "Undo did not restore all nodes")
        print("Verified", setting, value, flush=True)
    await call("select_clip", clip_ids=[])
    check((await call("player", command="seek", frame=start["frame"]))["frame"] == start["frame"]
          and normalized(pid) == baseline, "Check the final playhead and project")


async def check_region_drag(call, pid, original):
    """Edit a middle Camera View diamond and verify the full saved draft after every Undo."""
    shot = original["tracks"][0]["clips"][1]
    check(shot.get("view_mode") == "camera view" and not shot.get("keyframes")
          and not shot.get("keyframe_groups"), "Use a clean Camera View OSV")
    player = await call("player")
    selected = (await call("select_clip"))["clip_ids"]
    check(not player["playing"], "Pause before testing")
    states = [normalized(pid)]
    params = dict(clip_id=shot["clip_id"])

    async def seek(frame):
        check((await call("player", command="seek", frame=frame))["frame"] == frame, "Check the paused frame")
        check(normalized(pid) == states[-1], "The draft changed during navigation")

    await seek(165)
    await call("select_clip", **params)
    for frame in (165, 195, 225):
        await seek(frame)
        result = await call("region_keyframe", **params, expected_frame=frame, action="add")
        check(result["status"] == "verified" and len(result["regions"]) == 1, "Check the Camera View region")
        params["group_id"] = result["regions"][0]["id"]
        states.append(normalized(pid))
    await seek(195)
    moved = await call("player_drag", **params, mode="reframe", expected_frame=195, dx=36, dy=-18)
    check(moved["status"] == "verified" and moved["scope"] == "region_key"
          and moved["group_id"] == params["group_id"] and moved["saved"]["t"] == 2.5,
          "Check the selected region and middle key")
    for prior in reversed(states):
        current = await call("player")
        await call("timeline", command="undo", expected_frame=current["frame"])
        check(normalized(pid) == prior, "Inspect the region keys, globe switch and soundtrack before continuing")
    await call("select_clip", clip_ids=selected)
    check((await call("player", command="seek", frame=player["frame"]))["frame"] == player["frame"]
          and normalized(pid) == states[0], "Inspect the restored draft")
    print("Verified Camera View player drag and Undo", flush=True)


async def check_dashboard(call, pid, original, index, metric):
    """Add General, show and reposition one indicator, then check every native Undo."""
    baseline = normalized(pid)
    shot = original["tracks"][0]["clips"][index]
    sizes = {(16, 9): [1920, 1080], (9, 16): [1080, 1920], (1, 1): [1080, 1080],
             (4, 3): [1440, 1080], (3, 4): [1080, 1440]}
    canvas = sizes.get(tuple(original["ratio"]))
    check(not shot.get("dashboard") and canvas, "Use a clean shot on a Studio canvas")
    start = await call("player")
    check(not start["playing"], "Pause the timeline")
    frame = round(shot["timeline"][0]*30)+45
    check((await call("player", command="seek", frame=frame))["frame"] == frame, "Check the paused playhead")
    params = dict(clip_id=shot["clip_id"])
    check(normalized(pid) == baseline, "The fixture changed")
    panel = await call("dashboard", **params, action="add")
    added = normalized(pid)
    check(panel["status"] == "verified" and panel["indicators"][metric] == "available"
          and not panel["dashboard"]["external_data"], "Check the installed General template and video source")
    params["dashboard_id"] = panel["dashboard"]["id"]
    shown = await call("dashboard", **params, action="show", metric=metric)
    visible = normalized(pid)
    check(shown["status"] == "verified" and shown["indicators"][metric] == "selected", f"Check the {metric} indicator")
    params["expected_frame"] = frame
    layout = await call("dashboard_layout", **params)
    check(layout["canvas"] == canvas, "Check the dashboard reference dimensions")
    move = dict(params, action="move", metric=metric, x=465, y=480, expected_revision=layout["revision"])
    preview = await call("dashboard_layout", **move, preview=True)
    check(preview["status"] == "preview" and normalized(pid) == visible, "The preview changed the draft")
    result = await call("dashboard_layout", **move)
    check(result["status"] == "verified" and all(
        abs(result["indicators"][metric][k]-preview["target"][k]) < .001 for k in ("x", "y")
    ), f"Check {metric} placement")
    for prior in (visible, added, baseline):
        await call("timeline", command="undo", expected_frame=frame)
        check(normalized(pid) == prior, "Inspect the dashboard and audio before continuing")
    await call("select_clip", clip_ids=[])
    check((await call("player", command="seek", frame=start["frame"]))["frame"] == start["frame"]
          and normalized(pid) == baseline, "Check the final playhead and project")
    print(f"Verified General dashboard, {metric} placement and Undo", flush=True)


async def check_recovery(call, pid, original, index):
    """Apply a test profile, re-read its timeline badge and undo on a disposable mixed track."""
    baseline = normalized(pid)
    shot = original["tracks"][0]["clips"][index]
    key = shot["clip_id"]
    check(not shot["dlogm_lut"], "Use a clip without a recovery filter")
    start = await call("player")
    check(not start["playing"], "Pause the timeline")
    await call("select_clip", clip_id=key)
    prior = await call("log_recovery", clip_id=key)
    check(prior["mode"] in ("off", "auto", "none") and not prior["filter"], "Use a default test clip")
    if not prior["enabled"]:
        enabled = await call("log_recovery", clip_id=key, action="enable")
        check(enabled["enabled"] and not enabled["filter"], "Check automatic detection before applying a test profile")
    check(normalized(pid) == baseline, "The fixture changed before choosing a profile")
    params = dict(clip_id=key, action="apply", profile="avata_360")
    result = await call("log_recovery", **params)
    saved = normalized(pid)
    check(result["status"] == "verified" and result["filter"]["profile"] == "LOG_Avata360_DLogM",
          "Verify the Avata 360 resource")
    expected = deepcopy(original)
    expected["tracks"][0]["clips"][index].update(log_recovery=result["filter"], dlogm_lut=True)
    check(draft.summarize(saved) == expected, "Other clips or audio settings changed")
    check((await call("log_recovery", **params))["status"] == "unchanged" and normalized(pid) == saved,
          "The same profile changed the project")
    await call("timeline", command="undo", expected_frame=start["frame"])
    check(normalized(pid) == baseline, "Undo did not restore the project")
    await call("select_clip", clip_id=key)
    current = await call("log_recovery", clip_id=key)
    if current["mode"] != prior["mode"]:
        action = "disable" if not prior["enabled"] else prior["mode"]
        current = await call("log_recovery", clip_id=key, action=action)
    check(current["mode"] == prior["mode"] and normalized(pid) == baseline, "Check the restored Log switch")
    await call("select_clip", clip_ids=[])
    print("Verified Color Recovery, the linked profile and Undo", index, flush=True)


async def check_separate_removal(client, call, pid, original):
    """Remove only the outside shots, then inspect each native Undo."""
    start = normalized(pid)
    clips = original["tracks"][0]["clips"]
    ids = [c["clip_id"] for c in clips]
    files = [Path(c["file"]) for c in clips]

    def sources():
        return [(p.stat().st_size, p.stat().st_mtime_ns) for p in files]

    files_before = sources()
    initial = await call("select_clip")
    check(not initial["clip_ids"] and not (await call("player"))["playing"], "Pause and clear selection")
    magnet = (await call("timeline_options"))["switches"]["magnet"]
    args = dict(remove_ids=ids[::2], clip_ids=ids, close_gap=magnet)
    plan = await call("delete_clips", **args)
    bounds = [0, 31.733] if magnet else [4, 35.733]
    check(plan["status"] == "preview" and plan["remaining"] == [ids[1]] and plan["ranges"] == [bounds]
          and plan["selections"] == [[ids[2]], [ids[0]]] and plan["undo_steps"] == 2,
          "Check the removal plan before confirming")
    for revision in (None, "invalid"):
        rejected = await client.call_tool("dji_delete_clips", dict(project_id=pid, **args, confirm=True,
                                                                  expected_revision=revision))
        check(rejected.is_error and "expected_revision" in rejected.content[0].text
              and normalized(pid) == start and await call("select_clip") == initial, "Check stale confirmation")
    result = await call("delete_clips", **args, confirm=True, expected_revision=plan["expected_revision"])
    expected = deepcopy(original)
    expected["tracks"][0]["clips"] = [dict(clips[1], timeline=bounds)]
    check(result["status"] == "verified" and result["removed_clips"] == ids[::2] and result["backup"]
          and result["undo_steps"] == 2 and draft.summarize(normalized(pid)) == expected,
          "Inspect the remaining OSV and backup before Undo")
    for count in (2, 3):
        frame = await call("player")
        check(not frame["playing"] and draft.summarize(normalized(pid)) == expected, "Check draft before Undo")
        await call("timeline", command="undo", expected_frame=frame["frame"])
        expected["tracks"][0]["clips"] = clips[:count]
        check(draft.summarize(normalized(pid)) == expected, "Check the restored clips after Undo")
    await call("select_clip", clip_ids=[])
    await call("player", command="seek", frame=initial["frame"])
    check(normalized(pid) == start and await call("select_clip") == initial and sources() == files_before,
          "Check all original nodes, selection, frame and source files")
    print("Verified two separate removals and both Undo steps, magnet", magnet, flush=True)


async def check_moves(client, call, pid, original):
    """Check all single and two-shot moves, restoring the three-shot fixture after each."""
    baseline = normalized(pid)
    clips = original["tracks"][0]["clips"]
    ids = [c["clip_id"] for c in clips]
    files = [Path(c["file"]) for c in clips]

    def sources():
        return [(p.stat().st_size, p.stat().st_mtime_ns) for p in files]

    before = sources()
    initial = await call("select_clip")
    check(not initial["clip_ids"] and not (await call("player"))["playing"], "Pause and clear selection")
    await call("player", command="start")
    cases = [(0, 2, 1), (0, 3, 1), (2, 1, 1), (2, 0, 1), (1, 0, 1), (1, 3, 1), (0, 3, 2), (1, 0, 2)]
    for index, target, count in cases:
        check(normalized(pid) == baseline and before == sources(), "The fixture changed")
        selected = ids[index:index+count]
        selection = dict(clip_id=ids[index]) if count == 1 else dict(clip_ids=selected)
        await call("select_clip", **selection)
        args = dict(**selection, before_clip_id=ids[target] if target < 3 else None)
        order = list(range(3))
        del order[index:index+count]
        dest = target-count if target > index else target
        order[dest:dest] = range(index, index+count)
        expected = deepcopy(original)
        shots = []
        cursor = 0
        for i in order:
            end = cursor+[4000000, 31733333, 3000000][i]
            shots.append(dict(clips[i], timeline=[round(cursor/1e6, 3), round(end/1e6, 3)]))
            cursor = end
        expected["tracks"][0]["clips"] = shots
        preview = await call("move_clip", **args)
        check(preview["status"] == "preview" and preview["moving_ids"] == selected
              and preview["clip_ids"] == [ids[i] for i in order]
              and normalized(pid) == baseline, "Check the move preview")
        if index == 0 and target == 2:
            for revision in (None, "invalid"):
                result = await client.call_tool("dji_move_clip", dict(project_id=pid, **args, confirm=True,
                                                                       expected_revision=revision))
                check(result.is_error and "expected_revision" in result.content[0].text
                      and normalized(pid) == baseline, "Check stale confirmation")
        result = await call("move_clip", **args, confirm=True, expected_revision=preview["expected_revision"])
        check(result["status"] == "verified" and result["backup"] and result["frame"] == 0
              and draft.summarize(normalized(pid)) == expected, "Check moved shots before Undo")
        check((await call("move_clip", **args))["status"] == "unchanged", "Check duplicate move")
        await call("timeline", command="undo", expected_frame=0)
        check(normalized(pid) == baseline and before == sources(), "Check restored nodes and media")
        print("Verified order and Undo", order, flush=True)
    await call("select_clip", clip_ids=[])
    await call("player", command="seek", frame=initial["frame"])
    check(await call("select_clip") == initial and normalized(pid) == baseline, "Check restored player")


async def check_audio_segments(client, call, pid, original):
    """Move and trim one half of a split WAV, then verify each Undo."""
    baseline = normalized(pid)
    sounds = original["tracks"][1]["clips"]
    check(len(sounds) == 2 and all(c["type"] == "AudioClip" and not c["audio"]["extracted"] for c in sounds)
          and [c["timeline"] for c in sounds] == [[7.467, 9.967], [9.967, 12.467]]
          and [(c["source_in"], c["source_out"]) for c in sounds] == [(0, 2.5), (2.5, 5)],
          "Use the five-second local WAV at frame 224 split at 299")
    initial = await call("player")
    selection = (await call("select_clip"))["clip_ids"]
    settings = await call("timeline_options")
    check(not initial["playing"], "Pause before the test")
    bad = await client.call_tool("dji_audio_range", dict(project_id=pid, action="move", frame=285,
                                 clip_id=sounds[1]["clip_id"], expected_start=299, expected_end=374, preview=True))
    check(bad.is_error and "clear of other audio" in bad.content[0].text and normalized(pid) == baseline,
          "Refuse overlapping audio before any gesture")
    for idx, action, frame, interval, source in (
            (1, "move", 419, [419, 494], [2.5, 5]),
            (0, "end", 269, [224, 269], [0, 1.5]),
            (1, "start", 329, [329, 374], [3.5, 5]),
            (1, "move", 90, [90, 165], [2.5, 5])):
        args = dict(clip_id=sounds[idx]["clip_id"], action=action, expected_start=224+75*idx,
                    expected_end=299+75*idx, frame=frame)
        preview = await call("audio_range", **args, preview=True)
        check(preview["status"] == "preview" and [preview["start"], preview["end"]] == interval
              and [preview["source_in"], preview["source_out"]] == source and normalized(pid) == baseline,
              "Check the requested segment and source")
        result = await call("audio_range", **args)
        expected = deepcopy(original)
        segments = expected["tracks"][1]["clips"]
        segments[idx].update(timeline=[round(t/30, 3) for t in interval], source_in=source[0], source_out=source[1])
        segments.sort(key=lambda c: c["timeline"][0])
        check(result["status"] == "verified" and result["frame"] == frame
              and draft.summarize(normalized(pid)) == expected and await call("timeline_options") == settings,
              "Inspect the saved times, other clips and snapping state before Undo")
        await call("timeline", command="undo", expected_frame=frame)
        check(normalized(pid) == baseline, "Undo did not restore the complete draft")
        print("Verified segment", idx+1, action, interval, flush=True)
    await call("player", command="seek", frame=initial["frame"])
    check((await call("select_clip", clip_ids=selection))["clip_ids"] == selection
          and normalized(pid) == baseline, "Check the original selection and project")


async def check_scroll(call, pid):
    """Check editor layout and timeline navigation without changing any saved node."""
    baseline = normalized(pid)
    player = await call("player")
    check(not player["playing"] and player["frame"] == 0 and not (await call("select_clip"))["clip_ids"],
          "Pause at frame zero with nothing selected")
    previous = (await call("zoom"))["level"]
    height = await call("timeline_height")
    initial = height["height_pixels"]
    check(previous == int(previous) and (await call("timeline_scroll"))["horizontal"]["travel_pixels"] == 0,
          "Start at an integer zoom that shows the complete timeline")
    for value in (height["minimum_pixels"], height["maximum_pixels"], initial):
        result = await call("timeline_height", pixels=value)
        check(abs(value-result["height_pixels"]) <= 1 and normalized(pid) == baseline,
              "Unexpected timeline height or project change")
    check((await call("zoom", command="set", level=45))["level"] == 45, "Cannot zoom in")
    for pos in (50, 100, 0, 100):
        result = await call("timeline_scroll", position=pos)
        bar = result["horizontal"]
        check(bar["travel_pixels"] > 100 and abs(bar["position_percent"]-pos) <= 2
              and result["playhead_visible"] == (pos == 0) and result["frame"] == 0
              and normalized(pid) == baseline, "Check the horizontal scrollbar and playhead")
    fit = await call("zoom", command="fit")
    check(fit["level"] < 45 and fit["horizontal"]["travel_pixels"] == 0 and fit["playhead_visible"]
          and fit["frame"] == 0, "Check the fitted timeline")
    check((await call("zoom", command="set", level=int(previous)))["level"] == previous,
          "Could not restore zoom")
    check(normalized(pid) == baseline and (await call("player"))["frame"] == 0
          and not (await call("select_clip"))["clip_ids"], "Check the original project and selection")
    print("Verified timeline height, scroll and fit at level", fit["level"], flush=True)


async def run(pid, options):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=220 if options.scroll else 120) as client:
        async def call(tool, **params):
            result = await client.call_tool("dji_"+tool, {"project_id": pid, **params})
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = draft.list_projects()
        check(draft.open_project_ids() == [pid] and any(p.id == pid and p.name == "InsertBench" for p in projects),
              "Open only the scratch project named InsertBench")
        original = draft.summarize(draft.load(pid)[1])
        tracks = original["tracks"]
        paired = options.image or options.recovery or options.dashboard or options.canvases or options.region_drag
        counts = (1, 2) if paired else (2,) if options.markers or options.audio_segments else (1,)
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) in counts
              and len(tracks[0]["clips"]) == 3, "Use three test videos on one track at 30 fps")
        clips = tracks[0]["clips"]
        check([Path(c["file"]).suffix.lower() for c in clips] == [".mov", ".osv", ".mp4"]
              and [c["timeline"] for c in clips] == [[0, 4], [4, 35.733], [35.733, 38.733]]
              and all(c.get("speed") == 1 and not c.get("transition_out") for c in clips),
              "Use the normal-speed MOV, OSV and MP4 fixture")
        if options.scroll:
            await check_scroll(call, pid)
            return
        if options.audio_segments:
            await check_audio_segments(client, call, pid, original)
            return
        if options.move:
            await check_moves(client, call, pid, original)
            return
        if options.separate_removal:
            await check_separate_removal(client, call, pid, original)
            return
        if options.region_drag:
            await check_region_drag(call, pid, original)
            return
        if options.canvases:
            await check_canvases(call, pid, original)
            return
        if options.dashboard:
            await check_dashboard(call, pid, original, ("mov", "osv", "mp4").index(options.dashboard),
                                  options.indicator or "timer")
            return
        if options.recovery:
            await check_recovery(call, pid, original, ("mov", "osv", "mp4").index(options.recovery))
            return
        if options.image:
            await check_image(call, pid, original)
            return
        if options.markers:
            audio = tracks[1]["clips"]
            check(len(audio) == 1 and audio[0]["type"] == "AudioClip"
                  and [round(t*30) for t in audio[0]["timeline"]] == [224, 374]
                  and not audio[0]["audio"]["extracted"], "Add one independent WAV at frames [224, 374)")
            video_id, audio_id = clips[1]["clip_id"], audio[0]["clip_id"]
            expected = {}
            for frame, owner in [(270, video_id), (315, None), (350, audio_id),
                                 (270, video_id), (350, audio_id), (315, None)]:
                player = await call("player", command="seek", frame=frame)
                check(player["frame"] == frame, "Check the paused playhead")
                command = "remove_marker" if frame in expected else "add_marker"
                target = {"clip_id": owner} if owner else {"marker_scope": "timeline"}
                before = draft.summarize(draft.load(pid)[1])
                preview = await call("timeline", command=command, expected_frame=frame, preview=True, **target)
                check(preview["status"] == "preview" and draft.summarize(draft.load(pid)[1]) == before,
                      "The marker preview changed the draft")
                result = await call("timeline", command=command, expected_frame=frame, **target)
                if frame in expected:
                    del expected[frame]
                else:
                    expected[frame] = ("clip" if owner else "timeline", owner)
                saved = draft.summarize(draft.load(pid)[1])
                actual = {round(m["seconds"]*30): (m["scope"], m.get("clip_id")) for m in saved["markers"]}
                check(len(saved["markers"]) == len(expected) and actual == expected
                      and result["status"] == "verified" and result["markers"] == saved["markers"]
                      and dict(saved, markers=[]) == original, "Check marker ownership and all tracks")
                print("Verified", command, frame, flush=True)
            return
        if options.separate_export_preview:
            frame = (await call("player"))["frame"]
            queue = gui.export_jobs(100)
            ids = [c["clip_id"] for c in clips[::2]]
            result = await call("export_settings", clip_ids=ids)
            check(result["range"] == "separate_selections" and result["status"] == "preview"
                  and result["timeline_seconds"] == 7
                  and [(p["clip_ids"], p["timeline_seconds"]) for p in result["previews"]]
                  == [([ids[0]], 4), ([ids[1]], 3)], "Check both selected export previews")
            check(gui.export_jobs(100) == queue and (await call("player"))["frame"] == frame
                  and draft.summarize(draft.load(pid)[1]) == original, "Queue, frame or draft changed")
            print("Verified separate selected clips without submitting any jobs")
            return
        if options.zoom_only:
            frame = (await call("player"))["frame"]
            previous = (await call("zoom"))["level"]
            check(previous == int(previous), "Start from an integer zoom level")
            for level in [*range(101), int(previous)]:
                result = await call("zoom", command="set", level=level)
                check(result["level"] == level, "Incorrect timeline zoom")
                check((await call("player"))["frame"] == frame, "Zoom moved the playhead")
                check(draft.summarize(draft.load(pid)[1]) == original, "Zoom changed the project")
            print("Verified levels 0 through 100 and restored", previous)
            return
        if options.paste_speed or options.paste_curve:
            player = await call("player")
            check(not player["playing"] and player["frame"] == 0 and (await call("zoom"))["level"] == 17
                  and (await call("timeline_options"))["switches"]["magnet"],
                  "Pause at frame zero with zoom 17 and the main track magnet on")

            def snapshot():
                doc = draft.load(pid)[1]
                return {n["id"]: n for n in doc["data"]["nodes"]}

            ids = [c["clip_id"] for c in clips]
            history = [snapshot()]
            await call("select_clip", clip_id=ids[0])
            if options.paste_curve:
                result = await call("speed_curve", clip_id=ids[0], preset=options.paste_curve)
            else:
                result = await call("speed", clip_id=ids[0], rate=1.5)
            check(result["status"] == "verified", "Check the MOV rate")
            for src, dst, section, frames in [(0, 1, "speed_group", 635), (1, 2, "speed", 60)]:
                history.append(snapshot())
                params = dict(source_id=ids[src], target_id=ids[dst], sections=[section])
                preview = await call("paste_properties", **params, preview=True)
                check(preview["status"] == "preview" and snapshot() == history[-1], "Preview changed the project")
                timing = preview["retiming"]
                if options.paste_curve:
                    check(timing["preset"] == options.paste_curve and "estimated_frames" in timing,
                          "Check the curve and predicted duration")
                else:
                    check(timing["frames"] == frames, "Check the expected constant duration")
                result = await call("paste_properties", **params)
                check(result["status"] == "verified", "Check the speed paste")
                saved = draft.summarize(draft.load(pid)[1])["tracks"][0]["clips"]
                check(saved[dst]["source_out"] == clips[dst]["source_out"], "Source interval changed")
                if options.paste_curve:
                    frames = result["retiming"]["frames"]
                    low, high = timing["frame_range"]
                    start, end = saved[dst]["timeline"]
                    check(low <= frames <= high and round(30*(end-start)) == frames
                          and saved[dst]["curve_type"] == ui.PRESETS.index(options.paste_curve)
                          and saved[dst]["curve_speeds"] == timing["points"], "Check the saved curve and cuts")
                else:
                    check(saved[dst]["speed"] == 1.5
                          and saved[dst]["timeline"] == ([2.667, 23.833] if dst == 1 else [23.833, 25.833]),
                          "Unexpected saved rate or cut")
                repeat = await call("paste_properties", **params)
                check(repeat["status"] == "unchanged", "Unexpected repeat paste")
                print("Verified", section, frames, "frames", flush=True)
            for before in reversed(history):
                state = await call("player")
                check(not state["playing"], "Pause before Undo")
                await call("timeline", command="undo", expected_frame=state["frame"])
                check(snapshot() == before, "Undo did not restore the original nodes")
            print("Verified all three Undo operations", flush=True)
            return
        if options.slider:
            for idx, percent, rate in [(1, 40, 2), (1, 10, .6), (1, 100, 64), (1, 0, .1),
                                       (0, 50, 3.5), (2, 30, 1.5)]:
                check(draft.summarize(draft.load(pid)[1]) == original, "The fixture changed")
                key = clips[idx]["clip_id"]
                await call("select_clip", clip_id=key)
                current = await call("speed", clip_id=key)
                check(current["rate"] == 1 and current["slider_percent"] == 20, "Check the initial rate")
                result = await call("speed", clip_id=key, slider_percent=percent)
                saved = draft.summarize(draft.load(pid)[1])
                shot = ui.check_retime(clips, saved["tracks"][0]["clips"], idx)
                check(result["status"] == "verified" and shot["speed"] == result["rate"] == rate,
                      "Check the saved slider rate")
                player = await call("player")
                await call("timeline", command="undo", expected_frame=player["frame"])
                check(draft.summarize(draft.load(pid)[1]) == original, "Undo did not restore the fixture")
                print("Verified", idx, percent, result["slider_percent"], rate, flush=True)
            return
        if options.speed_graph:
            key = clips[0]["clip_id"]
            await call("select_clip", clip_id=key)
            curve = await call("speed_curve", clip_id=key, preset="montage")
            check(curve["status"] == "verified", "Check the MOV speed curve")
            montage = draft.summarize(draft.load(pid)[1])

            async def graph(action, **params):
                return await call("speed_graph", action=action, clip_id=key, **params)

            zoom = await graph("zoom", zoom_level=100)
            check(zoom["magnification"] == 10, "Cannot confirm graph zoom")
            for seconds in (0, 4, 1.6):
                first, last = (await graph("pan", seconds=seconds))["visible_source"]
                check(first <= seconds <= last and draft.summarize(draft.load(pid)[1]) == montage,
                      "Pan changed the project or missed the requested time")
            for action, params in [("move", {"index": 2, "rate": 7}), ("add", {"seconds": 1.55}),
                                   ("remove", {"index": 3})]:
                result = await graph(action, expected_preset="montage", **params)
                check(result["status"] == "verified" and result["preset"] == "custom", "Check the speed points")
                saved = draft.summarize(draft.load(pid)[1])
                shot = ui.check_retime(montage["tracks"][0]["clips"], saved["tracks"][0]["clips"], 0)
                check(shot["curve_speeds"] == result["points"], "The returned curve differs from the draft")
                restored = await graph("reset", expected_preset="custom")
                check(restored["preset"] == "montage" and draft.summarize(draft.load(pid)[1]) == montage,
                      "Reset did not restore the preset and timeline")
                print("Verified at 10x", action, flush=True)
            await graph("zoom", zoom_level=0)
            return
        if options.clip_menu:
            keys = [c["clip_id"] for c in clips]
            paths = [Path(c["file"]) for c in clips]

            def files():
                return [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]

            sources = files()
            for key, path in zip(keys, paths):
                result = await call("reveal_media", clip_id=key)
                check(result["status"] == "verified" and result["tile"] == path.name, "Check the source tile")
                check(draft.summarize(draft.load(pid)[1]) == original, "Reveal changed the project")
            for idx in (2, 0, 1):
                key = keys[idx]
                check(draft.summarize(draft.load(pid)[1]) == original, "The fixture changed")
                expected = clip_menu.deletion_plan(original, key, keys, True)
                result = await call("delete_clip", clip_id=key, clip_ids=keys, close_gap=True)
                check(result["status"] == "verified" and draft.summarize(draft.load(pid)[1]) == expected,
                      "Check the remaining clips")
                check(files() == sources, "The source files changed")
                player = await call("player")
                await call("timeline", command="undo", expected_frame=player["frame"])
                check(draft.summarize(draft.load(pid)[1]) == original, "Undo did not restore the fixture")
                print("Verified reveal, removal and undo", idx, flush=True)
            return
        if options.inspector:
            cases = [
                ("transform", "transform", {"action": "scale", "value": 82}),
                ("adjust", "basic", {"action": "set", "values": {"contrast": 11}}),
                ("hsl", "hsl", {"action": "set", "color": "red", "values": {"hue": 17}}),
                ("wheels", "wheels", {"action": "set", "wheel": "lift", "values": {"r": .11}}),
                ("curves", "curves", {"action": "add", "channel": "g", "x": .5, "y": .6}),
                ("beauty", "beauty", {"action": "set", "values": {"smooth": 12}}),
            ]
            for idx, clip in enumerate(clips):
                for tool, section, params in cases:
                    check(draft.summarize(draft.load(pid)[1]) == original, "The fixture changed")
                    key = clip["clip_id"]
                    await call("select_clip", clip_id=key)
                    result = await call(tool, clip_id=key, **params)
                    check(result["status"] == "verified", f"Check the {section} panel")
                    expected = deepcopy(original)
                    expected["tracks"][0]["clips"][idx][section] = result[section]
                    check(expected != original and draft.summarize(draft.load(pid)[1]) == expected,
                          f"Unexpected changes outside {section}")
                    player = await call("player")
                    await call("timeline", command="undo", expected_frame=player["frame"])
                    check(draft.summarize(draft.load(pid)[1]) == original, "Undo did not restore the fixture")
                    print("Verified", idx, section, flush=True)
            return
        for idx, rate in [(1, 2), (0, 2), (2, 1.5)]:
            check(draft.summarize(draft.load(pid)[1]) == original, "The fixture changed")
            key = clips[idx]["clip_id"]
            await call("select_clip", clip_id=key)
            result = await call("speed", clip_id=key, rate=rate)
            check(result["status"] == "verified", "Check the selected shot and timeline")
            saved = (await call("read_project"))["tracks"][0]["clips"]
            check(ui.check_retime(clips, saved, idx)["speed"] == rate, "Check the saved rate")
            await call("select_clip", clip_id=clips[(idx+1) % len(clips)]["clip_id"])
            await call("select_clip", clip_id=key)
            player = await call("player")
            await call("timeline", command="undo", expected_frame=player["frame"])
            check(draft.summarize(draft.load(pid)[1]) == original, "Undo did not restore the timeline")
            print("Verified", idx, rate, [c["timeline"] for c in saved], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--markers", action="store_true", help="Add and remove video, timeline and WAV markers")
    group.add_argument("--paste-curve", choices=ui.PRESETS[1:], help="Paste a speed curve twice and undo")
    group.add_argument("--paste-speed", action="store_true", help="Copy speed to the OSV and MP4, then undo")
    group.add_argument("--slider", action="store_true", help="Check slider positions and undo each change")
    group.add_argument("--speed-graph", action="store_true", help="Edit at 10x and leave Montage on the MOV")
    group.add_argument("--clip-menu", action="store_true", help="Reveal and remove each test shot, then undo")
    group.add_argument("--scroll", action="store_true", help="Resize, pan and fit the native timeline")
    group.add_argument("--audio-segments", action="store_true", help="Move and trim split WAV segments and undo")
    group.add_argument("--move", action="store_true", help="Move each shot and each adjacent pair and undo")
    group.add_argument("--separate-removal", action="store_true", help="Remove only the first and last shots, then undo")
    group.add_argument("--region-drag", action="store_true", help="Create three Camera View keys, drag and undo")
    group.add_argument("--dashboard", choices=("mov", "osv", "mp4"), help="Add General, move an indicator and undo")
    parser.add_argument("--indicator", choices=("timer", "altimeter", "power", "torque"),
                        help="Indicator to place with --dashboard (default: timer)")
    group.add_argument("--recovery", choices=("mov", "osv", "mp4"), help="Check a test Log profile and undo")
    group.add_argument("--canvases", action="store_true", help="Check all ratios and vertical OSV positioning")
    group.add_argument("--image", action="store_true", help="Check OSV Image controls with an optional WAV")
    group.add_argument("--inspector", action="store_true", help="Check shared clip inspector controls")
    group.add_argument("--separate-export-preview", action="store_true", help="Preview the MOV and MP4 only")
    group.add_argument("--zoom-only", action="store_true", help="Check all zoom levels without retiming")
    args = parser.parse_args()
    if args.indicator and not args.dashboard:
        parser.error("--indicator requires --dashboard")
    asyncio.run(run(args.edit_scratch_project, args))
