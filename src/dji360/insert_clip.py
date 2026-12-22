"""Insert a verified local video from Studio's media grid onto an empty timeline."""
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import draft, gui, media, project_settings, studio_ui as ui


def asset(pid, source):
    db = draft.project_dir(pid)/"proj.db"
    if not db.is_file():
        raise gui.StudioError("Studio's media index is unavailable")
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=2)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        rows = conn.execute("SELECT path, size, duration FROM mediaAssetInfo_v3")
        matches = [(p, size, ticks) for p, size, ticks in rows if isinstance(p, str)
                   and Path(p).name.casefold() == source.name.casefold()]
    if (len(matches) != 1 or media.norm(matches[0][0]).casefold() != media.norm(source).casefold()
            or matches[0][1] != source.stat().st_size or type(matches[0][2]) is not int or matches[0][2] <= 0):
        raise gui.StudioError("Import the exact source once. Check duplicate filenames and file size")
    return matches[0][2]/30000


def drop_target(st, name):
    items = [i for i, _ in ui.controls(st)]
    tiles = [i["box"] for i in items if i["role"] == "Button" and i["enabled"]
             and i.get("id", "").startswith("delegateItem") and i.get("name", "").casefold() == name.casefold()]
    if len(tiles) != 1 or not any(i.get("panel") == "media" and i.get("selected") for i in items):
        raise gui.StudioError("Show the unique source in the Studio media grid")
    x, y, r, b = tiles[0]
    image = st.shot()
    if (r-x, b-y) != (140, 102) or not (120 <= x and r < 435 and 125 <= y < b < image.height-420):
        raise gui.StudioError("Use the standard media grid at 100% scaling")
    area = (85, image.height-405, 645, image.height-30)
    labels = [box for word, box in st.ocr(area, 2, image=image) if gui.matches("empty timeline", word)]
    if len(labels) != 1:
        raise gui.StudioError("Cannot verify the empty timeline drop target")
    return (x+70, y+36), ui.center(labels[0])


def first_clip(before, after, source, duration):
    if (after["ratio"] != before["ratio"] or after["markers"] or len(after["tracks"]) != 1
            or after["tracks"][0]["type"] != 1 or len(after["tracks"][0]["clips"]) != 1):
        return None
    clip = after["tracks"][0]["clips"][0]
    kind = "PanoramaVideo" if source.suffix.lower() == ".osv" else "VideoClip"
    num, den = after["fps"]
    if (clip["type"] != kind or not clip.get("clip_id") or not clip.get("file")
            or media.norm(clip["file"]).casefold() != media.norm(source).casefold()
            or clip["timeline"][0] != 0 or clip["source_in"] != 0 or num <= 0 or den <= 0
            or abs(clip["source_out"]-duration) > .002 or abs(clip["timeline"][1]-duration) > den/num+.001):
        return None
    return clip


def insert(st, pid, file):
    source = Path(media.source(file, (".osv", ".mp4", ".mov")))
    state = ui.editor(st, pid)
    before = draft.summarize(draft.load(pid)[1])
    if (st.s != .4 or before["markers"] or len(before["tracks"]) > 1
            or any(t["clips"] or t["type"] != 1 for t in before["tracks"])):
        raise gui.StudioError("Use an empty video timeline at 100% Windows scaling")
    ratio = ":".join(map(str, before["ratio"]))
    if ratio not in project_settings.display.RATIOS:
        raise gui.StudioError("Choose a supported project aspect ratio")
    duration = asset(pid, source)
    ui.panel(st, pid, "media")
    start, dest = drop_target(st, source.name)
    backup = str(draft.backup(pid))
    if (drop_target(st, source.name) != (start, dest) or asset(pid, source) != duration
            or draft.summarize(draft.load(pid)[1]) != before or ui.editor(st, pid) != state):
        raise gui.StudioError(ui.STALE)
    ui._drag(st, st.hwnd, start, dest)
    deadline = time.monotonic()+20
    while time.monotonic() < deadline:
        time.sleep(.6)
        saved = draft.summarize(draft.load(pid)[1])
        if saved == before:
            continue
        # On a reopened empty draft Studio can adopt the incoming video's aspect ratio.
        if not first_clip(dict(before, ratio=saved["ratio"]), saved, source, duration):
            break
        time.sleep(1.2)
        live = ui.identity(st)
        if live[:2] != state[:2] or live[3:5] != state[3:5]:
            break
        if draft.summarize(draft.load(pid)[1]) != saved:
            continue
        restore = saved["ratio"] != before["ratio"]
        if restore:
            if live != state:
                raise gui.StudioError(f"Clip inserted. Check the overlay and restore {ratio}. Backup: {backup}")
            try:
                project_settings.change(st, pid, ratio=ratio)
            except Exception as exc:
                raise gui.StudioError(f"Clip inserted. Check project ratio {ratio}. Backup: {backup}. {exc}") from exc
            live = ui.editor(st, pid)
            if draft.summarize(draft.load(pid)[1]) != dict(saved, ratio=before["ratio"]):
                break
            saved = dict(saved, ratio=before["ratio"])
        clip = first_clip(before, saved, source, duration)
        if clip:
            return {"status": "verified", "project_id": pid, "clip_id": clip["clip_id"],
                    "timeline": clip["timeline"], "view_mode": clip.get("view_mode"), "fps": saved["fps"],
                    "ratio": ratio, "ratio_restored": restore,
                    "overlay_visible": bool(live[2] or live[-1]), "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed insertion. Check the timeline before retrying. Backup: {backup}")
