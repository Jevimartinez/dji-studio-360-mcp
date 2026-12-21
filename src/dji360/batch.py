"""Run one native tracking pass per subject and combine the saved paths on the sphere."""
from __future__ import annotations

import time

import numpy as np
from pydantic import Field

from . import draft, gui, media, native, projection as P
from .specs import View, _Strict


class Selection(_Strict):
    file: str
    in_: float = Field(alias="in", ge=0)
    out: float = Field(gt=0, le=86400)
    framing: View
    boxes: list[list[float]] = Field(min_length=1, max_length=4)


def track(st, shots, name, template):
    if not name.isascii() or not name.isalnum() or not 1 <= len(name) <= 12:
        raise ValueError("Use a short name of 1-12 ASCII letters or digits")
    total = sum(len(s.boxes) for s in shots)
    if not 1 <= total <= 12 or draft.open_project_ids() or st.tabs():
        raise ValueError("Close project tabs and provide 1-12 selections")
    names = [f"{name}T{i+1}" for i in range(total)]
    existing = {p.name.casefold() for p in draft.list_projects()}
    if any(n.casefold() in existing for n in names):
        raise ValueError("Choose a fresh batch name")
    for s in shots:
        info = media.probe(s.file)
        if (info.video_streams != 2 or not 1 <= s.out-s.in_ <= 60 or s.out > info.duration
                or s.framing.t != 0):
            raise ValueError("Use OSV ranges of 1-60 seconds and a framing view at t=0")
        if any(box in s.boxes[:i] for i, box in enumerate(s.boxes)):
            raise ValueError("Use a different selection for each subject")
        for box in s.boxes:
            native.rectangle(box, (0, 0, 4096, 2304))
    clips, runs = [], []
    for s in shots:
        ids = []
        clips.append({"file": s.file, "in": s.in_, "out": s.out, "track_projects": ids})
        for box in s.boxes:
            run = {"name": names[len(runs)]}
            runs.append(run)
            try:
                if draft.open_project_ids() or st.tabs():
                    raise gui.StudioError("Unexpected open project")
                pid = gui.new_project(st, run["name"], template, "16:9")
                run["project_id"] = pid
                spec = draft.ClipSpec(s.file, s.in_, s.out, [s.framing.model_dump()])
                draft.write_timeline(pid, [spec], fps=30)
                gui.open_project(st, pid)
                time.sleep(2)
                result, _ = native.smart_track(st, pid, box)
                run.update(result)
                if result["status"] == "partial":
                    raise gui.StudioError("Studio saved partial tracking. Review coverage before retrying.")
                if result["status"] != "saved":
                    raise gui.StudioError("Tracking unconfirmed. Inspect Studio before retrying.")
                gui.close_project(st, pid)
                groups = native.single_clip(pid).get("keyframe_groups", [])
                if not any(g["type"] == 2 and g["source_in"] <= s.in_+0.04 and
                           g["source_out"] >= s.out-0.04 for g in groups):
                    raise gui.StudioError("Tracking ended early. Trim to the saved coverage.")
                ids.append(pid)
            except Exception as exc:
                return {"status": "incomplete", "runs": runs, "partial_clips": clips, "reason": str(exc)}
    return {"status": "saved", "runs": runs, "clips": clips}


def read_track(pid, clip):
    '''Only use a single complete, matching Smart Tracking group.'''
    _, doc = draft.load(pid)
    clips = [c for t in draft.summarize(doc)["tracks"] for c in t["clips"]]
    if len(clips) != 1 or clips[0].get("view_mode") != "free view":
        raise ValueError(f"Expected a single tracked Free View clip in project {pid}")
    item = clips[0]
    if (media.norm(clip.file).casefold() != media.norm(item["file"]).casefold()
            or item["stabilize"] != clip.stabilize or item["horizon_correct"] != clip.horizon_correct):
        raise ValueError(f"Source or stabilization differs from tracking project {pid}")
    groups = [g for g in item.get("keyframe_groups", []) if g["type"] == 2
              and g["source_in"] <= clip.in_ + 0.04 and g["source_out"] >= clip.out - 0.04]
    if len(groups) != 1:
        raise ValueError(f"Need one continuous track covering the selected range in project {pid}")
    group = next(n for n in doc["data"]["nodes"] if n["id"] == groups[0]["id"])
    frames = group["keyframes"]
    t = np.array([k.get("p", 0) for k in frames])/1e6
    v = np.array([k["v"] for k in frames], float)
    if (len(t) < 2 or v.shape != (len(t), 5) or not np.isfinite(v).all() or not np.isfinite(t).all()
            or t[0] > clip.in_+0.04 or t[-1] < clip.out-0.04 or np.any(np.diff(t) <= 0)
            or np.any(np.diff(t) > 0.2) or np.any(abs(v[:, :3]) > 100)
            or np.any((v[:, 3] < 5) | (v[:, 3] > 170) | (v[:, 4] < 0) | (v[:, 4] > 1))):
        raise ValueError(f"Invalid or incomplete samples in project {pid}")
    return t, v


def group_path(clip, aspect):
    '''Center the tracked directions on the unit sphere, with a fixed safety margin per shot.'''
    times = np.linspace(0, clip.length, max(2, round(clip.length*30)+1))
    tracks = []
    for pid in clip.track_projects:
        t, v = read_track(pid, clip)
        v[:, 1] = np.unwrap(v[:, 1])
        tracks.append(np.array([np.interp(times+clip.in_, t, column) for column in v.T]))
    tracks = np.array(tracks)
    pitch, yaw = tracks[:, 0], tracks[:, 1]
    vectors = np.stack([np.cos(pitch)*np.cos(yaw), np.cos(pitch)*np.sin(yaw), np.sin(pitch)], axis=-1)
    center = vectors.mean(axis=0)
    norm = np.linalg.norm(center, axis=-1)
    if norm.min() < 0.1:
        raise ValueError("Subjects face opposite directions. Split this shot.")
    center /= norm[:, None]
    y = np.degrees(np.unwrap(np.arctan2(center[:, 1], center[:, 0])))
    p = np.degrees(np.arcsin(np.clip(center[:, 2], -1, 1)))
    # Fit the largest separation into the shorter side, leaving 20% for subject extent.
    angle = np.arccos(np.clip((vectors*center).sum(axis=-1), -1, 1)).max()
    distortion = tracks[0, 4]
    denominator = np.cos(angle) + distortion.min()
    if denominator <= 0:
        raise ValueError("Subjects cannot share this view")
    radius = np.sin(angle) / denominator
    width = 9/16 if aspect == "9:16" else 1
    required = np.degrees(2*np.arctan(radius / (width*0.8)))
    if required > 130:
        raise ValueError("Subjects are too far apart. Use separate shots.")
    fov = np.maximum(tracks[:, 3].max(axis=0), required)
    roll = tracks[0, 2] if len(tracks) == 1 else np.zeros_like(times)
    return P.linear_keyframes(times, y, p, np.degrees(roll), fov, distortion, tolerance=0.025)
