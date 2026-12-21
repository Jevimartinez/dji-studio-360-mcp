import pytest

from dji360 import filter_library as library, gui


def test_filter_categories_have_unique_codes_and_a_hidden_slot():
    assert tuple(library.ROWS) == library.CATEGORIES
    codes = [k for row in library.ROWS.values() for k in row if k != "-"]
    assert len(set(codes)) == len(codes) == 131
    assert library.ROWS["retro"][2] == "-"
    assert not library.ROWS["lut"]


@pytest.mark.parametrize("category,preset", [("retro", "-"), ("retro", "W03"), ("bad", None),
                                             ("lut", "A01"), ("aerial", "S01")])
def test_bad_request_stops_before_reading_studio(category, preset):
    with pytest.raises(ValueError):
        library.browse(None, 1, category, preset)


@pytest.mark.parametrize("code,text", [("Vista Pro", "VistaPro"), ("S05", "sos"), ("A01", "AOI"),
                                       ("BW01", "BWOI"), ("U03", "IJ03"), ("AUT01", "AUTOI")])
def test_filter_code_normalizes_only_ambiguous_suffixes(code, text):
    assert library.match(code, text)
    assert not library.match(code, "unknown")
    assert not library.match("A02", text)
    assert not library.match("-", "...")


def test_scrolled_grid_checks_row_offsets():
    class View:
        def ocr(self, box, zoom, image):
            if box[0] == 138:
                return [("A02", (141, 168, 161, 181)), ("A05", (141, 280, 161, 292))]
            return []

    assert library.scroll_origin(View(), None, "aerial", 822) == -143

    class Broken:
        def ocr(self, box, zoom, image):
            return [("A02", (141, 168, 161, 181)), ("A05", (141, 311, 161, 325))]

    with pytest.raises(gui.StudioError):
        library.scroll_origin(Broken(), None, "aerial", 822)


@pytest.mark.parametrize("top,delta", [(-130, 2), (81, 2), (82, 0), (718, 0), (719, -2)])
def test_scroll_in_both_directions_when_studio_remembers_offset(top, delta):
    assert library.scroll_step(top, 822) == delta
