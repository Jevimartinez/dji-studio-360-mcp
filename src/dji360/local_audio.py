"""Identify local Studio audio rows and use the native picker and timeline buttons."""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from . import clip_audio, draft, gui, labels, media, music_library as music, studio_ui as ui
from .playback import Player


@dataclass(frozen=True)
class Asset:
    audio_id: str
    title: str
    ticks: int
    path: str
    source: str

    def info(self):
        return {"audio_id": self.audio_id, "title": self.title, "seconds": self.ticks / 30000,
                "source_name": Path(self.source).name}


def catalog():
    """Read Studio metadata. Never use a path from the database to select a file."""
    db = draft.DJI_ROOT / "localAudios" / "localAudios.db"
    if not db.is_file():
        return []
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        rows = conn.execute("SELECT audioId, songName, mk_duration, filePath, originalPath "
                            "FROM localAudioAssetInfo_v1")
        return [Asset(*r) for r in rows if all(isinstance(v, str) and v for v in (*r[:2], *r[3:]))
                and isinstance(r[2], int) and r[2] > 0]


def match_rows(assets, boxes, lines):
    result = {}
    for x, y, r, b in boxes:
        if (x, r, b-y) != (394, 414, 20) or (137, y-22, 426, b+22) not in boxes:
            continue
        hits = [labels.key(t) for t, rect in lines if abs(ui.center(rect)[1]-y) <= 5]
        matches = [a for a in assets if hits == [labels.key(a.title)]]
        if len(matches) == 1:
            result.setdefault(matches[0], []).append((404, y+10))
    return {a: points[0] for a, points in result.items() if len(points) == 1}


def local_panel(st, state):
    music.selected(st, state)
    image = st.shot()
    hits = [box for text, box in st.ocr((137, 92, 270, 125), 3, image=image)
            if gui.matches("extract audio", text)]
    if not music.red(image, 110) or len(hits) != 1:
        raise gui.StudioError("Expected the local Extract audio button")
    return image, ui.center(hits[0])


def visible(st, state):
    im, _ = local_panel(st, state)
    bottom = min(816, st.rel(st.by_id("playerOverlay"))[3])
    boxes = [i["box"] for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"]
             and 128 <= i["box"][1] and i["box"][3] <= bottom and 135 <= i["box"][0] < 430]
    lines = st.ocr((201, 134, 390, bottom), 3, image=im)
    return match_rows(catalog(), boxes, lines)


def source(file):
    path = media.source(file, (".wav", ".mp4", ".mov"))
    options = ["-protocol_whitelist", "file", "-f", "wav"] if path.lower().endswith(".wav") else media.LOCAL_MOV
    result = media.run([media.FFPROBE, "-v", "error", *options, "-select_streams", "a:0",
                        "-show_entries", "stream=codec_type", "-of", "csv=p=0", path], timeout=30)
    if result.returncode or result.stdout.strip() != "audio":
        raise ValueError("No readable audio stream in the local WAV, MP4 or MOV")
    return path


def add_asset(st, pid, file):
    path = source(file)
    music.browse(st, pid, "local")
    state = ui.editor(st, pid)
    old = clip_audio.read(pid)
    previous = catalog()
    existing = [a for a in previous if Path(a.source) == Path(path)]
    if existing:
        if len(existing) != 1:
            raise gui.StudioError("Multiple local entries for this file. Check dji_music_library.")
        return dict(existing[0].info(), status="already listed")
    _, point = local_panel(st, state)
    if ui.file_dialog(st) or ui.editor(st, pid) != state or catalog() != previous:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *point, hover=.15)
    ui.pick_open_file(st, pid, path)
    deadline = time.monotonic()+35
    while time.monotonic() < deadline:
        time.sleep(.6)
        if ui.file_dialog(st):
            continue
        live = ui.identity(st)
        if live[:2] != state[:2] or live[3:5] != state[3:5] or clip_audio.read(pid) != old:
            raise gui.StudioError(ui.STALE)
        if live != state:
            continue
        current = catalog()
        new = [a for a in current if a not in previous]
        if len(new) == 1 and len(current) == len(previous)+1 and Path(new[0].source) == Path(path):
            return dict(new[0].info(), status="imported", visible=new[0] in visible(st, state))
    raise gui.StudioError("Import not confirmed. Inspect Studio's local audio list before retrying.")


def placement(before, frame, fps, asset, allow_overlap):
    """Report occupied rows without guessing which free row Studio will choose."""
    if type(allow_overlap) is not bool:
        raise ValueError("allow_overlap must be a boolean")
    from . import timeline

    tracks = timeline.layer_rows(before, 2)
    if (not tracks or tracks[0]["type"] != 1 or not tracks[0]["clips"]
            or any(c["type"] not in ("VideoClip", "PanoramaVideo") for c in tracks[0]["clips"])
            or any(t["type"] != 2 or not t["clips"]
                   or any(c["type"] != "AudioClip" or not c.get("audio") or c["audio"]["extracted"]
                          for c in t["clips"]) for t in tracks[1:])):
        raise gui.StudioError("Use one video track with independent local audio")
    end = frame + round(asset.ticks*fps/30000)
    if (end <= frame or frame/fps + asset.ticks/30000 > tracks[0]["clips"][-1]["timeline"][1] + .001):
        raise ValueError("The complete soundtrack must fit inside the video")
    occupied = [t["id"] for t in tracks[1:] if any(
        round(c["timeline"][0]*fps) < end and round(c["timeline"][1]*fps) > frame for c in t["clips"])]
    if occupied and not allow_overlap:
        raise ValueError("Audio already occupies this interval. Set allow_overlap=true to layer the sound")
    return end, occupied


def addition(before, after):
    """Find one new audio clip by ID and account for every previous track and clip."""
    previous = before["tracks"]
    tracks = after["tracks"]
    if len(tracks) not in (len(previous), len(previous)+1):
        return None
    ids = {c.get("clip_id") for t in previous for c in t["clips"]}
    added = [(i, j) for i, t in enumerate(tracks) for j, c in enumerate(t["clips"])
             if c.get("clip_id") not in ids]
    if len(added) != 1:
        return None
    i, j = added[0]
    track = tracks[i]
    if not i or track["type"] != 2:
        return None
    item = track["clips"][j]
    remaining = list(tracks)
    if len(tracks) > len(previous):
        if (i != len(previous) or track["muted"] or track["volume"] != 1 or len(track["clips"]) != 1
                or track.get("id") and any(t.get("id") == track["id"] for t in previous)):
            return None
        remaining.pop(i)
    else:
        clips = track["clips"]
        if any(a["timeline"][1] > b["timeline"][0] for a, b in zip(clips, clips[1:])):
            return None
        remaining[i] = dict(track, clips=clips[:j]+clips[j+1:])
    if dict(after, tracks=remaining) != before:
        return None
    return track, item


def inserted(before, after, asset, frame, fps):
    found = addition(before, after)
    if not found:
        return False
    _, item = found
    duration = asset.ticks / 30000
    return (item["type"] == "AudioClip" and bool(item["clip_id"]) and item.get("file")
            and Path(item["file"]) == Path(asset.path) and item["source_in"] == 0
            and abs(item["source_out"] - duration) <= 1/fps
            and round(item["timeline"][0]*fps) == frame
            and abs((item["timeline"][1] - item["timeline"][0]) - duration) <= 1/fps
            and item.get("audio") == dict(volume=100, muted=False, separated=False, extracted=False,
                                          fade_in=0, fade_out=0))


def insert(st, pid, audio_id, expected_frame, allow_overlap=False, preview=False):
    if not audio_id or type(expected_frame) is not int or expected_frame < 0:
        raise ValueError("Confirm the visible audio ID and playhead frame")
    before = clip_audio.read(pid)
    music.browse(st, pid, "local")
    player = Player(st, pid)
    matches = [(a, pt) for a, pt in visible(st, player.state).items() if a.audio_id == audio_id]
    if len(matches) != 1:
        raise gui.StudioError("Check the visible local audio IDs with dji_music_library")
    asset, point = matches[0]
    media.source(asset.path, (".wav", ".m4a", ".mp3", ".flac", ".aac"))
    end, occupied = placement(before, expected_frame, player.fps, asset, allow_overlap)
    if player.frame() != expected_frame:
        raise gui.StudioError(ui.STALE)
    clip_audio.check(player, before)
    result = dict(audio_id=audio_id, start=expected_frame, end=end, overlapping_track_ids=occupied)
    if preview:
        return dict(result, status="preview")
    backup = str(draft.backup(pid))
    if visible(st, player.state).get(asset) != point or player.frame() != expected_frame:
        raise gui.StudioError(ui.STALE)
    clip_audio.check(player, before)
    st._send(st.hwnd, *point, hover=.15)

    def verify(after):
        return inserted(before, after, asset, expected_frame, player.fps)

    after = clip_audio.wait(player, before, verify, backup)
    track, item = addition(before, after)
    return dict(result, status="verified", track_id=track["id"], audio_clip=item, backup=backup,
                new_track=len(after["tracks"]) > len(before["tracks"]))
