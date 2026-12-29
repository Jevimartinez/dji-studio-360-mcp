"""Exercise native effects and library controls on a disposable eight-second EffectBench shot."""
import argparse
import asyncio
import json
import os
import sys
from copy import deepcopy

from mcp import Client, StdioServerParameters


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


# Values and order observed in the desktop inspector, independent of the cache parser.
CASES = {
    "FT_SoftLight": ("light", {"strength": .8}),
    "FT_BacklightFocus": ("light", {"style_factor": .6}),
    "FT_BubbleZoom": ("light", {"speed": .3, "strength": 1}),
    "FT_ShootingExtract": ("retro", {"style_factor": .6, "speed": .3}),
    "FT_Film02": ("retro", {"horizon": .55, "vertical": .55}),
    "FT_OldVhs": ("retro", {"speed": .33, "horizon": .45, "vertical": .4}),
    "FT_RollingFilm": ("retro", {"speed": 5}),
    "FT_RollingShow": ("retro", {"style_factor": 1}),
    "FT_WhiteFilm": ("retro", {"style_factor": 1}),
    "FT_BlackFilm": ("retro", {"style_factor": 1}),
    "FT_FocusV2": ("basic", {"blurSize": 1}),
}


async def rows_pass(pid, call, clip):
    """Check all three Videotape controls and the intermediate Undo states."""
    from dji360 import draft, effect_controls, effects, timeline

    active = clip.get("effect", {})
    preset = "FT_OldVhs"
    check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
          and active.get("preset") == preset and active.get("enabled")
          and active.get("parameters") == CASES[preset][1], "Apply Videotape at its defaults")
    state = await call("dji_player")
    check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
    args = dict(clip_id=clip["clip_id"], effect_id=active["id"])
    initial = draft.load(pid)[1]
    keep = effects.protected_nodes(initial, clip["clip_id"], "set")

    def saved():
        doc = draft.load(pid)[1]
        check(effects.protected_nodes(doc, clip["clip_id"], "set") == keep, "Inspect unrelated project nodes")
        return effect_controls.node(doc, active)["effect_params"]

    listing = await call("dji_effect_library", category="retro", preset=preset)
    check([row["preset"] for row in listing["visible"] if row["checkmark"]] == [preset],
          "Check the mark on Videotape")
    request = dict(**args, action="set", values={"vertical": .6, "speed": .41, "horizon": .52})
    preview = await call("dji_effect", **request, preview=True)
    check(preview["status"] == "preview" and preview["edits"] == 3
          and [s["parameter"] for s in preview["steps"]] == ["speed", "horizon", "vertical"]
          and draft.load(pid)[1] == initial, "Check preview order and original draft")
    result = await call("dji_effect", **request)
    check(result["status"] == "verified" and result["edits"] == 3
          and effect_controls.sliders_match(saved(), request["values"]), "Check the three edited rows")
    repeat = await call("dji_effect", **request)
    check(repeat["status"] == "unchanged" and repeat["edits"] == 0, "Check repeated values")
    changed = draft.load(pid)[1]
    reset = dict(**args, action="reset", parameter="all")
    preview_reset = await call("dji_effect", **reset, preview=True)
    check(preview_reset["steps"] == [dict(parameter="all", method="reset", value=CASES[preset][1])]
          and draft.load(pid)[1] == changed, "Check the combined reset preview")
    result = await call("dji_effect", **reset)
    check(result["edits"] == 1 and effect_controls.sliders_match(saved(), CASES[preset][1]),
          "Check the native reset arrow")
    for count in (3, 2, 1, 0):
        current = dict(active["parameters"])
        for step in preview["steps"][:count]:
            current[step["parameter"]] = step["value"]
        await call("dji_timeline", command="undo", expected_frame=0)
        check(effect_controls.sliders_match(saved(), current), "Check the intermediate Undo state")
    check(timeline.history_nodes(draft.load(pid)[1]) == timeline.history_nodes(initial), "Check the original draft")
    print("Verified Videotape rows, repeat, reset and four Undo operations", flush=True)


async def installed_pass(call, tracks, clip, preset):
    """Check the selected effect, each row in isolation and the joint reset."""
    category, defaults = CASES[preset]
    active = clip.get("effect", {})
    check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8] and clip.get("speed") == 1
          and active.get("preset") == preset and active.get("enabled") and active.get("parameters") == defaults,
          "Apply the chosen effect at its defaults to the disposable shot")
    state = await call("dji_player")
    check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
    report = await call("dji_effect_library", category=category)
    entry, = [item for item in report["presets"] if item["preset"] == preset]
    rows = entry["installed_parameters"]
    check([(row["parameter"], row["default"]) for row in rows] == list(defaults.items()),
          "Installed settings differ from the fixture")
    args = dict(clip_id=clip["clip_id"], effect_id=active["id"])
    current = await call("dji_effect", action="status", **args)
    check(current["controls"] == [dict(row, step=.01) for row in rows], "Check inspector order and ranges")
    expected = deepcopy(tracks)
    for i, key in enumerate(defaults):
        value = 4.25 if preset == "FT_RollingFilm" else (.41, .52, .63)[i]
        result = await call("dji_effect", action="slider", parameter=key, value=value, **args)
        actual = result["effect"]["parameters"][key]
        check(abs(actual-value) < 1e-12, f"Unexpected {key} value")
        expected[0]["clips"][0]["effect"]["parameters"][key] = actual
        saved = await call("dji_read_project")
        check(result["status"] == "verified" and saved["tracks"] == expected and not saved["markers"],
              f"Check the {key} slider and other parameters")
    result = await call("dji_effect", action="reset", parameter="all" if len(defaults) > 1 else None, **args)
    saved = await call("dji_read_project")
    state = await call("dji_player")
    check(result["status"] == "verified" and saved["tracks"] == tracks and not saved["markers"]
          and state["frame"] == 0 and not state["playing"], "Check the restored effect and player")
    print("Verified", preset, list(defaults), flush=True)


async def badge_pass(pid, call, clip):
    """Check all four timeline shortcuts and the seven native speed menu rows."""
    from dji360 import draft, timeline

    def nodes():
        return timeline.history_nodes(draft.load(pid)[1])

    original = nodes()
    check(original and clip.get("view_mode") == "free view" and clip["timeline"] == [0, 16]
          and clip.get("speed") == .5 and clip.get("dashboard", {}).get("enabled")
          and clip.get("effect", {}).get("preset") == "FT_OldVhs" and clip["effect"]["enabled"],
          "Use an eight-second OSV at 0.5x with Videotape and the General dashboard")
    selected = await call("dji_select_clip")
    check(selected["clip_ids"] == [clip["clip_id"]] and selected["frame"] == 0,
          "Select the shot and pause on frame zero")
    args = dict(clip_id=clip["clip_id"], via="timeline")
    sections = ["video", "effects", "dashboard", "speed"]
    for section in sections:
        result = await call("dji_inspector", **args, section=section)
        check(result["section"] == section and result["frame"] == 0 and result["visible_badges"] == sections
              and nodes() == original, "Verify all timeline labels and unchanged draft")
    rates = [.1, .2, .5, 1, 1.5, 2, 10]
    info = await call("dji_speed", **args)
    check(info["rates"] == rates and info["rate"] == .5 and nodes() == original, "Check the menu")
    noop = await call("dji_speed", **args, rate=.5)
    check(noop["status"] == "unchanged" and nodes() == original, "The current rate should need no edit")
    for rate in rates:
        if rate == .5:
            continue
        result = await call("dji_speed", **args, rate=rate)
        check(result["status"] == "verified" and result["frame"] == 0 and result["rate"] == rate
              and abs(result["seconds"]-8/rate) < .001, "Check menu rate and duration")
        if rate == .2:
            slow = nodes()
            restored = await call("dji_speed", **args, rate=.5)
            check(restored["status"] == "verified" and nodes() == original, "Check 0.5x menu row")
            await call("dji_timeline", command="undo", expected_frame=0)
            check(nodes() == slow, "Check Undo back to 0.2x")
        await call("dji_timeline", command="undo", expected_frame=0)
        check(nodes() == original, "Check Undo of the speed change")
        print("Verified menu and Undo", rate, flush=True)


async def run(pid, film, preview=False, favorites=False, installed=None, tabs=False, badges=False, rows=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=180) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, dict(project_id=pid, **params))
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = await client.call_tool("dji_list_projects", {})
        check(not projects.is_error, "Cannot read Studio projects")
        opened = [(p["id"], p["name"]) for p in json.loads(projects.content[0].text)["projects"]
                  if p["open_in_studio"]]
        check(opened == [(pid, "EffectBench")], "Open only the scratch project named EffectBench")
        original = await call("dji_read_project")
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        if rows:
            await rows_pass(pid, call, clip)
            return
        if badges:
            await badge_pass(pid, call, clip)
            return
        if tabs:
            check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
                  and clip.get("dashboard", {}).get("linked") and clip.get("effect", {}).get("preset") == "FT_Mosaic"
                  and clip["effect"]["enabled"], "Select a Free View shot with Mosaic and the General dashboard")
            state = await call("dji_player")
            check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
            for section in ("dashboard", "video", "dashboard", "image", "effects", "adjust",
                            "dashboard", "beauty", "effects", "speed", "video"):
                result = await call("dji_inspector", section=section)
                current = await call("dji_inspector", section="status")
                saved = await call("dji_read_project")
                check(current["section"] == section and current["visible_tabs"], "Check the selected tab")
                check(result["status"] == "verified" and result["section"] == section
                      and saved["tracks"] == tracks and not saved["markers"], "Unexpected inspector or edit")
                print("Verified", section, flush=True)
            result = await call("dji_effect", action="status", clip_id=clip["clip_id"], effect_id=clip["effect"]["id"])
            check(result["name"] == "Mosaic" and result["sliders"] == 1, "Verify Mosaic after scrolling back")
            state = await call("dji_player")
            check(not state["playing"] and state["frame"] == 0 and (await call("dji_read_project"))["tracks"] == tracks,
                  "Verify the original shot and playhead")
            return
        if installed:
            await installed_pass(call, tracks, clip, installed)
            return
        if favorites:
            state = await call("dji_player")
            check(not state["playing"], "Pause the timeline")
            for category in ("favorites", "favorites", "basic", "favorites", "split"):
                result = await client.call_tool("dji_effect_library", dict(project_id=pid, category=category))
                check(not result.is_error and len(result.content) == 2 and result.content[1].type == "image",
                      "Expected a library panel image")
                info = json.loads(result.content[0].text)
                check(info["category"] == category, "Unexpected category")
                if category == "favorites":
                    check(info["status"] == "verified" and info["timeline_frame"] == state["frame"],
                          "Check the selected Favorites tab")
                else:
                    check(info["visible"] and info["presets"], "Expected an expanded effects category")
                player = await call("dji_player")
                saved = await call("dji_read_project")
                check(player["frame"] == state["frame"] and not player["playing"]
                      and saved["tracks"] == tracks and not saved["markers"], "Check the unchanged timeline")
                print("Verified", category, info.get("empty", len(info.get("visible", []))), flush=True)
            return
        if preview:
            state = await call("dji_player")
            check(not state["playing"] and state["end_frame"] == 240, "Pause on an eight-second timeline")
            for frame, category, preset in [(61, "basic", "FT_Snow1"), (120, "split", "FT_SplitScreenLeftRight"),
                                            (0, "retro", "FT_BlackWhiteFilm")]:
                await call("dji_player", command="seek", frame=frame)
                result = await client.call_tool("dji_effect_library", dict(project_id=pid, category=category,
                                                                          preset=preset, preview=True))
                check(not result.is_error and len(result.content) == 2 and result.content[1].type == "image",
                      "Check the installed effect and sample capture")
                info = json.loads(result.content[0].text)
                player = await call("dji_player")
                saved = await call("dji_read_project")
                check(info["status"] == "verified" and info["preset"] == preset and info["sample_frame"] > 0
                      and info["timeline_frame"] == frame == player["frame"] and not player["playing"]
                      and saved["tracks"] == tracks and not saved["markers"], "Check the restored timeline")
                print("Verified sample", preset, frame, flush=True)
            await call("dji_player", command="seek", frame=state["frame"])
            return
        preset = "FT_BlackWhiteFilm" if film else "FT_Mosaic"
        defaults = {"strength": 1, "speed": .3} if film else {"blur": 0}
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and clip.get("speed") == 1 and clip.get("effect", {}).get("preset") == preset
              and clip["effect"]["enabled"] and clip["effect"]["parameters"] == defaults,
              "Apply the test effect at its defaults on an eight-second Free View shot")
        state = await call("dji_player")
        check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
        target = dict(clip_id=clip["clip_id"], effect_id=clip["effect"]["id"])
        if film:
            cases = [("status", None, None, defaults), ("slider", "strength", .5, dict(defaults, strength=.5)),
                     ("set", "speed", .6, {"strength": .5, "speed": .6}),
                     ("decrease", "speed", None, {"strength": .5, "speed": .59}),
                     ("increase", "strength", None, {"strength": .51, "speed": .59}),
                     ("reset", "all", None, defaults)]
        else:
            cases = [(action, None, value, {"blur": want}) for action, value, want in
                     [("status", None, 0), ("set", .37, .37), ("increase", None, .38),
                      ("decrease", None, .37), ("set", .6, .6), ("slider", .06, .06),
                      ("set", .94, .94), ("slider", 1, 1), ("reset", None, 0)]]
        for action, parameter, value, want in cases:
            result = await call("dji_effect", action=action, parameter=parameter, value=value, **target)
            check(result["status"] == "verified"
                  and [c["parameter"] for c in result["controls"]] == list(defaults),
                  "Check the selected effect controls")
            expected = deepcopy(tracks)
            expected[0]["clips"][0]["effect"]["parameters"] = want
            saved = await call("dji_read_project")
            check(saved["tracks"] == expected and not saved["markers"], "Check the saved effect and timeline")
            print("Verified", action, want, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--film", action="store_true", help="Test B&W Film instead of Mosaic")
    mode.add_argument("--preview", action="store_true", help="Preview three installed effects without applying them")
    mode.add_argument("--favorites", action="store_true", help="Inspect Favorites and reopen two categories")
    mode.add_argument("--rows", action="store_true", help="Adjust Videotape rows, reset and check Undo")
    mode.add_argument("--badges", action="store_true", help="Exercise inspector labels and the native speed menu")
    mode.add_argument("--tabs", action="store_true", help="Navigate an OSV with Mosaic and General applied")
    mode.add_argument("--installed", choices=CASES, help="Check all rows of an applied effect at its defaults")
    args = parser.parse_args()
    asyncio.run(run(args.edit_scratch_project, args.film, args.preview, args.favorites, args.installed, args.tabs,
                    args.badges, args.rows))
