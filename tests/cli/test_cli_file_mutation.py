from types import SimpleNamespace

from ffadv4manager import cli


def test_files_delete_requires_ready_and_calls_client(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))
    calls = []

    class Client:
        def __init__(self, *_args, **_kwargs):
            pass

        def status(self):
            return SimpleNamespace(status_available=True, ready_to_print=True)

        def files(self):
            return ["/data/test.gx"]

        def delete_stored(self, remote_name, listed):
            calls.append((remote_name, listed))
            return remote_name

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    assert cli.main(["--host", "printer", "files", "delete", "/data/test.gx"]) == 0
    assert calls == [("/data/test.gx", ["/data/test.gx"])]
    assert capsys.readouterr().out.strip() == "/data/test.gx"


def test_files_delete_blocks_when_printer_not_ready(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))

    class Client:
        def __init__(self, *_args, **_kwargs):
            pass

        def status(self):
            return SimpleNamespace(status_available=True, ready_to_print=False)

        def delete_stored(self, *_args):
            raise AssertionError("must not mutate a non-ready printer")

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    assert cli.main(["--host", "printer", "files", "delete", "/data/test.gx"]) == 1
    assert "not ready; delete blocked" in capsys.readouterr().err


def _fake_receiver(payload, created):
    class Receiver:
        def __init__(self, host, token, port):
            self.url = "http://127.0.0.1:45678/token1234567890123456"
            self.payload = payload
            self.received = SimpleNamespace(wait=lambda timeout: True)
            self.closed = False
            created.append(self)

        def close(self):
            self.closed = True

    return Receiver


def test_files_download_writes_output_via_local_receiver(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))
    payload = b"xgcode 1.0\n\x00hi"
    created = []

    class Client:
        def __init__(self, *_args, **_kwargs):
            pass

        def status(self):
            return SimpleNamespace(status_available=True, ready_to_print=False)

        def files(self):
            return ["/data/test.gx"]

        def download_stored(self, remote_name, listed, callback_url):
            assert remote_name == "/data/test.gx"
            assert listed == ["/data/test.gx"]
            assert callback_url == "http://127.0.0.1:45678/token1234567890123456"
            return remote_name

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    monkeypatch.setattr(cli, "TransferReceiver", _fake_receiver(payload, created))
    monkeypatch.setattr(cli, "local_ip_for", lambda host, port: "127.0.0.1")
    output = tmp_path / "download.gx"
    assert cli.main(["--host", "printer", "files", "download", "/data/test.gx", "--output", str(output)]) == 0
    assert output.read_bytes() == payload
    assert created and created[0].closed
    assert capsys.readouterr().out.strip() == str(output)


def test_files_download_blocks_unknown_state(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))

    class Client:
        def __init__(self, *_args, **_kwargs):
            pass

        def status(self):
            return SimpleNamespace(status_available=False, ready_to_print=False)

        def download_stored(self, *_args):
            raise AssertionError("must not download with unknown state")

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    assert cli.main(["--host", "printer", "files", "download", "/data/test.gx",
                     "--output", str(tmp_path / "out.gx")]) == 1
    assert "download blocked" in capsys.readouterr().err
