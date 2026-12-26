"""Export separated selections through Studio's native Export selected clips menu."""
from __future__ import annotations

import time
from pathlib import Path

from . import diagnostics, draft, export_controls, gui, studio_ui as ui
from .playback import Player


def groups(summary, ids):
    """Split only where a shot in the saved timeline is skipped."""
    if not 2 <= len(ids) <= export_controls.MAX_BATCH:
        raise ValueError("Choose 2 to 100 video clips")
    items = export_controls.video_plan(summary)
    positions = {c["clip_id"]: i for i, c in enumerate(items)}
    previous, runs = -2, []
    for key in ids:
        index = positions.get(key)
        if index is None or index <= previous:
            raise ValueError("Choose distinct video clip IDs in timeline order")
        if index != previous+1:
            runs.append([])
        runs[-1].append(items[index])
        previous = index
    return runs


def current(pid):
    return draft.summarize(draft.load(pid)[1])


def separate(st, pid, clip_ids, options, *, submit=False):
    """Return None for the ordinary single-dialog path. Never retry a submission."""
    if clip_ids is None:
        return None
    individual = options.get("individual_clips")
    export_controls.validate_method((individual or None) if submit else individual, options.get("clip_id"),
                                    options.get("panorama"), options.get("watermark"), clip_ids)
    before = current(pid)
    runs = groups(before, clip_ids)
    if len(runs) == 1:
        return None
    player = Player(st, pid)
    frame = player.frame()
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause on one fully visible video track at 100% scaling")
    entries = []
    result = {"range": "separate_selections", "clip_ids": clip_ids,
              "timeline_seconds": round(sum(c["expected_seconds"] for run in runs for c in run), 3),
              "status": "submitted" if submit else "preview", "jobs" if submit else "previews": entries}
    if submit:
        if options.get("expected_folder") is None:
            options = dict(options, expected_folder=str(gui.export_folder()))
        name = options.get("name")
        if name is None:
            name = gui.project_name(pid)
        stem = gui.export_name(name, ())
        gui.export_name(f"{stem}_{len(runs):02d}", ())
    for i, run in enumerate(runs):
        keys = [c["clip_id"] for c in run]
        args = dict(options, clip_id=keys[0] if len(keys) == 1 else None,
                    clip_ids=keys if len(keys) > 1 else None)
        if submit:
            args["name"] = f"{stem}_{i+1:02d}"
            if i and args.get("output_folder") is not None:
                args["expected_folder"] = args["output_folder"]
        try:
            if submit:
                gui._wait_export_ready(st, pid)
            player.check()
            if player.running() or player.frame() != frame or current(pid) != before:
                raise gui.StudioError(ui.STALE)
            if submit:
                item = gui.start_export(st, pid, **args, expected_project=before)
                entries.append(dict(item, clip_ids=keys))
            else:
                item = export_controls.inspect(st, pid, **args)
                if (item["timeline_seconds"] != round(sum(c["expected_seconds"] for c in run), 3)
                        or item["method"] != "individual_clips" or item["panorama"]):
                    raise gui.StudioError("Check the native export selection and duration")
                entries.append(dict(item, clip_ids=keys))
            if current(pid) != before or player.frame() != frame:
                raise gui.StudioError(ui.STALE)
        except Exception as exc:
            if not submit:
                raise
            # Submission may have succeeded even if the new row could not be matched.
            return dict(result, status="unconfirmed", check_clip_ids=keys, error=str(exc),
                        not_attempted=[c["clip_id"] for group in runs[i+1:] for c in group],
                        advice="Check dji_export_status and the Studio queue before retrying.")
    return result


def verify_completed(job, panorama=None, ten_bit=None):
    report = diagnostics.verify_job(job, panorama, ten_bit)
    if report.get("header_rechecks") or any(c.get("header_rechecks") for c in report.get("clips", ())):
        # The queue's first size reading may have come from an incomplete file.
        paths = job.get("outputs") or [job["output"]]
        sizes = [gui._output_size(Path(path)) for path in paths]
        available = all(size is not None for size in sizes)
        job.update(local_file_available=available, size_mb=round(sum(sizes)/1e6, 1) if available else 0)
    return report


def finish(job, seconds, panorama, ten_bit):
    done = gui.wait_export(job["job"], seconds)
    result = {**job, **done}
    if result.get("status") == "done":
        try:
            depth = result.get("settings", {}).get("ten_bit") if ten_bit is None else ten_bit
            result["verification"] = verify_completed(result, panorama, depth)
        except Exception as exc:
            result["verification"] = {"issues": [f"Export finished but could not be verified: {exc}"]}
    return result


def finish_runs(report, seconds, ten_bit):
    deadline = time.monotonic()+seconds
    for i, job in enumerate(report["jobs"]):
        try:
            report["jobs"][i] = finish(job, max(0, deadline-time.monotonic()), False, ten_bit)
        except Exception as exc:
            report["jobs"][i] = dict(job, status="unknown", error=str(exc))
    if report["status"] == "submitted":
        states = {job["status"] for job in report["jobs"]}
        if states == {"done"}:
            report["status"] = "done"
        elif states <= {"done", "exporting"}:
            report["status"] = "exporting"
        else:
            report["status"] = "unconfirmed"
    return report
