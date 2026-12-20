"""Plan aspect-specific Studio edits without changing existing projects."""
from __future__ import annotations

import math
from pathlib import Path

from pydantic import Field, PositiveInt, model_validator

from . import batch, diagnostics, draft, finish, gui, media, timing
from .specs import Clip, sequence


class Shot(Clip):
    track_projects: list[PositiveInt] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def check_tracks(self):
        if self.track_projects and (self.follow or self.keyframes or self.smooth or self.length > 60
                                    or len(set(self.track_projects)) != len(self.track_projects)):
            raise ValueError("Combine distinct track projects for up to 60 seconds without other camera controls")
        return self

    def path(self, aspect="16:9"):
        if self.track_projects:
            return batch.group_path(self, aspect), None
        return super().path(aspect)


def prepare(clips, speeds, music, music_start, snap_seconds, fps):
    if not 1 <= len(clips) <= 64 or fps not in (24, 25, 30, 48, 50, 60) or not 0 <= snap_seconds <= 0.5:
        raise ValueError("Use 1-64 shots, a Studio frame rate and a snap tolerance of 0-0.5 seconds")
    if not music and music_start:
        raise ValueError("music_start needs a music file")
    clock = timing.Clock(speeds)
    frames = 0
    shots = []
    for c in clips:
        info = media.probe(c.file)
        n = round(c.length * fps)
        if info.video_streams != 2 or n < 1 or n > int((info.duration - c.in_) * fps):
            raise ValueError("Use OSV clips containing whole output frames within the source duration")
        shots.append(c.model_copy(update={"file": info.path, "out": c.in_ + n/fps}))
        frames += n
    length = frames / fps
    if speeds and speeds[-1].t > length:
        raise ValueError("A speed point exceeds the Studio timeline")
    final = max(1, round(float(clock.output(length))*fps))/fps
    track = None
    accents = []
    if music:
        result = timing.beats(music, music_start, final)
        if result["duration"] < music_start + final - 1e-6:
            raise ValueError("Music must cover the entire result")
        accents = result["accents"]
        if not speeds:
            track = draft.Soundtrack(music, music_start, result["duration"])
    offset = 0
    moves, cuts = [], []
    for i, c in enumerate(shots):
        if c.keyframes and snap_seconds and accents:
            keys, changes = timing.snap(c.keyframes, offset, c.length, clock, accents, snap_seconds, fps)
            shots[i] = c.model_copy(update={"keyframes": keys})
            moves.extend({"shot": i+1, **change} for change in changes)
        if i:
            cuts.append(round(float(clock.output(offset)), 4))
        offset += c.length
    plan = {"studio_seconds": length, "final_seconds": final, "fps": fps, "final_cuts": cuts,
            "synced_keys": moves, "accents": len(accents), "studio_music": bool(track)}
    if speeds:
        plan["finish_args"] = {"speeds": [p.model_dump() for p in speeds], "music": music,
                               "music_start": music_start, "silent": not music}
    return shots, track, plan


def variants(shots):
    versions = {}
    for aspect in ("16:9", "9:16"):
        paths, _, notes = sequence(shots, aspect)
        specs = []
        for shot, path in zip(shots, paths):
            keys = []
            for k in path:
                key = {"t": k.t, "ease": k.ease, **k.view.as_dict()}
                if aspect == "9:16" and not shot.follow:
                    # Preserve the shorter side's span for centered subjects. Limit extra widening.
                    fov = key["fov"]
                    wider = math.degrees(2*math.atan(math.tan(math.radians(fov/2))*16/9))
                    key["fov"] = round(max(fov, min(wider, 95)), 3)
                keys.append(key)
            if aspect == "9:16" and not keys:
                keys.append({"t": 0, "fov": 90})
            specs.append(draft.ClipSpec(shot.file, shot.in_, shot.out, keys, shot.stabilize,
                                        shot.horizon_correct, shot.dlogm_lut))
        versions[aspect] = (specs, notes)
    return versions


def compose(clips, name, template, speeds, music, music_start, snap_seconds, fps, dry_run, export_resolution=None):
    if export_resolution not in (None, "1080P", "4K"):
        raise ValueError("Choose 1080P or 4K")
    if not name.isascii() or not name.isalnum() or not 1 <= len(name) <= 12:
        raise ValueError("Use a short name of 1-12 ASCII letters or digits")
    shots, soundtrack, plan = prepare(clips, speeds, music, music_start, snap_seconds, fps)
    versions = variants(shots)
    plan["dry_run"] = dry_run
    plan["versions"] = [{"name": name + suffix, "aspect": aspect, "notes": notes,
                         "keyframes": [len(s.keyframes) for s in specs]}
                        for (aspect, (specs, notes)), suffix in zip(versions.items(), ("Wide", "Tall"))]
    if dry_run:
        return plan
    with gui.studio() as st:
        if export_resolution and (draft.open_project_ids() or st.tabs()):
            raise ValueError("Close project tabs before automatic export")
        existing = {p.name.casefold() for p in draft.list_projects()}
        if any(v["name"].casefold() in existing for v in plan["versions"]):
            raise ValueError("Choose a new base name for both projects")
        for version in plan["versions"]:
            try:
                aspect = version["aspect"]
                pid = gui.new_project(st, version["name"], template, aspect)
                version["project_id"] = pid
                result = draft.write_timeline(pid, versions[aspect][0], aspect, fps, music=soundtrack)
                version["backup"] = result["backup"]
            except Exception as exc:
                return {**plan, "status": "incomplete", "reason": str(exc)}
        if export_resolution:
            for version in plan["versions"]:
                try:
                    pid = version["project_id"]
                    job = gui.start_export(st, pid, version["name"], False, export_resolution, fps, None)
                    version["export"] = job
                    done = gui.wait_export(job["job"], 600)
                    job.update(done)
                    if done["status"] != "done":
                        raise gui.StudioError("Check dji_export_status before continuing")
                    source = done["output"]
                    check = diagnostics.verify(source, False, plan["studio_seconds"])
                    stream = check["stream"]
                    a, b = map(int, version["aspect"].split(":"))
                    if (check["issues"] or stream["width"]*b != stream["height"]*a
                            or abs(media._fps(stream["r_frame_rate"])-fps) > 0.01):
                        raise gui.StudioError(f"Unexpected Studio export: {check}")
                    gui.close_project(st, pid)
                    if speeds:
                        dest = Path(source).with_suffix(".retimed.mp4")
                        version["finished"] = finish.finish(source, str(dest), speeds, music, music_start, not music)
                except Exception as exc:
                    return {**plan, "status": "incomplete", "reason": str(exc)}
    return {**plan, "status": "saved"}
