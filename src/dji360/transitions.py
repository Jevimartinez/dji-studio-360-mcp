"""DJI Studio's native Basic transition library and cut inspector."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal, get_args

from . import draft, effects, framing, gui, playback, studio_ui as ui, timeline
from .playback import Player

Preset = Literal["slide_left", "slide_up", "zoom_out", "stretch_right", "stretch_left",
                 "twist_roll_right", "zoom_in_01", "slide_right_01", "slide_down_01", "roll_left_01"]
NAMES = get_args(Preset)
LABELS = ("slide", "slide", "zoomout", "stretchright", "stretchleft",
          "twistroll", "zoomin", "slide", "slide", "roll")
RESOURCES = ("TR_ShotMoveLeftN", "TR_ShotMoveUpN", "TR_ShotZoomOutN", "TR_StretchOffRightN",
             "TR_StretchOffLeftN", "TR_ShotMoveRotationRightN", "TR_ShotZoomInN",
             "TR_ShotMoveRightN", "TR_ShotMoveDownN", "TR_ShotMoveRotationLeftN")
Action = Literal["list", "favorites", "retry", "download", "preview", "add", "select", "duration", "remove", "reset", "apply_all"]


def catalog(lines, image):
    """Match the entire three-column layout. Direction arrows are unreliable in OCR."""
    if len(lines) != 11 or not any(gui.matches("basic transitions", t) for t, _ in lines):
        raise gui.StudioError("Open the top of Studio's Basic transition list")
    result = {}
    gray = image.convert("L")
    for idx, name in enumerate(NAMES):
        x, y = 141+92*(idx % 3), 128+112*(idx // 3)
        labels = [t.casefold() for t, r in lines if abs(r[0]-x) <= 3 and abs(r[1]-y-87) <= 4]
        if len(labels) != 1 or not labels[0].startswith(LABELS[idx]):
            raise gui.StudioError("Unrecognized transition layout or label")
        icon = gray.crop((x+58, y+59, x+74, y+75))
        white = sum(icon.histogram()[150:])
        if white < 12:
            ready = True
        elif (30 <= white <= 100 and sum(icon.crop((4, 10, 12, 14)).histogram()[150:]) >= 10
              and sum(icon.crop((6, 1, 10, 7)).histogram()[150:]) >= 6):
            ready = False
        else:
            raise gui.StudioError("Cannot determine whether a transition needs downloading")
        result[name] = {"ready": ready, "center": (x+40, y+40), "download": (x+66, y+67)}
    return result


def split_notice(lines):
    """Exclude only the known network status line, keeping every tile caption mandatory."""
    notices = [(title, box) for title, box in lines if gui.matches("transition network", title)]
    if not notices:
        return lines, None
    if len(notices) != 1:
        raise gui.StudioError("Ambiguous transition network status")
    _, (left, top, right, bottom) = notices[0]
    if not (195 <= left < 255 and 448 <= top <= 454 and 315 <= right < 375 and 457 <= bottom <= 466):
        raise gui.StudioError("Unexpected transition network notice position")
    return [line for line in lines if line != notices[0]], notices[0][1]


def retry_point(st, image, notice):
    x, y, right, bottom = notice
    words = st.ocr((135, 90, 423, 584), 3, image=image, words=True)
    buttons = [box for word, box in words if gui.matches("transition retry", word)]
    if len(buttons) == 1:
        a, b, c, d = buttons[0]
        if (x+50 <= a < c <= right+2 and y-2 <= b < d <= bottom+2 and abs(c-right) <= 3
                and sum(r > 160 and g < 100 and blue < 120 for r, g, blue in
                        (image.getpixel((u, v))[:3] for u in range(a, c) for v in range(b, d))) >= 25):
            return ui.center(buttons[0])
    raise gui.StudioError("Cannot verify the transition Retry button")


def cached(preset):
    resource = RESOURCES[NAMES.index(preset)]
    config = draft.DJI_ROOT / "transition" / resource / "config.json"
    return config.is_file() and config.resolve() == config.absolute()


def panel_state(st, pid):
    state = ui.editor(st, pid)
    tabs = [i for i, _ in ui.controls(st) if i.get("panel") == "transitions" and i.get("selected")]
    overlay = st.by_id("playerOverlay")
    if (overlay is None or len(tabs) != 1 or tabs[0]["box"] != (290, 38, 312, 79)
            or st.rel(overlay)[0] < 420 or st.s != .4):
        raise gui.StudioError("Expected the expanded transition library at 100% Windows scaling")
    return state


def read_library(st, pid):
    state = panel_state(st, pid)
    image = st.shot()
    lines, notice = split_notice(st.ocr((135, 90, 423, 584), 3, image=image))
    result = catalog(lines, image)
    if ui.editor(st, pid) != state:
        raise gui.StudioError(ui.STALE)
    return result, notice, image


def library(st, pid):
    return read_library(st, pid)[0]


def open_basic(st, player, before):
    pid = player.pid
    ui.panel(st, pid, "transitions")
    panel_state(st, pid)
    check(player, before)
    image = st.shot()
    if effects.favorites_selected(image):
        effects.sidebar_button(st, image, "effect favorites", 110)
        point = effects.sidebar_button(st, image, "collapsed transitions", 154)
        check(player, before)
        panel_state(st, pid)
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(1)
    check(player, before)
    return read_library(st, pid)


def browse(st, player, before, action):
    pid = player.pid
    origin = player.frame()
    if action == "favorites":
        ui.panel(st, pid, "transitions")

        def guard():
            panel_state(st, pid)
            check(player, before)

        report, _ = effects.favorites_page(st, player, guard)
        return report
    items, notice, image = open_basic(st, player, before)
    if action == "retry" and notice:
        point = retry_point(st, image, notice)
        current, current_notice, image = read_library(st, pid)
        if (current != items or current_notice != notice or retry_point(st, image, notice) != point
                or player.frame() != origin):
            raise gui.StudioError(ui.STALE)
        check(player, before)
        st._send(st.hwnd, *point, hover=.15)
        for _ in range(12):
            time.sleep(.5)
            check(player, before)
            items, pending, _ = read_library(st, pid)
            if not pending:
                break
        else:
            raise gui.StudioError("Studio still reports a network error. Cached transitions remain available.")
    check(player, before)
    if player.frame() != origin:
        raise gui.StudioError(ui.STALE)
    return {"presets": {k: {"ready": i["ready"] and cached(k), "resource": r}
                        for (k, i), r in zip(items.items(), RESOURCES)},
            "network_notice": bool(notice and action != "retry"),
            "status": "unchanged" if action == "retry" and not notice else "verified",
            "timeline_frame": origin}


def target(summary, left, right, action, transition_id):
    rows = timeline.tracks(summary)
    if len(rows) != 1 or any(c["type"] != "PanoramaVideo" for c in rows[0]):
        raise gui.StudioError("Use one visible OSV track")
    clips = rows[0]
    matches = [i for i, (a, b) in enumerate(zip(clips, clips[1:]))
               if (a["clip_id"], b["clip_id"]) == (left, right) and a["timeline"][1] == b["timeline"][0]]
    if (not left or not right or left == right or len(matches) != 1
            or len({c["clip_id"] for c in clips}) != len(clips)):
        raise ValueError("Confirm two adjacent clip IDs without a gap")
    idx = matches[0]
    current = clips[idx].get("transition_out")
    if action in ("add", "preview"):
        if current or transition_id is not None:
            raise ValueError("Use a cut without a transition for add or preview")
    elif not current or not current["linked"] or not transition_id or current["id"] != transition_id:
        raise ValueError("Confirm the outgoing transition ID from dji_read_project")
    return idx, current


def confirmed(old, new, idx, action, preset=None, seconds=None):
    before, after = deepcopy(old), deepcopy(new)
    a = timeline.tracks(before)[0][idx].pop("transition_out", None)
    if not timeline.tracks(after) or len(timeline.tracks(after)[0]) <= idx:
        return False
    b = timeline.tracks(after)[0][idx].pop("transition_out", None)
    if before != after:
        return False
    if action == "remove":
        return a is not None and b is None
    if not b or not b.get("linked") or not b.get("id") or not b.get("seconds"):
        return False
    if action == "duration":
        return bool(a) and b == dict(a, seconds=seconds)
    return action == "add" and not a and b["resource"] == RESOURCES[NAMES.index(preset)]


def summary(pid):
    return draft.summarize(draft.load(pid)[1])


def outlined(image, x, top):
    gray = image.crop((x-10, top-3, x+11, top+68)).convert("L")
    return all(sum(gray.getpixel((u, v)) > 200 for u in range(21)) >= 8 for v in (0, 70))


def cut(st, clips, idx, player):
    if player.scale != 1:
        raise gui.StudioError("Set Windows scaling to 100%")
    boxes, active = framing.selection(st, clips, player.scale)
    x, top, _, _ = boxes[idx+1]
    if x-boxes[idx][0] < 85:
        raise gui.StudioError("Zoom in to separate the two clip headers")
    return x-22, top, active


def inspector(st, clips, idx, player, transition):
    x, top, active = cut(st, clips, idx, player)
    if (active or not outlined(st.shot(), x, top)
            or transition["resource"] not in RESOURCES):
        return None
    left = st.rel(st.by_id("playerOverlay"))[2]
    items = [(i, c) for i, c in ui.controls(st) if i["enabled"] and i["box"][0] > left
             and 65 < i["box"][1] < 390 and i["role"] in ("Edit", "Slider")]
    fields = [c for i, c in items if i["role"] == "Edit" and i["box"][0]-left == 216
              and i["box"][1] == 163 and i.get("value") == f'{transition["seconds"]:.1f}s']
    sliders = [i for i, _ in items if i["role"] == "Slider" and i["box"][0]-left == 90
               and i["box"][1] == 169 and i.get("value") == transition["seconds"]]
    if len(fields) != 1 or len(sliders) != 1 or len(items) != 2:
        return None
    lines = st.ocr((left+10, 37, left+295, 204), 3)
    if not all(any(gui.matches(k, t) for t, _ in lines) for k in ("transitions", "duration", "apply all")):
        return None
    label = LABELS[RESOURCES.index(transition["resource"])]
    if not any(t.casefold().startswith(label) and abs(r[0]-left-90) <= 3 and abs(r[1]-134) <= 4
               for t, r in lines):
        return None
    return fields[0]


def check(player, before):
    player.check()
    if player.running() or summary(player.pid) != before:
        raise gui.StudioError(ui.STALE)


def select(st, clips, idx, player, transition, before):
    for offset in (0, 4, -5, None):
        field = inspector(st, clips, idx, player, transition)
        check(player, before)
        if field is not None:
            return field
        if offset is not None:
            x, top, _ = cut(st, clips, idx, player)
            st.click(x+offset, top+32)
            time.sleep(.65)
    raise gui.StudioError("Cannot verify the transition outline and duration inspector")


def tile(st, player, before, preset, download):
    pid = player.pid
    item = open_basic(st, player, before)[0][preset]
    if not item["ready"]:
        if not download:
            raise ValueError("This preset needs a download. Request download=true with permission")
        if library(st, pid)[preset] != item or cached(preset):
            raise gui.StudioError(ui.STALE)
        check(player, before)
        st.click(*item["download"])
        for _ in range(8):
            time.sleep(2.5)
            try:
                item = library(st, pid)[preset]
            except gui.StudioError:
                continue
            if item["ready"] and cached(preset):
                break
    if not item["ready"] or not cached(preset):
        raise gui.StudioError("Studio did not confirm the requested transition in its cache")
    check(player, before)
    return item


def preview(st, player, before, idx, preset):
    """Play a native sample at a confirmed cut without dragging it onto the track."""
    pid = player.pid
    origin = player.frame()
    edge = round(timeline.tracks(before)[0][idx]["timeline"][1] * player.fps)
    if origin != edge or player.indicator is None:
        raise ValueError("Show the timeline playhead and seek to the confirmed cut before preview")
    item = tile(st, player, before, preset, False)
    center = item["center"]
    handle = st.rel(player.indicator)
    items, _, image = read_library(st, pid)
    playback.ruler_position(handle, image.size)
    check(player, before)
    if (items[preset] != item or effects.selected_sample(image, *center) or not cached(preset)
            or player.frame() != origin or st.rel(player.indicator) != handle):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *center, hover=.15)
    try:
        previous = None
        for _ in range(45):
            time.sleep(.12)
            if ui.editor(st, pid) != player.state:
                raise gui.StudioError(ui.STALE)
            if player.indicator.IsEnabled or not effects.selected_sample(st.shot(), *center):
                previous = None
                continue
            current = player.frame()
            if previous is not None and current > previous and player.running():
                _, image = st.player()
                sample_frame = player.frame()
                if (player.indicator.IsEnabled or st.rel(player.indicator) != handle
                        or not effects.selected_sample(st.shot(), *center)
                        or image.convert("L").getextrema()[1] < 5):
                    raise gui.StudioError("Cannot verify the transition preview image")
                break
            previous = current
        else:
            raise gui.StudioError("Cannot verify transition playback at this cut")
    finally:
        if (ui.editor(st, pid) == player.state and not player.indicator.IsEnabled
                and st.rel(player.indicator) == handle and summary(pid) == before):
            playback.return_to_timeline(st, pid)
            restored = Player(st, pid)
            check(restored, before)
            # The timecode can show the cut while the slider still reports the sample frame.
            if restored.indicator is None or st.rel(restored.indicator) != handle:
                raise gui.StudioError(ui.STALE)
            restored.move(origin)
    check(player, before)
    if player.frame() != origin or st.rel(player.indicator) != handle:
        raise gui.StudioError("Check the timeline after leaving the transition preview")
    return {"status": "verified", "preset": preset, "sample_frame": sample_frame,
            "timeline_frame": origin}, image


def validate(action, left, right, preset, transition_id, seconds, download):
    if action not in get_args(Action):
        raise ValueError("Unknown transition command")
    if action in ("list", "favorites", "retry", "download") and any(
            v is not None for v in (left, right, transition_id)):
        raise ValueError("Library commands take no clip or transition IDs")
    if action == "download" and not download:
        raise ValueError("Confirm the download with download=true")
    if action == "preview" and download:
        raise ValueError("Preview requires an installed transition")
    if action in ("add", "download", "preview"):
        if preset not in NAMES:
            raise ValueError("Choose a Basic transition preset")
    elif preset is not None or download:
        raise ValueError("Only add, preview and download accept a preset")
    if action == "duration":
        if seconds is None or not .1 <= seconds <= 1.5 or round(seconds, 1) != seconds:
            raise ValueError("Use 0.1 to 1.5 seconds in tenths")
    elif seconds is not None:
        raise ValueError("Use duration separately to adjust the length")


def validate_all(clips, ids, existing, source):
    if (len(clips) < 3 or ids != [c["clip_id"] for c in clips] or len(set(ids)) != len(ids)
            or any(a["timeline"][1] != b["timeline"][0] for a, b in zip(clips, clips[1:]))
            or clips[-1].get("transition_out")):
        raise ValueError("Confirm all clip IDs in order on one contiguous track of at least three shots")
    effects = [c["transition_out"] for c in clips if c.get("transition_out")]
    if (existing != [t["id"] for t in effects] or len(set(existing)) != len(existing)
            or not all(t.get("linked") for t in effects)):
        raise ValueError("Confirm every existing transition ID in timeline order, including the source")
    if (source["resource"] not in RESOURCES or not .1 <= source["seconds"] <= 1.5
            or any(b-a < source["seconds"] for a, b in (c["timeline"] for c in clips))):
        raise ValueError("Select a Basic transition that fits every clip")


def all_confirmed(before, after, idx):
    old, new = deepcopy(before), deepcopy(after)
    if len(timeline.tracks(new)) != 1:
        return False
    clips, saved = timeline.tracks(old)[0], timeline.tracks(new)[0]
    if len(clips) != len(saved):
        return False
    source = clips[idx]["transition_out"]
    seen = set()
    for i, (a, b) in enumerate(zip(clips[:-1], saved[:-1])):
        a.pop("transition_out", None)
        t = b.pop("transition_out", None)
        if (not t or not t.get("id") or t["id"] in seen or t != dict(source, id=t["id"])
                or (i == idx and t != source)):
            return False
        seen.add(t["id"])
    return old == new


def apply_all(st, player, clips, idx, before, result):
    if all_confirmed(before, before, idx):
        return {**result, "status": "unchanged"}
    pid = player.pid
    backup = str(draft.backup(pid))
    for attempt in range(2):
        if attempt and (st.dialogs() or st.overlay() or summary(pid) != before):
            break
        if inspector(st, clips, idx, player, result["transition_out"]) is None:
            raise gui.StudioError(ui.STALE)
        left = st.rel(st.by_id("playerOverlay"))[2]
        buttons = [ui.center(r) for name, r in st.ocr((left+10, 37, left+295, 204), 3)
                   if gui.matches("apply all", name)]
        if len(buttons) != 1 or abs(buttons[0][0]-left-229) > 5 or abs(buttons[0][1]-105) > 3:
            raise gui.StudioError("Cannot verify Apply to all in the transition inspector")
        check(player, before)
        st._send(st.hwnd, *buttons[0], hover=.16)
        # Some builds consume the initial click as hover. A toast indicates acceptance.
        time.sleep(.4)
        if st.dialogs() or st.overlay():
            break
        time.sleep(2)
    for _ in range(30):
        time.sleep(.5)
        try:
            after = summary(pid)
        except (ValueError, OSError):
            continue
        if st.dialogs() or after == before:
            continue
        if all_confirmed(before, after, idx):
            player.check()
            return {**result, "backup": backup, "status": "verified",
                    "transitions": [c["transition_out"] for c in timeline.tracks(after)[0][:-1]]}
        break
    raise gui.StudioError(f"Unconfirmed Apply to all. Check every cut before retrying. Backup: {backup}")


def change(st, pid, action="list", left=None, right=None, preset=None, transition_id=None,
           seconds=None, download=False, clip_ids=None, transition_ids=None):
    validate(action, left, right, preset, transition_id, seconds, download)
    if action != "apply_all" and (clip_ids is not None or transition_ids is not None):
        raise ValueError("Only apply_all accepts clip_ids and transition_ids")
    player = Player(st, pid)
    if player.running():
        raise gui.StudioError("Pause Studio before using transitions")
    before = summary(pid)
    if action in ("list", "retry", "favorites"):
        return browse(st, player, before, action)
    if action == "download":
        origin = player.frame()
        installed = cached(preset)
        tile(st, player, before, preset, True)
        if player.frame() != origin:
            raise gui.StudioError(ui.STALE)
        return {"status": "unchanged" if installed else "verified", "preset": preset,
                "resource": RESOURCES[NAMES.index(preset)], "timeline_frame": origin}
    idx, current = target(before, left, right, action, transition_id)
    clips = timeline.tracks(before)[0]
    result = {"left_clip_id": left, "right_clip_id": right, "transition_out": current}
    if action == "apply_all":
        validate_all(clips, clip_ids, transition_ids, current)
    if action == "reset":
        if current["resource"] not in RESOURCES:
            raise ValueError("Use reset only on a known Basic transition")
        # The reset icon can change the display without saving until the next unrelated edit.
        action, seconds = "duration", .9
    cut(st, clips, idx, player)
    if action == "preview":
        return preview(st, player, before, idx, preset)
    if action == "add":
        item = tile(st, player, before, preset, download)
        framing.select(st, pid, left)
    else:
        if action == "duration" and seconds > min(b-a for a, b in
                                                  (c["timeline"] for c in clips[idx:idx+2])):
            raise ValueError("Choose a duration within both clips")
        select(st, clips, idx, player, current, before)
        if action == "apply_all":
            return apply_all(st, player, clips, idx, before, result)
        if action == "select" or (action == "duration" and seconds == current["seconds"]):
            return {**result, "status": "verified" if action == "select" else "unchanged"}
    backup = str(draft.backup(pid))
    if action == "add":
        if library(st, pid)[preset] != item:
            raise gui.StudioError(ui.STALE)
        x, top, active = cut(st, clips, idx, player)
        check(player, before)
        if active != [idx]:
            raise gui.StudioError(ui.STALE)
        ui._drag(st, st.hwnd, item["center"], (x, top+34))
    else:
        if action == "remove":
            if not gui._user32.PostMessageW(st.hwnd, 7, 0, 0):
                raise gui.StudioError("Cannot focus the Studio timeline")
            time.sleep(.4)
        field = inspector(st, clips, idx, player, current)
        check(player, before)
        if field is None:
            raise gui.StudioError(ui.STALE)
        if action == "duration":
            ui.enter(st, field, f"{seconds:.1f}")
        else:
            if field.HasKeyboardFocus or st.overlay():
                raise gui.StudioError("Cannot delete while a field or popup is active")
            for msg, param in ((256, 0x1530001), (257, 0xC1530001)):
                if not gui._user32.PostMessageW(st.hwnd, msg, 46, param):
                    raise gui.StudioError(f"Unconfirmed Delete. Inspect Studio. Backup: {backup}")
                time.sleep(.12)
    for _ in range(30):
        time.sleep(.5)
        try:
            after = summary(pid)
        except (ValueError, OSError):
            continue
        if confirmed(before, after, idx, action, preset, seconds):
            player.check()
            return {**result, "transition_out": timeline.tracks(after)[0][idx].get("transition_out"),
                    "backup": backup, "status": "verified"}
        if after != before:
            break
    raise gui.StudioError(f"Unconfirmed transition change. Inspect the cut before retrying. Backup: {backup}")
