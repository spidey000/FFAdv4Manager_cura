import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from ffadv4manager import cli
from ffadv4manager.core.models import PrinterStatus


def test_timelapse_saves_interval_frames_and_manifest(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))
    monkeypatch.setattr(cli.time, "sleep", lambda _seconds: None)

    readings = iter([{"Y": 19}, {}, {"Y": 0}, {"Y": 8},
                     {"Y": -0.5}, {"Y": 0.3}, {"Y": 0.1}, {"Y": -0.8}])
    captured = []

    class Client:
        def __init__(self, *_args, **_kwargs):
            pass

        def position(self):
            return next(readings)

        def status(self):
            return PrinterStatus(raw="", machine_status="BUILDING", current_file="part.gx", sd_current=5, sd_total=10)

    def capture(_url, destination):
        captured.append(Path(destination))
        Path(destination).write_bytes(b"\xff\xd8\xff\xd9")
        return Path(destination)

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    monkeypatch.setattr(cli, "capture_first_frame", capture)
    folder = tmp_path / "timelapse"
    assert cli.main(["--host", "printer", "camera", "timelapse", str(folder), "--count", "2"]) == 0
    assert len(list(folder.glob("frame-*.jpg"))) == 2
    records = [json.loads(line) for line in (folder / "timelapse.jsonl").read_text().splitlines()]
    assert len(records) == 2
    assert records[0]["current_file"] == "part.gx"
    assert records[0]["progress_percent"] == 50
    assert records[0]["y_before_mm"] == -0.5 and records[0]["y_after_mm"] == 0.3
    assert records[1]["y_before_mm"] == 0.1 and records[1]["y_after_mm"] == -0.8
    assert len(captured) == 3  # First photo was deleted because Y moved before the second reading.
    assert all(not path.exists() for path in captured)
    capsys.readouterr()


@pytest.mark.parametrize(("error", "exit_code"), [
    (cli.CameraError("could not read camera stream"), 1),
    (OSError("could not write JPEG"), 1),
    (KeyboardInterrupt(), 130),
])
def test_timelapse_stops_on_capture_error(monkeypatch, tmp_path, capsys, error, exit_code):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))
    client = Mock()
    client.position.return_value = {"Y": 0.0}
    monkeypatch.setattr(cli, "FlashForgeClient", lambda *_a, **_kw: client)

    def capture(_url, output):
        output.write_bytes(b"partial")
        raise error

    monkeypatch.setattr(cli, "capture_first_frame", capture)
    monkeypatch.setattr(cli.time, "sleep", lambda _: pytest.fail("capture errors must not retry"))
    folder = tmp_path / "timelapse"
    assert cli.main(["--host", "printer", "camera", "timelapse", str(folder), "--count", "1"]) == exit_code
    result = capsys.readouterr()
    assert result.out == ""
    if exit_code == 1:
        assert str(error) in result.err
    assert not list(folder.iterdir())


def test_timelapse_duration_without_a_centered_frame_fails(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))
    client = Mock()
    client.position.return_value = {"Y": 10.0}
    monkeypatch.setattr(cli, "FlashForgeClient", lambda *_a, **_kw: client)
    now = [0.0]
    monkeypatch.setattr(cli.time, "monotonic", lambda: now[0])

    def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(cli.time, "sleep", sleep)
    capture = Mock()
    monkeypatch.setattr(cli, "capture_first_frame", capture)
    folder = tmp_path / "timelapse"
    assert cli.main(["--host", "printer", "camera", "timelapse", str(folder), "--duration", "1"]) == 1
    capture.assert_not_called()
    assert "without a centered frame" in capsys.readouterr().err
    assert not list(folder.iterdir())
