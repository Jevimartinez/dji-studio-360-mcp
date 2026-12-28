"""Studio's seven constant speed choices in the timeline header."""
from __future__ import annotations

import time

from . import draft, gui, property_speed, studio_ui as ui, timeline
from .clip_badges import Badges

RATES = (.1, .2, .5, 1, 1.5, 2, 10)


def row_matches(text, rate):
    names = ("Slow", "Lento") if rate < 1 else ("Fast", "Rápido") if rate > 1 else ("Normal",)
    # Keep the decimal separator. In this menu 1x and 10x are different commands.
    text = text.casefold().replace(" ", "").replace(",", ".").replace("×", "x")
    return any(text == f"{name.casefold()}{rate:g}x" for name in names)


def choices(st, box, current):
    image = st.shot()
    x, y = box[2], ui.center(box)[1]
    if x+125 > image.width or y < 115 or y+115 > image.height:
        raise gui.StudioError("Make room for the speed menu beside the selected badge")
    points = {}
    for i, rate in enumerate(RATES):
        cy = y+(i-3)*32
        area = x+24, cy-14, x+118, cy+14
        for scale in (7, 6, 4, 8):
            words = st.ocr(area, scale, image=image)
            if len(words) == 1 and row_matches(words[0][0], rate):
                break
        else:
            raise gui.StudioError(f"Cannot identify the {rate:g}x speed menu row")
        rect = words[0][1]
        if abs(rect[0]-x-32) > 3 or abs(ui.center(rect)[1]-cy) > 3:
            raise gui.StudioError("Unexpected speed menu layout")
        mark = image.crop((x+7, cy-8, x+26, cy+8)).convert("L")
        lights = sum(v > 140 for v in mark.tobytes())
        if not (14 <= lights <= 30 if rate == current else lights == 0):
            raise gui.StudioError("The speed menu check mark disagrees with the saved rate")
        points[rate] = ui.center(rect)
    return points


def verified(doc, saved, clips, idx, rate, fps):
    """Compare every saved node, allowing only retiming and the selected audio flag."""
    nodes, after = timeline.history_nodes(doc), timeline.history_nodes(saved)
    if not nodes or nodes.keys() != after.keys():
        return False
    rows = timeline.tracks(draft.summarize(saved))
    if len(rows) != 1:
        return False
    shot = ui.check_retime(clips, rows[0], idx)
    key = clips[idx]["clip_id"]
    track_id = nodes[key]["parent_id"]
    track = nodes[track_id]
    if track["__type__"] != "Track" or [r["id"] for r in track["clips"]] != [c["clip_id"] for c in clips]:
        return False
    speed = property_speed.filter_for(nodes, nodes[key], "SourceRangeFilter")
    start, stop = speed["source_range"]
    if (shot.get("speed", 1) != rate or shot.get("speed_type") != 1
            or after[speed["id"]] != dict(speed, speed=rate, speed_type=1)):
        return False
    expected = nodes.copy()
    expected[speed["id"]] = after[speed["id"]]
    audio = [n for n in nodes.values() if n["__type__"] == "AudioBasicFilter" and n.get("parent_id") == key]
    if len(audio) > 1:
        return False
    if audio:
        sound = audio[0].copy()
        if rate == 1:
            sound.pop("disable", None)
        else:
            sound["disable"] = True
        expected[sound["id"]] = sound
    entries = after[track_id]["clips"]
    if len(entries) != len(clips):
        return False
    updated = []
    ripple = entries[idx]["e"]-track["clips"][idx]["e"]
    for i, (row, current) in enumerate(zip(track["clips"], entries)):
        cid = row["id"]
        a, b = current.get("s", 0), current["e"]
        left, right = row.get("s", 0), row["e"]
        if nodes[cid].get("time_range") != [left, right] or b <= a:
            return False
        if i == idx:
            if a != left or abs(b-a-(stop-start)/rate) > 1e6/fps+2:
                return False
        elif i < idx:
            if [a, b] != [left, right]:
                return False
        elif not any(abs(a-left-delta) <= 2 and abs(b-right-delta) <= 2 for delta in (0, ripple)):
            return False
        changed = dict(row, e=b)
        if a or "s" in row:
            changed["s"] = a
        updated.append(changed)
        expected[cid] = dict(nodes[cid], time_range=[a, b])
    expected[track_id] = dict(track, clips=updated)
    return expected == after


def audio_disabled(data, clip_id):
    return next((bool(n.get("disable")) for n in data["data"]["nodes"]
                 if n["__type__"] == "AudioBasicFilter" and n.get("parent_id") == clip_id), None)


def menu(st, pid, clip_id, rate):
    if rate is not None and (type(rate) not in (int, float) or rate not in RATES):
        raise ValueError(f"Choose one of the speed menu rates {RATES}")
    badges = Badges(st, pid, clip_id)
    clips, idx, doc = badges.clips, badges.idx, badges.doc
    old = badges.clip
    current = old.get("speed", 1)
    if len(timeline.tracks(badges.summary)) != 1 or old.get("speed_type") != 1 or current == 1:
        raise ValueError("Select a retimed constant-speed shot on a single video track")
    player = badges.player
    _, found = badges.open("speed")
    box, expanded = found["speed"]
    if not expanded:
        raise gui.StudioError("Show the full constant speed dropdown on the timeline")
    x, y = box[2]-8, ui.center(box)[1]
    reading = rate is None or rate == current
    backup = None if reading else str(draft.backup(pid))
    if badges.read() != found:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, x, y, hover=.15)
    time.sleep(.65)

    def options():
        state = ui.identity(st)
        dialogs = st.dialogs()
        left, top, right, bottom = state[4]
        if (state[:-1] != player.state[:-1] or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
                or state[-1] != ((0, 0, right-left, bottom-top),)):
            raise gui.StudioError("Expected the timeline speed menu")
        items = choices(st, box, current)
        if (ui.identity(st) != state or player.frame() != badges.frame or player.running()
                or draft.load(pid)[1] != doc):
            raise gui.StudioError(ui.STALE)
        return items

    items = options()
    if options() != items:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *((x, y) if reading else items[rate]), hover=.1)
    time.sleep(.7)
    result = dict(clip_id=clip_id, via="timeline", rates=list(RATES), previous_rate=current)
    if reading:
        if badges.read() != found:
            raise gui.StudioError(ui.STALE)
        return dict(result, status="verified" if rate is None else "unchanged", rate=current,
                    seconds=round(old["timeline"][1]-old["timeline"][0], 3))
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        saved = draft.load(pid)[1]
        if saved == doc:
            time.sleep(.4)
            continue
        player.check()
        if player.running() or not verified(doc, saved, clips, idx, rate, player.fps):
            break
        shot = timeline.tracks(draft.summarize(saved))[0][idx]
        return dict(result, status="verified", rate=rate, seconds=round(shot["timeline"][1]-shot["timeline"][0], 3),
                    backup=backup, frame=player.frame(),
                    audio_filter_disabled=dict(before=audio_disabled(doc, clip_id), after=audio_disabled(saved, clip_id)))
    raise gui.StudioError(f"Unconfirmed speed menu edit. Check the saved clip before retrying. Backup: {backup}")
