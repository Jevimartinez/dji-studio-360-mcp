"""Native Studio media library selection and source lookup."""
from __future__ import annotations

from pathlib import Path

from . import clip_menu, draft, gui, studio_ui as ui, timeline


def outlined(image, box, scale):
    x, y, right, bottom = box
    height = round(72*scale)
    if abs(right-x-140*scale) > 3 or bottom-y < height:
        return False

    def red(i, j):
        r, g, b = image.getpixel((i, j))[:3]
        return abs(r-242) < 15 and abs(g-36) < 15 and abs(b-67) < 15

    xs = range(x+round(14*scale), right-round(14*scale))
    ys = range(y+round(8*scale), y+height-round(8*scale))
    return (all(sum(red(i, j) for i in xs) > .85*len(xs) for j in (y, y+height-1))
            and all(sum(red(i, j) for j in ys) > .85*len(ys)
                    for i in (x+round(6*scale), right-round(6*scale)-1))
            and sum(red(i, y+height//2) for i in xs) < .85*len(xs))


def tile(st, name, scale):
    items = [i for i, _ in ui.controls(st)]
    if not any(i.get("panel") == "media" and i.get("selected") for i in items):
        raise gui.StudioError("Studio did not select the media library")
    tiles = [i for i in items if i["role"] == "Button" and i.get("id", "").startswith("delegateItem")]
    matches = [i for i in tiles if i.get("name", "").casefold() == name.casefold()]
    if len(matches) != 1:
        raise gui.StudioError("Cannot identify a unique source in the visible media grid")
    image = st.shot()
    if [i for i in tiles if outlined(image, i["box"], scale)] != matches:
        raise gui.StudioError("Cannot verify the highlighted source tile")
    return matches[0]["box"]


def reveal(st, pid, clip_id):
    old = draft.summarize(draft.load(pid)[1])
    idx = clip_menu.index_of(old, clip_id)
    name = Path(timeline.tracks(old)[0][idx]["file"]).name
    player = clip_menu.invoke(st, pid, old, clip_id, "show in media")
    player.check()
    box = tile(st, name, player.scale)
    if draft.summarize(draft.load(pid)[1]) != old:
        raise gui.StudioError(ui.STALE)
    return {"status": "verified", "clip_id": clip_id, "tile": name, "box": box}
