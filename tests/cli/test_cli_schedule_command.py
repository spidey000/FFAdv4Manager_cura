"""Print-scheduler cron command tests through the real ffadv4manager CLI."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socketserver
import sys
import threading

from ffadv4manager import cli


def iso(value):
    return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def write_schedule(data_dir: Path, due_at, *, remote='0:/user/real.gx', host='127.0.0.1', profile=None):
    record = {
        'id': 'schedule-test',
        'remote_path': remote,
        'name': remote.rsplit('/', 1)[-1],
        'due_at': iso(due_at),
        'created_at': iso(datetime.now(timezone.utc)),
        'selection': {'host': host, 'profile': profile},
    }
    (data_dir / 'print-schedule.json').write_text(
        json.dumps({'scheduled': record, 'notifications': []}), encoding='utf-8')


def read_state(data_dir: Path):
    return json.loads((data_dir / 'print-schedule.json').read_text(encoding='utf-8'))


def test_cron_command_uses_pure_cli_for_due_job(monkeypatch, tmp_path, capsys):
    fake = tmp_path / 'fake-adv4'
    log = tmp_path / 'calls.log'
    fake.write_text(
        '#!' + sys.executable + '\n' + r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with Path(os.environ['AD4_TEST_CALLS']).open('a') as fh:
    fh.write(json.dumps(args) + '\n')
if args == ['--host', '192.168.1.42', 'status', '--json']:
    print(json.dumps({'machine_status': 'READY', 'status_available': True}))
elif args == ['--host', '192.168.1.42', 'files', '--json']:
    print(json.dumps(['/data/real.gx']))
elif args == ['--host', '192.168.1.42', 'print', '0:/user/real.gx']:
    print('M23 ok\nM24 ok\n')
else:
    raise RuntimeError(args)
''', encoding='utf-8')
    fake.chmod(0o755)
    monkeypatch.setenv('AD4_CLI', str(fake))
    monkeypatch.setenv('AD4_TEST_CALLS', str(log))
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    write_schedule(data_dir, datetime.now(timezone.utc) - timedelta(seconds=1), host='192.168.1.42')

    assert cli.main(['schedule', 'run', '--data-dir', str(data_dir), '--json']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['started'] is True
    assert result['filename'] == 'real.gx'
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert calls == [
        ['--host', '192.168.1.42', 'status', '--json'],
        ['--host', '192.168.1.42', 'files', '--json'],
        ['--host', '192.168.1.42', 'print', '0:/user/real.gx'],
    ]
    state = read_state(data_dir)
    assert state['scheduled'] is None
    assert state['notifications'][0]['kind'] == 'scheduled_started'


def test_cron_command_does_not_touch_printer_before_due(monkeypatch, tmp_path, capsys):
    fake = tmp_path / 'fake-adv4'
    fake.write_text('#!/bin/sh\nexit 99\n', encoding='utf-8')
    fake.chmod(0o755)
    monkeypatch.setenv('AD4_CLI', str(fake))
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    write_schedule(data_dir, datetime.now(timezone.utc) + timedelta(hours=1))

    assert cli.main(['schedule', 'run', '--data-dir', str(data_dir), '--json']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['pending'] is True
    assert read_state(data_dir)['scheduled']['id'] == 'schedule-test'


def test_cron_command_fails_and_notifies_when_printer_busy(monkeypatch, tmp_path, capsys):
    fake = tmp_path / 'fake-adv4'
    log = tmp_path / 'calls.log'
    fake.write_text(
        '#!' + sys.executable + '\n' + r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with Path(os.environ['AD4_TEST_CALLS']).open('a') as fh:
    fh.write(json.dumps(args) + '\n')
if args[-2:] == ['status', '--json']:
    print(json.dumps({'machine_status': 'BUILDING_FROM_SD', 'status_available': True}))
else:
    raise RuntimeError(args)
''', encoding='utf-8')
    fake.chmod(0o755)
    monkeypatch.setenv('AD4_CLI', str(fake))
    monkeypatch.setenv('AD4_TEST_CALLS', str(log))
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    write_schedule(data_dir, datetime.now(timezone.utc) - timedelta(seconds=1), host='192.168.1.42')

    assert cli.main(['schedule', 'run', '--data-dir', str(data_dir), '--json']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['started'] is False
    assert 'BUILDING_FROM_SD' in result['error']
    state = read_state(data_dir)
    assert state['scheduled'] is None
    assert state['notifications'][0]['kind'] == 'scheduled_failed'
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert all(item[-2] != 'print' for item in calls)


class _FakePrinterHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(2)
        payload = self.request.recv(4096).decode('utf-8', errors='replace')
        command = payload.strip().strip('~').strip()
        self.server.commands.append(command)
        if command == 'M119':
            response = b'MachineStatus: READY\r\nMoveMode: READY\r\nCurrentFile: \r\nok\r\n'
        elif command == 'M105':
            response = b'T0:25/0 B:25/0\r\nok\r\n'
        elif command == 'M27':
            response = b'SD printing byte 0/0\r\nok\r\n'
        elif command == 'M661':
            response = b'CMD M661 Received.\r\nOK\r\n/data/real.gx:\x01metadata\n'
        elif command.startswith('M23 ') or command == 'M24':
            response = b'ok\r\n'
        else:
            response = b'ok\r\n'
        self.request.sendall(response)


def test_cron_command_with_real_cli_against_fake_tcp_printer(monkeypatch, tmp_path, capsys):
    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), _FakePrinterHandler)
    server.daemon_threads = True
    server.commands = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        config = tmp_path / 'config.ini'
        config.write_text(
            f'[connection]\nhost = 127.0.0.1\nport = {server.server_address[1]}\ntimeout = 2\n',
            encoding='utf-8')
        monkeypatch.setenv('FFADV4MANAGER_CONFIG', str(config))
        monkeypatch.delenv('AD4_CLI', raising=False)
        data_dir = tmp_path / 'data'
        data_dir.mkdir()
        write_schedule(data_dir, datetime.now(timezone.utc) - timedelta(seconds=1), host='127.0.0.1')

        assert cli.main(['schedule', 'run', '--data-dir', str(data_dir), '--json']) == 0
        result = json.loads(capsys.readouterr().out)
        assert result['started'] is True
        assert 'M23 0:/user/real.gx' in server.commands
        assert 'M24' in server.commands
        state = read_state(data_dir)
        assert state['scheduled'] is None
        assert state['notifications'][0]['kind'] == 'scheduled_started'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_cron_command_defers_when_execution_lock_is_busy(monkeypatch, tmp_path, capsys):
    from server import print_scheduler

    fake = tmp_path / 'fake-adv4'
    fake.write_text('#!/bin/sh\nexit 99\n', encoding='utf-8')
    fake.chmod(0o755)
    monkeypatch.setenv('AD4_CLI', str(fake))
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    write_schedule(data_dir, datetime.now(timezone.utc) - timedelta(seconds=1), host='192.168.1.42')
    class Bridge:
        DATA_DIR = data_dir
    with print_scheduler.execution_lock(Bridge(), timeout=0):
        assert cli.main(['schedule', 'run', '--data-dir', str(data_dir), '--json']) == 0
        result = json.loads(capsys.readouterr().out)
        assert result['deferred'] is True
        assert read_state(data_dir)['scheduled']['id'] == 'schedule-test'


def test_cron_help_is_available_without_host(monkeypatch, capsys):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("help must not contact a printer")
    monkeypatch.setattr(cli, 'FlashForgeClient', forbidden)
    assert cli.main(['help', 'schedule']) == 0
    output = capsys.readouterr().out
    assert 'cron' in output
    assert 'AD4_DATA_DIR' in output
