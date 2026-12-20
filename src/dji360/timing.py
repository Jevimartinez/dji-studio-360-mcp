"""Source-clock speed curves, musical attacks and beat-aligned camera cues."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from pydantic import Field

from . import media
from .specs import _Strict


class Speed(_Strict):
    t: float = Field(ge=0, le=86400, description="Seconds on the original Studio timeline, before retiming")
    rate: float = Field(ge=0.25, le=8, description="Playback multiplier")


class Clock:
    """Smoothstep in seconds per source second. Integrate analytically to avoid drift."""
    def __init__(self, points):
        if len(points) > 128 or any(a.t >= b.t for a, b in zip(points, points[1:])):
            raise ValueError("Provide up to 128 strictly increasing speed points")
        points = points or [Speed(t=0, rate=1)]
        self.x = np.array([p.t for p in points])
        self.y = 1 / np.array([p.rate for p in points])
        self.offset = np.r_[0, np.cumsum(np.diff(self.x)*(self.y[1:] + self.y[:-1])/2)] + self.x[0]*self.y[0]

    def output(self, t):
        t = np.asarray(t, dtype=float)
        if len(self.x) == 1:
            return t * self.y[0]
        i = np.clip(np.searchsorted(self.x, t) - 1, 0, len(self.x)-2)
        span = self.x[i+1] - self.x[i]
        u = np.clip((t-self.x[i])/span, 0, 1)
        mid = self.offset[i] + span*(self.y[i]*u + (self.y[i+1]-self.y[i])*u**3*(1-u/2))
        return np.where(t < self.x[0], t*self.y[0],
                        np.where(t > self.x[-1], self.offset[-1]+(t-self.x[-1])*self.y[-1], mid))

    def source(self, t):
        lo, hi = 0., float(t)*8
        for _ in range(36):
            mid = (lo + hi) / 2
            if self.output(mid) < t:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    def frames(self, count, fps):
        # Output timestamps nearest to each input frame, bounded at both ends.
        edges = self.output((np.arange(count-1) + 0.5) / fps)
        total = max(1, round(float(self.output(count / fps)) * fps))
        return np.searchsorted(edges, np.arange(total) / fps, side="right")


FORMATS = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "mov"}


def audio(file):
    path = media.source(file, tuple(FORMATS))
    args = ["-protocol_whitelist", "file", "-f", FORMATS[Path(path).suffix.lower()], "-i", path]
    probe = media.run([media.FFPROBE, "-v", "error", *args, "-select_streams", "a:0", "-show_entries",
                       "stream=index:format=duration", "-of", "json"], 30)
    info = json.loads(probe.stdout or "{}")
    duration = float(info.get("format", {}).get("duration", 0))
    if probe.returncode or not info.get("streams") or not 0 < duration <= 86400:
        raise ValueError("Expected local audio with a known duration up to one day")
    return args, duration


def attacks(samples):
    """Spectral flux at 10 ms hops with local noise rejection and peak suppression."""
    if len(samples) < 480 or not np.isfinite(samples).all():
        raise ValueError("Invalid or very short audio")
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(samples, (240, 240)), 480)[::120]
    flux = []
    last = np.zeros(241)
    for i in range(0, len(windows), 1024):
        spectrum = np.sqrt(np.abs(np.fft.rfft(windows[i:i+1024] * np.hanning(480))))
        flux.extend(np.maximum(np.diff(spectrum, axis=0, prepend=last[None]), 0).sum(axis=1))
        last = spectrum[-1]
    strength = np.array(flux)
    floor = np.convolve(np.pad(strength, 20), np.ones(41)/41, "valid")
    peaks = np.flatnonzero((strength > floor*1.6) & (strength > strength.max()*0.06))
    used = np.zeros(len(strength), bool)
    selected = []
    for i in peaks[np.argsort(-strength[peaks])]:
        if not used[i]:
            used[max(0, i-14):i+15] = True
            selected.append(round((int(i)+1)/100, 2))
    hits = sorted(selected)
    intervals = np.diff(hits)
    bpm = None
    if len(intervals) >= 3:
        period = np.median(intervals)
        if np.mean(abs(intervals-period) < 0.05) >= 0.6:
            bpm = round(float(60/period), 1)
    return {"accents": hits, "estimated_bpm": bpm}


def beats(file, start=0., seconds=60.):
    args, duration = audio(file)
    if not (0 <= start < duration and 0 < seconds <= 600):
        raise ValueError("Select up to 600 seconds inside the music")
    r = media.run([media.FFMPEG, "-nostdin", "-v", "error", *args, "-ss", str(start), "-t", str(seconds),
                   "-map", "0:a:0", "-ac", "1", "-ar", "12000", "-f", "f32le", "-"], 120, binary=True)
    if r.returncode:
        raise ValueError("Could not decode the audio")
    return {"start": start, "duration": duration, **attacks(np.frombuffer(r.stdout, "<f4"))}


def snap(keys, offset, length, clock, accents, tolerance, fps):
    """Move interior keys only. Keep the ordering, endpoints and tracked paths intact."""
    keys = sorted(keys, key=lambda k: k.t)
    moves = []
    for i in range(1, len(keys)-1):
        key = keys[i]
        when = float(clock.output(offset + key.t))
        if not accents or not 0 < key.t < length:
            continue
        beat = min(accents, key=lambda t: abs(t-when))
        if abs(beat-when) > tolerance:
            continue
        local = round(clock.source(beat)*fps)/fps - offset
        if max(0, keys[i-1].t) < local < min(length, keys[i+1].t):
            keys[i] = key.model_copy(update={"t": local})
            moves.append({"from": round(when, 4), "accent": beat, "to": round(float(clock.output(offset+local)), 4)})
    return keys, moves
