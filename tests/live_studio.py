"""Manual smoke test. Edits the open disposable EditBench project through stdio."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def color_pass(call, pid, clips):
    """Run on a disposable two-shot fixture with default color settings."""
    from dji360 import draft

    ids = [clip["clip_id"] for clip in clips]
    params = {"project_id": pid, "clip_id": ids[0]}
    for clip in clips:
        check(clip["hsl"] == draft.hsl_values({}) and clip["basic"] == draft.basic_values({})
              and clip["wheels"] == draft.wheel_values({}) and clip["curves"]["enabled"]
              and clip["log_wheels"] == draft.wheel_values({}, draft.LOG_WHEELS)
              and all(clip["curves"][ch] == [[0, 0], [1, 1]] for ch in "yrgb"),
              "Start with default color controls")
    await call("dji_select_clip", **params)
    await call("dji_adjust", **params, action="set", values={"exposure": 11})
    await call("dji_hsl", **params, action="set", color="green", values={"hue": -9})
    await call("dji_wheels", **params, action="primary")
    await call("dji_wheels", **params, action="set", wheel="gamma", values={"g": .07})
    await call("dji_wheels", **params, action="log")
    await call("dji_wheels", **params, mode="log", action="set", wheel="midtone", values={"b": -.12})
    current = await call("dji_wheels", **params, action="status")
    check(current["mode"] == "log" and current["log_wheels"]["midtone"]["b"] == -.12
          and current["wheels"]["gamma"]["g"] == .07, "Check both sets of grading controls")
    await call("dji_wheels", **params, action="primary")
    await call("dji_curves", **params, action="add", channel="g", x=.48, y=.67)

    async def apply(section, status="verified"):
        result = await call("dji_apply_color", **params, clip_ids=ids, section=section)
        check(result["status"] == status, "Unexpected Apply to all result")

    await apply("curves")
    await apply("curves", "unchanged")
    await apply("hsl")
    preview = await call("dji_apply_color", **params, clip_ids=ids, section="wheels", preview=True)
    check(preview["different_clip_ids"] == ids[1:] and preview["source_log_wheels"] == current["log_wheels"],
          "Check the grading preview and destination")
    await apply("wheels")
    result = await call("dji_read_project", project_id=pid)
    a, b = next(t["clips"] for t in result["tracks"] if t["clips"])
    check(a["basic"]["exposure"] == 11 and b["basic"]["exposure"] == 0, "Exposure changed")
    check(a["hsl"] == b["hsl"] and b["hsl"]["colors"]["green"]["hue"] == -9, "Missing HSL")
    check(a["curves"] == b["curves"] and len(b["curves"]["g"]) == 3, "Missing green curve")
    check(a["wheels"] == b["wheels"] and b["wheels"]["gamma"]["g"] == .07, "Missing Gamma adjustment")
    check(a["log_wheels"] == b["log_wheels"] == current["log_wheels"], "Missing Log adjustment")
    for section in ("wheels", "hsl", "curves"):
        await call("dji_"+section, **params, action="reset_all")
        await apply(section)
    await call("dji_adjust", **params, action="reset")


async def paste_pass(call, pid, clips):
    """Use cached A01 and General on two disposable OSVs, then verify every Undo."""
    from dji360 import draft, properties

    a, b = clips
    for shot in clips:
        check(shot["type"] == "PanoramaVideo" and not shot.get("filter") and not shot.get("dashboard")
              and shot["basic"] == draft.basic_values({}) and shot["hsl"] == draft.hsl_values({})
              and shot["wheels"] == draft.wheel_values({})
              and shot["log_wheels"] == draft.wheel_values({}, draft.LOG_WHEELS)
              and shot["beauty"] == draft.beauty_values({}) and shot["curves"]["enabled"]
              and shot["curves"]["g"] == [[0, 0], [1, 1]], "Use default color settings without dashboards")

    def snapshot():
        check(draft.open_project_ids() == [pid], "Check the active editor")
        doc = draft.load(pid)[1]
        doc.pop("signature", None)
        doc["data"]["nodes"].sort(key=lambda row: row["id"])
        return doc

    source = dict(project_id=pid, clip_id=a["clip_id"])
    params = dict(project_id=pid, source_id=a["clip_id"], target_id=b["clip_id"], sections=["all"])
    history = [snapshot()]
    start = await call("dji_player", project_id=pid)
    check(not start["playing"], "Pause the editor")
    await call("dji_player", project_id=pid, command="seek", frame=45)
    await call("dji_select_clip", **source)
    initial = await call("dji_wheels", **source, action="status")

    async def edit(tool, **kw):
        check(snapshot() == history[-1], "Unexpected change before edit")
        result = await call(tool, **source, **kw)
        current = snapshot()
        check(result["status"] == "verified" and current != history[-1], "Check the saved edit")
        history.append(current)

    await edit("dji_curves", action="add", channel="g", x=.5, y=.6)
    await edit("dji_apply_filter", category="aerial", preset="A01")
    await edit("dji_adjust", action="set", values={"contrast": 11})
    await edit("dji_hsl", action="set", color="red", values={"hue": 17})
    await edit("dji_beauty", action="set", values={"smooth": 12})
    for mode, value in (("primary", .19), ("log", -.09)):
        await call("dji_wheels", **source, action=mode)
        await edit("dji_wheels", mode=mode, action="set", wheel="offset", values={"b": value})
    await edit("dji_dashboard", action="add")
    preview = await call("dji_paste_properties", **params, preview=True)
    check(preview["status"] == "preview" and snapshot() == history[-1]
          and {"wheels", "log_wheels", "hsl", "filter", "basic", "beauty", "dashboard"} <= preview["changes"].keys(),
          "Missing preview changes")
    result = await call("dji_paste_properties", **params)
    saved = snapshot()
    left, right = draft.summarize(saved)["tracks"][0]["clips"]
    check(result["status"] == "verified" and properties.channels_preserved(history[-1], saved)
          and all(left[key] == right[key] for key in ("basic", "wheels", "log_wheels", "hsl", "beauty"))
          and right["filter"] == dict(left["filter"], id=result["filter_id"])
          and right["filter"]["id"] != left["filter"]["id"]
          and right["dashboard"]["metrics"] == left["dashboard"]["metrics"]
          and right["curves"] == b["curves"] != left["curves"], "Inspect the paste before Undo")
    history.append(saved)
    check((await call("dji_paste_properties", **params))["status"] == "unchanged", "Unexpected repeat")
    while len(history) > 1:
        check(snapshot() == history[-1], "Unexpected change before Undo")
        result = await call("dji_timeline", project_id=pid, command="undo", expected_frame=45)
        history.pop()
        check(result["status"] == "verified" and snapshot() == history[-1], "Inspect the restored draft")
    await call("dji_select_clip", **source)
    await call("dji_wheels", **source, action=initial["mode"])
    await call("dji_player", project_id=pid, command="seek", frame=start["frame"])
    check(snapshot() == history[0], "Inspect the original project")


async def transition_pass(call, pid, clips):
    """Use one cached preset on the disposable two-shot fixture."""
    a, b = clips
    check(not any(c.get("transition_out") for c in clips), "Start without transitions")
    args = {"project_id": pid, "left_clip_id": a["clip_id"], "right_clip_id": b["clip_id"]}
    favorites = await call("dji_transition", project_id=pid, action="favorites")
    check(favorites["category"] == "favorites", "Cannot open Favorites")
    library = await call("dji_transition", project_id=pid)
    items = library["presets"]
    check(library["timeline_frame"] == favorites["timeline_frame"], "Library moved the playhead")
    check(items["zoom_in_01"]["ready"], "Download Zoom In 01 in Studio before this test")
    cached = await call("dji_transition", project_id=pid, action="download", preset="zoom_in_01", download=True)
    check(cached["status"] == "unchanged" and cached["timeline_frame"] == library["timeline_frame"],
          "Unexpected download or playhead change")
    await call("dji_player", project_id=pid, command="seek", frame=90)
    preview = await call("dji_transition", **args, action="preview", preset="zoom_in_01")
    check(preview["timeline_frame"] == 90, "Preview left the timeline at the wrong frame")
    check((await call("dji_read_project", project_id=pid))["tracks"][0]["clips"] == clips,
          "Preview changed the project")
    effect = (await call("dji_transition", **args, action="add", preset="zoom_in_01"))["transition_out"]
    check(effect["resource"] == "TR_ShotZoomInN" and effect["linked"], "Unexpected effect")
    args["transition_id"] = effect["id"]
    await call("dji_transition", **args, action="select")
    changed = await call("dji_transition", **args, action="duration", seconds=.6)
    check(changed["transition_out"] == dict(effect, seconds=.6), "Duration did not persist")
    for action, expected in (("increase", .7), ("decrease", .6), ("slider", .8)):
        params = {"seconds": expected} if action == "slider" else {}
        changed = await call("dji_transition", **args, action=action, **params)
        check(changed["transition_out"] == dict(effect, seconds=expected), f"Incorrect {action} duration")
    reset = await call("dji_transition", **args, action="reset")
    check(reset["transition_out"] == effect, "Unexpected reset result")
    removed = await call("dji_transition", **args, action="remove")
    check(removed["transition_out"] is None, "Transition still present")
    await call("dji_panel", project_id=pid, panel="media")
    await call("dji_player", project_id=pid, command="start")
    await call("dji_select_clip", project_id=pid, clip_id=a["clip_id"])


async def title_pass(call, pid, clips):
    """Check that the only text overlay can be removed without touching the video."""
    item = (await call("dji_title", project_id=pid, action="add", clip_id=clips[1]["clip_id"],
                       text="Aéreo 360°"))["title"]
    check(item["timeline"] == [3, 6], "Unexpected title interval")
    args = {"project_id": pid, "clip_id": item["clip_id"]}
    text = "Vista aérea\n360°"
    edited = await call("dji_title", **args, action="edit", text=text)
    check(edited["title"]["text"] == text, "Unexpected title content")
    await call("dji_title", **args, action="preset", preset="yellow_black")
    await call("dji_title_format", **args, setting="bold", enabled=True)
    await call("dji_title_format", **args, setting="font_size", value=72)
    result = await call("dji_title_format", **args, setting="right")
    style = result["title"]["text_style"]
    check(style["font_size"] == 72 and style["bold"] and style["align"] == 2, "Unexpected text style")
    removed = await call("dji_title", **args, action="remove")
    check(removed["title"] is None, "Title still present")
    await call("dji_panel", project_id=pid, panel="media")
    await call("dji_player", project_id=pid, command="start")
    await call("dji_select_clip", project_id=pid, clip_id=clips[0]["clip_id"])


async def run(pid, color=False, transitions=False, titles=False, paste=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=120) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            if tool == "dji_transition" and params.get("action") == "preview":
                check(len(result.content) == 2 and result.content[1].type == "image", "Missing sample image")
            print(tool, params.get("command", params.get("setting", "")), flush=True)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        check(opened == [(pid, "EditBench")], "Open only the scratch project named EditBench")
        project = await call("dji_read_project", project_id=pid)
        tracks = [t["clips"] for t in project["tracks"] if t["clips"]]
        check(project["fps"] == [30, 1] and not project["markers"] and len(tracks) == 1,
              "Need one track at 30 fps without markers")
        clips = tracks[0]
        check([c["timeline"] for c in clips] == [[0, 3], [3, 9]], "Expected 3s and 6s shots")
        check(all(c.get("view_mode") == "free view" and c.get("speed") == 1
                  and [k["t"] for k in c["keyframes"]] == [0] for c in clips), "Invalid fixture")
        for idx, clip in enumerate(clips):
            groups = clip.get("keyframe_groups", [])
            check(not groups or ((transitions or paste) and idx == 1 and len(groups) == 1
                                 and groups[0].get("movement", {}).get("preset") == "Camera_360_05"),
                  "Only transition and paste fixtures can include Push In on the second shot")

        if color or transitions or titles or paste:
            smoke = paste_pass if paste else color_pass if color else transition_pass if transitions else title_pass
            await smoke(call, pid, clips)
            final = await call("dji_read_project", project_id=pid)
            check(final["tracks"] == project["tracks"] and not final["markers"], "Inspect the final draft")
            print(f"Studio {smoke.__name__} smoke test passed")
            return

        async def move(cmd, expected, **kwargs):
            result = await call("dji_player", project_id=pid, command=cmd, **kwargs)
            check(not result["playing"] and result["frame"] == expected, "Unexpected frame")

        async def edit(cmd, frame, ranges):
            result = await call("dji_timeline", project_id=pid, command=cmd, expected_frame=frame)
            check(result["tracks"] == [ranges], "Unexpected clip ranges")
            return result

        await move("start", 0)
        await move("next_cut", 90)
        await move("end", 270)
        await move("step", 269, frame=-1)
        await move("previous_cut", 90)
        await move("seek", 30, seconds=1)
        for clip in reversed(clips):
            await call("dji_select_clip", project_id=pid, clip_id=clip["clip_id"])

        original = [[0, 90], [90, 270]]
        split = [[0, 30], [30, 90], [90, 270]]
        await edit("add_keyframe", 30, original)
        await edit("remove_keyframe", 30, original)
        marker = (await edit("add_marker", 30, original))["markers"][0]
        check(marker["scope"] == "clip" and marker["seconds"] == 1, "Unexpected marker")
        check(not (await edit("remove_marker", 30, original))["markers"], "Marker still present")
        await edit("split", 30, split)
        await edit("undo", 30, original)
        await edit("redo", 30, split)
        await edit("undo", 30, original)
        await edit("trim_right", 30, [[0, 30], [30, 210]])
        await edit("undo", 30, original)
        await edit("trim_left", 30, [[0, 60], [60, 240]])
        await edit("undo", 0, original)
        final = await call("dji_read_project", project_id=pid)
        check(final["tracks"] == project["tracks"] and not final["markers"], "Inspect the final draft")
        print("Studio timeline smoke test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--titles", action="store_true", help="Run the native title test")
    group.add_argument("--transitions", action="store_true", help="Run the cached Zoom In 01 test")
    group.add_argument("--color", action="store_true", help="Run color tests instead of timeline edits")
    group.add_argument("--paste", action="store_true", help="Verify Select All using cached A01 and General")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.color, args.transitions, args.titles, args.paste))
