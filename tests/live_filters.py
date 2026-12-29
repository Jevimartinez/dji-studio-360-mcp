"""Check native filters on one disposable eight-second EffectBench shot, undoing each edit."""
import argparse
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from dji360.filter_library import CATEGORIES, ROWS, match


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


async def run(pid, category, presets, download, preview=False, scan=False, download_only=False):
    env = {"DJI360_OCR": os.getenv("DJI360_OCR", "es-ES")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "dji360.server"], env=env)
    async with Client(server, read_timeout_seconds=240) as client:
        async def call(tool, **params):
            result = await client.call_tool(tool, params)
            check(not result.is_error, result.content[0].text)
            return json.loads(result.content[0].text)

        projects = (await call("dji_list_projects"))["projects"]
        opened = [(p["id"], p["name"]) for p in projects if p["open_in_studio"]]
        check(opened == [(pid, "EffectBench")], "Open only the scratch project named EffectBench")
        original = await call("dji_read_project", project_id=pid)
        tracks = original["tracks"]
        check(original["fps"] == [30, 1] and not original["markers"] and len(tracks) == 1
              and len(tracks[0]["clips"]) == 1, "Use a single OSV at 30 fps")
        clip = tracks[0]["clips"][0]
        check(clip.get("view_mode") == "free view" and clip["timeline"] == [0, 8]
              and not clip.get("filter") and not clip.get("keyframes") and not clip.get("keyframe_groups")
              and clip.get("speed") == 1, "Use an eight-second Free View shot without filters or keys")
        state = await call("dji_player", project_id=pid)
        check(not state["playing"] and state["frame"] == 0, "Pause on frame zero")
        if scan:
            # Start on Aerial. Studio can retain its scroll offset across sidebar clicks.
            await call("dji_filter_library", project_id=pid, category="aerial", preset="A01")
            for name in CATEGORIES[:-1]:
                expected = set(ROWS[name])-{"-"}
                found = {}
                for target in (None, ROWS[name][-1], ROWS[name][0]):
                    page = await call("dji_filter_library", project_id=pid, category=name, preset=target)
                    found.update({item["preset"]: item["badge"] for item in page["visible"]})
                    if set(found) == expected:
                        break
                print(name, len(found), "missing", sorted(expected-set(found)), flush=True)
                check(set(found) == expected, "Review the missing filter captions")
            player = await call("dji_player", project_id=pid)
            saved = await call("dji_read_project", project_id=pid)
            check(player["frame"] == 0 and not player["playing"] and saved["tracks"] == tracks
                  and not saved["markers"], "Check the unchanged timeline")
            return
        check(all(code in ROWS[category] and code != "-" for code in presets), "Check the selected presets")
        for code in presets:
            params = dict(project_id=pid, category=category, preset=code)
            listing = await call("dji_filter_library", **params)
            check(code in [i["preset"] for i in listing["visible"]], "Missing caption")
            if download_only:
                item, = [i for i in listing["visible"] if i["preset"] == code]
                want = "verified" if item["badge"] == "download" else "unchanged"
                for expected in (want, "unchanged"):
                    info = await call("dji_filter_library", **params, download=True)
                    player = await call("dji_player", project_id=pid)
                    saved = await call("dji_read_project", project_id=pid)
                    check(info["status"] == expected and info["preset"] == code
                          and ("resource" in info) == (expected == "verified")
                          and info["timeline_frame"] == player["frame"] == 0 and not player["playing"]
                          and saved["tracks"] == tracks and not saved["markers"], "Check the download and timeline")
                    print("Download", category, code, info["status"], flush=True)
                continue
            if preview:
                result = await client.call_tool("dji_filter_library", dict(params, preview=True))
                check(not result.is_error and len(result.content) == 2 and result.content[1].type == "image",
                      "Check the installed filter and preview image")
                info = json.loads(result.content[0].text)
                player = await call("dji_player", project_id=pid)
                saved = await call("dji_read_project", project_id=pid)
                check(info["status"] == "verified" and info["preset"] == code and info["restored"]
                      and info["timeline_frame"] == player["frame"] == 0 and not player["playing"]
                      and saved["tracks"] == tracks and not saved["markers"], "Check the restored filter preview")
                print("Verified preview", category, code, flush=True)
                continue
            result = await call("dji_apply_filter", **params, clip_id=clip["clip_id"], download=download)
            check(result["status"] == "verified" and match(code, result["name_ocr"])
                  and result["library_preset"] == {"category": category, "preset": code}, "Check the inspector")
            repeat = await call("dji_apply_filter", **params, clip_id=clip["clip_id"], filter_id=result["filter"]["id"])
            check(repeat["status"] == "unchanged" and repeat["filter"] == result["filter"],
                  "Check that requesting the same filter preserves its ID and strength")
            library = await call("dji_filter_library", **params)
            check([item["preset"] for item in library["visible"] if item["checkmark"]] == [code],
                  "Check the mark on the applied filter tile")
            saved = await call("dji_read_project", project_id=pid)
            check(saved["tracks"][0]["clips"][0]["filter"] == result["filter"], "Check the saved filter")
            await call("dji_timeline", project_id=pid, command="undo", expected_frame=0)
            final = await call("dji_read_project", project_id=pid)
            check(final["tracks"] == tracks and not final["markers"], "Check the restored track")
            print("Verified", category, code, result["filter"]["resource"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-scratch-project", required=True, type=int)
    parser.add_argument("--category", choices=CATEGORIES[:-1], default="aerial")
    parser.add_argument("--preset", action="append")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scan", action="store_true", help="Check all filter captions without applying presets")
    mode.add_argument("--preview", action="store_true", help="Preview installed filters without applying them")
    mode.add_argument("--download-only", action="store_true", help="Download and check again without applying")
    mode.add_argument("--download", action="store_true", help="Allow Studio to download the chosen presets")
    args = parser.parse_args()
    if bool(args.preset) == args.scan:
        parser.error("Choose either --scan or at least one --preset")
    asyncio.run(run(args.edit_scratch_project, args.category, args.preset, args.download,
                    args.preview, args.scan, args.download_only))
