"""Operate the native Text inspector's RGB fields without using the clipboard."""
from __future__ import annotations

import time

from . import draft, gui, studio_ui as ui, titles


def channels(item, setting):
    return titles.rgb(item["text_style"][setting][:3])


def accepted(before, after, setting, target):
    """Match exactly one color, including Studio's float32 channel rounding."""
    old, new = titles.title(before), titles.title(after)
    values = new["text_style"][setting]
    if (len(values) != len(old["text_style"][setting]) or len(values) < 3
            or not all(abs(v-byte/255) <= 1e-7 for v, byte in zip(values[:3], target))
            or values[3:] != old["text_style"][setting][3:]):
        return False
    style = dict(new["text_style"], **{setting: old["text_style"][setting]})
    track = dict(after["tracks"][1], clips=[dict(new, text_style=style)])
    return dict(after, tracks=[after["tracks"][0], track]) == before


def fields(st, area, expected):
    a, b, r, end = area
    lines = st.ocr((a+4, b+175, a+80, b+217), 3)
    if not any(gui.matches("RGB", text) for text, _ in lines):
        raise gui.StudioError("Set the Studio color picker to RGB mode")
    items = [(i, c) for i, c in ui.controls(st) if i["role"] == "Edit" and a < i["box"][0] < r
             and b < i["box"][1] < end]
    items.sort(key=lambda pair: pair[0]["box"][0])
    if len(items) != 3:
        raise gui.StudioError("Cannot verify all three RGB fields")
    for j, (i, c) in enumerate(items):
        x = a+86+j*54
        if (i["box"] != (x, b+184, x+50, b+208) or not i["enabled"] or c.IsPassword
                or i.get("value") != str(expected[j]) or not c.ClassName.startswith("TextField_")
                or c.GetValuePattern().IsReadOnly):
            raise gui.StudioError("The RGB picker and saved title disagree")
    return items


def change(st, player, before, x, y, setting, target):
    item = titles.title(before)
    stroke = setting == "stroke_color"
    if stroke and not titles.format_value(item, "stroke"):
        raise ValueError("Enable stroke before editing its color")
    frame = player.frame()
    if stroke:
        from .image_controls import scroll_image

        scroll_image(st, player, bottom=True)
        x, y = titles.lower_origin(st, item)
    sy = y+(558 if stroke else 397)
    titles.visible_row(st, sy)
    current = channels(item, setting)
    titles.check(player, before)
    if player.frame() != frame or st.shot().getpixel((x+100, sy))[:3] != current:
        raise gui.StudioError("The title swatch and saved color disagree")
    if target == current:
        return {"status": "unchanged", "title": item}
    backup = str(draft.backup(player.pid))
    if (titles.lower_origin(st, item) if stroke else titles.field(st, item)[1:]) != (x, y):
        raise gui.StudioError(ui.STALE)
    titles.check(player, before)
    st._send(st.hwnd, x+149, sy, hover=.15)
    time.sleep(.65)
    area = x, sy+18, x+256, sy+363

    def guard(data):
        dialogs = st.dialogs()
        if (len(dialogs) != 1 or dialogs[0].ClassName != "QQuickPopupItem"
                or st.rel(dialogs[0]) != area or ui.identity(st) != (*player.state[:-1], (area,))
                or player.frame() != frame or player.running() or titles.read(player.pid) != data):
            raise gui.StudioError(ui.STALE)

    state = before
    for j, value in enumerate(target):
        if current[j] == value:
            continue
        guard(state)
        info, control = fields(st, area, current)[j]
        guard(state)
        st._send(st.hwnd, *ui.center(info["box"]), hover=.12)
        time.sleep(.35)
        guard(state)
        pattern = control.GetValuePattern()
        if not control.HasKeyboardFocus or pattern.Value != str(current[j]):
            raise gui.StudioError("Cannot verify the focused RGB field")
        pattern.SetValue(str(value))
        guard(state)
        if not control.HasKeyboardFocus or pattern.Value != str(value):
            raise gui.StudioError("Cannot verify the entered RGB value")
        st.press_enter()
        current = (*current[:j], value, *current[j+1:])
        for _ in range(20):
            time.sleep(.35)
            saved = titles.read(player.pid)
            if saved != state:
                break
        if not accepted(before, saved, setting, current):
            raise gui.StudioError(f"Unconfirmed title color. Check all three channels. Backup: {backup}")
        state = saved
    guard(state)
    fields(st, area, current)
    guard(state)
    # The swatch opens a new popup on a second click. Dismiss via the Text header.
    st._send(st.hwnd, x+15, 58, hover=.15)
    time.sleep(.65)
    titles.check(player, state)
    if player.frame() != frame or st.shot().getpixel((x+100, sy))[:3] != target:
        raise gui.StudioError(f"Check the final title swatch. Backup: {backup}")
    return {"status": "verified", "title": titles.title(state), "backup": backup}
