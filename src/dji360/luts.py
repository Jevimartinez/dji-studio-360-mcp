"""Import and apply custom 3D LUT files through Studio's native Filters library."""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import re
import tempfile
import time
from pathlib import Path
from typing import Literal

from . import draft, filter_library as library, filters, framing, gui, labels, media, studio_ui as ui
from .playback import Player

Action = Literal["list", "import", "apply", "rename", "delete"]
LIMIT = 16 * 1024 * 1024
UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.I)


def triple(parts):
    if len(parts) != 3:
        raise ValueError("Expected three LUT values")
    values = tuple(map(float, parts))
    if any(not math.isfinite(v) or abs(v) > 65504 for v in values):
        raise ValueError("Invalid LUT values")
    return values


def validate(data):
    return describe(data)[0]


def describe(data):
    """Validate a 3D table and check all lattice points for an identity mapping."""
    neutral = True
    size = None
    samples = 0
    headers = {}
    for raw in data.decode("utf-8-sig").splitlines():
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        if len(line) > 512 or "\0" in line:
            raise ValueError("Invalid LUT line")
        key, *args = line.split()
        if key in ("TITLE", "LUT_3D_SIZE", "DOMAIN_MIN", "DOMAIN_MAX"):
            if key in headers or samples:
                raise ValueError("Misplaced or repeated LUT header")
            if key == "LUT_3D_SIZE":
                if len(args) != 1 or not args[0].isdigit() or not 2 <= int(args[0]) <= 65:
                    raise ValueError("Use a 3D LUT grid size from 2 to 65")
                size = int(args[0])
            elif key.startswith("DOMAIN_"):
                headers[key] = triple(args)
            headers.setdefault(key, True)
        else:
            if size is None or samples >= size**3:
                raise ValueError("Expected a single 3D LUT table")
            values = triple([key, *args])
            if neutral:
                # The .cube order increments red fastest, then green and blue.
                neutral = all(abs(value - (samples//stride % size)/(size-1)) <= 1e-7
                              for value, stride in zip(values, (1, size, size*size)))
            samples += 1
    low = headers.get("DOMAIN_MIN", (0, 0, 0))
    high = headers.get("DOMAIN_MAX", (1, 1, 1))
    if not size or samples != size**3 or any(a >= b for a, b in zip(low, high)):
        raise ValueError("Incomplete LUT or invalid input domain")
    return size, neutral and low == (0, 0, 0) and high == (1, 1, 1)


def read(path):
    if path.resolve() != path.absolute() or not path.is_file():
        raise ValueError("Missing or linked LUT file")
    with path.open("rb") as handle:
        data = handle.read(LIMIT+1)
    if not 0 < len(data) <= LIMIT:
        raise ValueError("Use a nonempty LUT up to 16 MiB")
    return data


def catalog():
    index = draft.DJI_ROOT / "local_filter" / "data.json"
    if not index.exists():
        return {}
    rows = json.loads(read(index).decode("utf-8-sig"))["custom_filter"]
    result = {}
    for row in rows:
        key, name = row["slug"], row["name"]
        if (row.get("type") != "filter" or not UUID.fullmatch(key) or key in result
                or not name.isprintable() or not name.lower().endswith(".cube") or len(name) > 255):
            raise gui.StudioError("Unexpected local filter catalog entry")
        result[key] = name
    return result


def content(key):
    if not UUID.fullmatch(key):
        raise ValueError("Invalid LUT resource ID")
    return read(draft.DJI_ROOT / "local_filter" / key / "filter.cube")


def import_button(st, entries):
    if entries:
        hits = [i["box"] for i, _ in ui.controls(st) if i["role"] == "Button" and i["enabled"]
                and gui.matches("import", i.get("name", "")) and i["box"][0:2] == (141, 96)]
    else:
        area = (133, 84, 430, min(820, st.rel(st.by_id("playerOverlay"))[3]+48))
        lines = st.ocr(area, 3)
        hits = [box for title, box in lines if labels.key(title) in ("importlut", "importarlut")]
        if not any(".cube" in text.casefold() for text, _ in lines):
            raise gui.StudioError("Cannot verify the empty LUT panel")
    if len(hits) != 1:
        raise gui.StudioError("Cannot identify the LUT import button")
    return ui.center(hits[0])


def existing(entries, path, data):
    for key, name in entries.items():
        same = content(key) == data
        if same:
            return key
        if labels.key(name) == labels.key(path.name):
            raise ValueError("A different LUT already has this name. Choose a unique filename.")
    return None


def add(st, player, old, entries, file):
    path = Path(media.source(file, (".cube",)))
    data = read(path)
    size = validate(data)
    key = existing(entries, path, data)
    if key:
        return {"status": "already listed", "lut_id": key, "name": entries[key], "size": size}
    point = import_button(st, entries)
    library.check(st, player, old)
    if ui.file_dialog(st) or read(path) != data or catalog() != entries:
        raise gui.StudioError(ui.STALE)
    st._send(st.hwnd, *point, hover=.15)
    ui.pick_open_file(st, player.pid, str(path))
    deadline = time.monotonic()+25
    while time.monotonic() < deadline:
        time.sleep(.6)
        if ui.file_dialog(st):
            continue
        try:
            now = catalog()
        except (OSError, ValueError, KeyError):
            continue
        new = now.keys()-entries.keys()
        if not new:
            continue
        if len(new) != 1 or not entries.items() <= now.items():
            break
        key, = new
        if now[key] != path.name:
            break
        try:
            if content(key) != data:
                continue
        except (OSError, ValueError):
            continue
        if ui.identity(st) != player.state:
            continue
        library.check(st, player, old)
        return {"status": "verified", "lut_id": key, "name": path.name, "size": size}
    raise gui.StudioError("Unconfirmed LUT import. Inspect the local filter catalog before retrying.")


def caption_key(name):
    # Windows OCR can read Cool2 as C0012. Require uniqueness even for exact matches.
    return labels.key(name).translate(str.maketrans("ol", "01"))


def caption(text, entries, key):
    parts = text.replace("…", "...").split("...")
    if len(parts) == 1:
        hits = [k for k, name in entries.items() if caption_key(text) == caption_key(name)]
        return hits == [key]
    if len(parts) != 2:
        return False
    first, last = map(caption_key, parts)
    if len(first) < 4 or len(last) < 4:
        return False
    hits = [k for k, name in entries.items() if caption_key(name).startswith(first)
            and caption_key(name).endswith(last)]
    return hits == [key]


def locate(st, entries, key, image=None):
    name = caption_key(entries[key])
    if not name or sum(caption_key(v) == name for v in entries.values()) != 1:
        raise gui.StudioError("Ambiguous LUT name")
    image = st.shot() if image is None else image
    bottom = min(st.rel(st.by_id("playerOverlay"))[3]+48, image.height)
    points = []
    for x in (141, 233, 325):
        for text, box in st.ocr((x-3, 126, x+84, bottom), 3, image=image):
            if abs(box[0]-x) <= 5 and box[1] >= 215 and caption(text, entries, key):
                points.append((x+40, box[1]-45))
    if len(points) != 1:
        raise gui.StudioError("Show a uniquely identifiable LUT filename in the grid and retry")
    return points[0]


def preview(st, pid, key):
    """Show one installed custom table on the paused frame without editing the clip."""
    entries = catalog()
    if key not in entries:
        raise ValueError("Choose a local LUT from the current catalog")
    data = content(key)
    size, neutral = describe(data)
    player = Player(st, pid)
    if player.scale != 1 or player.running():
        raise gui.StudioError("Pause at 100% Windows scaling")
    old, frame = filters.read(pid), player.frame()
    library.browse(st, pid, "lut")
    library.check(st, player, old)
    point = locate(st, entries, key)
    if catalog() != entries or content(key) != data or locate(st, entries, key) != point:
        raise gui.StudioError(ui.STALE)
    report, image = library.preview_tile(st, player, old, frame, point, neutral=neutral)
    if catalog() != entries or content(key) != data:
        raise gui.StudioError(ui.STALE)
    return dict(report, category="lut", lut_id=key, name=entries[key], size=size, identity_table=neutral), image


def rename_target(entries, key, expected_name, name):
    if not expected_name or entries.get(key) != expected_name:
        raise ValueError("Confirm the LUT ID and its exact current filename")
    if (not name or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,47}\.cube", name)
            or name[-6] == " " or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", name[:-5], re.I)):
        raise ValueError("Choose a simple unique filename with a .cube extension")
    if any(other != key and caption_key(value) == caption_key(name) for other, value in entries.items()):
        raise ValueError("Choose a distinct LUT name")


def menu_rows(lines, box):
    left, top, right, bottom = box
    if (len(lines) != 2 or not 68 <= right-left <= 155 or abs(bottom-top-68) > 2
            or not gui.matches("rename", lines[0][0]) or not gui.matches("delete lut", lines[1][0])):
        raise gui.StudioError("Cannot verify both LUT menu actions")
    for i, (_, rect) in enumerate(lines):
        x, y, r, b = rect
        if not (left < x < r < right and top+4+32*i <= y < b <= top+32+32*i):
            raise gui.StudioError("Unexpected LUT menu row position")
    return [ui.center(rect) for _, rect in lines]


def popup(st, player, entries, key, data):
    current = ui.identity(st)
    dialogs = gui._export_dialogs(st)
    if (current[:2] != player.state[:2] or current[3:5] != player.state[3:5]
            or current[2] != st._export_queue or len(current[-1]) != 2 or len(dialogs) != 1
            or dialogs[0].ProcessId != current[1] or dialogs[0].ClassName != "QQuickPopupItem"
            or gui._user32.GetWindowLongW(current[2], -20) & 0x20
            or catalog() != entries or content(key) != data):
        raise gui.StudioError(ui.STALE)
    return dialogs[0]


def selected_text(image):
    if image.size != (80, 20):
        return False
    # Studio draws the selected text in a light band over a dark inline field.
    def bright(x, y):
        r, g, b = image.getpixel((x, y))[:3]
        return min(r, g, b) >= 100 and max(r, g, b)-min(r, g, b) < 5

    return (sum(bright(x, 5) and bright(x, 18) for x in range(80)) >= 15
            and all(max(image.getpixel((x, 1))[:3]) < 65 for x in range(80)))


@contextmanager
def context_menu(st, player, old, entries, key, data, point):
    from . import effects, export_queue

    pid = player.pid
    x, y = point
    library.check(st, player, old)
    # Studio's shared popup can ignore clicks without the task panel open.
    export_queue.show(st, pid, "active", 0)
    over = st.overlay()
    st._export_queue = over
    try:
        if (not over or len(st.dialogs()) != 1 or st.rel(st.dialogs()[0])[0] <= 434
                or ui.identity(st)[3] != (pid,) or catalog() != entries or content(key) != data
                or locate(st, entries, key, image=st._capture(st.hwnd)) != point or filters.read(pid) != old):
            raise gui.StudioError(ui.STALE)
        st._send(st.hwnd, x, y, 0x204, 0x205, 2, .15)
        time.sleep(.65)
        menu = popup(st, player, entries, key, data)
        box = st.rel(menu)
        if (box[:2] != point or not effects.selected_sample(st._capture(st.hwnd), x, y)):
            raise gui.StudioError("Cannot verify the selected LUT tile")
        rows = menu_rows(st.ocr(box, 3), box)
        if st.rel(popup(st, player, entries, key, data)) != box or filters.read(pid) != old:
            raise gui.StudioError(ui.STALE)
        yield over, rows
    finally:
        if over and st.overlay() == over and len(st.dialogs()) == 1 and gui._is_queue(st.dialogs()[0]):
            gui._dismiss_queue(st)


def dismiss_unfocused(st, player, old, entries, key, data, rect):
    """Cancel only an untouched, fully selected editor before retrying focus."""
    over = st._export_queue
    queue = [d for d in st.dialogs() if gui._is_queue(d)]
    field = popup(st, player, entries, key, data)
    if (len(queue) != 1 or st.rel(queue[0])[0] <= 500 or st.rel(field) != rect
            or not selected_text(st.shot().crop(rect)) or filters.read(player.pid) != old):
        raise gui.StudioError(ui.STALE)
    x, y = st.rel(queue[0])[:2]
    st._send(over, x-24, y+24)
    time.sleep(.65)
    windows = st.dialogs()
    if windows:
        if (st.overlay() or len(windows) != 1 or st.rel(windows[0]) != rect
                or windows[0].ClassName != "QQuickPopupItem" or ui.identity(st)[3] != (player.pid,)
                or not selected_text(st.shot().crop(rect)) or catalog() != entries):
            raise gui.StudioError(ui.STALE)
        # Empty sidebar below the collapsed category list, outside the name editor.
        st._send(st.hwnd, 66, 261)
        time.sleep(.65)
    library.check(st, player, old)
    if catalog() != entries or content(key) != data:
        raise gui.StudioError(ui.STALE)


def rename(st, player, old, entries, key, data, name):
    pid = player.pid
    frame = player.frame()
    if entries[key] == name:
        return {"status": "unchanged", "lut_id": key, "name": name}
    point = locate(st, entries, key)
    x, y = point
    for attempt in range(2):
        with context_menu(st, player, old, entries, key, data, point) as (over, rows):
            st._send(over, *rows[0], hover=.15)
            time.sleep(.65)

            def field(require_focus=True):
                control = popup(st, player, entries, key, data)
                rect = st.rel(control)
                if ((require_focus and not control.HasKeyboardFocus) or not control.IsEnabled or rect[0] != x-40
                        or abs(rect[1]-y-38) > 3 or rect[2]-rect[0] != 80 or rect[3]-rect[1] != 20):
                    raise gui.StudioError("Cannot verify the focused LUT name field")
                return rect

            rect = field(require_focus=False)
            if not selected_text(st.shot().crop(rect)) or filters.read(pid) != old:
                raise gui.StudioError("Check the selected LUT filename")
            if not popup(st, player, entries, key, data).HasKeyboardFocus:
                dismiss_unfocused(st, player, old, entries, key, data, rect)
                if attempt or player.frame() != frame:
                    raise gui.StudioError("Studio did not focus the LUT name field")
                continue
            # This inline editor belongs to the main window, not the queue overlay.
            field()
            for ch in name:
                if not gui._user32.PostMessageW(st.hwnd, 0x102, ord(ch), 1):
                    raise gui.StudioError("Studio rejected LUT name input")
                time.sleep(.03)
            time.sleep(.25)
            if selected_text(st.shot().crop(field())):
                raise gui.StudioError("Studio did not replace the selected name")
            field()
            for msg, flags in ((0x100, 0x001C0001), (0x101, 0xC01C0001)):
                gui._user32.PostMessageW(st.hwnd, msg, 13, flags)
                time.sleep(.06)
            time.sleep(.8)
        break
    library.check(st, player, old)
    if (player.frame() != frame or catalog() != {**entries, key: name} or content(key) != data):
        raise gui.StudioError("Unconfirmed LUT rename. Inspect the catalog before retrying.")
    return {"status": "verified", "lut_id": key, "previous_name": entries[key], "name": name}


def references(key):
    """Count active local Nova drafts whose latest saved data includes this LUT ID."""
    used = checked = 0
    for project in draft.list_projects():
        if project.format == "unavailable":
            raise gui.StudioError("Cannot check references in unavailable Studio project storage")
        if project.format != "nova":
            continue
        if Path(project.path) != draft.project_dir(project.id):
            raise gui.StudioError("Cannot check a relocated Studio project for LUT references")
        doc = draft.load(project.id)[1]
        if not isinstance(doc.get("data", {}).get("nodes"), list):
            raise gui.StudioError("Cannot check a Studio project for LUT references")
        used += key.casefold() in json.dumps(doc["data"], ensure_ascii=False).casefold()
        checked += 1
    return used, checked


def backup_table(data, suffix=".cube"):
    if suffix not in (".cube", ".3dl"):
        raise ValueError("Unexpected LUT backup extension")
    base = draft.BACKUPS / "luts"
    if not base.is_absolute() or base.resolve() != base:
        raise gui.StudioError("Choose an absolute, unlinked backup directory")
    base.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(dir=base, prefix=time.strftime("%Y%m%d-%H%M%S-"))) / ("table"+suffix)
    with path.open("xb") as handle:
        handle.write(data)
    if read(path) != data:
        raise gui.StudioError("Cannot verify the LUT backup")
    return path


def delete(st, player, old, entries, key, data, confirm):
    frame = player.frame()
    point = locate(st, entries, key)
    used, checked = references(key)
    result = {"lut_id": key, "name": entries[key], "shared_library": True,
              "checked_projects": checked, "referencing_projects": used}
    library.check(st, player, old)
    if catalog() != entries or content(key) != data or player.frame() != frame:
        raise gui.StudioError(ui.STALE)
    if not confirm:
        return dict(result, status="preview")
    if used or not checked:
        raise gui.StudioError("Check saved Studio projects before removing a referenced LUT")
    backup = backup_table(data)
    expected = {k: v for k, v in entries.items() if k != key}
    with context_menu(st, player, old, entries, key, data, point) as (over, rows):
        # Studio deletes immediately. Recheck the popup after the final project scan.
        if references(key) != (0, checked) or read(backup) != data:
            raise gui.StudioError(ui.STALE)
        box = st.rel(popup(st, player, entries, key, data))
        if (box[:2] != point or menu_rows(st.ocr(box, 3), box) != rows
                or filters.read(player.pid) != old or player.frame() != frame):
            raise gui.StudioError(ui.STALE)
        st._send(over, *rows[1], hover=.15)
        time.sleep(1)
    library.check(st, player, old)
    if player.frame() != frame or catalog() != expected or read(backup) != data:
        raise gui.StudioError(f"Unconfirmed LUT removal. Check the library before retrying. Backup: {backup}")
    return dict(result, status="verified", backup=str(backup))


def change(st, pid, action="list", file=None, lut_id=None, clip_id=None, filter_id=None,
           expected_name=None, name=None, confirm=False):
    if action not in ("list", "import", "apply", "rename", "delete") or (file is not None) != (action == "import"):
        raise ValueError("Supply a local .cube file only for import")
    if action != "delete" and confirm:
        raise ValueError("Only delete accepts confirm")
    if action not in ("rename", "delete") and (expected_name is not None or name is not None):
        raise ValueError("Supply names only for rename or delete")
    if action == "delete":
        if not lut_id or not expected_name or any(x is not None for x in (name, clip_id, filter_id)):
            raise ValueError("Confirm the LUT ID and expected_name only")
    elif action == "rename":
        if not lut_id or not expected_name or not name or clip_id is not None or filter_id is not None:
            raise ValueError("Confirm the LUT ID, expected_name and new name only")
    elif action == "apply":
        if not lut_id or not clip_id:
            raise ValueError("Confirm the LUT ID and shot ID")
    elif any(x is not None for x in (lut_id, clip_id, filter_id)):
        raise ValueError("Supply IDs only for apply")
    player = Player(st, pid)
    old = filters.read(pid)
    entries = catalog()
    if action == "rename":
        rename_target(entries, lut_id, expected_name, name)
    if action == "delete" and entries.get(lut_id) != expected_name:
        raise ValueError("Confirm the LUT ID and its exact current filename")
    if action in ("apply", "rename", "delete"):
        if lut_id not in entries:
            raise ValueError("Choose a local LUT from the current catalog")
        data = content(lut_id)
        validate(data)
    if action == "apply":
        idx, active = library.target(old, clip_id, filter_id)
        if active and active["resource"] == lut_id:
            current = filters.change(st, pid, clip_id, filter_id=filter_id)
            if not caption(current["name_ocr"], entries, lut_id):
                raise gui.StudioError(ui.STALE)
            return dict(current, status="unchanged", lut_id=lut_id)
        framing.select_ids(st, pid, [clip_id], soundtrack=True)
        filters.guard(st, player, old, idx)
    library.browse(st, pid, "lut")
    library.check(st, player, old)
    if catalog() != entries:
        raise gui.StudioError(ui.STALE)
    if action == "delete":
        return delete(st, player, old, entries, lut_id, data, confirm)
    if action == "rename":
        return rename(st, player, old, entries, lut_id, data, name)
    if action == "list":
        return {"luts": [{"lut_id": key, "name": name} for key, name in entries.items()]}
    if action == "import":
        return add(st, player, old, entries, file)
    point = locate(st, entries, lut_id)
    backup = str(draft.backup(pid))
    library.check(st, player, old)
    if locate(st, entries, lut_id) != point or catalog() != entries or content(lut_id) != data:
        raise gui.StudioError(ui.STALE)
    current = library.drag(st, player, old, idx, point, {lut_id}, backup)
    if not caption(current["name_ocr"], entries, lut_id):
        raise gui.StudioError(f"Check the saved LUT name before retrying. Backup: {backup}")
    return dict(current, lut_id=lut_id, backup=backup)
