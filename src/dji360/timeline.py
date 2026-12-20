"""Native Studio timeline toolbar with saved-draft verification."""
from __future__ import annotations

import time
from typing import Literal

from . import draft, gui, studio_ui as ui
from .playback import Player

Edit = Literal["undo", "redo", "split", "trim_left", "trim_right", "add_marker", "remove_marker",
               "add_keyframe", "remove_keyframe"]
BUTTONS = {"undo": 0, "redo": 1, "split": 2, "trim_left": 3, "trim_right": 4,
           "add_marker": 5, "remove_marker": 5, "add_keyframe": 6, "remove_keyframe": 6}


def button(items, command):
    row = sorted((i for i, c in items if i["role"] == "Button" and c.ClassName.startswith("TrackToolsButton_")),
                 key=lambda i: i["box"][0])
    if (len(row) != 6 or row[4].get("id") != "trackToolsBar.trackDockCutToRight"
            or row[5].get("id") != "trackToolsBar.markPointButton"):
        raise gui.StudioError("Unexpected Studio toolbar layout")
    points = [ui.center(i["box"]) for i in row]
    x, y = points[0]
    gap = points[1][0] - x
    if gap < 28 or any(abs(a-x-idx*gap) > 2 or abs(b-y) > 1 for idx, (a, b) in enumerate(points)):
        raise gui.StudioError("Unexpected Studio toolbar spacing")
    idx = BUTTONS[command]
    if idx < len(row):
        if not row[idx]["enabled"]:
            raise gui.StudioError("Toolbar command disabled")
        return points[idx]
    # The diamond immediately after the marker is absent from Qt accessibility.
    return points[-1][0] + gap, y


def tracks(summary):
    return [t["clips"] for t in summary["tracks"] if t["clips"]]


def clip_at(summary, frame, fps):
    rows = tracks(summary)
    if len(rows) == 1:
        for i, clip in enumerate(rows[0]):
            left, right = (round(t*fps) for t in clip["timeline"])
            if left <= frame < right and clip["type"] in ("PanoramaVideo", "VideoClip"):
                return i, clip, left, right
    raise gui.StudioError("Use one populated video track with the playhead inside the target clip")


def marks(summary, fps):
    if any(m["seconds"] is None for m in summary["markers"]):
        raise gui.StudioError("Cannot map markers attached to a speed curve")
    return {round(m["seconds"]*fps) for m in summary["markers"]}


def key_positions(clip, fps):
    return sorted(round(k["t"]*fps) for k in clip["keyframes"])


def validate(cmd, summary, frame, fps):
    if cmd not in BUTTONS:
        raise ValueError("Unknown timeline command")
    if cmd in ("undo", "redo"):
        return
    if cmd.endswith("_marker"):
        if (frame in marks(summary, fps)) != (cmd == "remove_marker"):
            raise ValueError("Marker state does not match the requested change")
        return
    _, clip, left, _ = clip_at(summary, frame, fps)
    if cmd.endswith("_keyframe"):
        if (clip.get("view_mode") != "free view" or clip.get("keyframe_groups")
                or clip.get("speed_type") == 3 or clip.get("speed", 1) != 1):
            raise gui.StudioError("Select an untracked normal-speed Free View clip")
        if (frame-left in key_positions(clip, fps)) != (cmd == "remove_keyframe"):
            raise ValueError("Keyframe state does not match the requested change")
    elif frame == left:
        raise ValueError("Move the playhead away from the clip boundary")


def ranges(clips, fps):
    return [tuple(round(t*fps) for t in clip["timeline"]) for clip in clips]


def confirmed(cmd, old, new, frame, fps):
    if cmd in ("undo", "redo"):
        return old != new
    if cmd.endswith("_marker"):
        return marks(old, fps) ^ marks(new, fps) == {frame}
    idx, clip, left, right = clip_at(old, frame, fps)
    rows = tracks(new)
    if len(rows) != 1:
        return False
    expected = ranges(tracks(old)[0], fps)
    actual = ranges(rows[0], fps)
    if cmd.endswith("_keyframe"):
        if actual != expected or clip["clip_id"] != rows[0][idx]["clip_id"]:
            return False
        keys = key_positions(clip, fps)
        if cmd == "add_keyframe":
            keys.append(frame-left)
        else:
            keys.remove(frame-left)
        return sorted(keys) == key_positions(rows[0][idx], fps)
    if cmd == "split":
        expected[idx:idx+1] = [(left, frame), (frame, right)]
        return expected == actual
    # Studio can trim in place or ripple the following clips with the main track magnet.
    delta = frame-left if cmd == "trim_left" else right-frame
    for ripple in (True, False):
        result = expected.copy()
        result[idx] = (left, right-delta) if ripple or cmd == "trim_right" else (frame, right)
        if ripple:
            result[idx+1:] = [(a-delta, b-delta) for a, b in result[idx+1:]]
        if result == actual:
            return True
    return False


def edit(st, pid, command, expected_frame):
    player = Player(st, pid)
    frame, fps = player.frame(), player.fps
    if player.running() or frame != expected_frame:
        raise gui.StudioError("Pause and check the current frame with dji_player before editing")
    old = draft.summarize(draft.load(pid)[1])
    validate(command, old, frame, fps)
    point = button(ui.controls(st), command)
    x, y = point
    d = round(10*player.scale)
    icon = st.shot().crop((x-d, y-d, x+d, y+d)).convert("L")
    if icon.getextrema()[1] < 160:
        raise gui.StudioError("Inactive timeline button. Check the selection and playhead.")
    if command.endswith("_marker"):
        # A small minus in the top right indicates removal for the current selection.
        plus_area = icon.crop((d+round(2*player.scale), d-round(6*player.scale),
                               d+round(4*player.scale), d-round(4*player.scale)))
        if (plus_area.getextrema()[1] < 160) != (command == "remove_marker"):
            raise gui.StudioError("Check selection. Studio distinguishes clip markers from timeline markers.")
    backup = str(draft.backup(pid))
    player.check()
    if (player.running() or player.frame() != frame or button(ui.controls(st), command) != point
            or draft.summarize(draft.load(pid)[1]) != old):
        raise gui.StudioError(ui.STALE)
    st.click(*point)
    deadline = time.monotonic() + 16
    while time.monotonic() < deadline:
        time.sleep(.35)
        try:
            new = draft.summarize(draft.load(pid)[1])
        except (OSError, ValueError):
            continue
        if new == old:
            continue
        if ui.editor(st, pid) != player.state or not confirmed(command, old, new, frame, fps):
            break
        return {"command": command, "status": "verified", "at_frame": frame, "backup": backup,
                "markers": new["markers"], "tracks": [ranges(row, fps) for row in tracks(new)]}
    raise gui.StudioError(f"Unconfirmed {command}. Inspect Studio before retrying. Backup: {backup}")
