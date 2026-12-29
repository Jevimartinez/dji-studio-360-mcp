"""Preview and create one preset with the native Save as Preset dialog."""
from __future__ import annotations

import hashlib
import re
import time

from . import draft, export_catalog as catalog, export_controls as controls, export_presets as presets
from . import gui, labels, studio_ui as ui

FIELDS = ("panorama", "resolution", "frame rate", "bitrate", "bitrate_mbps", "ten_bit",
          "noise_reduction", "noise_priority", "watermark", "watermark_position", "watermark_design")


def validate(name, before, confirm, expected):
    if not name or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9 _-]{0,13}", name) or name.endswith(" "):
        raise ValueError("Start with a letter. Use 1-14 ASCII letters, digits, spaces, underscores or hyphens")
    if confirm != (expected is not None) or confirm and not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("Use confirm=true together with expected_preview from the preview")
    if (gui.matches("custom", name) or any(labels.key(row["name"]) == labels.key(name) for row in before)
            or labels.key(name) in {labels.key(key) for mode in (False, True) for key in presets.choices(mode)}):
        raise ValueError("Choose a new preset name distinct from existing presets")


def saved(before, after, name, settings):
    ids = {r["id"] for r in before}
    new = [row for row in after if row["id"] not in ids]
    if (len(new) != 1 or [row for row in after if row != new[0]] != before or new[0]["name"] != name
            or new[0]["mode"] != int(settings["panorama"])
            or new[0]["colorDepth"] != (10 if settings["ten_bit"] else 8)
            or new[0]["waterMark"]["enabled"] != bool(settings["watermark"])
            or settings.get("watermark_design") is not None
            and new[0]["waterMark"].get("waterMarkSlug") != settings["watermark_design"]):
        raise gui.StudioError("Unconfirmed save. List Studio presets before retrying")
    return catalog.describe(new[0])


def _popup(st, over):
    dialogs = gui._export_dialogs(st)
    hits = [d for d in dialogs if d.ClassName == "QQuickPopupItem" and st.rel(d)[0] > 0]
    if st.overlay() != over or len(dialogs) != 2 or len(hits) != 1 or not gui._export_open(st):
        raise gui.StudioError("Expected the Save as Preset dialog")
    box = a, b, c, d = st.rel(hits[0])
    edits = [k for k in hits[0].GetChildren() if k.ControlTypeName == "EditControl"]
    if (c-a != 360 or d-b != 370 or len(edits) != 1 or not edits[0].IsEnabled or edits[0].IsPassword
            or st.rel(edits[0]) != (a+88, b+57, c-28, b+85)):
        raise gui.StudioError("Unexpected preset name field")
    image = st.shot()
    title = st.ocr((a+36, b+4, c-6, b+43), 3, True, image=image)
    buttons = st.ocr((a+139, d-55, c-20, d-19), 3, True, image=image)
    if (len(title) != 1 or labels.key(title[0][0]) not in ("guardarcomoajustepreestablecido", "saveaspreset")
            or len(buttons) not in (1, 2) or not gui.matches("cancel export", buttons[0][0])
            or len(buttons) == 2 and labels.key(buttons[1][0]) not in ("guardar", "save")):
        raise gui.StudioError("Cannot verify Save as Preset, Cancel and Save")
    cancel = ui.center(buttons[0][1])
    save = ui.center(buttons[1][1]) if len(buttons) == 2 else None
    if (not a+148 < cancel[0] < a+236 or abs(cancel[1]-(d-39)) > 5
            or save and not (a+244 < save[0] < c-28 and abs(save[1]-(d-39)) <= 5)):
        raise gui.StudioError("The preset buttons moved")
    return box, edits[0], cancel, save, image


def _open(st, over):
    x, y, right, bottom = presets.bounds(st, False)
    fields = st.ocr((x-3, y-5, right+67, bottom+5), 3)
    if (len(fields) != 2 or not gui.matches("custom", fields[0][0])
            or labels.key(fields[1][0]) not in ("guardar", "save")
            or not right+8 < ui.center(fields[1][1])[0] < right+64 or gui._export_surface(st)[0] != over):
        raise gui.StudioError("Expected Custom and Save in Studio's export form")
    st._send(over, *ui.center(fields[1][1]))
    time.sleep(.8)


def _details(st, settings):
    values = {k: settings[k] for k in FIELDS if k in settings}
    values.update(controls.read_choices(st, settings))
    return values


def _summary_switches(st, box, image, values):
    """Accessibility can toggle a checkbox without updating Studio's saved settings."""
    a, b, c, _ = box
    rows = st.ocr((a+161, b+133, c-14, b+277), 3, image=image)
    fields = [("noise_reduction", 217), ("ten_bit", 240)]
    if not values["panorama"]:
        fields.append(("watermark", 263))
    for key, offset in fields:
        hits = [text for text, rect in rows if abs(ui.center(rect)[1] - (b+offset)) <= 6]
        if len(hits) != 1:
            raise gui.StudioError(f"Cannot read {key} in Studio's preset summary")
        flag = labels.key(re.split(r"[;,]", hits[0], maxsplit=1)[0])
        allowed = ("activada", "enabled", "on") if values[key] else ("desactivada", "disabled", "off")
        if flag not in allowed:
            raise gui.StudioError(f"Studio's preset summary disagrees with {key}. No preset saved")


def _fill(st, over, name, pid, before, expected, values):
    box, edit, cancel, _, _ = _popup(st, over)
    sent = False
    try:
        pattern = edit.GetValuePattern()
        if pattern.Value:
            raise gui.StudioError("The new preset field is not empty")
        pattern.SetValue(name)
        time.sleep(.6)
        current, field, _, save, image = _popup(st, over)
        a, b, c, d = current
        red, green, blue = image.getpixel((c-38, d-40))[:3]
        if (box != current or save is None or field.GetValuePattern().Value != name
                or red < 180 or green > 100 or blue > 135):
            raise gui.StudioError("Studio has not enabled Save for this name")
        _summary_switches(st, current, image, values)
        summary = image.crop((a+28, b+101, c-28, b+282))
        # Bind confirmation to the visible summary, including options not decoded by OCR.
        preview = catalog.revision([pid, name, values, before, hashlib.sha256(summary.tobytes()).hexdigest()])
        if expected is not None and preview != expected:
            raise gui.StudioError("Preview changed. Check Studio and preview the preset again")
        if (ui.identity(st)[3] != (pid,) or catalog.read() != before or st.overlay() != over
                or len(gui._export_dialogs(st)) != 2 or field.GetValuePattern().Value != name):
            raise gui.StudioError(ui.STALE)
        if expected is None:
            return preview
        sent = True
        st._send(over, *save)
        return preview
    finally:
        if not sent and st.overlay() == over and len(gui._export_dialogs(st)) == 2:
            current, _, back, _, _ = _popup(st, over)
            if current == box and abs(back[0]-cancel[0]) <= 3:
                st._send(over, *back)
                time.sleep(.65)


def save(st, pid, name, panorama, confirm, expected, **options):
    before = catalog.read()
    validate(name, before, confirm, expected)
    if st.s != .4:
        raise gui.StudioError("Use 100% Windows scaling for Save as Preset")
    result = {}
    jobs = gui.export_jobs(100)
    if any(job["status"] == "exporting" for job in jobs):
        raise gui.StudioError("Wait until Studio's export queue is idle")

    def capture(settings):
        if any(options.get(k) is not None and options[k] != settings[k]
               for k in ("noise_reduction", "ten_bit", "watermark")):
            raise gui.StudioError("Studio changed a requested preset switch")
        if not gui.matches("custom", settings["preset_text"] or "") or settings["panorama"] != panorama:
            raise gui.StudioError("Expected a Custom preset for the requested video type")
        values = _details(st, settings)
        over = gui._export_surface(st)[0]
        if catalog.read() != before or ui.identity(st)[3] != (pid,):
            raise gui.StudioError(ui.STALE)
        _open(st, over)
        preview = _fill(st, over, name, pid, before, expected, values)
        result.update(status="preview", name=name, settings=values, expected_preview=preview)
        if not confirm:
            if gui._export_surface(st)[0] != over or catalog.read() != before:
                raise gui.StudioError("Check Studio after closing the preset preview")
            return
        for _ in range(20):
            time.sleep(.25)
            if len(gui._export_dialogs(st)) == 1 and catalog.read() != before:
                break
        item = saved(before, catalog.read(), name, values)
        actual = controls.read(st, False, preview=True)
        presets.verify(actual, item["saved_preset"])
        if _details(st, actual) != values:
            raise gui.StudioError("Studio settings changed while saving. Inspect the new preset")
        result.update(status="verified", **item)

    controls.inspect(st, pid, None, panorama=panorama, capture=capture,
                     individual_clips=False if options.get("watermark") else None, **options)
    if gui.export_jobs(100) != jobs or draft.open_project_ids() != [pid]:
        raise gui.StudioError("Project or queue changed. Check saved presets before retrying")
    if confirm:
        if saved(before, catalog.read(), name, result["settings"])["saved_preset"] != result["saved_preset"]:
            raise gui.StudioError("Studio did not retain the same preset")
    elif catalog.read() != before:
        raise gui.StudioError("The preset catalog changed during preview")
    return result
