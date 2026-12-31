"""Identify full installed family names in Studio's native title font picker."""
from __future__ import annotations

from copy import deepcopy
import time
from typing import Literal

from . import draft, gui, labels, studio_ui as ui, titles

Action = Literal["list", "select", "favorite", "unfavorite"]


def installed():
    import win32gui

    names = set()
    dc = win32gui.GetDC(0)
    try:
        def collect(font, metrics, kind, context):
            name = font.lfFaceName
            if name and name.isprintable() and not name.startswith("@"):
                names.add(name)
            return 1

        win32gui.EnumFontFamilies(dc, None, collect, None)
    finally:
        win32gui.ReleaseDC(0, dc)
    return names


def families(names):
    result = {}
    for name in names:
        key = labels.key(name)
        if key and key not in ("system", "sistema"):
            result[key] = name if key not in result else None
    return dict(result, system="System", sistema="System")


def heart(image, x, y):
    """Match the two lobes and tip of a native heart beside a font preview."""
    for v in range(y-3, y+4):
        pixels = [image.getpixel((x+dx, v+dy))[:3] for dx, dy in
                  ((-4, -4), (3, -4), (-6, -1), (5, -1), (-3, 3), (2, 3), (0, 5))]
        if any(max(image.getpixel((x+dx, v+5))[:3]) > 120 for dx in (-5, 5)):
            continue
        center = image.getpixel((x, v))[:3]
        if sum(min(c) > 105 for c in pixels) >= 5 and max(center) < 100:
            return False
        if sum(r > 160 and g < 95 and b < 125 for r, g, b in pixels+[center]) >= 7:
            return True
    return None


def rows(st, area, names):
    a, b, r, end = area
    image = st.shot()
    hits = {}
    for scale in (4, 5):
        for text, box in st.ocr((a+34, b+8, r-72, end-10), scale, image=image):
            if "." in text or "…" in text or abs(box[0]-a-40) > 3:
                continue
            y = ui.center(box)[1]
            name = names.get(labels.key(text))
            if not name or not b+16 <= y <= end-16:
                continue
            flag = heart(image, a+222, y)
            if flag is not None:
                hits.setdefault(name, []).append((scale, y, flag))
    result = {}
    for name, candidates in hits.items():
        if len({v for _, _, v in candidates}) != 1:
            continue
        for scale, y, flag in candidates:
            if scale == 4 and any(s == 5 and abs(p-y) <= 2 for s, p, _ in candidates):
                result[name] = (y, flag)
                break
    return result


def settled(st, area, names, guard):
    """Wait for the Qt list to stop moving before using a row or scrolling again."""
    previous = None
    for _ in range(8):
        guard(True)
        current = rows(st, area, names)
        if current == previous:
            return current
        previous = current
        time.sleep(.25)
    raise gui.StudioError("The title font list is still moving")


def verified(original, saved, cid, name):
    """Only the chosen title, font asset and its references may change."""
    before = {n["id"]: n for n in original["data"]["nodes"]}
    after = {n["id"]: n for n in saved["data"]["nodes"]}
    if len(before) != len(original["data"]["nodes"]) or len(after) != len(saved["data"]["nodes"]):
        return False
    old, new = before[cid], after.get(cid, {})
    src, dst = old.get("resource_asset"), new.get("resource_asset")
    roots = [n for n in before.values() if n["__type__"] == "Draft"]
    if (not src or not dst or src == dst or len(roots) != 1 or old["__type__"] != "TextClip"
            or new != dict(old, resource_asset=dst) or src not in before or dst not in after):
        return False
    expected = deepcopy(before)
    root = expected[roots[0]["id"]]
    origin = expected[src]
    if origin.get("type") != 8 or origin.get("scheme") != 13 or origin.get("ref_nodes", []).count(cid) != 1:
        return False
    origin["ref_nodes"].remove(cid)
    if not origin["ref_nodes"]:
        del origin["ref_nodes"]
    if dst not in expected:
        expected[dst] = dict(id=dst, __type__="Asset", type=8, scheme=13, locator=name, name=name)
        assets = after.get(root["id"], {}).get("assets", [])
        if assets.count(dst) != 1 or [v for v in assets if v != dst] != root["assets"]:
            return False
        root["assets"] = assets
    asset = expected[dst]
    refs = asset.setdefault("ref_nodes", [])
    if (asset.get("type") != 8 or asset.get("scheme") != 13 or asset.get("locator") != name
            or asset.get("__type__") != "Asset" or cid in refs or root["assets"].count(dst) != 1):
        return False
    refs.append(cid)
    expected[cid]["resource_asset"] = dst
    return expected == after


def change(st, pid, clip_id, action, family=None, scroll=0):
    if (action not in ("list", "select", "favorite", "unfavorite") or not clip_id
            or (action == "list") != (family is None) or type(scroll) is not int or not 0 <= scroll <= 160):
        raise ValueError("Choose a title, a scroll offset from 0 to 160 and a family only when editing")
    names = families(installed())
    if family is not None and (not family or family not in names.values()):
        raise ValueError("Use the exact family name returned by list")
    player = titles.Player(st, pid)
    frame = player.frame()
    original = draft.load(pid)[1]
    before = draft.summarize(original)
    item = titles.title(before, clip_id)
    if player.scale != 1 or player.running() or clip_id != item["clip_id"]:
        raise gui.StudioError("Pause on the selected title at 100% Windows scaling")
    _, x, y = titles.selected_field(st, player, before, clip_id)
    titles.visible_row(st, y+285)
    if not any(gui.matches("title font", t) for t, _ in st.ocr((x-5, y+266, x+260, y+303), 3)):
        raise gui.StudioError("Cannot verify the title font label")
    area = x, y+303, x+256, y+727

    def guard(opened):
        dialogs = st.dialogs()
        if (len(dialogs) != int(opened) or opened and dialogs[0].ClassName != "QQuickPopupItem"
                or ui.identity(st) != (*player.state[:-1], (area,) if opened else ())
                or player.running() or player.frame() != frame or draft.load(pid)[1] != original):
            raise gui.StudioError(ui.STALE)

    def close():
        guard(True)
        st._send(st.hwnd, x+15, 58, hover=.15)
        time.sleep(.65)
        guard(False)

    guard(False)
    st._send(st.hwnd, x+237, y+285, hover=.15)
    time.sleep(1.3)
    guard(True)
    # The dropdown initially scrolls to the current family. Start from the
    # top, including any recent rows and favorites Studio inserted there.
    st.wheel(x+100, y+505, 220)
    time.sleep(.9)
    found = settled(st, area, names, guard)
    if scroll:
        guard(True)
        st.wheel(x+100, y+505, -scroll)
        time.sleep(.9)
        found = settled(st, area, names, guard)
    result = dict(clip_id=clip_id, font=item["font"], scroll=scroll,
                  visible=[dict(family=k, favorite=v) for k, (_, v) in found.items()])
    if action == "list":
        close()
        return dict(result, status="verified")
    if family not in found:
        close()
        raise gui.StudioError("Font not verified at this offset. Use list and adjust scroll")
    cy, flag = found[family]
    want = action == "favorite"
    font = "Segoe UI" if family == "System" else family
    if (action == "select" and item["font"] == font) or (action != "select" and flag == want):
        close()
        return dict(result, status="unchanged", family=family, favorite=flag)
    backup = str(draft.backup(pid)) if action == "select" else None
    if rows(st, area, names).get(family) != (cy, flag):
        close()
        raise gui.StudioError("The font list moved. Refresh the requested offset")
    guard(True)
    if action != "select":
        st._send(st.hwnd, x+222, cy, hover=.15)
        time.sleep(1)
        guard(True)
        updated = settled(st, area, names, guard)
        close()
        if family not in updated or updated[family][1] != want:
            raise gui.StudioError("Font rows changed. Inspect favorites before retrying")
        return dict(status="verified", clip_id=clip_id, font=item["font"], family=family, favorite=want)
    st._send(st.hwnd, x+55, cy, hover=.15)
    for _ in range(24):
        time.sleep(.4)
        saved = draft.load(pid)[1]
        if saved == original or st.dialogs():
            continue
        player.check()
        if (not player.running() and player.frame() == frame and verified(original, saved, clip_id, font)):
            return dict(status="verified", clip_id=clip_id, font=font, family=family, backup=backup)
        break
    raise gui.StudioError(f"Unconfirmed font selection. Check the title before retrying. Backup: {backup}")
