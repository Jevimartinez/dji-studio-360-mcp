"""Read-only checks for the installed editor and exported files."""
from __future__ import annotations

import ctypes
import json
import math
import os
import re
import time
from pathlib import Path

import psutil

from . import draft, install, media


def memory_snapshot(hwnd):
    """Report available memory and the editor window owner's working set without UI Automation."""
    from . import gui

    mib = 1024**2
    result = {"available_mib": None, "studio_working_set_mib": None}
    try:
        result["available_mib"] = psutil.virtual_memory().available // mib
        if hwnd:
            pid = ctypes.wintypes.DWORD()
            if gui._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) and pid.value:
                studio = next((p for p in draft.studio_processes() if p.pid == pid.value), None)
                if studio:
                    result["studio_working_set_mib"] = studio.memory_info().rss // mib
    except (OSError, psutil.Error):
        pass
    return result


def doctor() -> dict:
    from winrt.windows.media.ocr import OcrEngine
    from . import gui

    result = {"studio": install.version(), "running": draft.studio_running(),
              "executable_found": install.exe() is not None, "lut_found": install.dlogm_lut() is not None,
              "ocr_preference": os.getenv("DJI360_OCR", "en-US"),
              "ocr_languages": [lang.language_tag for lang in OcrEngine.available_recognizer_languages],
              "ffmpeg": Path(media.FFMPEG).is_file(), "ffprobe": Path(media.FFPROBE).is_file()}
    issues = []
    hwnd = gui._find_hwnd() if result["running"] else None
    result["window_responsive"] = gui.responsive(hwnd) if hwnd else None
    result["memory"] = memory_snapshot(hwnd)
    if result["window_responsive"] is False:
        issues.append(gui.NOT_RESPONDING)
    if not result["executable_found"]:
        issues.append("Install DJI Studio or set DJI_STUDIO_EXE.")
    if not result["ocr_languages"]:
        issues.append("Install the Windows OCR pack for the Studio interface language.")
    if not result["ffmpeg"] or not result["ffprobe"]:
        issues.append("Add ffmpeg and ffprobe to PATH and restart the MCP client.")
    warning = install.version_warning()
    if warning:
        issues.append(warning)
    try:
        projects = draft.list_projects()
        templates = [p for p in projects if p.format == "nova" and not p.open_in_studio]
        result["closed_nova_projects"] = len(templates)
        if not templates:
            result["template_hint"] = "Use dji_create_project on Home or save a closed template for dji_new_project."
    except Exception as exc:
        issues.append(f"Studio project index unavailable ({type(exc).__name__}). Open Studio and retry.")
    return {**result, "issues": issues}


class MissingMovieHeader(ValueError):
    """ffprobe cannot see the MP4/MOV movie header yet."""


def verify(file: str, panorama: bool | None = None, expected_seconds: float | None = None,
           ten_bit: bool | None = None) -> dict:
    path = media.source(file, (".mp4", ".mov"))
    r = media.run([media.FFPROBE, "-v", "error", *media.LOCAL_MOV, "-select_streams", "v:0",
                   "-show_entries", "stream=codec_name,pix_fmt,width,height,nb_frames,duration,r_frame_rate,bit_rate,"
                   "sample_aspect_ratio:stream_side_data=side_data_type,projection", "-of", "json", path], 60)
    if r.returncode:
        if "moov atom not found" in r.stderr.lower():
            raise MissingMovieHeader("Cannot read export: moov atom not found")
        raise ValueError(f"Cannot read export: {r.stderr[:300]}")
    streams = json.loads(r.stdout).get("streams", [])
    if not streams:
        raise ValueError("No video stream in export")
    return check_video(streams[0], panorama, expected_seconds, ten_bit)


def verify_job(job, panorama=None, ten_bit=None):
    """Match each output to its shot when the submission plan is still available."""
    # Studio can report done before the MP4 writer has flushed the movie
    # header. Share a small retry budget across all files in this job.
    deadline = None
    retries_left = 12

    def check_file(path, seconds):
        nonlocal deadline, retries_left
        attempts = 0
        while True:
            try:
                result = verify(path, panorama, seconds, ten_bit)
                break
            except MissingMovieHeader:
                now = time.monotonic()
                if deadline is None:
                    deadline = now + 6
                if job.get("status") != "done" or retries_left == 0 or now >= deadline:
                    raise
                retries_left -= 1
                attempts += 1
                time.sleep(min(.5, deadline-now))
        if attempts:
            result["header_rechecks"] = attempts
        stream = result.get("stream", {})
        settings = job.get("settings", {})
        size = re.search(r"(\d{3,5})x(\d{3,5})$", settings.get("resolution", ""), re.I)
        fps = re.fullmatch(r"(\d+)fps", settings.get("frame rate", ""), re.I)
        if size and (stream.get("width"), stream.get("height")) != tuple(map(int, size.groups())):
            result["issues"].append("Dimensions differ from Studio's export settings")
        if fps and abs(media._fps(stream.get("r_frame_rate", ""))-int(fps.group(1))) > .01:
            result["issues"].append("Frame rate differs from Studio's export settings")
        return result

    plan = job.get("clips")
    if "output_folder" not in job or (job.get("fragment_count") == 1 and not plan):
        return check_file(job["output"], job.get("expected_seconds"))
    outputs = [job["output"]] if job.get("fragment_count") == 1 else job.get("outputs")
    if not outputs or len(outputs) != job["fragment_count"] or (plan and len(plan) != len(outputs)):
        raise ValueError("Cannot match Studio's file count to the batch")
    results, issues = [], []
    for i, path in enumerate(outputs):
        clip = plan[i] if plan else {}
        try:
            result = check_file(path, clip.get("expected_seconds"))
        except Exception as exc:
            result = {"issues": [f"Could not verify output: {exc}"]}
        results.append({"output": path, **clip, **result})
        issues.extend(f"Clip {i+1}: {issue}" for issue in result["issues"])
    return {"clips": results, "issues": issues}


def check_video(stream: dict, panorama: bool | None, expected_seconds: float | None,
                ten_bit: bool | None = None) -> dict:
    spherical = any(item.get("projection") == "equirectangular" for item in stream.get("side_data_list", []))
    duration = float(stream.get("duration", 0))
    fps = media._fps(stream.get("r_frame_rate", ""))
    issues = []
    if not (math.isfinite(duration) and duration > 0 and math.isfinite(fps) and fps > 0):
        issues.append("Missing or invalid duration or frame rate")
    if expected_seconds is not None:
        if not math.isfinite(expected_seconds) or expected_seconds <= 0:
            raise ValueError("Expected duration must be positive and finite")
        if abs(duration - expected_seconds) > 1 / max(fps, 1) + 0.001:
            issues.append("Duration differs by more than one frame")
    if ten_bit is not None:
        fmt = stream.get("pix_fmt") or ""
        expected = r"(?:yuv4(?:20|22|44)p10|p010)(?:le|be)" if ten_bit else r"(?:yuvj?4(?:20|22|44)p|nv12)"
        if not re.fullmatch(expected, fmt):
            issues.append(f"Cannot confirm {10 if ten_bit else 8}-bit output from pixel format {fmt!r}")
    if panorama is not None and panorama != spherical:
        issues.append("Unexpected spherical metadata" if spherical else "Missing equirectangular metadata")
    if (panorama or spherical) and stream.get("width") != 2 * stream.get("height", 0):
        issues.append("Expected a 2:1 full panorama")
    if stream.get("sample_aspect_ratio") not in (None, "1:1"):
        issues.append("Check pixel aspect ratio")
    return {"stream": stream, "equirectangular": spherical, "issues": issues}
