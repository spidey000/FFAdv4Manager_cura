from ffadv4manager import cli


def test_fan_on_and_off_dispatch_to_part_cooling_controls(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))

    class Client:
        calls = []

        def __init__(self, *_args, **_kwargs):
            pass

        def set_fan(self, speed):
            self.calls.append(("M106", speed))
            return "ok"

        def fan_off(self):
            self.calls.append(("M107",))
            return "ok"

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    Client.calls.clear()
    assert cli.main(["--host", "printer", "fan", "on"]) == 0
    capsys.readouterr()
    assert cli.main(["--host", "printer", "fan", "off"]) == 0
    capsys.readouterr()
    assert Client.calls == [("M106", 255), ("M107",)]


def test_chamber_fan_commands_dispatch_to_m651_m652(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))

    class Client:
        calls = []

        def __init__(self, *_args, **_kwargs):
            pass

        def set_chamber_fan(self):
            self.calls.append("M651 P100")
            return "ok"

        def chamber_fan_off(self):
            self.calls.append("M652")
            return "ok"

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    Client.calls.clear()
    assert cli.main(["--host", "printer", "fan", "chamber", "on"]) == 0
    capsys.readouterr()
    assert cli.main(["--host", "printer", "fan", "chamber", "off"]) == 0
    capsys.readouterr()
    assert Client.calls == ["M651 P100", "M652"]


def test_light_commands_dispatch_to_m146(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FFADV4MANAGER_CONFIG", str(tmp_path / "config.ini"))

    class Client:
        calls = []

        def __init__(self, *_args, **_kwargs):
            pass

        def light_on(self):
            self.calls.append("M146 r255 g255 b255 F0")
            return "ok"

        def light_off(self):
            self.calls.append("M146 r0 g0 b0 F0")
            return "ok"

    monkeypatch.setattr(cli, "FlashForgeClient", Client)
    Client.calls.clear()
    assert cli.main(["--host", "printer", "light", "on"]) == 0
    capsys.readouterr()
    assert cli.main(["--host", "printer", "light", "off"]) == 0
    capsys.readouterr()
    assert Client.calls == ["M146 r255 g255 b255 F0", "M146 r0 g0 b0 F0"]
