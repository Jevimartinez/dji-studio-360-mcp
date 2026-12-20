"""Operate Studio's full-screen timeline overlay, which has its own transport."""
from __future__ import annotations

import math
import time
from typing import Literal

from . import draft, gui, playback, studio_ui as ui

Command = Literal["status", "enter", "play", "pause", "seek", "exit"]


def seek_point(box, scale, frame, end):
    if not 0 <= frame <= end:
        raise ValueError(f"Choose a frame from 0 to {end}")
    x, _, right, _ = box
    inset = round(2*scale)
    span = right-x-2*inset
    offset = math.ceil(frame*span/end)
    if span <= 0 or offset*end >= (frame+1)*span:
        raise ValueError("This frame falls between slider pixels. Exit full screen and use dji_player.")
    return x+inset+offset, ui.center(box)[1]


def verify(st, pid):
    state = ui.identity(st)
    if state[3] != (pid,) or state[2] or state[-1]:
        raise gui.StudioError("Use the requested project alone with no dialogs")
    return state


def control(st, overlay, state):
    if (overlay.ProcessId != state[1] or overlay.Name != "editor_overlay"
            or overlay.AutomationId != "playerOverlay"):
        raise gui.StudioError("Expected the timeline full-screen player")
    items = [c for c in overlay.GetChildren() if c.ClassName.startswith("LightBaseSlider_") and c.IsEnabled]
    if len(items) != 1:
        raise gui.StudioError("No unique full-screen slider")
    return st.rel(items[0])


def change(st, pid, command, frame):
    if (frame is not None) != (command == "seek"):
        raise ValueError("Supply a frame only for seek")
    state = verify(st, pid)
    old = draft.summarize(draft.load(pid)[1])
    fps, edges = playback.timing(old)
    scale = st.s/.4
    overlay = st.fullscreen_overlay()
    if overlay is None:
        player = playback.Player(st, pid)
        if command in ("status", "exit"):
            return {"fullscreen": False, "playing": player.running(), "frame": player.frame()}
        if command != "enter" or player.running() or st.by_id("playerOverlay") is None:
            raise gui.StudioError("Pause in single view and enter full screen first")
        player.check()
        st._send(st.hwnd, player.box[2]-round(20*scale), player.button[1], hover=.06)
        time.sleep(1)
        state = verify(st, pid)
        overlay = st.fullscreen_overlay()
        if overlay is None:
            raise gui.StudioError("Studio did not enter full screen")
    hwnd = overlay.NativeWindowHandle
    box = control(st, overlay, state)
    x, y = ui.center(box)
    button = box[0]-round(22*scale), y
    sliders = [c for c in st.children() if c.ClassName.startswith("PlayerSlider_")]
    if len(sliders) != 1:
        sliders = [c for i, c in ui.controls(st) if i["role"] == "Slider" and c.ClassName.startswith("PlayerSlider_")]
    if len(sliders) != 1:
        raise gui.StudioError("Cannot verify the timeline frame")
    position = sliders[0].GetRangeValuePattern()

    def guard():
        active = st.fullscreen_overlay()
        if (not active or active.NativeWindowHandle != hwnd or verify(st, pid) != state
                or control(st, active, state) != box):
            raise gui.StudioError(ui.STALE)

    def running():
        if not gui._user32.PostMessageW(hwnd, 0x200, 0, (y << 16) | x):
            raise gui.StudioError("Cannot reveal the full-screen controls")
        time.sleep(.35)
        return playback.playing(st._capture(hwnd), button, scale)

    guard()
    if command == "exit":
        # Escape also works with the auto-hidden bottom bar.
        for event, param in ((256, 0x10001), (257, 0xc0010001)):
            if not gui._user32.PostMessageW(st.hwnd, event, 27, param):
                raise gui.StudioError("Studio rejected Escape")
            time.sleep(.06)
        time.sleep(.85)
        if st.fullscreen_overlay() is not None:
            raise gui.StudioError("Studio did not exit full screen")
        player = playback.Player(st, pid)
        result = {"fullscreen": False, "playing": player.running(), "frame": player.frame()}
    else:
        playing = running()
        if command in ("play", "pause") and playing != (command == "play"):
            guard()
            st._send(hwnd, *button, hover=.06)
            time.sleep(.4)
            playing = running()
            if playing != (command == "play"):
                raise gui.StudioError("Studio did not confirm the requested full-screen playback state")
        if command == "seek":
            if playing:
                raise gui.StudioError("Pause before seeking")
            if round(position.Value) != frame:
                point = seek_point(box, scale, frame, edges[-1])
                guard()
                st._send(hwnd, *point, hover=.06)
                time.sleep(.5)
            if round(position.Value) != frame or running():
                raise gui.StudioError(f"Requested frame {frame}, Studio reports {round(position.Value)}")
        guard()
        result = {"fullscreen": True, "playing": playing, "frame": round(position.Value)}
    if draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {**result, "end_frame": edges[-1], "fps": fps}
