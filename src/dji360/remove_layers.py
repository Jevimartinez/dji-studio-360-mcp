"""Preview and verify one Studio Delete action on a selection of titles or sounds."""
from __future__ import annotations

import hashlib
import json
import time

from . import audio_layers, clip_menu, draft, gui, studio_ui as ui, timeline, titles
from .playback import Player


def plan(before, nodes, ids):
    if not isinstance(ids, list) or len(ids) < 2 or before["markers"]:
        raise ValueError("Select two or more clips in a project without markers")
    timeline.layer_video(before)
    rows = before["tracks"]
    audio_layers.indices([t["clips"] for t in rows], ids)
    selected = set(ids)
    kinds = {c["type"] for t in rows for c in t["clips"] if c["clip_id"] in selected}
    if kinds not in ({"TextClip"}, {"AudioClip"}):
        raise ValueError("Delete only a group of titles or only independent audio segments")
    roots = [n for n in nodes.values() if n["__type__"] == "Draft"]
    if len(roots) != 1 or roots[0].get("tracks") != [t["id"] for t in rows]:
        raise gui.StudioError("Cannot verify the original project tracks")
    root = roots[0]
    expected = nodes.copy()
    empty, removed = [], []
    for row in rows[1:]:
        tid = row["id"]
        track = nodes.get(tid, {})
        links = track.get("clips", [])
        if (track.get("__type__") != "Track" or track.get("type") != row["type"]
                or [link["id"] for link in links] != [c["clip_id"] for c in row["clips"]]):
            raise gui.StudioError("Check the original track and clip IDs")
        keep = []
        for link in links:
            key = link["id"]
            if key not in selected:
                keep.append(link)
                continue
            clip = nodes.get(key, {})
            if (clip.get("parent_id") != tid or clip.get("__type__") not in kinds
                    or clip.get("time_range") != [link.get("s", 0), link["e"]]):
                raise gui.StudioError("Cannot confirm ownership and timing of the selection")
            removed.append(key)
        if keep:
            expected[tid] = dict(track, clips=keep)
        else:
            empty.append(tid)
            del expected[tid]
    if removed != ids:
        raise gui.StudioError("Cannot match the complete selection to the saved layers")
    expected[root["id"]] = dict(root, tracks=[tid for tid in root["tracks"] if tid not in empty])
    expected = clip_menu.discard_clips(expected, ids)
    return expected, dict(clip_ids=ids, clip_type=next(iter(kinds)), removed_track_ids=empty)


def change(st, pid, clip_ids, confirm=False, expected_revision=None):
    player = Player(st, pid)
    frame = player.frame()
    original = draft.load(pid)[1]
    nodes = timeline.history_nodes(original)
    before = draft.summarize(original)
    expected, details = plan(before, nodes, clip_ids)

    def check():
        titles.check(player, before)
        if (player.scale != 1 or player.frame() != frame or st.overlay() or st.dialogs()
                or timeline.select_layer(st, player, before, None)["clip_ids"] != clip_ids):
            raise gui.StudioError("Pause and select only the requested group at 100% scaling")
        if (any(c.HasKeyboardFocus for i, c in ui.controls(st) if i["role"] == "Edit")
                or draft.load(pid)[1] != original or player.frame() != frame):
            raise gui.StudioError(ui.STALE)
        titles.check(player, before)

    check()
    payload = json.dumps([pid, nodes, frame, details], sort_keys=True, allow_nan=False)
    revision = hashlib.sha256(payload.encode()).hexdigest()
    if not confirm:
        return dict(details, status="preview", frame=frame, expected_revision=revision)
    if revision != expected_revision:
        raise gui.StudioError("Preview the selection again and pass its expected_revision")
    backup = str(draft.backup(pid))
    if not gui._user32.PostMessageW(st.hwnd, 7, 0, 0):
        raise gui.StudioError("Cannot focus the Studio timeline")
    time.sleep(.45)
    check()
    try:
        for msg, param in ((256, 0x1530001), (257, 0xC1530001)):
            if not gui._user32.PostMessageW(st.hwnd, msg, 46, param):
                raise gui.StudioError("Studio did not accept Delete")
            time.sleep(.12)
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            time.sleep(.4)
            saved = draft.load(pid)[1]
            current = timeline.history_nodes(saved)
            if current == nodes:
                continue
            if (current != expected or not timeline.saved_editor(st, pid, player.state, saved, deadline)
                    or player.frame() != frame or player.running()):
                break
            return dict(details, status="verified", frame=frame, backup=backup)
        raise gui.StudioError("Unconfirmed removal")
    except Exception as exc:
        raise gui.StudioError(f"Check the remaining tracks before retrying. {exc} Backup: {backup}") from exc
