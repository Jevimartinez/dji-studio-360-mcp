"""Native Studio clip audio, extraction and independent soundtrack controls."""
from __future__ import annotations

import time
from copy import deepcopy
from typing import Literal

from . import clip_menu, draft, framing, gui, studio_ui as ui
from .playback import Player

Setting = Literal["volume", "fade_in", "fade_out"]


def read(pid):
    return draft.summarize(draft.load(pid)[1])


def target(summary, clip_id, extract=False, *, segments=False, layers=False):
    from . import timeline

    tracks = timeline.layer_rows(summary, 2) if layers and not extract else summary["tracks"]
    if (not extract and tracks and (len(tracks) <= 2 or layers)
            and [t["type"] for t in tracks] == [1]+[2]*(len(tracks)-1) and tracks[0]["clips"]
            and all(c["type"] in ("VideoClip", "PanoramaVideo") for c in tracks[0]["clips"])
            and all(len(t["clips"]) == 1 or segments and t["clips"] for t in tracks[1:])):
        sounds = [c for t in tracks[1:] for c in t["clips"]]
        if all(c["type"] == "AudioClip" and c.get("audio") and not c["audio"]["extracted"] for c in sounds):
            hits = [c for t in tracks for c in t["clips"] if c.get("clip_id") == clip_id]
            if not clip_id or len(hits) != 1:
                raise ValueError("Confirm the exact clip ID from dji_read_project")
            item = hits[0]
            if item.get("speed") != 1:
                raise gui.StudioError("Use a normal-speed clip for mixing")
            if item not in sounds and (not item.get("audio") or item["audio"]["separated"]
                                      or not item.get("file") or item.get("speed_type") not in (0, 1)):
                raise gui.StudioError("Use a video with embedded sound at normal speed")
            return item
    if ([t["type"] for t in tracks] not in ([1], [1, 2])
            or any(len(t["clips"]) != 1 for t in tracks)):
        raise gui.StudioError("Use one flat video with at most its extracted audio track")
    video = tracks[0]["clips"][0]
    if (video["type"] != "VideoClip" or video["timeline"][0] != 0 or video.get("speed_type") != 0
            or video.get("speed") != 1 or not video.get("audio") or not video.get("file")):
        raise gui.StudioError("Use a normal-speed MP4 or MOV at the timeline start")
    if len(tracks) == 1:
        item = video
        if item["audio"]["separated"]:
            raise gui.StudioError("This video has already been separated")
    else:
        item = tracks[1]["clips"][0]
        if (extract or item["type"] != "AudioClip" or not item.get("audio", {}).get("extracted")
                or not video["audio"]["separated"] or item["file"] != video["file"]
                or item["timeline"] != video["timeline"]):
            raise gui.StudioError("Expected a single aligned extracted audio clip")
    if not clip_id or item["clip_id"] != clip_id:
        raise ValueError("Confirm the exact clip ID from dji_read_project")
    if extract and (item["audio"]["muted"] or item["audio"]["volume"] != 100
                    or item["audio"]["fade_in"] or item["audio"]["fade_out"]):
        raise ValueError("Use an unmuted clip with default volume and no fades for extraction")
    return item


def extracted(before, after):
    if len(after["tracks"]) != 2 or len(after["tracks"][1]["clips"]) != 1:
        return False
    expected = deepcopy(before)
    source = expected["tracks"][0]["clips"][0]
    track = after["tracks"][1]
    audio = track["clips"][0]
    if (track["type"] != 2 or track["muted"] or track["volume"] != 1
            or audio["type"] != "AudioClip" or not audio["clip_id"] or audio["clip_id"] == source["clip_id"]
            or audio.get("audio") != dict(source["audio"], extracted=True)
            or any(audio.get(k) != source.get(k) for k in ("file", "source_in", "source_out", "timeline", "speed"))):
        return False
    source["audio"].update(muted=True, separated=True)
    return dict(after, tracks=after["tracks"][:1]) == expected


def check(player, before):
    player.check()
    if player.running() or player.scale != 1 or read(player.pid) != before:
        raise gui.StudioError("Pause and use 100% Windows scaling with an unchanged project")


def wait(player, old, verify, backup):
    for _ in range(40):
        time.sleep(.5)
        try:
            after = read(player.pid)
        except (OSError, ValueError):
            continue
        if after == old:
            continue
        if verify(after):
            player.check()
            return after
        break
    raise gui.StudioError(f"Unconfirmed audio change. Inspect both tracks before retrying. Backup: {backup}")


def header(st):
    bottom = st.rel(st.by_id("playerOverlay"))[3]
    buttons = [i for i, c in ui.controls(st) if i["role"] == "Button" and i["box"][1] > bottom
               and c.ClassName.startswith("IconTextButton_")]
    if len(buttons) != 1 or buttons[0]["enabled"]:
        raise gui.StudioError("Expected one visible video header")
    x, y, r, b = buttons[0]["box"]
    if x != 106 or r-x < 42 or b-y != 14:
        raise gui.StudioError("Scroll to the beginning and zoom in on the flat video")
    return x, y


def selected(image, x, top):
    gray = image.crop((x, top, x+32, top+2)).convert("L")
    return max(sum(gray.getpixel((u, v)) > 200 for u in range(32)) for v in range(2)) >= 25


def select(st, player, old, audio):
    x, y = header(st)
    top = y+81 if audio else y-3
    for _ in range(2):
        check(player, old)
        image = st.shot()
        if selected(image, x, top):
            return x+28, top+29
        st.click(x+28, top+29)
        time.sleep(.7)
    raise gui.StudioError("Cannot verify the selected clip outline")


def extract(st, pid, clip_id):
    before = read(pid)
    target(before, clip_id, extract=True)
    player = Player(st, pid)
    point = select(st, player, before, False)
    backup = str(draft.backup(pid))
    check(player, before)
    st.right_click(*point)
    time.sleep(.65)
    for _ in range(3):
        dialogs = st.dialogs()
        state = ui.identity(st)
        if (state[:-1] != player.state[:-1] or len(dialogs) != 1
                or dialogs[0].ClassName != "QQuickPopupItem"):
            raise gui.StudioError("Expected the selected video's context menu")
        area = st.rel(dialogs[0])
        image = st.shot()
        box = clip_menu.menu_item(st.ocr(area, 3, image=image), "extract audio")
        if image.crop(box).convert("L").getextrema()[1] < 155:
            raise gui.StudioError("Studio disabled Extract audio for this clip")
        if read(pid) != before or ui.identity(st) != state:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *ui.center(box), hover=.1)
        time.sleep(.8)
        if not st.dialogs():
            break
    after = wait(player, before, lambda data: extracted(before, data), backup)
    return {"status": "verified", "video_clip_id": clip_id, "audio_clip": after["tracks"][1]["clips"][0],
            "backup": backup}


def removal_item(lines):
    labels = ("copy properties", "paste properties", "delete clip")
    hits = [[box for text, box in lines if gui.matches(label, text)] for label in labels]
    if (any(len(boxes) != 1 for boxes in hits)
            or any(a[0][3] >= b[0][1] for a, b in zip(hits, hits[1:]))
            or any(gui.matches(label, t) for t, _ in lines for label in clip_menu.ROWS if label not in labels)):
        raise gui.StudioError("Cannot verify the soundtrack context menu")
    return hits[-1][0]


def without_audio(before, row, index):
    expected = deepcopy(before)
    tracks = expected["tracks"]
    tracks[row]["clips"].pop(index)
    if not tracks[row]["clips"]:
        tracks.pop(row)
        for i, t in enumerate(tracks):
            if "track" in t:
                t["track"] = i
    return expected


def confirm_removal(st, player, before, frame, point):
    """Retry once only while Studio still shows the same selected clip and menu."""
    dialogs = st.dialogs()
    state = ui.identity(st)
    if (state[:-1] != player.state[:-1] or len(dialogs) != 1
            or dialogs[0].ClassName != "QQuickPopupItem"):
        raise gui.StudioError("Expected the audio clip context menu")
    area = st.rel(dialogs[0])
    x, y, r, b = area
    if abs(r-x-211) > 3 or abs(b-y-100) > 3 or abs(x-point[0]) > 2 or not y <= point[1] <= b:
        raise gui.StudioError("Unexpected soundtrack menu location or size")
    # The popup can cover the right half of the selection. Compare the
    # exposed left half including both horizontal outlines before retrying.
    exposed = (84, point[1]-30, x-2, point[1]+30)
    previous = None
    for attempt in range(2):
        image = st.shot()
        box = removal_item(st.ocr(area, 3, image=image))
        signature = box, image.crop(exposed).tobytes()
        if (previous is not None and signature != previous
                or image.crop(box).convert("L").getextrema()[1] < 155 or player.frame() != frame
                or player.running() or read(player.pid) != before or ui.identity(st) != state):
            raise gui.StudioError(ui.STALE)
        current = st.dialogs()
        if len(current) != 1 or current[0].ClassName != "QQuickPopupItem" or st.rel(current[0]) != area:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *ui.center(box), hover=.19)
        if attempt:
            return
        time.sleep(.8)
        if not st.dialogs() or read(player.pid) != before:
            return
        previous = signature


def selection(st, player, before, ids):
    if any(t["type"] == 3 for t in before["tracks"]):
        from . import title_range

        return title_range.select(st, player, before, ids)
    return framing.select_ids(st, player.pid, ids, soundtrack=True)


def remove(st, pid, track_id, clip_id, confirm=False):
    from . import timeline

    before = read(pid)
    item = target(before, clip_id, segments=True, layers=True)
    track = timeline.audio_track(before, track_id, layers=True)
    if (track["type"] != 2 or item not in track["clips"] or item["audio"]["extracted"]
            or before["markers"]):
        raise ValueError("Confirm an independent audio segment without markers and its track ID")
    player = Player(st, pid)
    check(player, before)
    result = {"clip_id": clip_id, "track_id": track_id, "timeline": item["timeline"]}
    if not confirm:
        return {**result, "status": "preview"}
    backup = str(draft.backup(pid))
    frame = selection(st, player, before, [clip_id])["frame"]
    controls(st, item)
    check(player, before)
    boxes, active = framing.selection(st, before["tracks"][0]["clips"], 1, allow_flat=True)
    tracks = timeline.layer_rows(before, 2)
    row = tracks.index(track)
    index = track["clips"].index(item)
    if len(tracks) > 2:
        from . import audio_layers
        bands, _ = audio_layers.inspect(st.shot(), boxes, tracks, 1)
    else:
        bands = framing.audio_bands(st.shot(), boxes[0][1]+81, track["clips"])
    position = sum(len(t["clips"]) for t in tracks[1:row])+index
    point = bands[position][0]
    if active or [i for i, (_, selected) in enumerate(bands) if selected] != [position] or player.frame() != frame:
        raise gui.StudioError(ui.STALE)
    st.right_click(*point)
    time.sleep(.65)
    confirm_removal(st, player, before, frame, point)
    expected = without_audio(before, before["tracks"].index(track), index)
    wait(player, before, lambda data: data == expected, backup)
    return {**result, "status": "verified", "backup": backup}


def controls(st, item):
    right = st.rel(st.by_id("playerOverlay"))[2]
    items = [i for i, _ in ui.controls(st) if i["box"][0] > right and 90 < i["box"][1] < 260]
    sliders = [i for i in items if i["role"] == "Slider" and i["enabled"]
               and i["box"] == (right+84, 115, right+239, 155)]
    switches = sorted((i for i in items if i["role"] == "CheckBox" and i["enabled"]),
                      key=lambda i: i["box"][1])
    captions = st.ocr((right+10, 87, right+295, 226), 3)
    audio = item["audio"]
    if (len(sliders) != 1 or sliders[0].get("value") != audio["volume"]
            or not any(gui.matches("volume", t) for t, _ in captions)):
        raise gui.StudioError("Cannot verify the native clip volume slider")
    result = {"volume": sliders[0]["box"]}
    if item["type"] == "AudioClip":
        if len(switches) != 2:
            raise gui.StudioError("Cannot verify the two audio fades")
        for key, y, control in zip(("fade_in", "fade_out"), (162, 190), switches):
            if (control["box"] != (right+253, y, right+277, y+14)
                    or control.get("checked") != (audio[key] > 0)
                    or not any(gui.matches(key, t) for t, _ in captions)):
                raise gui.StudioError("Saved fade differs from the inspector")
            result[key] = control["box"]
    elif switches:
        raise gui.StudioError("Unexpected video audio controls")
    return result


def confirmed(before, after, setting, want, clip_id=None):
    old, new = deepcopy(before), deepcopy(after)
    if clip_id is None:
        clip_id = old["tracks"][-1]["clips"][0]["clip_id"]

    def find(summary):
        return [c.get("audio") for t in summary["tracks"] for c in t["clips"] if c.get("clip_id") == clip_id]

    left, right = find(old), find(new)
    if len(left) != 1 or len(right) != 1 or not left[0] or not right[0]:
        return False
    a, b = left[0], right[0]
    previous, actual = a.pop(setting), b.pop(setting, None)
    if actual is None or actual == previous or old != new:
        return False
    if setting == "volume":
        return actual == want
    return (0 < actual <= 2) if want else actual == 0


def mix(st, pid, clip_id, setting=None, value=None, enabled=None):
    if (setting not in (None, "volume", "fade_in", "fade_out") or
            (setting == "volume") != (value is not None) or
            (setting in ("fade_in", "fade_out")) != (enabled is not None)):
        raise ValueError("Use value with volume or enabled with one fade")
    if value is not None and (type(value) is not int or not 0 <= value <= 100):
        raise ValueError("Use an integer volume from 0 to 100")
    before = read(pid)
    item = target(before, clip_id, segments=True, layers=True)
    separate = item["type"] == "AudioClip"
    if enabled is not None and not separate:
        raise ValueError("Extract audio first to use the fade switches")
    if enabled and item["timeline"][1] - item["timeline"][0] < 4:
        raise ValueError("Leave four seconds for Studio's two fade switches")
    player = Player(st, pid)
    segmented = separate and (len(before["tracks"]) > 2 or len(before["tracks"][1]["clips"]) > 1)
    if segmented:
        selection(st, player, before, [clip_id])
        check(player, before)
    elif separate and not item["audio"]["extracted"]:
        # Keep supporting an already selected soundtrack when its row is scrolled out.
        check(player, before)
        try:
            controls(st, item)
        except gui.StudioError:
            selection(st, player, before, [clip_id])
            check(player, before)
    elif separate:
        select(st, player, before, True)
    else:
        selection(st, player, before, [clip_id])
        check(player, before)
        ui.inspector(st, pid, "audio")
    boxes = controls(st, item)
    current = item["audio"]
    want = value if setting == "volume" else enabled
    if not setting or (current[setting] if value is not None else bool(current[setting])) == want:
        return {"clip_id": clip_id, "status": "verified" if not setting else "unchanged", "audio": current}
    backup = str(draft.backup(pid))
    box = boxes[setting]
    point = (box[0]+6+round(143*value/100), 135) if value is not None else ui.center(box)
    for _ in range(3):
        check(player, before)
        if segmented:
            selected_ids = selection(st, player, before, None)
            if selected_ids["clip_ids"] != [clip_id]:
                raise gui.StudioError(ui.STALE)
            check(player, before)
        elif not separate:
            videos = before["tracks"][0]["clips"]
            active = framing.selection(st, videos, player.scale, allow_flat=True)[1]
            if active != framing.selection_indices(videos, [clip_id]):
                raise gui.StudioError(ui.STALE)
        if controls(st, item) != boxes:
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, *point, hover=.15)
        time.sleep(.8)
        live = [i for i, _ in ui.controls(st) if i["box"] == box]
        if len(live) != 1 or live[0].get("value" if value is not None else "checked") == want:
            break
    after = wait(player, before, lambda data: confirmed(before, data, setting, want, clip_id), backup)
    result = target(after, clip_id, segments=True, layers=True)
    controls(st, result)
    return {"clip_id": clip_id, "status": "verified", "audio": result["audio"], "backup": backup}
