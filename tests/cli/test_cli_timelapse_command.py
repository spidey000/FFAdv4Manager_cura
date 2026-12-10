import json
from pathlib import Path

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
