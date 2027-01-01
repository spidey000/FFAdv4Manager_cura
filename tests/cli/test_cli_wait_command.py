import json
import socket

import pytest

from ffadv4manager import cli
from ffadv4manager.core.models import PrinterStatus


def test_wait_returns_when_bed_is_below_threshold(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))

    class Client:
        def __init__(self, *_args, **_kwargs):
            pass

        def status(self, *, deadline=None):
            return PrinterStatus(raw="", machine_status="READY", bed_current=35)

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    assert cli.main(["--host", "printer", "wait", "--bed-below", "40", "--timeout", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["matched"] is True


def test_wait_rejects_a_match_after_the_deadline(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))
    now = [0.0]
    monkeypatch.setattr(cli.time, "monotonic", lambda: now[0])

    class Client:
        def status(self, *, deadline):
            now[0] = deadline + 0.1
            return PrinterStatus(raw="", machine_status="READY")

    monkeypatch.setattr(cli, "FlashForgeClient", lambda *_a, **_kw: Client())
    assert cli.main(["--host", "printer", "wait", "--state", "READY", "--timeout", "1"]) == 1
    result = capsys.readouterr()
    assert result.out == ""
    assert "Timed out" in result.err


def test_wait_shares_timeout_across_connections_and_reads(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))
    now = [0.0]
    monkeypatch.setattr(cli.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_kw: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 8899))
    ])
    sent, budgets = [], []

    class Socket:
        def __init__(self, *_a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            pass

        def settimeout(self, timeout):
            self.timeout = timeout

        def connect(self, _addr):
            budgets.append(self.timeout)
            now[0] += 0.25

        def sendall(self, data):
            sent.append(data)

        def recv(self, _size):
            budgets.append(self.timeout)
            if sent[-1] == b"~M119\r\n":
                now[0] += 0.25
                return b"MachineStatus: BUILDING\nok\n"
            now[0] += self.timeout
            raise socket.timeout()

    monkeypatch.setattr(socket, "socket", Socket)
    assert cli.main(["--host", "printer", "wait", "--state", "READY", "--timeout", "1"]) == 1
    assert sent == [b"~M119\r\n", b"~M105\r\n"]
    assert budgets == pytest.approx([1.0, 0.75, 0.5, 0.25])
    assert "Timed out" in capsys.readouterr().err
