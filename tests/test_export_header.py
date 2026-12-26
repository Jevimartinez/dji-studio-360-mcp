"""An early Done notification may precede the movie header. Only recheck the file."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from dji360 import diagnostics as checks, export_runs, gui


@pytest.fixture
def clock(monkeypatch):
    timer = Mock()
    timer.monotonic.return_value = 10
    monkeypatch.setattr(checks, "time", timer)
    return timer


def test_late_header_does_not_repeat_export_or_drop_stream_checks(clock, monkeypatch):
    monkeypatch.setattr(gui, "_output_size", lambda path: 42_900_000)
    submitted = Mock()
    monkeypatch.setattr(gui, "start_export", submitted)
    monkeypatch.setattr(gui, "wait_export", lambda *_: {"status": "done"})
    monkeypatch.setattr(checks.media, "source", lambda path, _: path)
    error = SimpleNamespace(returncode=1, stderr="[mov] moov atom not found")
    ok = SimpleNamespace(returncode=0, stdout='{"streams":[{"duration":"8","r_frame_rate":"30/1",'
                                           '"width":1920,"height":1080,"pix_fmt":"yuv420p"}]}')
    probe = Mock(side_effect=[error, error, ok])
    monkeypatch.setattr(checks.media, "run", probe)
    job = {"job": 5, "output": "test.mp4", "expected_seconds": 8,
           "settings": {"resolution": "1080P-1920x1080", "frame rate": "60fps", "ten_bit": False}}
    result = export_runs.finish(job, 0, False, None)
    assert result["size_mb"] == 42.9 and result["local_file_available"]
    report = result["verification"]
    assert report["header_rechecks"] == 2
    assert report["issues"] == ["Frame rate differs from Studio's export settings"]
    assert clock.sleep.call_args_list == [call(.5), call(.5)]
    assert probe.call_count == 3
    submitted.assert_not_called()


def test_recheck_budget_shared_by_all_batch_outputs(clock, monkeypatch):
    verify = Mock(side_effect=checks.MissingMovieHeader("not ready"))
    monkeypatch.setattr(checks, "verify", verify)
    result = checks.verify_job(dict(status="done", output_folder="batch", fragment_count=2, outputs=["one", "two"]))
    assert verify.call_count == 14 and clock.sleep.call_count == 12
    assert len(result["issues"]) == 2
    assert verify.call_args.args[0] == "two"


def test_recheck_deadline(clock, monkeypatch):
    clock.monotonic.side_effect = [10, 17]
    verify = Mock(side_effect=checks.MissingMovieHeader("not ready"))
    monkeypatch.setattr(checks, "verify", verify)
    with pytest.raises(checks.MissingMovieHeader):
        checks.verify_job({"status": "done", "output": "sample"})
    assert verify.call_count == 2
    clock.sleep.assert_called_once_with(.5)


@pytest.mark.parametrize("error, status", [(ValueError("Invalid path"), "done"),
                                             (checks.MissingMovieHeader("incomplete"), "exporting")])
def test_other_failures_never_recheck(clock, monkeypatch, error, status):
    verify = Mock(side_effect=error)
    monkeypatch.setattr(checks, "verify", verify)
    with pytest.raises(ValueError):
        checks.verify_job({"status": status, "output": "sample"})
    verify.assert_called_once()
    clock.sleep.assert_not_called()
