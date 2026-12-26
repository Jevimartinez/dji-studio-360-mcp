from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from dji360 import export_presets as presets, gui

BOX = (50, 20, 231, 48)


def fixture(pano, checked):
    image = Image.new("RGB", (300, 300), "#43454a")
    sizes = ("8K", "6K") if pano else ("4K", "1080p")
    text = ["Personalizado", "Ajustes preestablecidos oficiales"]
    for size in sizes:
        text.extend([size+":Tasadebitsalta", size+"-Tasadebitsre..."])
    rows = []
    for i, (name, offset) in enumerate(zip(text, (49, 85, 117, 149, 181, 213))):
        y = BOX[1]+offset
        rows.append((name, (86, y-6, 201, y+6)))
        if checked == i:
            ImageDraw.Draw(image).line((67, y, 72, y+2, 77, y-3), fill="white", width=2)
    return image, rows


@pytest.mark.parametrize("pano", [False, True])
@pytest.mark.parametrize("index", [0, 1, 2, 3, 4])
def test_tick_order_and_clipped_labels(pano, index):
    checked = index+1 if index else 0
    im, rows = fixture(pano, checked)
    text, box = rows[checked]
    rows[checked] = ("v'"+text, box)
    current, points = presets.menu(im, BOX, rows, pano)
    assert current == presets.choices(pano)[index]
    assert list(points) == presets.choices(pano)
    assert points[current] == (143, box[1]+6)


@pytest.mark.parametrize("problem", ["order", "unknown", "shift", "heading", "double", "missing", "extra"])
def test_unverified_rows_are_never_selected(problem):
    im, rows = fixture(False, None if problem == "missing" else 0)
    if problem == "order":
        rows[3], rows[2] = rows[2], rows[3]
    if problem == "unknown":
        rows[2] = ("My preset", rows[2][1])
    if problem == "shift":
        rows[2] = (rows[2][0], (85, 110, 142, 128))
    if problem == "heading":
        rows[1] = ("User presets", rows[1][1])
    if problem == "double":
        ImageDraw.Draw(im).line((65, 137, 75, 137), fill="white")
    if problem == "extra":
        rows.append(rows[2])
    with pytest.raises(gui.StudioError):
        presets.menu(im, BOX, rows, False)


@pytest.mark.parametrize("name", ["4K: Tasa de bits alta", "4K - High Bitrate"])
def test_preset_requires_matching_caption_size_and_rate(name):
    item = {"preset_text": name, "resolution": "4K-3840x2160", "bitrate": "Alta"}
    presets.verify(item, "4k_high")
    for field in ("resolution", "bitrate", "preset_text"):
        with pytest.raises(gui.StudioError):
            presets.verify(dict(item, **{field: "Unknown"}), "4k_high")


def test_custom_does_not_mean_the_original_settings_are_back():
    old = {"preset_text": "Personalizado", "frame rate": "30fps", "ten_bit": False}
    presets.restored(old, dict(old, restored=True))
    for change in ({"frame rate": "60fps"}, {"ten_bit": True}, {"bitrate_mbps": 100}):
        with pytest.raises(gui.StudioError):
            presets.restored(old, {**old, **change})


@pytest.mark.parametrize("args", [
    ("4k_high", True, None, None, None, None),
    ("6k_high", False, None, None, None, None),
    ("custom", False, "4k", None, None, None),
    ("4k_high", False, None, 60, None, None),
    ("8k_recommended", True, None, None, "high", None),
    ("1080p_high", False, None, None, None, 16),
])
def test_conflicting_preset_request_stops_before_ui(args, monkeypatch):
    wait = Mock()
    monkeypatch.setattr(gui, "_wait_export_ready", wait)
    preset, pano, size, fps, rate, mbps = args
    with pytest.raises(ValueError):
        gui.start_export(None, 1, None, pano, size, fps, rate, preset=preset, bitrate_mbps=mbps)
    wait.assert_not_called()


@pytest.mark.parametrize("explicit, expected", [(None, True), (False, False), (True, True)])
def test_check_output_depth_even_when_the_preset_set_it(monkeypatch, explicit, expected):
    from dji360 import export_runs

    monkeypatch.setattr(gui, "wait_export", lambda *_: {"status": "done"})
    verify = Mock(return_value={"issues": []})
    monkeypatch.setattr(export_runs.diagnostics, "verify_job", verify)
    export_runs.finish({"job": 1, "settings": {"preset": "1080p_high", "ten_bit": True}}, 0, False, explicit)
    assert verify.call_args.args[-1] is expected


def test_cancel_after_ignored_escape_requires_a_separate_labeled_button(monkeypatch):
    st = Mock()
    st.hwnd = 1
    cancel = Mock(ControlTypeName="ButtonControl", ClassName="BaseConfirmBtn_QMLTYPE_24",
                  AutomationId="", IsEnabled=True)
    confirm = Mock(ControlTypeName="ButtonControl", ClassName=cancel.ClassName,
                   AutomationId="globalExportConfirm", IsEnabled=True)
    dialog = Mock()
    dialog.GetChildren.return_value = [confirm, cancel]
    st.ocr.return_value = [("Cancelar", (1245, 908, 1295, 922))]
    rects = {cancel: (1226, 901, 1314, 929), confirm: (1322, 901, 1410, 929)}
    st.rel.side_effect = rects.get
    monkeypatch.setattr(gui, "_confirm", lambda _: (dialog, confirm))
    monkeypatch.setattr(gui, "_export_surface", lambda _: (30, confirm))
    monkeypatch.setattr(gui, "_export_dialogs", lambda _: [] if st._send.called else [dialog])
    monkeypatch.setattr(gui, "_activate_export", Mock())
    monkeypatch.setattr(gui, "_dismiss_queue", Mock())
    monkeypatch.setattr(gui, "_user32", Mock())
    monkeypatch.setattr(gui.time, "sleep", lambda _: None)
    gui.cancel_export_dialog(st)
    st._send.assert_called_once_with(30, 1270, 915)
    assert st.ocr.call_count == 2

    st.ocr.return_value = [("Exportar", (1245, 908, 1295, 922))]
    with pytest.raises(gui.StudioError, match="label"):
        gui._cancel_point(st, 30)
    rects[cancel] = rects[confirm]
    with pytest.raises(gui.StudioError, match="separate"):
        gui._cancel_point(st, 30)
    with pytest.raises(gui.StudioError, match="identify"):
        gui._cancel_point(st, 29)
