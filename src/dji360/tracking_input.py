"""Absolute Manual Framing entry for Smart Tracking and manual keys in tracking gaps."""
from __future__ import annotations

from _ctypes import COMError

from . import draft, framing, gui, native, player_zoom, studio_ui as ui, tracking_view as view, view_input
from .tracking_time import sample_at


def path_limits(path, sample, setting, goals):
    """Check all stored poses, including the portions hidden by trims or cuts."""
    low, high = framing.FIELDS[setting][2:4]
    origin = view.pose(sample)[setting]
    values = [view.pose(k)[setting] for k in path["keyframes"]]
    minimum, maximum = min(values), max(values)
    for goal in goals:
        shift = goal-origin
        if minimum+shift < low-.00004 or maximum+shift > high+.00004:
            raise gui.StudioError(f"An intermediate or final {setting} would cross a limit on the recorded path")


def targets(sample, setting, value, path=None):
    text, steps = view_input.plan(setting, value)
    current = view.pose(sample)[setting]
    goals = []
    # The path verifier ignores shifts within its uniformity tolerance.
    tolerance = .0002 if path is not None else .00004
    if abs(current-value) > tolerance:
        if steps and abs(current-float(text)) > tolerance:
            goals.append(float(text))
        goals.append(value)
    if path is not None:
        path_limits(path, sample, setting, goals)
    return text, steps, goals


class Entry:
    verify_anchor = None

    def __init__(self, doc, summary, clip_id, group_id, frame, fps, setting, value):
        self.doc, self.summary = doc, summary
        self.clip_id, self.frame = clip_id, frame
        self.setting, self.value = setting, value
        self.idx, self.target = player_zoom.resolve(doc, summary, clip_id, frame, group_id, fps,
                                                    layers=group_id is not None)
        self.path = None
        if group_id is not None:
            if self.target.scope != "tracking_group":
                raise gui.StudioError("Expected the selected tracking path")
            self.path = native.originals(doc, [{"id": group_id}])[group_id]
            node = self.path
        else:
            if self.target.scope != "manual_key":
                raise gui.StudioError("Expected a manual tracking gap key")
            node = next(n for n in doc["data"]["nodes"] if n["id"] == self.target.node_id)
        sample = sample_at(node["keyframes"], self.target.index)
        self.text, self.steps, self.goals = targets(sample, setting, value, self.path)
        self.before = self.capture(doc)

    def capture(self, doc):
        return view_input.capture(doc, self.clip_id, self.target, self.setting, path=self.path)

    def details(self):
        return dict(via="input", edits=len(self.goals), targets=self.goals,
                    previous_value=self.before[0][self.setting], value=self.value)

    def check_saved(self, saved, *, sample=None):
        return view_input.matches(self.before, self.capture(saved), self.setting, self.value)

    def apply(self, st, player, point, backup, *, expected_box=None):
        controls = framing.switches(st)

        def guard(expected=self.doc):
            # The popup has its own identity checks. player.check requires no open dialog.
            if (player.running() or player.frame() != self.frame or framing.switches(st) != controls
                    or expected_box is not None and st.player()[0] != expected_box
                    or framing.layer_selection(st, player, self.summary)[1] != [self.idx]
                    or draft.load(player.pid)[1] != expected):
                raise gui.StudioError(ui.STALE)

        try:
            player.check()
            guard()
            count = view_input.apply(st, player, point, self.text, self.steps, guard, self.doc,
                                     self.before, self.clip_id, self.target, self.setting, path=self.path,
                                     verify_anchor=self.verify_anchor)
            if count != len(self.goals):
                raise gui.StudioError("Unexpected number of tracking adjustments")
        except (gui.StudioError, COMError, ValueError, KeyError, IndexError, OSError) as exc:
            raise gui.StudioError(f"Unconfirmed tracking input. Check Studio before retrying. {exc}. Backup: {backup}") from exc


class CurveEntry(Entry):
    """Use the inspector's displayed angle and independently verify the saved path shift."""

    def __init__(self, doc, summary, clip_id, frame, window, sample, setting, value):
        self.doc, self.summary = doc, summary
        self.clip_id, self.frame = clip_id, frame
        self.setting, self.value, self.window = setting, value, window
        self.intermediate = None
        self.idx = framing.video_index(summary, clip_id)
        group_id = window.group["id"]
        self.target = player_zoom.Target("tracking_group", group_id, None, window.group["active_samples"])
        self.path = native.originals(doc, [{"id": group_id}])[group_id]
        self.text, self.steps, self.goals = targets(sample, setting, value, self.path)
        axis = view.CHANNELS.index(setting)
        self.moving = any(k["v"][axis] != self.path["keyframes"][0]["v"][axis] for k in self.path["keyframes"])
        if self.moving:
            # One displayed angle represents a bin of width 0.1 degrees.
            for error in (-.05, .05):
                path_limits(self.path, sample, setting, [g+error for g in self.goals])
        self.before = self.snapshot(doc, sample)

    def snapshot(self, doc, sample):
        return (view.pose(sample), *self.window.protected(doc, self.clip_id, (self.setting,)))

    def confirmed(self, doc, sample, goal):
        node = native.originals(doc, [self.window.group])[self.target.node_id]
        shifts = view.uniform(self.path, node, (self.setting,))
        if not shifts:
            return False
        expected = goal-self.before[0][self.setting]
        tolerance = .0502 if self.moving else .00004
        if abs(shifts[self.setting]-expected) > tolerance:
            return False
        return view_input.matches(self.before, self.snapshot(doc, sample), self.setting, goal)

    def verify_anchor(self, st, saved, anchor):
        from . import tracking_curve

        node = native.originals(saved, [self.window.group])[self.target.node_id]
        sample = tracking_curve.read_pose(st, self.window, node["keyframes"])
        if not self.confirmed(saved, sample, anchor):
            return False
        self.intermediate = saved
        return True

    def check_saved(self, saved, *, sample=None):
        return sample is not None and self.confirmed(saved, sample, self.value)
