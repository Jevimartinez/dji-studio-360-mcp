"""Preview a complete reset of the active custom keyboard profile."""
from __future__ import annotations

import re
import time

from . import gui, shortcut_binding as binding, shortcut_map as sm, studio_ui as ui

DEFAULTS = {"custom_1": "premiere_pro", "custom_2": "final_cut_pro"}


def plan(pid, owner, profile, maps):
    source = DEFAULTS[profile]
    target = {**maps, profile: maps[source].copy()}
    entries = []
    for page, slots in sm.SLOTS.items():
        for slot, name in slots.items():
            previous, new = maps[profile][name], target[profile][name]
            if previous != new:
                entries.append(dict(page=page, slot=slot, command=name.replace("%20", " "),
                                    previous_key=previous, default_key=new))
    for name in sm.EXTRA:
        previous, new = maps[profile][name], target[profile][name]
        if previous != new:
            entries.append(dict(page=None, slot=None, command=name, previous_key=previous, default_key=new))
    result = dict(profile=profile, default_profile=source, scope="global", changes=entries,
                  status="preview" if entries else "unchanged", changed=False)
    if entries:
        result["expected_revision"] = binding.digest(["reset_shortcuts", pid, owner, profile, maps])
    return result, target


def check_button(st, card):
    y = card.height-38
    lines = st.ocr((20, y-17, 127, y+17), 3, image=card, contrast=True)
    if (len(lines) != 1 or lines[0][0].rstrip(".…") not in ("Restablec", "Restablecer")
            or abs(ui.center(lines[0][1])[0]-72) > 5 or abs(ui.center(lines[0][1])[1]-y) > 4
            or card.getpixel((34, y)) != (104, 105, 109) or binding.footer(st, card)
            or binding.focused(card, "player")):
        raise gui.StudioError("Cannot verify the native Reset button in Spanish Studio")


def reset(st, pid, profile, confirm=False, expected_revision=None):
    if (profile not in DEFAULTS or type(confirm) is not bool
            or (confirm and not re.fullmatch("[0-9a-f]{64}", expected_revision or ""))
            or (not confirm and expected_revision is not None)):
        raise ValueError("Preview the active custom profile first, then confirm with its expected_revision")
    session = binding.Session(st, pid, profile)
    result, target = plan(pid, session.owner, profile, session.expected)
    if confirm and result.get("expected_revision") != expected_revision:
        raise gui.StudioError("Shortcut reset preview changed. Inspect the active profile and preview again")
    if not confirm:
        return result

    # Reset is immediate on this build. Never press it to obtain a preview.
    state, before, origin, _ = session.start("player")
    card = binding.current_card(st, state, "player", profile, origin)
    check_button(st, card)
    session.guard()
    if binding.cells(card, "player") != before["player"] or ui.identity(st) != state:
        raise gui.StudioError(ui.STALE)
    st._send(state[2], origin[0]+72, origin[1]+card.height-38, hover=.15)
    time.sleep(1)
    if sm.read() != target or ui.identity(st) != state:
        raise gui.StudioError("Reset was not verified. Inspect the keyboard profiles before retrying")
    session.expected = target
    after, origin, card = binding.sheet(st, state, "player", profile, target[profile])
    check_button(st, card)
    session.close(state, "player", origin, after["player"])
    state, reopened, origin, _ = session.start("player")
    session.close(state, "player", origin, reopened["player"])
    expected = {(item["page"], item["slot"]) for item in result["changes"] if item["page"]}
    observed = {(page, slot) for page, rows in after.items() for slot, key in rows.items()
                if before[page][slot] != key}
    if expected != observed or reopened != after:
        raise gui.StudioError("Studio reset the profile but the visible changes differ. Inspect the shortcut map")
    return dict(result, status="verified", changed=True)
