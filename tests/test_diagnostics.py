import pytest

from dji360.diagnostics import check_video


def test_spherical_metadata_required_for_panorama():
    stream = {"width": 3840, "height": 1920, "duration": "7.5", "r_frame_rate": "60/1"}
    assert check_video(stream, True, 7.5)["issues"]
    stream["side_data_list"] = [{"projection": "equirectangular"}]
    assert check_video(stream, True, 7.5)["issues"] == []
    assert check_video(stream, False, 7.5)["issues"]
    assert check_video(stream, True, 8)["issues"]


def test_dimensions_and_pixel_aspect():
    stream = {"width": 3840, "height": 2160, "duration": "7.5", "r_frame_rate": "60/1",
              "sample_aspect_ratio": "1:1"}
    assert not check_video(stream, False, 7.51)["issues"]
    stream["sample_aspect_ratio"] = "2:1"
    assert check_video(stream, False, 7.5)["issues"]
    with pytest.raises(ValueError):
        check_video(stream, False, float("nan"))
