from pathlib import Path

import numpy as np
import pytest

from dji360 import finish, media, timing
from dji360.specs import Keyframe
from dji360.timing import Clock, Speed


def test_ramp_and_inverse():
    clock = Clock([Speed(t=0, rate=1), Speed(t=3, rate=2), Speed(t=6, rate=1)])
    assert clock.output(6) == 4.5
    assert clock.output(8) == 6.5
    for t in (0, 0.1, 2, 3, 5.2, 6, 9):
        assert clock.source(clock.output(t)) == pytest.approx(t)
    indices = clock.frames(180, 30)
    assert len(indices) == 135
    assert set(np.diff(indices)) == {1, 2}
    assert indices[1] == 1 and indices[-1] == 179
    assert np.array_equal(Clock([]).frames(60, 30), np.arange(60))
    assert len(Clock([Speed(t=1, rate=0.5)]).frames(30, 30)) == 60


def test_bad_speed():
    with pytest.raises(ValueError):
        Clock([Speed(t=1, rate=2)]*2)
    with pytest.raises(ValueError):
        Speed(t=0, rate=float("nan"))


def test_pulse_train_and_silence():
    samples = np.zeros(48000)
    assert timing.attacks(samples)["accents"] == []
    samples[3000::6000] = 1
    r = timing.attacks(samples)
    assert r["estimated_bpm"] == 120
    assert np.allclose(r["accents"], np.arange(0.25, 4, 0.5), atol=0.02)


def test_sync_accounts_for_prior_clips_and_speed():
    keys = [Keyframe(t=t) for t in [0, 1.18, 1.2, 2]]
    result, report = timing.snap(keys, 2, 2, Clock([Speed(t=0, rate=2)]), [1.5], 0.15, 30)
    assert [k.t for k in result] == [0, 1, 1.2, 2]
    assert len(report) == 1 and report[0]["to"] == 1.5


def test_existing_output_is_never_replaced(tmp_path):
    file = tmp_path / "test.mp4"
    file.write_bytes(b"untouched")
    with pytest.raises(FileExistsError):
        finish.finish(str(file), str(file), [], silent=True)
    assert file.read_bytes() == b"untouched"


@pytest.mark.skipif(not all(Path(p).is_file() for p in (media.FFMPEG, media.FFPROBE)), reason="needs FFmpeg")
def test_finish_encodes_and_checks_frames(tmp_path):
    source = tmp_path / "input.mp4"
    out = tmp_path / "new file.mp4"
    # Generate a small local CFR clip. The fd protocol keeps the file seekable on Windows.
    import subprocess
    with source.open("xb") as target:
        subprocess.run([media.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=2",
                        "-c:v", "libx264", "-f", "mp4", "-fd", "1", "fd:"], stdout=target, check=True)
    result = finish.finish(str(source), str(out), [Speed(t=0, rate=1), Speed(t=2, rate=2)], silent=True)
    assert result["frames"] == 45 and result["duration"] == 1.5
    assert result["verification"]["issues"] == []
    assert out.exists() and source.exists()
