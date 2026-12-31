import json
from copy import deepcopy
from types import SimpleNamespace
from typing import get_args

import pytest
from PIL import Image

from dji360 import draft, gui, log_recovery as recovery


def project():
    return {"data": {"nodes": [
        {"id": "p", "__type__": "Draft", "tracks": ["t"]},
        {"id": "t", "__type__": "Track", "type": 1, "clips": [{"id": "c", "e": 1000000}]},
        {"id": "c", "__type__": "PanoramaVideo", "metadata_id": "m",
         "filters": [{"k": "LutRecoveryFilter", "v": "f"}]},
        {"id": "m", "__type__": "Metadata", "entries": {"clip.colorRestoreManual": True}},
        {"id": "f", "__type__": "LutRecoveryFilter", "parent_id": "c", "resource_asset": "l", "factor": 1.0},
        {"id": "l", "__type__": "Asset", "type": 17, "scheme": 5,
         "locator": "LOG_Avata360_DLogM", "ref_nodes": ["f"]},
    ]}}


def summary(doc):
    return draft.summarize(doc)["tracks"][0]["clips"][0]


def test_recovery_requires_bidirectional_resource_links():
    doc = project()
    item = summary(doc)
    assert item["dlogm_lut"]
    assert item["log_recovery"] == {"profile": "LOG_Avata360_DLogM", "manual": True,
                                    "linked": True, "enabled": True, "factor": 1}
    for location, key, wrong in [(-1, "type", 6), (-1, "ref_nodes", []), (-2, "parent_id", "x"),
                                 (-2, "resource_asset", None), (-2, "__type__", "EffectFilter")]:
        changed = deepcopy(doc)
        changed["data"]["nodes"][location][key] = wrong
        assert not summary(changed)["log_recovery"]["linked"]


@pytest.mark.parametrize("locator", ["C:/private/LOG_test.cube", "LOG_../../data", "LOG_"+"x"*80, 99])
def test_recovery_does_not_expose_custom_paths(locator):
    doc = project()
    doc["data"]["nodes"][-1]["locator"] = locator
    assert summary(doc)["log_recovery"]["profile"] is None


def pair():
    doc = project()
    saved = draft.summarize(doc)
    doc["data"]["nodes"][2]["filters"] = []
    return draft.summarize(doc), saved


def test_recovery_switch_and_auto_are_distinct_from_filter():
    old, new = pair()
    assert recovery.verified(old, old, 0, "enable", None, True, "auto")
    assert recovery.verified(new, old, 0, "disable", None, False, "off")
    assert recovery.verified(new, old, 0, "reset", None, True, "auto")
    assert not recovery.verified(new, new, 0, "reset", None, True, "auto")
    assert not recovery.verified(new, new, 0, "disable", None, False, "off")
    assert not recovery.verified(old, old, 0, "apply", "avata_360", True, "dlogm")


def test_same_caption_is_insufficient_for_manual_recovery():
    old, new = pair()
    assert recovery.verified(old, new, 0, "apply", "avata_360", True, "dlogm")
    assert not recovery.verified(old, new, 0, "apply", "avata_2", True, "dlogm")
    assert not recovery.verified(old, new, 0, "apply", "avata_360", True, "dcinelike")
    assert not recovery.verified(old, new, 0, "apply", "avata_360", False, "off")
    for field, value in [("linked", False), ("enabled", False), ("manual", False), ("factor", .9)]:
        other = deepcopy(new)
        other["tracks"][0]["clips"][0]["log_recovery"][field] = value
        assert not recovery.verified(old, other, 0, "apply", "avata_360", True, "dlogm")
    new["tracks"][0]["clips"][0]["basic"]["contrast"] = 1
    assert not recovery.verified(old, new, 0, "apply", "avata_360", True, "dlogm")


@pytest.mark.parametrize("action,profile", [("apply", None), ("apply", "unknown"), ("status", "avata"),
                                             ("enable", "avata"), ("reset", "osmo_360"), ("remove", None)])
def test_bad_request_precedes_ui(action, profile):
    with pytest.raises(ValueError):
        recovery.change(None, 1, "c", action, profile)


# Model headings and mode centers observed on the three scrollable series.
# Each tuple gives the initial heading y, then the labels on successive 32 px rows.
SCROLL_PAGES = {
    ("action", (8,)): (50, "OSMO ACTION 6", "D-LOG M", "OSMO ACTION 5 PRO", "D-LOG M",
                       "OSMO ACTION 4", "D-LOG M"),
    ("action", (-8,)): (97, "OSMO ACTION 3", "D-Cinelike", "OSMO ACTION 2", "D-Cinelike",
                        "OSMO ACTION", "D-Cinelike"),
    ("pocket", (8,)): (50, "OSMO POCKET 4P", "D-LOG", "D-LOG 2", "OSMO POCKET 4", "D-LOG",
                       "OSMO POCKET 3", "D-LOG M"),
    ("pocket", (-8,)): (97, "OSMO POCKET 3", "D-LOG M", "OSMO POCKET 2", "D-Cinelike",
                        "OSMO POCKET", "D-Cinelike"),
    ("mavic", (8,)): (50, "DJI MAVIC 4 PRO", "D-LOG", "D-LOG M", "DJI MAVIC 3 PRO", "D-LOG", "D-LOG M"),
    ("mavic", (8, -1, -1)): (98, "DJI MAVIC 3 CLASSIC", "D-LOG", "D-LOG M", "DJI MAVIC 3", "D-LOG", "D-LOG M"),
    ("mavic", (-8,)): (97, "DJI MAVIC AIR 2", "D-Cinelike", "DJI MAVIC 2 PRO", "D-LOG M",
                       "DJI MAVIC 2 ZOOM", "D-Cinelike"),
}


def menu_labels(family, steps):
    if steps:
        first, *rows = SCROLL_PAGES[family, steps]
    else:
        first = 50
        rows = [text for series, model, mode, _ in recovery.PROFILES.values()
                if series == family for text in (model, mode)]
    return {first+32*i: text for i, text in enumerate(rows)}


@pytest.mark.parametrize("name", get_args(recovery.Profile))
def test_choose_by_model_and_mode(name):
    family, model, mode, _ = recovery.PROFILES[name]
    steps, _ = recovery.page_layout(name)
    labels = menu_labels(family, steps)
    heading, = [y for y, text in labels.items() if text == model]
    expected = heading+32 if labels[heading+32] == mode else heading+64
    assert labels[expected] == mode

    def ocr(area, zoom, image):
        return [(labels[area[1]+14], area)]

    st = SimpleNamespace(shot=lambda: Image.new("RGB", (256, 276)), ocr=ocr)
    point = recovery.model_row(st, (0, 0, 256, 276), name)
    assert point == (196, expected) and 48 <= expected <= 259
    st.ocr = lambda *a, **k: [("D-Log M", (1, 2, 3, 4))]
    with pytest.raises(gui.StudioError):
        recovery.model_row(st, (0, 0, 256, 276), name)


@pytest.mark.parametrize("error", ["reversed", "ambiguous", "moved", "clipped", "wrong_page"])
def test_scrolled_mavic_rows_require_a_stable_page_and_mode(error):
    labels = menu_labels("mavic", (8,) if error == "wrong_page" else (8, -1, -1))
    if error == "reversed":
        labels[130], labels[162] = labels[162], labels[130]

    def ocr(area, zoom, image):
        y = area[1]+14
        if error == "clipped" and y == 194:
            return []
        box = (149, 90, 195, 101) if error == "moved" and y == 162 else area
        return [(labels.get(y, ""), box)] * (2 if error == "ambiguous" and y == 162 else 1)

    st = SimpleNamespace(shot=lambda: Image.new("RGB", (256, 276)), ocr=ocr)
    with pytest.raises(gui.StudioError):
        recovery.model_row(st, (0, 0, 256, 276), "mavic_3_classic_dlogm")


def test_panel_keeps_auto_and_disabled_distinct(monkeypatch):
    checks = [
        {"role": "CheckBox", "name": "Recuperación del color", "enabled": True,
         "checked": True, "box": (1430, 132, 1522, 151)},
        {"role": "CheckBox", "name": "Corrección básica", "enabled": True,
         "checked": True, "box": (1430, 215, 1546, 243)},
    ]
    lines = [("ModoLog", (1431, 170, 1484, 182)), ("Detecciónautomá...", (1508, 169, 1622, 180))]
    st = SimpleNamespace(by_id=lambda _: None, rel=lambda _: (435, 80, 1409, 568), ocr=lambda *a: lines)
    monkeypatch.setattr(recovery.ui, "controls", lambda _: [(i, None) for i in checks])
    assert recovery.panel(st) == ((1430, 132), True, "auto")
    lines.append(lines[-1])
    with pytest.raises(gui.StudioError):
        recovery.panel(st)
    checks[0]["checked"] = False
    assert recovery.panel(st) == ((1430, 132), False, "off")
    checks[1]["box"] = (1430, 230, 1546, 258)
    with pytest.raises(gui.StudioError):
        recovery.panel(st)


def test_refuse_new_project_or_other_selection_before_profile_click(monkeypatch):
    events = []
    state = (21, 22, None, (1,), (0, 0, 1706, 960), ())
    dialog = SimpleNamespace(ClassName="QQuickPopupItem")
    area = (1430, 191, 1686, 467)
    player = SimpleNamespace(state=state)
    st = SimpleNamespace(hwnd=21, dialogs=lambda: [dialog], overlay=lambda: None,
                         wheel=lambda *a: None, _send=lambda hwnd, x, y, **k: events.append((x, y)),
                         ocr=lambda *a: [("SerieAvata", (1443, 442, 1501, 452))])
    monkeypatch.setattr(recovery.ui, "identity", lambda _: (*state[:-1], (area,)))
    monkeypatch.setattr(recovery.time, "sleep", lambda _: None)
    monkeypatch.setattr(recovery, "model_row", lambda *a: (1604, 273))

    def guard(popup=False):
        if popup:
            raise gui.StudioError("selection changed")

    with pytest.raises(gui.StudioError, match="selection changed"):
        recovery.choose(st, player, (1430, 132), "avata_360", guard)
    assert (1604, 273) not in events
    assert events[-1] == (1640, 175)
    monkeypatch.setattr(recovery.ui, "identity", lambda _: (21, 22, None, (2,), state[4], (area,)))
    with pytest.raises(gui.StudioError, match="Unexpected Log mode menu"):
        recovery.choose(st, player, (1430, 132), "avata_360", guard)
    assert (1604, 273) not in events


def osmo_fixture(folder):
    for profile in ("osmo_360", "osmo_360_ii"):
        path = folder / recovery.PROFILES[profile][3]
        path.mkdir(parents=True)
        (path / "table.cube").write_bytes(b"fixture")
        (path / "config.json").write_text(json.dumps({"filter": {
            "slug": path.name, "service": "mika.style_json", "input": "filter.json"}}))
        (path / "filter.json").write_text(json.dumps({"filter": [{
            "service": "mika.lut2", "input": "table.cube", "properties": {"priority": 2600}}]}))
    return path


@pytest.mark.parametrize("file,change", [
    ("config.json", None), ("filter.json", b"[]"), ("config.json", b"not-json"),
    ("config.json", b" " * 65537), ("filter.json", b'{"filter": [null]}'),
    ("filter.json", b'{"filter": [{"service": "mika.lut2", "input": "../table.cube"}]}'),
])
def test_matching_tables_require_both_local_manifests(tmp_path, file, change):
    path = osmo_fixture(tmp_path) / file
    if change is None:
        path.unlink()
    else:
        path.write_bytes(change)
    assert not recovery.identical_osmo_luts(tmp_path)


def test_matching_tables_with_different_processing_are_not_equivalent(tmp_path):
    path = osmo_fixture(tmp_path) / "filter.json"
    assert recovery.identical_osmo_luts(tmp_path)
    data = json.loads(path.read_text())
    data["filter"][0]["properties"]["priority"] += 1
    path.write_text(json.dumps(data))
    assert not recovery.identical_osmo_luts(tmp_path)


def test_osmo_alias_is_limited_to_identical_installed_profiles(tmp_path, monkeypatch):
    folder = tmp_path / "filter" / "LUT"
    path = osmo_fixture(folder)
    exe = tmp_path / "DJI Studio.exe"
    st = SimpleNamespace(root=lambda: SimpleNamespace(ProcessId=45))
    monkeypatch.setattr(recovery.psutil, "Process", lambda _: SimpleNamespace(exe=lambda: str(exe)))
    saved = {"profile": "LOG_Osmo360_DLogM"}
    assert recovery.equivalent_osmo(st, "osmo_360_ii", saved)
    assert not recovery.equivalent_osmo(st, "avata_360", saved)
    assert not recovery.equivalent_osmo(st, "osmo_360_ii", {"profile": "LOG_Avata360_DLogM"})
    (path / "table.cube").write_bytes(b"changed")
    assert not recovery.equivalent_osmo(st, "osmo_360_ii", saved)
    (path / "table.cube").write_bytes(b"fixture")
    (path / "other.cube").write_bytes(b"fixture")
    assert not recovery.equivalent_osmo(st, "osmo_360_ii", saved)
    assert not recovery.identical_osmo_luts(tmp_path)


@pytest.mark.parametrize("name", get_args(recovery.Profile))
def test_exact_recovery_profile_in_saved_shot(name):
    old, new = pair()
    _, _, caption, resource = recovery.PROFILES[name]
    saved = new["tracks"][0]["clips"][0]["log_recovery"]
    saved["profile"] = resource
    mode = recovery.labels.key(caption)
    assert recovery.verified(old, new, 0, "apply", name, True, mode)
    saved["profile"] = resource + "_other"
    assert not recovery.verified(old, new, 0, "apply", name, True, mode)


def test_lito_ocr_is_specific_to_lito_x1():
    def ocr(area, zoom, image):
        return [(caption if area[1] == 36 else "D-LOG M", area)]

    st = SimpleNamespace(shot=lambda: Image.new("RGB", (256, 276)), ocr=ocr)
    caption = "DJI LITO XI"
    assert recovery.model_row(st, (0, 0, 256, 276), "lito_x1") == (196, 82)
    with pytest.raises(gui.StudioError, match="camera model"):
        recovery.model_row(st, (0, 0, 256, 276), "flip")
    caption = "DJI LITO X2"
    with pytest.raises(gui.StudioError, match="camera model"):
        recovery.model_row(st, (0, 0, 256, 276), "lito_x1")


@pytest.mark.parametrize("changed", [False, True])
def test_mavic_center_page_rechecks_dialog_and_captions_after_scroll(monkeypatch, changed):
    state = (21, 22, None, (1,), (0, 0, 1706, 960), ())
    dialog = SimpleNamespace(ClassName="QQuickPopupItem")
    area = (1430, 191, 1686, 467)
    player = SimpleNamespace(state=state)
    visible = []
    wheels = []
    clicks = []
    captions = menu_labels("mavic", (8, -1, -1))
    checks = []

    def send(hwnd, x, y, **kwargs):
        clicks.append((x, y))
        if (x, y) == (1640, 175) and not visible:
            visible.append(dialog)
        elif (x, y) != (1480, 287):
            visible.clear()

    def ocr(box, zoom, image=None):
        if image is None:
            return [("Serie Mavic", (1442, 282, 1518, 292))]
        y = box[1]+14-area[1]
        text = captions[y]
        if y == 98 and zoom == 3:
            checks.append(True)
        if changed and len(checks) > 1 and y == 98:
            text = "DJI MAVIC 3 PRO"
        return [(text, box)]

    st = SimpleNamespace(hwnd=21, dialogs=lambda: visible, overlay=lambda: None,
                         wheel=lambda *args: wheels.append(args), _send=send, ocr=ocr,
                         shot=lambda: Image.new("RGB", (1706, 960)))
    monkeypatch.setattr(recovery.ui, "identity", lambda _: (*state[:-1], (area,)) if visible else state)
    monkeypatch.setattr(recovery.time, "sleep", lambda _: None)
    args = st, player, (1430, 132), "mavic_3_classic_dlogm", lambda **kwargs: None
    if changed:
        with pytest.raises(gui.StudioError, match="camera model"):
            recovery.choose(*args)
        assert clicks[-1] == (1640, 175)
    else:
        recovery.choose(*args)
        assert clicks[-1] == (1626, 353)
    assert not visible
    assert len(checks) == 2
    assert clicks[:2] == [(1640, 175), (1480, 287)]
    assert wheels == [(1485, 371, -8)] + [(1626, 371, step) for step in (8, -1, -1)]


@pytest.mark.parametrize("expanded", [True, False])
def test_dlog2_disclosure_reads_the_live_style_and_disabled_controls(monkeypatch, expanded):
    basic_y = 363 if expanded else 279
    controls = [
        ({"role": "CheckBox", "name": "Recuperación del color", "enabled": True,
          "checked": True, "box": (1430, 132, 1522, 151)}, None),
        ({"role": "CheckBox", "name": "Corrección básica", "enabled": True,
          "checked": True, "box": (1430, basic_y, 1546, basic_y+28)}, None),
    ]
    if expanded:
        for y in [237, 265, 293]:
            controls.append(({"role": "Slider", "enabled": False, "value": 0.0, "box": (1500, y, 1650, y+12)},
                             SimpleNamespace(ClassName="LightCenterSlider_QML")))
    toggle_y = 327 if expanded else 243
    labels = {
        160: [("ModoLog", (1430, 170, 1484, 182)), ("D-LOG2", (1508, 170, 1558, 180))],
        194: [("Estilo", (1430, 208, 1458, 218)), ("Básico", (1508, 206, 1542, 216))],
        toggle_y-14: [("Contraer" if expanded else "Ampliar", (1527, toggle_y-5, 1583, toggle_y+5))],
    }
    st = SimpleNamespace(by_id=lambda _: None, rel=lambda _: (435, 80, 1409, 568),
                         ocr=lambda box, zoom: labels[box[1]])
    monkeypatch.setattr(recovery.ui, "controls", lambda _: controls)
    panel, style, point = recovery.read_panel(st)
    assert panel == ((1430, 132), True, "dlog2")
    assert point == (1555, toggle_y)
    assert style["expanded"] is expanded and style["label"] == "Básico"
    if expanded:
        assert style["controls"] == {k: {"enabled": False, "value": 0} for k in ("gain", "protection", "clarity")}
        controls[-1][0]["box"] = (1500, 294, 1650, 306)
        with pytest.raises(gui.StudioError, match="slider"):
            recovery.read_panel(st)
        controls.pop()
        with pytest.raises(gui.StudioError, match="sliders"):
            recovery.read_panel(st)
    else:
        assert "controls" not in style
    labels[toggle_y-14] = [("Unknown", (1527, toggle_y-5, 1583, toggle_y+5))]
    with pytest.raises(gui.StudioError, match="disclosure"):
        recovery.read_panel(st)


@pytest.mark.parametrize("action", ["expand", "collapse"])
def test_profile_argument_only_valid_for_apply(action):
    with pytest.raises(ValueError):
        recovery.change(None, 1, "c", action, "osmo_pocket_4p_dlog2")


@pytest.mark.parametrize("mode,expected", [("auto", (47, 82)), ("none", (37, 118))])
def test_log_mode_category_needs_both_labels(mode, expected):
    lines = [("LUT personalizada", (13, 44, 99, 56)), ("Detección aut...", (13, 76, 81, 88)),
             ("Ninguno", (13, 112, 61, 124)), ("Serie Pocket", (13, 144, 81, 156))]
    area = (0, 0, 256, 276)
    assert recovery.mode_category(lines, area, mode) == expected
    for bad in (lines[1:], lines[::-1], [lines[0], (lines[1][0], lines[2][1]), *lines[2:]]):
        with pytest.raises(gui.StudioError):
            recovery.mode_category(bad, area, mode)


@pytest.mark.parametrize("mode", ["auto", "none"])
def test_mode_option_needs_highlight_and_matching_right_label(mode):
    image = Image.new("RGB", (256, 276))
    y = 82 if mode == "auto" else 118
    area = (0, 0, 256, 276)
    choices = [("Det...", (149, 45, 177, 55)), ("Ninguno", (188, 45, 236, 55))] if mode == "auto" else [
        ("Ninguno", (149, 45, 199, 55))]
    st = SimpleNamespace(shot=lambda: image, ocr=lambda *a, **kw: choices)
    with pytest.raises(gui.StudioError, match="category"):
        recovery.mode_row(st, area, mode)
    image.putpixel((8, y), (53, 55, 56))
    assert recovery.mode_row(st, area, mode) == ((163, 50) if mode == "auto" else (174, 50))
    choices[0] = ("D-Log", (149, 45, 177, 55))
    with pytest.raises(gui.StudioError):
        recovery.mode_row(st, area, mode)


def test_none_and_auto_are_distinct_even_if_the_draft_does_not_change():
    empty, manual = pair()
    for mode in ("none", "auto"):
        recovery.validate(mode, None)
        with pytest.raises(ValueError):
            recovery.validate(mode, "avata")
        assert recovery.verified(empty, empty, 0, mode, None, True, mode)
        assert recovery.verified(manual, empty, 0, mode, None, True, mode)
        assert not recovery.verified(manual, manual, 0, mode, None, True, mode)
        assert not recovery.verified(empty, empty, 0, mode, None, False, "off")
        other = "none" if mode == "auto" else "auto"
        assert not recovery.verified(empty, empty, 0, mode, None, True, other)
    detected = deepcopy(manual)
    detected["tracks"][0]["clips"][0]["log_recovery"]["manual"] = False
    assert recovery.verified(empty, detected, 0, "auto", None, True, "auto")
    assert not recovery.verified(empty, detected, 0, "none", None, True, "none")


@pytest.mark.parametrize("kind", ["VideoClip", "PanoramaVideo"])
@pytest.mark.parametrize("custom", [True, False])
@pytest.mark.parametrize("layered", [True, False])
def test_color_recovery_targets_one_video_above_a_soundtrack(kind, custom, layered):
    from dji360 import recovery_luts

    doc = project()
    nodes = doc["data"]["nodes"]
    nodes[2]["__type__"] = kind
    nodes[1]["clips"].insert(0, {"id": "neighbor", "e": 1000000})
    nodes[1]["clips"][1].update(s=1000000, e=2000000)
    nodes[0]["tracks"].append("music")
    nodes.extend([
        dict(id="neighbor", __type__="VideoClip" if kind == "PanoramaVideo" else "PanoramaVideo"),
        dict(id="music", __type__="Track", type=2, clips=[dict(id="bed", e=2000000)]),
        dict(id="bed", __type__="AudioClip", filters=[dict(k="AudioBasicFilter", v="audio")]),
        dict(id="audio", __type__="AudioBasicFilter", volume=.61, parent_id="bed"),
    ])
    if layered:
        nodes[0]["tracks"].extend(["title", "music2"])
        nodes.extend([
            dict(id="title", __type__="Track", type=3, clips=[dict(id="text", e=2000000)]),
            dict(id="text", __type__="TextClip", text="Caption"),
            dict(id="music2", __type__="Track", type=2, clips=[dict(id="voice", e=2000000)]),
            dict(id="voice", __type__="AudioClip", filters=[dict(k="AudioBasicFilter", v="audio2")]),
            dict(id="audio2", __type__="AudioBasicFilter", volume=.31, parent_id="voice"),
        ])
    if custom:
        nodes[4]["recovery_type"] = 3
        nodes[5].update(scheme=3, locator="LOG_CUSTOM/Peak.cube")
    new = draft.summarize(doc)
    nodes[2]["filters"] = []
    old = draft.summarize(doc)
    shot = new["tracks"][0]["clips"][1]
    assert shot["dlogm_lut"] and shot["log_recovery"]["linked"]
    assert "Peak.cube" not in repr(new)

    def verify(data, index=1):
        if custom:
            return recovery_luts.verified(old, data, index, draft.recovery_id("LOG_CUSTOM/Peak.cube"))
        return recovery.verified(old, data, index, "apply", "avata_360", True, "dlogm")

    assert verify(new)
    assert not verify(new, 0)
    if layered:
        other = deepcopy(new)
        other["tracks"][2]["clips"][0]["text"] = "Changed"
        assert not verify(other)
    assert recovery.verified(new, old, 1, "disable", None, False, "off")
    for idx, field, value in ((0, "neighbor", True), (1, "volume", 62), (1, "extracted", True)):
        other = deepcopy(new)
        target = other["tracks"][idx]["clips"][0]
        if idx:
            target["audio"][field] = value
        else:
            target["basic"]["contrast"] = 3
        assert not verify(other)
    assert not verify(old)
    assert not verify(new, -1)


def recovery_project():
    doc = project()
    nodes = doc["data"]["nodes"]
    nodes[0]["assets"] = ["l"]
    nodes[3]["parent_id"] = "c"
    nodes.extend([
        dict(id="other", __type__="VideoClip", filters=[]),
        dict(id="music", __type__="AudioBasicFilter", parent_id="bed", volume=.123456789),
        dict(id="camera", __type__="PanoramaFilter", parent_id="c", base_mode=-1),
    ])
    return doc


def detached(doc, *, keep_asset):
    without = deepcopy(doc)
    rows = without["data"]["nodes"]
    del rows[2]["metadata_id"]
    rows[2]["filters"] = []
    del rows[5]["ref_nodes"]
    if not keep_asset:
        rows[0]["assets"].remove("l")
        del rows[5]
    del rows[3:5]
    return without


@pytest.mark.parametrize("keep_asset", [True, False])
def test_color_recovery_removal_preserves_other_filters_and_raw_audio(keep_asset):
    before = recovery_project()
    after = detached(before, keep_asset=keep_asset)
    assert recovery.preserved(before, after, "c")
    assert recovery.preserved(after, before, "c")
    assert before == recovery_project()
    for idx, key, value in ((-3, "speed", 2), (-2, "volume", .1234567891), (-1, "base_mode", 1)):
        other = deepcopy(after)
        other["data"]["nodes"][idx][key] = value
        assert not recovery.preserved(before, other, "c")
    before["data"]["nodes"][3]["entries"]["clip.fovChanged"] = True
    assert not recovery.preserved(before, after, "c")


@pytest.mark.parametrize("problem", ["duplicate", "owner", "metadata", "kind", "asset", "links", "multiple"])
def test_color_recovery_rejects_bad_filter_graphs_before_edit(problem):
    doc = recovery_project()
    rows = doc["data"]["nodes"]
    if problem == "duplicate":
        rows.append(rows[4])
    if problem == "owner":
        rows[4]["parent_id"] = "other"
    if problem == "metadata":
        rows[3]["parent_id"] = "other"
    if problem == "kind":
        rows[4]["__type__"] = "TransformFilter"
    if problem == "asset":
        rows[0]["assets"].clear()
    if problem == "links":
        rows[5]["ref_nodes"] *= 2
    if problem == "multiple":
        rows[2]["filters"] *= 2
    with pytest.raises(gui.StudioError):
        recovery.recovery_nodes(doc, "c")


def test_shared_recovery_table_cannot_drop_another_clip_reference():
    original = recovery_project()
    rows = original["data"]["nodes"]
    rows[5]["ref_nodes"].append("other_lut")
    rows[6]["filters"].append(dict(k="LutRecoveryFilter", v="other_lut"))
    rows.append(dict(rows[4], id="other_lut", parent_id="other"))
    saved = detached(original, keep_asset=True)
    asset = saved["data"]["nodes"][3]
    assert not recovery.preserved(original, saved, "c")
    asset["ref_nodes"] = ["other_lut"]
    assert recovery.preserved(original, saved, "c")
    asset["locator"] = "LOG_Avata2_DLogM"
    assert not recovery.preserved(original, saved, "c")
