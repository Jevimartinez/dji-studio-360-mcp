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


def zoom_target(command, level, before):
    if command == "set":
        if type(level) is not int or not 0 <= level <= 100:
            raise ValueError("Set requires an integer zoom level from 0 to 100")
        return level
    if level is not None or command not in ("status", "in", "out"):
        raise ValueError("Specify a level only for set")
    if command == "status":
        return before
    return min(100, max(0, round(before) + (10 if command == "in" else -10)))


def zoom_path(span, goal):
    """The slider has fewer physical pixels than levels. Its buttons step by ten."""
    for steps in (0, 1, -1, 2, -2):
        start = goal - steps*10
        pixel = round(span*start/100)
        if 0 <= start <= 100 and round(100*pixel/span) == start:
            return pixel, start, steps
    raise gui.StudioError("Cannot reach the requested zoom on this slider")


def zoom(st, pid, command, level):
    state = ui.editor(st, pid)
    items = ui.controls(st)
    _, row = button(items, "split")
    sliders = [(i["box"], c) for i, c in items if i["role"] == "Slider" and i["enabled"]
               and c.ClassName.startswith("LightSlider_") and abs(ui.center(i["box"])[1]-row) <= 2]
    if len(sliders) != 1:
        raise gui.StudioError("Cannot locate the timeline zoom slider")
    box, slider = sliders[0]
    a, b, r, bottom = box
    height = bottom-b
    pattern = slider.GetRangeValuePattern()

    def current():
        # Qt can report 1 as 0.9999999999999999 after two minus clicks.
        return round(pattern.Value, 10)

    before = current()
    if height <= 0 or r-a < 2*height or not 0 <= before <= 100:
        raise gui.StudioError("Unsupported zoom slider geometry")
    goal = zoom_target(command, level, before)

    def check():
        if (ui.editor(st, pid) != state or st.rel(slider) != box or not slider.IsEnabled or slider.IsOffscreen):
            raise gui.StudioError(ui.STALE)

    def step(direction, expected):
        x = r+round(height*.625) if direction > 0 else a-round(height*.625)
        for _ in range(3):
            check()
            if current() != expected:
                raise gui.StudioError(ui.STALE)
            st.click(*ui.check_point((x, row), st.shot().size))
            time.sleep(.35)
            if current() != expected:
                return
            # A magnifier can ignore the first background click after using the slider.
            time.sleep(.4)
            if current() != expected:
                return

    method = "unchanged"
    if command in ("in", "out") and goal != before:
        step(1 if command == "in" else -1, before)
        method = "button"
    if command != "status" and current() != goal:
        # Even with slider focus, Studio can route arrow keys to the playhead.
        offset, start, steps = zoom_path(r-a-height, goal)
        if current() != start:
            check()
            st.click(*ui.check_point((a+round(height/2)+offset, row), st.shot().size))
            time.sleep(.25)
            method = "slider"
        direction = 1 if steps > 0 else -1
        for n in range(abs(steps)):
            expected = start + 10*n*direction
            if current() != expected:
                break
            step(direction, expected)
            method = "slider+button" if method.startswith("slider") else "button"
    check()
    after = current()
    if after != goal:
        raise gui.StudioError(f"Zoom {goal} not confirmed. Studio reports {after}")
    return {"level": after, "previous_level": before, "method": method}


def audio_track(summary, track_id):
    rows = summary["tracks"]
    if (len(rows) not in (1, 2) or rows[0]["type"] != 1 or not rows[0]["clips"]
            or any(c["type"] not in ("VideoClip", "PanoramaVideo") for c in rows[0]["clips"])
            or len(rows) == 2 and (rows[1]["type"] != 2 or not rows[1]["clips"]
                                   or any(c["type"] != "AudioClip" for c in rows[1]["clips"]))):
        raise gui.StudioError("Use one video track with at most one populated soundtrack")
    matches = [t for t in rows if t["id"] == track_id]
    if not track_id or len(matches) != 1:
        raise gui.StudioError("Confirm the track ID from dji_read_project")
    return matches[0]


def paired_speakers(image, top, scale):
    """Match both speaker cones and the note below the video track at 100% scaling."""
    y = top+33
    if scale != 1 or y < 16 or y+84 >= image.height:
        raise gui.StudioError("Show both tracks at 100% Windows scaling")
    strip = image.crop((0, y-8, 70, y+84)).convert("L")
    for center in (8, 84):
        if (sum(strip.getpixel((56, center+i)) > 110 for i in range(-4, 4)) < 7
                or sum(strip.getpixel((50, center+i)) > 110 for i in range(-3, 2)) < 4):
            raise gui.StudioError("Cannot verify both Studio speaker icons")
    # Two stems and a pair of note heads distinguish this row from the video icon.
    if (any(strip.getpixel(pt) < 44 for pt in ((26, 82), (33, 82), (23, 86), (29, 86)))
            or strip.getpixel((28, 83)) > 40):
        raise gui.StudioError("Cannot identify the audio track header")
    return {1: (56, y), 2: (56, y+76)}


def speaker_muted(image, point):
    """Distinguish the cross from sound waves independently of hover brightness."""
    x, y = point
    gray = image.crop((x, y-3, x+6, y+3)).convert("L")
    base = gray.getpixel((1, 3))
    strength = gray.getpixel((0, 3))-base
    if strength > 80:
        outer = [(gray.getpixel((4, v))-base)/strength for v in (0, 5)]
        cross = (gray.getpixel((4, 2))-base)/strength
        if min(outer) > .6 and cross < .6:
            return False
        if max(outer) < .25 and cross > .75:
            return True
    raise gui.StudioError("Cannot distinguish the mute icon from the speaker waves")


def check_pair(image, top, scale, rows):
    points = paired_speakers(image, top, scale)
    if any(speaker_muted(image, points[t["type"]]) != t["muted"] for t in rows):
        raise gui.StudioError("Studio's speaker icons differ from the saved tracks")
    return points


def mute(st, pid, track_id, muted):
    from . import framing

    player = Player(st, pid)
    old = draft.summarize(draft.load(pid)[1])
    track = audio_track(old, track_id)
    result = {"track_id": track_id, "muted": track["muted"] if muted is None else muted, "volume": track["volume"]}
    paired = len(old["tracks"]) == 2
    if not paired and muted == track["muted"]:
        return {**result, "status": "unchanged"}
    video = old["tracks"][0]["clips"]
    headers, _ = framing.selection(st, video, player.scale, allow_flat=True)
    box = headers[0]
    scale = player.scale
    first = 92 if any(c["type"] == "VideoClip" for c in video) else 106
    if abs(box[0]-first*scale) > 5*scale:
        raise gui.StudioError("Scroll to the first clip in the timeline")
    image = st.shot()
    if paired:
        x, y = check_pair(image, box[1], scale, old["tracks"])[track["type"]]
    else:
        x, y = round(56*scale), box[1]+round(32*scale)
    d = round(8*scale)
    area = x-d, y-d, x+d, y+d
    icon = image.crop(area).convert("L")
    if icon.getextrema()[1] < 110:
        raise gui.StudioError("Cannot verify a visible track speaker")
    if muted is None or muted == track["muted"]:
        player.check()
        if draft.summarize(draft.load(pid)[1]) != old:
            raise gui.StudioError(ui.STALE)
        return {**result, "status": "verified" if muted is None else "unchanged"}
    backup = str(draft.backup(pid))
    player.check()
    if (player.running() or draft.summarize(draft.load(pid)[1]) != old
            or framing.selection(st, video, scale, allow_flat=True)[0] != headers
            or paired and check_pair(st.shot(), box[1], scale, old["tracks"])[track["type"]] != (x, y)):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, x, y, hover=.04)
    track["muted"] = muted
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        time.sleep(.4)
        if st.dialogs() or st.overlay():
            continue
        try:
            if draft.summarize(draft.load(pid)[1]) != old:
                continue
        except (ValueError, OSError):
            continue
        player.check()
        after = st.shot()
        if paired:
            check_pair(after, box[1], scale, old["tracks"])
        if after.crop(area).convert("L").tobytes() != icon.tobytes():
            return {**result, "status": "verified", "backup": backup}
    raise gui.StudioError(f"Unconfirmed mute switch. Read the track before retrying. Backup: {backup}")


SWITCHES = ("audio_highlight", "magnet", "snapping", "hover_preview")
Switch = Literal["audio_highlight", "magnet", "snapping", "hover_preview"]


def switch_state(image, point, scale):
    x, y = point
    d = round(10*scale)
    region = image.crop((x-d, y-d, x+d, y+d)).convert("RGB")
    pixels = region.load()
    lit = red = 0
    for a in range(2*d):
        for b in range(2*d):
            r, g, blue = pixels[a, b]
            lit += min(r, g, blue) > 160
            red += r > 165 and g < 95 and blue < 125
    if red >= 15*scale*scale and not lit:
        return True
    if lit >= 15*scale*scale and not red:
        return False
    raise gui.StudioError("Cannot verify a timeline toolbar switch")


def switches(st, scale):
    items = ui.controls(st)
    _, y = button(items, "split")
    sliders = [i["box"] for i, c in items if i["role"] == "Slider" and i["enabled"]
               and c.ClassName.startswith("LightSlider_") and abs(ui.center(i["box"])[1]-y) <= 2]
    if len(sliders) != 1 or abs(sliders[0][2]-sliders[0][0]-76*scale) > 3*scale:
        raise gui.StudioError("Cannot identify the timeline toolbar next to zoom")
    points = {k: (sliders[0][0]-round((214-48*i)*scale), y) for i, k in enumerate(SWITCHES)}
    if points[SWITCHES[0]][0] < 440*scale:
        raise gui.StudioError("Expand the Studio window to show the full timeline toolbar")
    im = st.shot()
    return points, {k: switch_state(im, point, scale) for k, point in points.items()}


def options(st, pid, setting, enabled):
    if (setting is None) != (enabled is None):
        raise ValueError("Provide both a switch and its desired state, or neither to read the toolbar")
    player = Player(st, pid)
    points, current = switches(st, player.scale)
    if setting is None or current[setting] == enabled:
        return {"status": "verified" if setting is None else "unchanged", "switches": current}
    before = draft.summarize(draft.load(pid)[1])
    backup = str(draft.backup(pid))
    player.check()
    if player.running() or switches(st, player.scale) != (points, current):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *points[setting], hover=.04)
    expected = {**current, setting: enabled}
    for _ in range(5):
        time.sleep(.6)
        player.check()
        if switches(st, player.scale) == (points, expected):
            if draft.summarize(draft.load(pid)[1]) == before:
                return {"status": "verified", "previous": current[setting], "switches": expected, "backup": backup}
            break
    raise gui.StudioError(f"Unconfirmed toolbar change. Inspect the timeline before retrying. Backup: {backup}")
