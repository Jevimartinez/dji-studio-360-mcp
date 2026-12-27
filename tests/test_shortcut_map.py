from unittest.mock import patch

import pytest

from dji360 import gui, shortcut_map as sm, shortcuts as sk


def fixture():
    entries = ["[General]", "version=19", "version_modify_shortkey=1"]
    for i in range(4):
        entries.append(f"[Type_{i}]")
        entries.extend(["Undo=Ctrl+Z", "Redo=Ctrl+Shift+Z", "Pause=Space", 'TrackEnlarge="Ctrl+="',
                        'ReferenceLine="Ctrl+;"', "SeparationAudio=Meta+Shift+S", "Close%20Project=Ctrl+W"])
        fields = {line.partition("=")[0] for line in entries[-7:]}
        entries.extend(f"{field}=A" for field in sorted(sm.ALL-fields) if field != "CopyProperty" or i == 0)
    return "\r\n".join(entries)


def test_native_command_inventory():
    assert sm.PROFILES == sk.PROFILES
    assert len(sm.ALL) == 52 and len(sm.EXTRA) == 7
    for page in sk.PAGES:
        assert list(sm.SLOTS[page]) == list(dict(sk.slots(page)))
    assert sm.SLOTS["player"]["left_1"] == "Pause"
    assert sm.SLOTS["edit"]["right_3"] == "openTrackingPopup"
    assert sm.SLOTS["basic"]["left_6"] == "CopyProperty"


def test_read_native_qt_values_without_interpolation(tmp_path, monkeypatch):
    folder = tmp_path / "media_db"
    folder.mkdir()
    path = folder / "shortcut.ini"
    path.write_bytes(fixture().encode("utf-8-sig"))
    monkeypatch.setattr(sm.draft, "DJI_ROOT", tmp_path)
    profiles = sm.read()
    assert profiles["custom_2"]["Close%20Project"] == "Ctrl+W"
    assert profiles["custom_2"]["CopyProperty"] is None
    assert profiles["premiere_pro"]["CopyProperty"] == "A"
    assert profiles["custom_1"]["SeparationAudio"] == "Meta+Shift+S"
    assert profiles["custom_1"]["TrackEnlarge"] == "Ctrl+="
    assert profiles["custom_2"]["ReferenceLine"] == "Ctrl+;"
    for bad in (b"0"*65537, b"\xff"):
        path.write_bytes(bad)
        with pytest.raises(gui.StudioError):
            sm.read()


@pytest.mark.parametrize("old,new", [
    ("version=19", "version=20"), ("[Type_2]", "[Type_3]"), ("[Type_0]", "[Unknown]"),
    ("Pause=Space", "Pause=Space\nPause=J"), ("Space", "untrusted-text"),
    ("Space", "Ctrl+Ctrl+K"), ("Space", "Ctrl+Alt+"), ("Pause", "Other"),
    ("Ctrl+Z", "Ctrl+X"), ("Pause=Space", "Pause"),
])
def test_invalid_maps_never_echo_file_data(old, new):
    with pytest.raises(gui.StudioError) as err:
        sm.parse(fixture().replace(old, new))
    assert str(err.value) == sm.INVALID


@pytest.mark.parametrize("case", ["missing", "inconsistent", "unknown_layout", "valid"])
def test_describe_checks_every_row_and_keeps_visual_readback(case):
    values = sm.parse(fixture())
    rows = [dict(slot=k, assigned=k != "left_6") for k in sm.SLOTS["basic"]]
    result = dict(page="basic", profile="custom_2", bindings=rows)
    if case == "inconsistent":
        rows[0]["assigned"] = False
    if case == "unknown_layout":
        rows.pop()
    with patch.object(sm, "read", return_value=values,
                      side_effect=gui.StudioError("missing") if case == "missing" else None):
        sm.describe(result)
    if case == "valid":
        assert result["saved_map"] == "read"
        assert rows[5]["saved_key"] is None
        assert rows[10]["command"] == "Close Project" and rows[10]["saved_key"] == "Ctrl+W"
        assert result["additional_bindings"]["ReferenceLine"] == "Ctrl+;"
    else:
        assert result["saved_map"] == ("unavailable" if case == "missing" else "layout_mismatch")
        assert all("command" not in row for row in rows) and "additional_bindings" not in result
