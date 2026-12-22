import pytest
from PIL import Image

from dji360 import gui, snapshot


@pytest.mark.parametrize("text,panorama,label,size", [
    ("720P-1280x720", False, "720P", (1280, 720)),
    ("2.7K-2688x1512", False, "2.7K", (2688, 1512)),
    ("1440x720", True, "1440x720", (1440, 720)),
    ("7776×3888", True, "7776x3888", (7776, 3888)),
])
def test_read_native_resolution(text, panorama, label, size):
    assert snapshot.parse(text, panorama) == (label, size)


@pytest.mark.parametrize("text,panorama", [
    ("1920x1080", False), ("4K", False), ("1080P-1920x1080", True), ("2048x1024", True)])
def test_wrong_resolution_dialog(text, panorama):
    with pytest.raises(gui.StudioError):
        snapshot.parse(text, panorama)


@pytest.mark.parametrize("name", ["foo.png", "a.b.jpg", "x:y.jpg", "CON.jpg", "foo..jpg", "foo .jpg",
                                   "missing/x.jpg", "../outside.jpg"])
def test_snapshot_path(tmp_path, name):
    with pytest.raises(ValueError):
        snapshot.destination(tmp_path/name)


def test_refuse_overwrite_and_verify_pixels(tmp_path):
    p = tmp_path/"frame_01.jpg"
    assert snapshot.destination(p) == p
    p.write_bytes(b"partial")
    with pytest.raises(ValueError):
        snapshot.destination(p)
    assert not snapshot.verify_file(p, (240, 120))
    Image.new("RGB", (240, 120)).save(p)
    assert snapshot.verify_file(p, (240, 120))
    assert not snapshot.verify_file(p, (240, 121))


@pytest.mark.parametrize("file_format", ["TIFF", "PNG"])
def test_snapshot_rejects_non_jpeg_content_even_with_jpg_suffix(tmp_path, file_format):
    path = tmp_path/"frame.jpg"
    Image.new("RGB", (240, 120)).save(path, format=file_format)
    assert not snapshot.verify_file(path, (240, 120))


def test_wrong_mode_rejected_before_ui():
    with pytest.raises(ValueError):
        snapshot.capture(None, 1, 0, False, "1440x720", None)
