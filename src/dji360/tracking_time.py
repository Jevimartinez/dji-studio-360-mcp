"""Translate constant-speed timeline frames to recorded and interpolated Smart Tracking poses."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, pi

from . import gui, property_speed, timeline, tracking_range


@dataclass(frozen=True)
class Between:
    """A presentation time between existing keys. No key is inserted into the path."""

    left: int
    fraction: float
    time_us: int
    ease: int

    def vector(self, values):
        i, t = self.left, self.fraction
        b, c = values[i], values[i+1]
        if self.ease == 1:
            return [x+t*(y-x) for x, y in zip(b, c, strict=True)]
        # Smooth uses the two neighboring slopes on the recorded path.
        # At a recorded endpoint Studio uses zero slope.
        a = values[i-1] if i else c
        d = values[i+2] if i+2 < len(values) else b
        return [v+.5*t*((w-u)+t*((2*u-5*v+4*w-z)+t*(3*(v-w)+z-u)))
                for u, v, w, z in zip(a, b, c, d, strict=True)]


def sample_at(keys, index):
    if isinstance(index, Between):
        return {"p": index.time_us, "v": index.vector([key["v"] for key in keys])}
    return keys[index]


def vector_at(values, index):
    return index.vector(values) if isinstance(index, Between) else values[index]


class TrackingTime:
    def __init__(self, doc, clip, fps):
        self.clip, self.fps = clip, fps
        self.left, self.end = timeline.ranges([clip], fps)[0]
        self.rate = Fraction(1)
        if clip.get("speed_type") == 3:
            raise gui.StudioError("Use constant speed for a Smart Tracking adjustment")
        speed = clip.get("speed", 1)
        if speed == 1:
            return
        if (clip.get("speed_type") != 1 or type(speed) not in (int, float)
                or not .1 <= speed <= 64 or abs(speed-round(speed, 2)) > .00001):
            raise gui.StudioError("Cannot verify a constant rate on the tracked clip")
        nodes = timeline.history_nodes(doc)
        node = nodes.get(clip["clip_id"], {})
        if node.get("__type__") != "PanoramaVideo":
            raise gui.StudioError("Cannot verify the retimed OSV")
        saved = property_speed.filter_for(nodes, node, "SourceRangeFilter")
        start, stop = saved["source_range"]
        if (saved.get("speed_type") != 1 or saved.get("speed") != speed
                or type(start) is not int or type(stop) is not int or not 0 <= start < stop
                or [round(s/1e6, 3) for s in (start, stop)] != [clip["source_in"], clip["source_out"]]
                or abs((stop-start)*fps/1e6/speed-(self.end-self.left)) > 1.001):
            raise gui.StudioError("Cannot reconcile tracking times with the saved speed filter")
        self.origin = start
        self.stop = stop
        self.rate = Fraction(str(round(speed, 2)))

    def bounds(self, group):
        a, b = tracking_range.bounds(self.clip, group, self.fps)
        return tuple(self.left+ceil((x-self.left)/self.rate) for x in (a, b))

    def between(self, frame, group, samples):
        """Resolve only a continuous, frame-aligned interval inside one tracked group."""
        offset = (frame-self.left)*self.rate
        if offset.denominator == 1:
            return None
        first = int(offset)
        lo = max(self.origin, round(group["source_in"]*1e6))
        hi = min(self.stop, round(group["source_out"]*1e6))
        indices = [i for i, key in enumerate(samples) if lo <= key["p"] < hi
                   and abs((key["p"]-self.origin)*self.fps/1e6-first) <= .0005]
        if len(indices) != 1:
            return None
        i, = indices
        ease = samples[i].get("e", 0)
        if ease not in (1, 3):
            return None
        start, stop = (max(0, i-1), min(len(samples), i+3)) if ease == 3 else (i, i+2)
        if i+1 >= len(samples):
            return None
        keys = samples[start:stop]
        for j, key in enumerate(keys, start):
            t = key["p"]
            if not lo <= t < hi or abs((t-self.origin)*self.fps/1e6-(first+j-i)) > .0005:
                return None
        # A discontinuous angle or changing lens can require native wrapping or
        # clipping. Only interpolate continuous poses with a fixed lens.
        if any(a["v"][3:] != b["v"][3:] or any(abs(x-y) >= pi for x, y in zip(a["v"][:3], b["v"][:3]))
               for a, b in zip(keys, keys[1:])):
            return None
        position = self.origin+round(float(offset)*1e6/self.fps)
        return Between(i, float(offset-first), position, ease)

    def source_frame(self, frame, group):
        """Use the 1x frame coordinate expected by the path and sample checks."""
        offset = (frame-self.left)*self.rate
        if offset.denominator != 1:
            lo, hi = self.bounds(group)
            step = self.rate.denominator
            prev = frame-(frame-self.left) % step
            choices = [f for f in (prev, prev+step) if max(lo, self.left) <= f < min(hi, self.end)]
            raise gui.StudioError(f"Studio interpolates this frame. Nearby exact frames in this path: {choices}")
        return self.left+int(offset)

    def verify_sample(self, frame, sample):
        if self.rate == 1:
            return
        position = sample["p"]
        elapsed = (position-self.origin)*self.fps/1e6
        if (not self.origin <= position < self.stop
                or abs(elapsed-float((frame-self.left)*self.rate)) > .0005):
            raise gui.StudioError("The playhead does not match an exact recorded source timestamp")

    def joins(self, paths):
        """Only report deltas with known poses on both adjacent presentation frames."""
        from . import tracking_view as view

        groups = sorted(self.clip["keyframe_groups"], key=lambda g: g["source_in"])
        result = []
        for left, right in zip(groups, groups[1:]):
            frame = self.bounds(right)[0]
            if (not self.left < frame < self.end or self.bounds(left)[1] != frame
                    or abs(left["source_out"]-right["source_in"])*1e6 > 1):
                continue
            poses = []
            for group, f in ((left, frame-1), (right, frame)):
                offset = (f-self.left)*self.rate
                if offset.denominator != 1:
                    break
                a, b = (round(group[k]*1e6) for k in ("source_in", "source_out"))
                keys = [k for k in paths[group["id"]]["keyframes"]
                        if max(a, self.origin) <= k["p"] < min(b, self.stop)
                        and abs((k["p"]-self.origin)*self.fps/1e6-int(offset)) <= .0005]
                if len(keys) != 1:
                    break
                poses.append(view.pose(keys[0]))
            if len(poses) == 2:
                change = {k: round(view.delta(poses[0][k], poses[1][k], k), 3) for k in view.CHANNELS}
                result.append(dict(previous_group=left["id"], next_group=right["id"],
                                   timeline_frame=frame, delta=change))
        return result
