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
    def __init__(self, doc, summary, clip_id, group_id, frame, fps, setting, value):
        self.doc, self.summary = doc, summary
        self.clip_id, self.frame = clip_id, frame
        self.setting, self.value = setting, value
        self.idx, self.target = player_zoom.resolve(doc, summary, clip_id, frame, group_id, fps)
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

    def check_saved(self, saved):
        return view_input.matches(self.before, self.capture(saved), self.setting, self.value)

    def apply(self, st, player, point, backup, *, expected_box=None):
        controls = framing.switches(st)

        def guard(expected=self.doc):
            # The popup has its own identity checks. player.check requires no open dialog.
            if (player.running() or player.frame() != self.frame or framing.switches(st) != controls
                    or expected_box is not None and st.player()[0] != expected_box
                    or framing.video_selection(st, self.summary, 1)[1] != [self.idx]
                    or draft.load(player.pid)[1] != expected):
                raise gui.StudioError(ui.STALE)

        try:
            player.check()
            guard()
            count = view_input.apply(st, player, point, self.text, self.steps, guard, self.doc,
                                     self.before, self.clip_id, self.target, self.setting, path=self.path)
            if count != len(self.goals):
                raise gui.StudioError("Unexpected number of tracking adjustments")
        except (gui.StudioError, COMError, ValueError, KeyError, IndexError, OSError) as exc:
            raise gui.StudioError(f"Unconfirmed tracking input. Check Studio before retrying. {exc}. Backup: {backup}") from exc
