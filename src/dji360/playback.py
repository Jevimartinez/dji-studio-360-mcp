"""Operate the native timeline player using controls on the Studio window only."""
from __future__ import annotations

import math
import time
from typing import Literal

from . import draft, gui, studio_ui as ui

Command = Literal["timeline", "status", "play", "pause", "seek", "step", "start", "end", "previous_cut", "next_cut"]


def timing(summary):
    num, den = summary["fps"] or (0, 1)
    if num <= 0 or den <= 0:
        raise gui.StudioError("Unknown timeline frame rate")
    fps = num / den
    edges = {round(t * fps) for track in summary["tracks"] for clip in track["clips"] for t in clip["timeline"]}
    if not edges or max(edges) <= 0:
        raise gui.StudioError("Use a nonempty timeline")
    return fps, sorted(edges | {0})


def target(command, frame, seconds, current, fps, edges):
    if command == "seek":
        if (frame is None) == (seconds is None):
            raise ValueError("Seek requires either frame or seconds")
        if seconds is not None:
            if not math.isfinite(seconds) or seconds < 0:
                raise ValueError("Use nonnegative seconds")
            frame = round(seconds * fps)
    elif command == "step":
        if frame is None or seconds is not None:
            raise ValueError("Step requires a signed frame count")
        frame += current
    elif frame is not None or seconds is not None:
        raise ValueError("Only seek and step accept a position")
    elif command == "start":
        frame = 0
    elif command == "end":
        frame = edges[-1]
    elif command == "previous_cut":
        frame = max((x for x in edges if x < current), default=0)
    elif command == "next_cut":
        frame = next((x for x in edges if x > current), edges[-1])
    elif command not in ("timeline", "status", "play", "pause"):
        raise ValueError("Unknown player command")
    if frame is not None and not 0 <= frame <= edges[-1]:
        raise ValueError(f"Outside the timeline (0 to {edges[-1]})")
    return frame


def playing(image, point, scale):
    """Distinguish the pause bars from the play triangle. Reject unknown layouts."""
    x, y = point
    d = round(12 * scale)
    icon = image.crop((x-d, y-d, x+d, y+d)).convert("L")
    for row in (d-1, d, d+1):
        bits = [icon.getpixel((i, row)) > 160 for i in range(2*d)]
        if bits[0] or bits[-1] or sum(bits) < 5*scale:
            continue
        runs = sum(b and not a for a, b in zip(bits, bits[1:]))
        if runs in (1, 2):
            return runs == 2
    raise gui.StudioError("Cannot identify the Studio play/pause button")


def arrow(st, slider, right):
    if not slider.HasKeyboardFocus or st.overlay():
        raise gui.StudioError("Studio slider lost focus")
    vk = 39 if right else 37
    lp = (gui._user32.MapVirtualKeyW(vk, 0) << 16) | 0x1000001
    for event, param in ((256, lp), (257, lp | 0xc0000000)):
        if not gui._user32.PostMessageW(st.hwnd, event, vk, param):
            raise gui.StudioError("Cannot step the Studio slider")


def visible_players(st):
    return [c.Name for c in st.children() if c.Name in ("editor_render", "mediaPreview_render")
            and c.NativeWindowHandle and gui._user32.IsWindowVisible(c.NativeWindowHandle)]


def ruler_point(controls, size):
    indicators = [i for i, c in controls if c.ClassName.startswith("FrameIndicator_")]
    if len(indicators) != 1 or indicators[0]["role"] != "Button" or indicators[0]["enabled"]:
        raise gui.StudioError("Cannot verify the inactive timeline playhead")
    return ruler_position(indicators[0]["box"], size)


def ruler_position(box, size):
    left, top, right, bottom = box
    width, height = size
    x = (left+right)//2
    if not (right-left == 9 and 82 <= x < width-10 and height-600 <= top <= height-150
            and 0 <= height-bottom <= 40):
        raise gui.StudioError("Show the timeline playhead at 100% Windows scaling")
    return x, top+5


def indicator(controls):
    hits = [c for i, c in controls if c.ClassName.startswith("FrameIndicator_") and i["role"] == "Button"]
    if len(hits) > 1:
        raise gui.StudioError("Cannot identify a unique timeline playhead")
    return hits[0] if hits else None


def return_to_timeline(st, pid):
    state = ui.editor(st, pid)
    players = visible_players(st)
    if players == ["editor_render"]:
        # Library previews reuse editor_render but disable the timeline playhead.
        handle = indicator(ui.controls(st))
        if handle is None or handle.IsEnabled:
            return
    if players not in (["mediaPreview_render"], ["editor_render"]) or st.s != .4:
        raise gui.StudioError("Use a single preview at 100% Windows scaling")
    before = draft.summarize(draft.load(pid)[1])
    timing(before)
    size = st.shot().size
    point = ruler_point(ui.controls(st), size)
    if (ruler_point(ui.controls(st), size) != point or visible_players(st) != players
            or ui.editor(st, pid) != state):
        raise gui.StudioError(ui.STALE)
    st.click(*point)
    for _ in range(20):
        time.sleep(.1)
        if ui.editor(st, pid) != state:
            raise gui.StudioError(ui.STALE)
        if visible_players(st) == ["editor_render"]:
            handle = indicator(ui.controls(st))
            if handle is None or not handle.IsEnabled:
                continue
            if draft.summarize(draft.load(pid)[1]) != before:
                raise gui.StudioError(ui.STALE)
            return
    raise gui.StudioError("Studio did not return to the timeline player")


class Player:
    def __init__(self, st, pid):
        self.st, self.pid = st, pid
        self.state = ui.editor(st, pid)
        self.scale = st.s / 0.4  # Studio.s is relative to 240 DPI.
        self.fps, self.edges = timing(draft.summarize(draft.load(pid)[1]))
        controls = ui.controls(st)
        self.indicator = indicator(controls)
        sliders = [c for i, c in controls if i["enabled"] and i["role"] == "Slider"
                   and c.ClassName.startswith("PlayerSlider_")]
        if len(sliders) != 1:
            raise gui.StudioError("Cannot locate the timeline slider")
        self.slider = sliders[0]
        self.range = self.slider.GetRangeValuePattern()
        self.box = st.rel(self.slider)
        x, y = ui.center(self.box)
        self.button = x, y + round(27*self.scale)
        self.check()

    def check(self):
        if (ui.editor(self.st, self.pid) != self.state or self.st.rel(self.slider) != self.box
                or not self.slider.IsEnabled or self.slider.IsOffscreen):
            raise gui.StudioError(ui.STALE)
        if (visible_players(self.st) != ["editor_render"]
                or self.indicator is not None and not self.indicator.IsEnabled):
            raise gui.StudioError("Use dji_player with command=timeline to leave the source or library preview")

    def frame(self):
        return round(self.range.Value)

    def running(self):
        return playing(self.st.shot(), self.button, self.scale)

    def toggle(self, want):
        self.check()
        if self.running() == want:
            return
        self.st.click(*self.button)
        for _ in range(12):
            time.sleep(.1)
            if self.running() == want:
                return
        raise gui.StudioError("Studio did not confirm the requested player state")

    def move(self, goal):
        """Click close to the goal, then correct rounding with focused slider arrows."""
        if self.frame() == goal:
            return
        self.check()
        left, top, right, bottom = self.box
        inset = round(6*self.scale)
        x = left + inset + round((right-left-2*inset) * goal / self.edges[-1])
        self.st.click(x, (top+bottom)//2)
        time.sleep(.2)
        for _ in range(48):
            here = self.frame()
            if here == goal:
                return
            if (not self.slider.HasKeyboardFocus or self.st.overlay() or abs(goal-here) > 48
                    or self.st.rel(self.slider) != self.box):
                break
            arrow(self.st, self.slider, goal > here)
            for _ in range(10):
                time.sleep(.025)
                if self.frame() != here:
                    break
            if self.frame() == here:
                break
        if self.frame() != goal:
            raise gui.StudioError(f"Requested frame {goal}, Studio reports {self.frame()}. Check the saved timeline.")


def playback(st, pid, command, frame=None, seconds=None):
    if command == "timeline":
        if frame is not None or seconds is not None:
            raise ValueError("Returning to the timeline takes no position")
        return_to_timeline(st, pid)
    player = Player(st, pid)
    before = player.frame()
    goal = target(command, frame, seconds, before, player.fps, player.edges)
    if command in ("play", "pause"):
        player.toggle(command == "play")
    elif goal is not None:
        if player.running():
            raise gui.StudioError("Pause before navigating")
        player.move(goal)
    player.check()
    running, after = player.running(), player.frame()
    if (goal is not None and (running or after != goal)) or (command in ("play", "pause") and running != (command == "play")):
        raise gui.StudioError(f"Unexpected playback state at frame {after}")
    return {"command": command, "playing": running, "frame": after, "seconds": after/player.fps,
            "fps": player.fps, "end_frame": player.edges[-1], "previous_frame": before}
