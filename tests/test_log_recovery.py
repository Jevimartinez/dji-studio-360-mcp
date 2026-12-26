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


@pytest.mark.parametrize("name", get_args(recovery.Profile))
def test_choose_by_model_and_mode(name):
    family = recovery.PROFILES[name][0]
    entries = [item for item in recovery.PROFILES.values() if item[0] == family]

    def ocr(area, zoom, image):
        _, y, _, _ = area
        row, side = divmod(y-36, 64)
        return [(entries[row][1 if side == 0 else 2], area)]

    st = SimpleNamespace(shot=lambda: Image.new("RGB", (256, 276)), ocr=ocr)
    point = recovery.model_row(st, (0, 0, 256, 276), name)
    assert point == (196, 82+64*entries.index(recovery.PROFILES[name]))
    st.ocr = lambda *a, **k: [("D-Log M", (1, 2, 3, 4))]
    with pytest.raises(gui.StudioError):
        recovery.model_row(st, (0, 0, 256, 276), name)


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
