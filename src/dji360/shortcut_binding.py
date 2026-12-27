"""Preview and confirm one native custom shortcut in Spanish DJI Studio."""
from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Literal

from . import draft, gui, preferences, shortcut_map as sm, shortcuts as sk, studio_ui as ui

Custom = Literal["custom_1", "custom_2"]
RED = (242, 36, 67)
DIM = (86, 45, 53)
KEYS = {c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"}
KEYS.update(space=32, home=36, end=35, left=37, up=38, right=39, down=40,
            delete=46, backspace=8)


def validate(page, slot, profile, key, confirm, revision):
    if (profile not in ("custom_1", "custom_2") or page not in sk.PAGES
            or slot not in dict(sk.slots(page))):
        raise ValueError("Select an active custom profile and a slot from dji_shortcuts")
    if key != "clear" and key not in KEYS:
        raise ValueError("Expected A-Z, 0-9, space, home, end, left, up, right, down, delete, backspace or clear")
    if type(confirm) is not bool or (confirm and not re.fullmatch("[0-9a-f]{64}", revision or "")
                                    or not confirm and revision is not None):
        raise ValueError("Preview first, then confirm with that expected_revision")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def cells(card, page):
    # Qt can round subpixel antialiasing differently after reopening the dialog.
    # Preserve the shape and brightness bands of every glyph, including modifiers.
    levels = [(v+16)//32 for v in range(256)]
    return {name: hashlib.sha256(sk.key_image(card, box).convert("L").point(levels).tobytes()).hexdigest()
            for name, box in sk.slots(page)}


def focused(card, page):
    return [slot for slot, (x, y, r, b) in sk.slots(page)
            if all(card.getpixel(pt) == RED for pt in
                   [(x, y+12), (r-1, y+12), (x+42, y), (x+42, b-1)])]


def footer(st, card):
    y = card.height-38
    lines = st.ocr((365, y-17, 580, y+18), 3, contrast=True, image=card)
    color = card.getpixel((391, y))
    expected = [("Cancelar", 528)]
    if color == RED:
        expected.append(("Guardar", 424))
    if (color not in (RED, DIM) or len(lines) != len(expected)
            or any(not any(t == text and abs(ui.center(r)[0]-x) <= 5 and abs(ui.center(r)[1]-y) <= 4
                           for t, r in lines) for text, x in expected)):
        raise gui.StudioError("Cannot verify Save and Cancel in Spanish Studio")
    return color == RED


def send_key(hwnd, key):
    # Only the verified AppOverlay window receives these messages.
    vk = KEYS[key]
    code = 1 | (gui._user32.MapVirtualKeyW(vk, 0) << 16)
    if 33 <= vk <= 46:
        code |= 1 << 24
    if not gui._user32.PostMessageW(hwnd, 0x100, vk, code):
        raise gui.StudioError("Studio did not receive the shortcut")
    try:
        time.sleep(.08)
    finally:
        if not gui._user32.PostMessageW(hwnd, 0x101, vk, code | 0xC0000000):
            raise gui.StudioError("Check shortcut input in Studio")


def prompt(st, state, origin, card, kind):
    current = ui.identity(st)
    a, b = origin
    im = st.shot()
    buttons = sorted(i["box"] for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"])
    if (current[:-1] != state[:-1] or current[-1] != state[-1]+((a, b, a+600, b+card.height),)
            or len(buttons) != 2 or kind not in ("discard", "conflict")):
        raise gui.StudioError("Unexpected shortcut prompt. Inspect Studio")
    left, right = buttons
    x, y = ui.center(left)
    area = (x-65, y-120, x+170, y-19)
    title = [t for t, _ in st.ocr(area, 3, image=im)]
    labels = st.ocr((left[0]-4, y-15, right[2]+4, y+15), 3, image=im, contrast=True)
    discard = kind == "discard"
    expected = "Cambiosnoguardados" if discard else "Conflictodeatajosdeteclado"
    cx, cy = ui.center(state[-1][0])
    if (abs(x+52-cx) > 2 or abs(y-cy-49) > 18
            or left != (x-44, y-14, x+44, y+14) or right != (x+60, y-14, x+148, y+14)
            or not "".join(title).startswith(expected) or im.getpixel((right[0]+5, y)) != RED
            or [t for t, _ in sorted(labels, key=lambda p: p[1][0])]
            != ["Cancelar", "Cancelar" if discard else "Sobrescribir"]
            or ui.identity(st) != current):
        raise gui.StudioError("Cannot identify the shortcut prompt. Inspect Studio")
    # Both buttons in the Spanish unsaved-changes prompt say Cancelar.
    st._send(state[2], *ui.center(right if discard else left), hover=.15)
    time.sleep(.85)
    return im.crop((x-75, y-130, x+180, y+20))


def sheet(st, state, page, profile, stored=None):
    result = {}
    for tab in [p for p in sk.PAGES if p != page]+[page]:
        origin, card = sk.visit(st, state, tab, profile)
        rows = sk.rows(st, tab, card)
        if not rows or (stored is not None and not sm.matches(rows, tab, stored)):
            raise gui.StudioError("Cannot identify all keyboard rows")
        result[tab] = cells(card, tab)
    return result, origin, card


def current_card(st, state, page, profile, origin):
    x, y, tab, active, im = sk.read(st, state)
    a, b = origin
    if (x-28, y-64, tab, active) != (a, b, page, profile):
        raise gui.StudioError(ui.STALE)
    return im.crop((a, b, a+600, b+sk.HEIGHTS[sk.PAGES.index(page)]))


def select(st, state, page, profile, slot, origin, original):
    x, y, _, _ = dict(sk.slots(page))[slot]
    a, b = origin
    previous = current_card(st, state, page, profile, origin)
    prior = focused(previous, page)
    if (len(prior) > 1 or slot in prior or cells(previous, page) != original
            or ui.identity(st) != state):
        raise gui.StudioError(ui.STALE)
    st._send(state[2], a+x+68, b+y+12, hover=.15)
    time.sleep(.45)
    locked = False
    if ui.identity(st) != state:
        im = st.shot()
        cx, cy = a+300, b+sk.HEIGHTS[sk.PAGES.index(page)]//2
        lines = st.ocr((cx-94, cy-16, cx+96, cy+16), 3, image=im)
        locked = [t for t, _ in lines] == ["Nosepuedeeditarelatajo"]
        for _ in range(12):
            if ui.identity(st) == state:
                break
            time.sleep(.3)
    card = current_card(st, state, page, profile, origin)
    # A locked row can leave the preceding editable field selected.
    # Only the verified toast permits this, and no key is sent in that case.
    active = focused(card, page)
    valid = active in ([], prior) if locked else active == [slot]
    if cells(card, page) != original or footer(st, card) or not valid:
        raise gui.StudioError("Cannot verify exclusive focus in the requested field")
    return None if locked else card


class Session:
    """Recheck the editor, paused project and complete maps at write boundaries."""

    def __init__(self, st, pid, profile):
        self.st, self.pid, self.profile = st, pid, profile
        self.player = sk.Player(st, pid)
        if self.player.scale != 1 or self.player.running():
            raise gui.StudioError("Pause at 100% Windows scaling")
        self.owner, self.frame = self.player.state[1], self.player.frame()
        self.doc = draft.load(pid)[1]
        self.summary = draft.summarize(self.doc)
        self.expected = sm.read()
        self.guard()

    def guard(self):
        preferences.check_idle(self.pid, self.owner, self.summary)
        if (sk.saved() != self.profile or draft.load(self.pid)[1] != self.doc
                or sm.read() != self.expected):
            raise gui.StudioError("Check the open project and saved keyboard profiles with dji_shortcuts")

    def start(self, page):
        self.guard()
        ui.open_settings(self.st, "shortcuts")
        state = ui.identity(self.st)
        if state[1] != self.owner or state[3] != (self.pid,) or not state[2] or len(state[-1]) != 1:
            raise gui.StudioError("Expected the Studio shortcuts overlay")
        keys, origin, card = sheet(self.st, state, page, self.profile, self.expected[self.profile])
        if footer(self.st, card) or focused(card, page):
            raise gui.StudioError("Expected a clean keyboard dialog")
        return state, keys, origin, card

    def close(self, state, page, origin, expected_cells, *, save_as=None):
        st = self.st
        card = current_card(st, state, page, self.profile, origin)
        dirty = footer(st, card)
        save = save_as is not None
        if cells(card, page) != expected_cells or (save and not dirty):
            raise gui.StudioError(ui.STALE)
        self.guard()
        if ui.identity(st) != state:
            raise gui.StudioError(ui.STALE)
        st._send(state[2], origin[0]+(424 if save else 528), origin[1]+card.height-38, hover=.15)
        time.sleep(.85)
        if dirty and not save:
            prompt(st, state, origin, card, "discard")
        if save:
            self.expected = save_as
        ui.editor(st, self.pid)
        self.player.check()
        self.guard()
        if self.player.running() or self.player.frame() != self.frame:
            raise gui.StudioError("Check playback and the keyboard profile before retrying")


def proposed(key):
    if key == "clear":
        return None
    if key == "delete":
        return "Del"
    return key.capitalize()


def change(st, pid, page, slot, profile, key, confirm=False, expected_revision=None):
    validate(page, slot, profile, key, confirm, expected_revision)
    session = Session(st, pid, profile)
    maps = session.expected
    name = sm.SLOTS[page][slot]
    target = {**maps, profile: {**maps[profile], name: proposed(key)}}
    state, before, origin, card = session.start(page)
    row = next(item for item in sk.rows(st, page, card) if item["slot"] == slot)
    result = dict(page=page, profile=profile, key=key, command=name.replace("%20", " "),
                  previous_key=maps[profile][name], requested_key=target[profile][name], **row)
    images = [card]
    box = dict(sk.slots(page))[slot]
    status = "unchanged"
    staged = before
    if row["assigned"] or key != "clear":
        field = select(st, state, page, profile, slot, origin, before[page])
        if field is None:
            status = "locked"
        else:
            session.guard()
            field = current_card(st, state, page, profile, origin)
            if (focused(field, page) != [slot] or cells(field, page) != before[page]
                    or ui.identity(st) != state):
                raise gui.StudioError(ui.STALE)
            if key == "clear":
                x, y = box[0]+106, box[1]+12
                if field.getpixel((x, y)) != (98, 98, 98):
                    raise gui.StudioError("Cannot verify the clear button")
                st._send(state[2], origin[0]+x, origin[1]+y, hover=.15)
            else:
                send_key(state[2], key)
            time.sleep(.9)
            if ui.identity(st) != state:
                images.append(prompt(st, state, origin, card, "conflict"))
                status = "conflict"
            new = current_card(st, state, page, profile, origin)
            after = cells(new, page)
            if after != before[page]:
                status = "unexpected" if status == "conflict" else "preview"
                images.append(new)
                staged, origin, new = sheet(st, state, page, profile)
                expected = {**before, page: {**before[page], slot: after[slot]}}
                if (target == maps or staged != expected or after != staged[page] or not footer(st, new)
                        or sk.assigned(sk.key_image(new, box)) != (key != "clear")):
                    status = "unexpected"
                if status == "preview":
                    result["expected_revision"] = digest(
                        [pid, session.owner, profile, page, slot, key, maps, before, staged])

    save = confirm and status == "preview" and result["expected_revision"] == expected_revision
    session.close(state, page, origin, staged[page], save_as=target if save else None)
    if staged != before:
        state, observed, origin, final = session.start(page)
        session.close(state, page, origin, observed[page])
        if observed != (staged if save else before):
            raise gui.StudioError("Cannot verify all 45 bindings. Inspect the active custom profile")
        if save:
            images[-1] = final
    if status == "unexpected" or (confirm and not save):
        raise gui.StudioError("Shortcut preview changed or was rejected. Check the map and preview again")
    return dict(result, status="verified" if save else status, changed=save,
                saved_key=session.expected[profile][name]), images


def check_fields(st, state, page, profile, origin, card):
    """Focus each slot once, with no keyboard input and no profile changes."""
    if profile not in ("custom_1", "custom_2") or sk.saved() != profile:
        raise gui.StudioError("Select a custom profile before checking editable fields")
    if footer(st, card) or focused(card, page):
        raise gui.StudioError("Expected a clean keyboard dialog")
    original = cells(card, page)
    rows = sk.rows(st, page, card)
    if not rows:
        raise gui.StudioError("Cannot identify the keyboard rows")
    for row in rows:
        field = select(st, state, page, profile, row["slot"], origin, original)
        row["editable"] = field is not None
    final = current_card(st, state, page, profile, origin)
    if footer(st, final) or cells(final, page) != original:
        raise gui.StudioError("Shortcut page changed during the focus check")
    return rows
