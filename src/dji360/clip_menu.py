"""Verified context-menu actions for a selected clip on a visible OSV track."""
from __future__ import annotations

import time

from . import draft, framing, gui, studio_ui as ui, timeline
from .playback import Player

ROWS = ("copy properties", "paste properties", "replace clip", "delete clip",
        "export selected clips", "show in media", "extract audio")


def menu_item(lines, command):
    hits = {name: [box for text, box in lines if gui.matches(name, text)] for name in ROWS}
    if command not in ROWS or len(hits[command]) != 1 or any(len(r) > 1 for r in hits.values()):
        raise gui.StudioError("Cannot identify a unique clip menu command")
    rows = [r[0] for r in hits.values() if r]
    if len(rows) < 5 or any(a[3] >= b[1] for a, b in zip(rows, rows[1:])):
        raise gui.StudioError("Unexpected clip context menu")
    return hits[command][0]


def index_of(summary, clip_id):
    rows = timeline.tracks(summary)
    if len(rows) != 1 or any(c["type"] != "PanoramaVideo" for c in rows[0]):
        raise gui.StudioError("Use one populated OSV track")
    hits = [i for i, c in enumerate(rows[0]) if c["clip_id"] == clip_id]
    if len(hits) != 1:
        raise ValueError("Confirm the clip ID from dji_read_project")
    return hits[0]


def invoke(st, pid, old, clip_id, command):
    index = index_of(old, clip_id)
    clips = timeline.tracks(old)[0]
    framing.select(st, pid, clip_id)
    player = Player(st, pid)
    boxes, selected = framing.selection(st, clips, player.scale)
    if selected != [index] or player.running() or draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    x, _, right, bottom = boxes[index]
    point = (x+right)//2, bottom+round(21*player.scale)
    player.check()
    frame = player.frame()
    st.right_click(*point)
    time.sleep(.65)
    state = ui.identity(st)
    dialogs = st.dialogs()
    if (state[:-1] != player.state[:-1] or len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"):
        raise gui.StudioError("Expected Studio's clip context menu")
    area = st.rel(dialogs[0])
    image = st.shot()
    box = menu_item(st.ocr(area, 3, image=image), command)
    if image.crop(box).convert("L").getextrema()[1] < 155:
        raise gui.StudioError("Studio disabled this clip command")
    if (ui.identity(st) != state or draft.summarize(draft.load(pid)[1]) != old
            or player.frame() != frame):
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *ui.center(box), hover=.06)
    time.sleep(.85)
    return player
