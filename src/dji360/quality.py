"""Motion screening of decoded frames. Findings are review candidates, not editing decisions."""
from __future__ import annotations

import math
import subprocess

import cv2
import numpy as np

from . import diagnostics, media


def measure(a, b):
    """Translation at image center and log differential stretch, independent of uniform zoom."""
    points = cv2.goodFeaturesToTrack(a, 220, 0.008, 10)
    if points is None or len(points) < 12:
        return None
    target, ok, err = cv2.calcOpticalFlowPyrLK(a, b, points, None, winSize=(19, 19), maxLevel=3)
    valid = (ok.ravel() > 0) & (err.ravel() < 24)
    if valid.sum() < max(10, len(points) * 0.28):
        return None
    matrix, mask = cv2.estimateAffine2D(points[valid], target[valid], ransacReprojThreshold=1.5)
    if matrix is None or mask.sum() < max(10, valid.sum() * 0.45):
        return None
    linear = matrix[:, :2]
    scales = np.linalg.svd(linear, compute_uv=False)
    if scales[-1] < 0.6 or scales[0] > 1.6:
        return None
    h, w = a.shape
    shift = (linear - np.eye(2)) @ [w/2, h/2] + matrix[:, 2]
    axes = np.linalg.norm(linear, axis=0)
    return np.array([*shift, math.log(axes[0] / axes[1]), math.log(scales[0] / scales[1])])


def screen(frames, fps, start=0.0, cuts=()):
    previous = None
    motion, breaks, gaps, known = [], [], [], []
    excluded = {round((cut-start)*fps) for cut in cuts if math.isfinite(cut) and cut >= start}
    for i, current in enumerate(frames):
        if previous is not None:
            t = start + i / fps
            item = None if i in excluded else measure(previous, current)
            if i in excluded:
                known.append(round(t, 3))
            elif item is None:
                (breaks if cv2.absdiff(previous, current).mean() > 16 else gaps).append(round(t, 3))
            motion.append(item)
        previous = current
    if len(motion) < 3:
        raise ValueError("At least four decoded frames are needed")
    events = []
    width = max(previous.shape)
    def report(kind, i, value, metric):
        events.append({"kind": kind, "t": round(start + (i + 1) / fps, 3), metric: round(float(value), 4)})

    run = []
    for i, m in enumerate(motion):
        if m is None:
            run.clear()
            continue
        run.append(m)
        if len(run) > max(1, round(fps * 0.4)):
            run.pop(0)
        stretch = abs(sum(x[2] for x in run)) * 100
        if m[3] > 0.006 or stretch > 2.5:
            report("uneven_scale", i, max(m[3]*100, stretch), "log_stretch_percent")
        if i and i+1 < len(motion) and motion[i-1] is not None and motion[i+1] is not None:
            before, after = motion[i-1][:2], motion[i+1][:2]
            residual = np.linalg.norm(m[:2] - (before + after) / 2)
            if residual > max(width * 0.0008, 0.34 * np.linalg.norm(m[:2])):
                report("jerk", i, residual / width * 100, "jump_percent")
    # Keep peaks spaced apart, preserving the strongest events of both types.
    peaks = []
    for kind in ("jerk", "uneven_scale"):
        ranked = sorted((e for e in events if e["kind"] == kind),
                        key=lambda e: e.get("jump_percent", e.get("log_stretch_percent")), reverse=True)
        kept = []
        for e in ranked:
            if all(abs(e["t"] - k["t"]) > 0.25 for k in kept):
                kept.append(e)
            if len(kept) == 30:
                break
        peaks.extend(kept)
    return {"frames": len(motion)+1, "fps": fps, "measured_pairs": len(motion)-len(breaks)-len(gaps)-len(known),
            "excluded_cuts": known,
            "possible_cuts": breaks[:40], "unmeasured_pairs": len(gaps), "first_gaps": gaps[:10],
            "event_counts": {k: sum(e["kind"] == k for e in events) for k in ("jerk", "uneven_scale")},
            "review": sorted(peaks, key=lambda e: e["t"]),
            "note": "Check both sides of each timestamp. Parallax, repeated frames, rapid turns and cuts can trigger alerts."}


def inspect(file, start=0.0, seconds=60.0, cuts=()):
    if not (0 <= start < 86400 and 0 < seconds <= 120) or len(cuts) > 1024:
        raise ValueError("Use a nonnegative start and up to 120 seconds per check")
    path = media.source(file, (".mp4", ".mov"))
    info = diagnostics.verify(path)
    stream = info["stream"]
    fps = media._fps(stream["r_frame_rate"])
    if info["equirectangular"] or not 1 <= fps <= 240:
        raise ValueError("Check a reframed video at 1-240 fps")
    w, h = stream["width"], stream["height"]
    w, h = [max(2, round(x * 640 / max(w, h))) for x in (w, h)]
    cmd = [media.FFMPEG, "-nostdin", "-v", "error", "-ss", str(start), *media.LOCAL_MOV, "-i", path,
           "-t", str(seconds), "-map", "0:v:0", "-vf", f"scale={w}:{h},format=gray", "-fps_mode", "passthrough",
           "-frames:v", str(math.ceil(fps * seconds)+1), "-f", "rawvideo", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=media.NO_WINDOW) as p:
        def frames():
            while raw := p.stdout.read(w*h):
                yield np.frombuffer(raw, np.uint8).reshape(h, w)
        try:
            result = screen(frames(), fps, start, cuts)
            if p.wait(timeout=10):
                raise RuntimeError("FFmpeg could not finish decoding the requested interval")
        finally:
            if p.poll() is None:
                p.kill()
    return {**result, "stream_issues": info["issues"], "start": start, "next_start": start + seconds}
