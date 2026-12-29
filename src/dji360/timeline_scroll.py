"""Pan the native timeline without seeking, and fit its full horizontal extent."""
from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Literal

from . import draft, gui, studio_ui as ui, timeline
from .playback import Player

Axis = Literal["horizontal", "vertical"]


@dataclass(frozen=True)
class Bar:
    box: tuple[int, int, int, int]
    offset: int
    length: int

    @property
    def horizontal(self):
        return self.box[3]-self.box[1] == 10

    @property
    def span(self):
        a, b, r, d = self.box
        return (r-a if self.horizontal else d-b)-4

    @property
    def travel(self):
        return self.span-self.length

    def details(self):
        return dict(position_percent=round(100*self.offset/self.travel, 3) if self.travel else 0,
                    travel_pixels=self.travel, offset_pixels=self.offset, thumb_pixels=self.length)

    def gesture(self, target):
        if self.length < 12:
            raise gui.StudioError("Zoom out to expose a larger scrollbar thumb")
        start = self.offset+self.length//2
        end = target+self.length//2
        # Move past the rounded thumb endpoint to clear subpixel scroll offsets.
        if target == 0:
            end -= 5
        elif target == self.travel:
            end += 5
        x, y = ui.center(self.box)
        if self.horizontal:
            return (self.box[0]+2+start, y), (self.box[0]+2+end, y)
        return (x, self.box[1]+2+start), (x, self.box[1]+2+end)


def thumb_edges(values, horizontal):
    # After returning to the start, Studio may leave its left-edge fade over
    # the first thirteen pixels of the thumb. Account for the measured ramp.
    if horizontal:
        values = [round(v*29/(16+i)) if i < 13 and 32 < v < 60 else v
                  for i, v in enumerate(values)]
    hits = [i for i, v in enumerate(values) if v >= 45]
    if (len(hits) < 4 or hits[-1]-hits[0]+1 != len(hits) or max(values) > 160
            or min(values[hits[0]+1:hits[-1]]) < 60):
        raise gui.StudioError("Cannot identify a single timeline scrollbar thumb")
    return hits[0], hits[-1]+1


def measure(image, box):
    """Check both center lines. The thumb brightens from 67 to 89 on hover."""
    x, y, r, b = box
    if not (0 <= x < r <= image.width and 0 <= y < b <= image.height):
        raise gui.StudioError("Show both timeline scrollbars")
    if b-y == 10 and r-x >= 100:
        lines = [image.crop((x+2, j, r-2, j+1)) for j in (y+4, y+5)]
    elif r-x == 10 and b-y >= 100:
        lines = [image.crop((i, y+2, i+1, b-2)) for i in (x+4, x+5)]
    else:
        raise gui.StudioError("Unexpected timeline scrollbar dimensions")
    edges = []
    for line in lines:
        values = line.convert("L").tobytes()
        edges.append(thumb_edges(values, b-y == 10))
    (left, right), (lo, hi) = edges
    if abs(left-lo) > 1 or abs(right-hi) > 1:
        raise gui.StudioError("Conflicting scrollbar edges")
    return Bar(box, min(left, lo), max(right, hi)-min(left, lo))


def layout(st, owner, size):
    """Studio exposes two sibling Qt scrollbars aligned at the lower right."""
    w, h = size
    pairs = []
    for parent in st.children():
        if parent.ProcessId != owner or parent.IsOffscreen:
            continue
        boxes = [st.rel(c) for c in parent.GetChildren()
                 if c.ControlTypeName == "ScrollBarControl" and c.ClassName.startswith("ScrollBar_")
                 and c.ProcessId == owner and not c.IsOffscreen and c.IsEnabled]
        for vertical in boxes:
            if (vertical[0] == w-18 and vertical[2] == w-8 and vertical[3] in (h-18, h-19)
                    and 100 <= vertical[3]-vertical[1] and vertical[1] > 300):
                pairs.extend((box, vertical) for box in boxes if box == (84, h-18, w-18, h-8))
    if len(pairs) != 1:
        raise gui.StudioError("Show the timeline scrollbars at 100% Windows scaling")
    return pairs[0]


class View:
    def __init__(self, st, pid):
        self.st = st
        self.player = Player(st, pid)
        self.frame = self.player.frame()
        self.doc = draft.load(pid)[1]
        if self.player.scale != 1 or self.player.running():
            raise gui.StudioError("Pause on the timeline at 100% Windows scaling")
        self.size = st.shot().size
        self.boxes = layout(st, self.player.state[1], self.size)

    def guard(self):
        p = self.player
        p.check()
        if (p.running() or p.frame() != self.frame or draft.load(p.pid)[1] != self.doc
                or self.st.shot().size != self.size or layout(self.st, p.state[1], self.size) != self.boxes):
            raise gui.StudioError(ui.STALE)

    def read(self):
        self.guard()
        image = self.st.shot()
        return tuple(measure(image, box) for box in self.boxes)

    def report(self, bars):
        current = Player(self.st, self.player.pid)
        visible = current.indicator is not None
        if visible:
            x, _ = ui.center(self.st.rel(current.indicator))
            visible = self.boxes[0][0]-2 <= x < self.boxes[0][2]
        if self.read() != bars:
            raise gui.StudioError(ui.STALE)
        return dict(frame=self.frame, playhead_visible=visible,
                    horizontal=bars[0].details(), vertical=bars[1].details())


def change(st, pid, axis="horizontal", position=None):
    if axis not in ("horizontal", "vertical") or (position is not None and
            (type(position) not in (int, float) or not 0 <= position <= 100)):
        raise ValueError("Choose a timeline scrollbar and a position from 0 to 100 percent")
    view = View(st, pid)
    bars = view.read()
    index = int(axis == "vertical")
    bar = bars[index]
    if position is None:
        return dict(view.report(bars), status="verified")
    goal = round(position*bar.travel/100)
    previous = bar.details()["position_percent"]
    result = dict(axis=axis, requested_percent=position, previous_percent=previous)
    if goal == bar.offset:
        return dict(view.report(bars), status="unchanged", **result)
    gesture = bar.gesture(goal)
    if view.read() != bars:
        raise gui.StudioError(ui.STALE)
    ui._drag(st, st.hwnd, *gesture)
    time.sleep(.5)
    after = view.read()
    moved = after[index]
    if (after[1-index] != bars[1-index] or abs(moved.length-bar.length) > 1
            or abs(moved.offset-goal) > 2 or moved.offset == bar.offset):
        raise gui.StudioError("Cannot confirm the timeline scroll position. Read both scrollbars again.")
    return dict(view.report(after), status="verified", **result)


def fit_level(current, fits):
    """Find the highest integer level whose scrollbar still spans the whole track."""
    low, high = -1, 101
    level = math.floor(current)
    while True:
        if fits(level):
            low = level
        else:
            high = level
        if high-low == 1:
            if low < 0:
                raise gui.StudioError("The timeline still needs scrolling at minimum zoom")
            return low
        if low < 0:
            level = max(0, high-10)
        elif high == 101:
            level = min(100, low+10)
        else:
            level = (low+high)//2


def fit(st, pid, level):
    if level is not None:
        raise ValueError("Omit level when fitting the timeline")
    view = View(st, pid)
    initial = timeline.zoom(st, pid, "status", None)["level"]
    current = initial

    def fits(goal):
        nonlocal current
        view.guard()
        if current != goal:
            result = timeline.zoom(st, pid, "set", goal, expected=current)
            current = result["level"]
        return view.read()[0].travel == 0

    goal = fit_level(initial, fits)
    if not fits(goal):
        raise gui.StudioError("Timeline width changed during zoom")
    bars = view.read()
    if bars[0].travel or timeline.zoom(st, pid, "status", None)["level"] != goal:
        raise gui.StudioError(ui.STALE)
    return dict(view.report(bars), level=goal, previous_level=initial, method="fit")


def divider(view):
    """Match the native split view to the player, timeline toolbar and scrollbar."""
    st = view.st
    w, _ = view.size
    y = view.boxes[1][1]-66
    owner = view.player.state[1]
    matches = [c for parent in st.children() if parent.ProcessId == owner and not parent.IsOffscreen
               for c in parent.GetChildren() if c.ClassName.startswith("SplitView_")
               and c.ProcessId == owner and c.IsEnabled and not c.IsOffscreen
               and st.rel(c) == (8, 34, w-8, y)]
    overlay = st.by_id("playerOverlay")
    if len(matches) != 1 or overlay is None or overlay.ProcessId != owner or overlay.IsOffscreen:
        raise gui.StudioError("Cannot identify the timeline divider")
    left, top, right, bottom = st.rel(overlay)
    _, row = timeline.button(ui.controls(st), "split")
    x = left+(right-left)//4
    if not (8 < left < x < right < w-8 and right-left >= 360 and top == 80
            and bottom == y-58 and row == y+21):
        raise gui.StudioError("Unexpected player or toolbar geometry")
    image = st.shot()
    if image.size != view.size or any(
        abs(image.getpixel((i, j))[0]-level) > 2
        for i in range(x-15, x+16) for j, level in ((y-1, 31), (y, 20), (y+1, 47))
    ):
        raise gui.StudioError("Cannot confirm the timeline divider pixels")
    return x, y


def height(st, pid, pixels=None):
    if pixels is not None and type(pixels) is not int:
        raise ValueError("Use an integer timeline height in pixels")
    before = View(st, pid)
    h = before.size[1]
    x, y = divider(before)
    previous = h-y
    minimum, maximum = 249, h-461
    if not minimum <= previous <= maximum:
        raise gui.StudioError("Unexpected timeline height")
    if pixels is not None and not minimum <= pixels <= maximum:
        raise ValueError(f"Choose a timeline height from {minimum} to {maximum} pixels")
    result = dict(frame=before.frame, previous_pixels=previous, requested_pixels=pixels,
                  minimum_pixels=minimum, maximum_pixels=maximum)
    before.guard()
    if pixels in (None, previous):
        return dict(result, height_pixels=previous, status="verified" if pixels is None else "unchanged")
    zoom = timeline.zoom(st, pid, "status", None)["level"]
    before.guard()
    if divider(before) != (x, y):
        raise gui.StudioError(ui.STALE)
    ui._drag(st, st.hwnd, (x, y), (x, h-pixels))
    time.sleep(.65)
    after = View(st, pid)
    new_x, new_y = divider(after)
    if (after.player.state != before.player.state or after.size != before.size or after.frame != before.frame
            or after.doc != before.doc or new_x != x or new_y == y or abs(h-new_y-pixels) > 1
            or timeline.zoom(st, pid, "status", None)["level"] != zoom):
        raise gui.StudioError("Cannot confirm timeline height. Read it again before continuing.")
    after.guard()
    return dict(result, height_pixels=h-new_y, status="verified")
