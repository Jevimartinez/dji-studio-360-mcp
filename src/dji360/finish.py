"""Frame-accurate retiming of a Studio render, with an independent soundtrack."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from . import diagnostics, media, render, timing


def finish(file, output, speeds, music=None, music_start=0., silent=False):
    source = media.source(file, (".mp4", ".mov"))
    out = media.local_path(output)
    if out.suffix.lower() != ".mp4" or not out.parent.is_dir():
        raise ValueError("Choose a local MP4 path in an existing folder")
    if out.exists():
        raise FileExistsError("Choose an unused output path")
    if bool(music) == silent or (not music and music_start):
        raise ValueError("Select music or explicitly request silent=true. Source audio is removed.")
    info = diagnostics.verify(source, False)
    stream = info["stream"]
    fps = media._fps(stream["r_frame_rate"])
    w, h = stream["width"], stream["height"]
    count = int(stream.get("nb_frames", 0))
    if (info["issues"] or not 1 <= fps <= 120 or min(w, h) < 2 or w*h > 4096*2304 or w%2 or h%2
            or not 1 <= count <= 3600*fps or abs(float(stream["duration"])*fps - count) > 1):
        raise ValueError("Use a reframed constant-rate Studio export up to 4K and one hour")
    clock = timing.Clock(speeds)
    if speeds and speeds[-1].t > count/fps + 0.001:
        raise ValueError("Last speed point exceeds the render duration")
    indices = clock.frames(count, fps)
    seconds = len(indices)/fps
    audio = ["-an"]
    if music:
        args, duration = timing.audio(music)
        if not 0 <= music_start <= duration - seconds + 0.001:
            raise ValueError("Music must cover the entire result from music_start")
        audio = ["-ss", str(music_start), *args, "-map", "0:v:0", "-map", "1:a:0",
                 "-c:a", "aac", "-b:a", "256k", "-t", f"{seconds:.9f}"]
    decode = [media.FFMPEG, "-nostdin", "-v", "error", *media.LOCAL_MOV, "-noautorotate", "-i", source, "-map", "0:v:0",
              "-an", "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
              "-frames:v", str(count), "-f", "rawvideo", "-"]
    encode = [media.FFMPEG, "-nostdin", "-v", "error", "-f", "rawvideo", "-pixel_format", "yuv420p",
              "-video_size", f"{w}x{h}", "-framerate", stream["r_frame_rate"], "-i", "-",
              *audio, *render._encoder(), "-f", "mp4", "-fd", "1", "fd:"]
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        tmp = Path(folder) / "render.mp4"
        # A regular seekable handle lets the MP4 muxer finalize sample tables even when
        # Windows protects the export folder from direct writes by external codecs.
        with tmp.open("xb") as target:
            pipe_frames(decode, encode, indices, w*h*3//2, count, target)
        check = diagnostics.verify(str(tmp), False, seconds)
        if check["issues"] or int(check["stream"].get("nb_frames", 0)) != len(indices):
            raise RuntimeError("Retimed export failed verification")
        tmp.rename(out)  # On Windows rename fails if the destination appeared meanwhile.
    return {"output": str(out), "duration": seconds, "frames": len(indices),
            "audio": "music" if music else "silent", "verification": check}


def pipe_frames(decode, encode, indices, size, count, target):
    with tempfile.TemporaryFile() as log:
        try:
            _stream(decode, encode, indices, size, count, log, target)
        except (BrokenPipeError, RuntimeError) as exc:
            log.seek(0)
            details = log.read(900).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"FFmpeg failed: {details or exc}") from exc


def _stream(decode, encode, indices, size, count, log, target):
    options = dict(creationflags=media.NO_WINDOW, stderr=log)
    with subprocess.Popen(decode, stdout=subprocess.PIPE, **options) as dec:
        try:
            with subprocess.Popen(encode, stdin=subprocess.PIPE, stdout=target, **options) as enc:
                try:
                    j = 0
                    for i in range(count):
                        raw = dec.stdout.read(size)
                        if len(raw) != size:
                            raise RuntimeError("Incomplete source frame")
                        while j < len(indices) and indices[j] == i:
                            enc.stdin.write(raw)
                            j += 1
                    enc.stdin.close()
                    if enc.wait(timeout=120) or dec.wait(timeout=30) or j != len(indices):
                        raise RuntimeError("FFmpeg could not finish the retimed export")
                finally:
                    if enc.poll() is None:
                        enc.kill()
        finally:
            if dec.poll() is None:
                dec.kill()
