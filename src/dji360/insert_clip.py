"""Insert a verified local video from Studio's media grid at a native video cut."""
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import display, draft, gui, media, project_settings, studio_ui as ui, timeline
from .playback import Player, return_to_timeline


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


def drop_target(st, name, destination=None):
    items = [i for i, _ in ui.controls(st)]
    tiles = [i["box"] for i in items if i["role"] == "Button" and i["enabled"]
             and i.get("id", "").startswith("delegateItem") and i.get("name", "").casefold() == name.casefold()]
    if len(tiles) != 1 or not any(i.get("panel") == "media" and i.get("selected") for i in items):
        raise gui.StudioError("Show the unique source in the Studio media grid")
    x, y, r, b = tiles[0]
    image = st.shot()
    if (r-x, b-y) != (140, 102) or not (120 <= x and r < 435 and 125 <= y < b < image.height-420):
        raise gui.StudioError("Use the standard media grid at 100% scaling")
    if destination:
        return (x+70, y+36), destination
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


def insertion_index(before, ids, index):
    clips = before["tracks"][0]["clips"] if before["tracks"] else []
    if not clips:
        if index is not None or ids:
            raise ValueError("Omit index and expected_clip_ids on an empty track")
        return None
    if (type(index) is not int or not 0 <= index <= len(clips)
            or ids != [c["clip_id"] for c in clips] or len(set(ids)) != len(clips)):
        raise ValueError("Confirm the ordered expected_clip_ids and a zero-based insertion index")
    end = 0
    for clip in clips:
        if (clip["type"] not in ("VideoClip", "PanoramaVideo") or clip.get("transition_out")
                or clip["timeline"][0] != end or clip["timeline"][1] <= end):
            raise ValueError("Use contiguous video clips without transitions, starting at zero")
        end = clip["timeline"][1]
    return index


def clipped_end(image, x, top):
    """Qt may expose the full filename width beyond Studio's actual clip edge."""
    if not (x >= 12 and x+42 <= image.width and 0 <= top < image.height-68):
        return False
    # Require the blue shot band directly before the handle and blank track
    # across the entire drop area beyond it, including the thumbnail row.
    band = image.crop((x-11, top+61, x-4, top+65)).convert("RGB")
    if not all(b > g+25 and g > r+15 for r, g, b in band.get_flattened_data()):
        return False
    blank = image.crop((x+6, top, x+42, top+66)).convert("RGB")
    return all(20 <= low <= high <= 40 and high-low <= 3 for low, high in blank.getextrema())


def boundary(st, player, clips, idx):
    player.check()
    end = idx == len(clips)
    position = clips[-1]["timeline"][1] if end else clips[idx]["timeline"][0]
    if player.running() or player.frame() != round(position*player.fps):
        raise gui.StudioError("Pause at the requested insertion boundary")
    if not timeline.switches(st, 1)[1]["magnet"]:
        raise gui.StudioError("Enable the main track magnet before inserting")
    controls = ui.controls(st)
    indicators = [i["box"] for i, c in controls if c.ClassName.startswith("FrameIndicator_")
                  and i["role"] == "Button" and i["enabled"]]
    if len(indicators) != 1:
        raise gui.StudioError("Cannot verify the timeline playhead")
    x = ui.center(indicators[0])[0]
    top = indicators[0][1]
    headers = sorted(i["box"] for i, c in controls if c.ClassName.startswith("IconTextButton_")
                     and i["role"] == "Button" and not i["enabled"] and i["box"][1] > top)
    image = st.shot()
    if (len(headers) != len(clips) or any(abs(b[1]-headers[0][1]) > 2 for b in headers)
            or not 82 <= x < image.width-70):
        raise gui.StudioError("Fit all video clip headers in the visible timeline")
    y = headers[0][1]+32
    if end:
        if x < headers[-1][2]-2 and not clipped_end(image, x, headers[-1][1]):
            raise gui.StudioError("Cannot locate the end of the last clip")
        return x+25, y
    if not 10 <= headers[idx][0]-x < 165:
        raise gui.StudioError("Cannot verify the destination clip header")
    return max(88, x), y


def inserted(before, after, source, duration, idx):
    if idx is None:
        return first_clip(before, after, source, duration)
    if len(after["tracks"]) != 1 or after["fps"] != before["fps"]:
        return None
    original = before["tracks"][0]["clips"]
    saved = after["tracks"][0]["clips"]
    if len(saved) != len(original)+1:
        return None
    item = saved[idx]
    start = original[idx-1]["timeline"][1] if idx else 0
    if item["timeline"][0] != start or item["clip_id"] in {c["clip_id"] for c in original}:
        return None
    length = item["timeline"][1]-start
    relative = dict(item, timeline=[0, length])
    track = after["tracks"][0]
    if length <= 0 or not first_clip(before, dict(after, tracks=[dict(track, clips=[relative])]), source, duration):
        return None
    num, den = before["fps"]
    shift = round(length*num/den)
    restored = list(saved)
    restored.pop(idx)
    for i in range(idx, len(restored)):
        a, b = restored[i]["timeline"], original[i]["timeline"]
        if any(round(x*num/den)-round(y*num/den) != shift for x, y in zip(a, b)):
            return None
        restored[i] = dict(restored[i], timeline=b)
    return item if dict(after, tracks=[dict(track, clips=restored)]) == before else None


def insert(st, pid, file, expected_clip_ids=None, index=None):
    source = Path(media.source(file, (".osv", ".mp4", ".mov")))
    state = ui.editor(st, pid)
    before = draft.summarize(draft.load(pid)[1])
    if (st.s != .4 or before["markers"] or len(before["tracks"]) > 1
            or any(t["type"] != 1 for t in before["tracks"])):
        raise gui.StudioError("Use one video track without markers at 100% Windows scaling")
    idx = insertion_index(before, expected_clip_ids, index)
    ratio = ":".join(map(str, before["ratio"]))
    if ratio not in display.RATIOS:
        raise gui.StudioError("Choose a supported project aspect ratio")
    duration = asset(pid, source)
    ui.panel(st, pid, "media")
    if idx is not None:
        return_to_timeline(st, pid)
        player = Player(st, pid)
        clips = before["tracks"][0]["clips"]
        if player.running():
            raise gui.StudioError("Pause before inserting a clip")
        at = clips[idx]["timeline"][0] if idx < len(clips) else clips[-1]["timeline"][1]
        player.move(round(at*player.fps))
        time.sleep(.5)

    def locate():
        target = boundary(st, player, clips, idx) if idx is not None else None
        return drop_target(st, source.name, target)

    start, dest = locate()
    backup = str(draft.backup(pid))
    if (locate() != (start, dest) or asset(pid, source) != duration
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
        expected = dict(before, ratio=saved["ratio"]) if idx is None else before
        if not inserted(expected, saved, source, duration, idx):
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
        clip = inserted(before, saved, source, duration, idx)
        if clip:
            return {"status": "verified", "project_id": pid, "clip_id": clip["clip_id"],
                    "timeline": clip["timeline"], "view_mode": clip.get("view_mode"), "fps": saved["fps"],
                    "ratio": ratio, "ratio_restored": restore,
                    "overlay_visible": bool(live[2] or live[-1]), "backup": backup}
        break
    raise gui.StudioError(f"Unconfirmed insertion. Check the timeline before retrying. Backup: {backup}")
