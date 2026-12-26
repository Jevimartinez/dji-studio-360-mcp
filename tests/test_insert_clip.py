import sqlite3

import pytest

from dji360 import gui, insert_clip as insert


def test_append_can_verify_a_clipped_filename_against_the_real_track(monkeypatch):
    from unittest.mock import Mock
    from PIL import Image

    st, player = Mock(), Mock(fps=30)
    player.running.return_value = False
    player.frame.return_value = 240
    image = Image.new("RGB", (800, 360), (29, 29, 30))
    st.shot.return_value = image
    indicator = {"box": (480, 40, 489, 340), "role": "Button", "enabled": True}
    header = {"box": (327, 180, 500, 194), "role": "Button", "enabled": False}
    controls = [(indicator, Mock(ClassName="FrameIndicator_X")), (header, Mock(ClassName="IconTextButton_X"))]
    monkeypatch.setattr(insert.ui, "controls", lambda st: controls)
    monkeypatch.setattr(insert.timeline, "switches", lambda *args: (None, {"magnet": True}))

    def append():
        return insert.boundary(st, player, [{"timeline": [0, 8]}], 1)

    with pytest.raises(gui.StudioError):
        append()
    image.paste((20, 54, 104), (85, 177, 483, 249))
    assert append() == (509, 212)
    image.putpixel((509, 212), (98, 125, 172))
    with pytest.raises(gui.StudioError):
        append()
    image.putpixel((509, 212), (29, 29, 30))
    player.frame.return_value = 239
    with pytest.raises(gui.StudioError):
        append()
    assert not insert.clipped_end(image, 2, 180)
    assert not insert.clipped_end(image, 484, 304)


def test_catalog_requires_exact_path_unique_basename_and_size(tmp_path, monkeypatch):
    monkeypatch.setattr(insert.draft, "project_dir", lambda pid: tmp_path)
    source = tmp_path/"shot.OSV"
    source.write_bytes(b"test")
    db = sqlite3.connect(tmp_path/"proj.db")
    try:
        db.execute("CREATE TABLE mediaAssetInfo_v3(path TEXT, size INTEGER, duration INTEGER)")
        db.execute("INSERT INTO mediaAssetInfo_v3 VALUES (?,?,?)", (str(source), 4, 300000))
        db.commit()
        assert insert.asset(1, source) == 10
        other = tmp_path/"elsewhere"/"shot.OSV"
        with pytest.raises(gui.StudioError):
            insert.asset(1, other)
        source.write_bytes(b"changed")
        with pytest.raises(gui.StudioError):
            insert.asset(1, source)
        source.write_bytes(b"test")
        db.execute("INSERT INTO mediaAssetInfo_v3 VALUES (?,?,?)", (str(other), 4, 300000))
        db.commit()
        with pytest.raises(gui.StudioError):
            insert.asset(1, source)
    finally:
        db.close()


@pytest.mark.parametrize("ext,kind", [("OSV", "PanoramaVideo"), ("mp4", "VideoClip")])
def test_first_source_uses_full_range_and_can_round_down_by_one_frame(tmp_path, ext, kind):
    source = tmp_path/f"shot.{ext}"
    before = {"ratio": [9, 16], "tracks": [], "markers": [], "fps": [30, 1]}
    clip = {"clip_id": "id", "file": str(source), "type": kind, "source_in": 0, "source_out": 31.765,
            "timeline": [0, 31.733]}
    after = dict(before, tracks=[{"type": 1, "clips": [clip]}])
    assert insert.first_clip(before, after, source, 31.765) == clip
    for changes in ({"ratio": [16, 9]}, {"markers": [1]}, {"tracks": []}, {"fps": [0, 1]}):
        assert not insert.first_clip(before, dict(after, **changes), source, 31.765)
    for changes in ({"source_in": 1}, {"source_out": 31}, {"file": "other"}, {"timeline": [1, 31.733]},
                    {"timeline": [0, 31.7]}, {"type": "title"}):
        saved = dict(before, tracks=[{"type": 1, "clips": [dict(clip, **changes)]}])
        assert not insert.first_clip(before, saved, source, 31.765)


@pytest.mark.parametrize("overlay,correct", [(None, True), (42, True), (None, False)])
def test_ratio_repair_only_on_exact_clip_without_overlays(tmp_path, monkeypatch, overlay, correct):
    from types import SimpleNamespace
    from unittest.mock import Mock

    path = tmp_path/"shot.OSV"
    state = (1, 2, None, (7,), (0, 0, 1600, 900), ())
    before = {"ratio": [9, 16], "tracks": [], "markers": [], "fps": [30, 1]}
    clip = {"clip_id": "id", "file": str(path) if correct else "unexpected.osv", "type": "PanoramaVideo",
            "source_in": 0, "source_out": 5, "timeline": [0, 5]}
    after = dict(before, ratio=[16, 9], tracks=[{"type": 1, "clips": [clip]}])
    drag = Mock()
    change = Mock()
    monkeypatch.setattr(insert.ui, "editor", lambda *a: state)
    monkeypatch.setattr(insert.ui, "identity", lambda *a: (*state[:2], overlay, *state[3:]))
    monkeypatch.setattr(insert.ui, "panel", Mock())
    monkeypatch.setattr(insert.ui, "_drag", drag)
    monkeypatch.setattr(insert, "drop_target", lambda *a: ((1, 2), (3, 4)))
    monkeypatch.setattr(insert, "asset", lambda *a: 5)
    monkeypatch.setattr(insert.media, "source", lambda *a: str(path))
    monkeypatch.setattr(insert.draft, "load", lambda *a: (None, None))
    monkeypatch.setattr(insert.draft, "backup", lambda *a: tmp_path)
    monkeypatch.setattr(insert.draft, "summarize", lambda _:
                        dict(after, ratio=[9, 16]) if change.called else after if drag.called else before)
    monkeypatch.setattr(insert.time, "sleep", lambda _: None)
    monkeypatch.setattr(insert.project_settings, "change", change)
    st = SimpleNamespace(s=.4, hwnd=1)
    if correct and not overlay:
        assert insert.insert(st, 7, str(path))["ratio_restored"]
        change.assert_called_once_with(st, 7, ratio="9:16")
    else:
        with pytest.raises(gui.StudioError):
            insert.insert(st, 7, str(path))
        change.assert_not_called()
    drag.assert_called_once()


def test_require_ordered_clip_ids_and_reject_transitions():
    items = [{"type": "PanoramaVideo", "clip_id": k, "timeline": [i, i+1]} for i, k in enumerate("ab")]
    before = {"tracks": [{"clips": items}]}
    for i in range(3):
        assert insert.insertion_index(before, ["a", "b"], i) == i
    for ids, index in [(None, 0), (["b", "a"], 1), (["a", "b"], 3), (["a", "b"], True)]:
        with pytest.raises(ValueError):
            insert.insertion_index(before, ids, index)
    items[0]["transition_out"] = {"id": "test"}
    with pytest.raises(ValueError):
        insert.insertion_index(before, ["a", "b"], 1)


def test_native_insert_preserves_every_other_clip_and_shift(tmp_path):
    source = tmp_path/"new.OSV"
    first = {"clip_id": "left", "timeline": [0, 3]}
    last = {"clip_id": "right", "timeline": [3, 5], "speed": 2}
    track = {"type": 1, "clips": [first, last]}
    before = {"tracks": [track], "ratio": [16, 9], "fps": [30, 1], "markers": []}
    item = {"type": "PanoramaVideo", "clip_id": "new", "file": str(source), "timeline": [3, 6],
            "source_in": 0, "source_out": 3}
    shifted = dict(last, timeline=[6, 8])
    saved = dict(before, tracks=[dict(track, clips=[first, item, shifted])])
    assert insert.inserted(before, saved, source, 3, 1) == item
    for change in ({"timeline": [6.033, 8]}, {"speed": 1}, {"clip_id": "changed"}):
        saved["tracks"][0]["clips"][-1] = dict(shifted, **change)
        assert not insert.inserted(before, saved, source, 3, 1)
