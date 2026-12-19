import pytest

from dji360.labels import matches, option_matches, row_center


@pytest.mark.parametrize("text", ["Copy draft", "Duplicate", "Copiarborrador", "复制草稿"])
def test_duplicate_is_a_localized_exact_match(text):
    assert matches("duplicate", text)
    assert not matches("duplicate", "Delete")
    assert not matches("duplicate", "Copiar borrador anterior")


def test_spanish_wrapped_export_labels_at_100_percent():
    lines = [(text, (1106, y, 1155, y + 11)) for text, y in (
        ("Resoluci", 670), ("ón", 684), ("Tasade", 714), ("fotog...", 728),
        ("Tasade", 758), ("bits", 773))]
    box = (1106, 388, 1434, 865)
    assert row_center(lines, box, 0.4, "resolution") == 682
    assert row_center(lines, box, 0.4, "frame rate") == 726
    assert row_center(lines, box, 0.4, "bitrate") == 771


def test_options():
    assert option_matches("recommended", "Recomendada")
    assert option_matches("4K", "4K-3840x2160")
    assert not option_matches("60fps", "50fps")
    assert not option_matches("low", "Recomendada")
    assert matches("panorama", "Vídeo panorámico")
    assert not matches("video", "Vídeo panorámico")
