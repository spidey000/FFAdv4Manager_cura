"""HTTP → subprocess transport → archived source → live geometry, without hardware."""
import json
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

from ffadv4manager import config, profiles
from server import ad4_bridge as bridge


def test_uploaded_source_becomes_current_job_preview_through_real_http_and_subprocess(monkeypatch, tmp_path):
    state = tmp_path / 'fake-printer.json'
    fake = tmp_path / 'fake-cli'
    fake.write_text('#!' + sys.executable + '\n' + r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
while args and args[0].startswith('--'):
    args = args[2:]
path = Path(os.environ['AD4_TEST_PRINTER_STATE'])
state = json.loads(path.read_text()) if path.exists() else {'machine_status':'READY'}
if args[0] == 'upload':
    assert Path(args[1]).is_file()
    state = {'machine_status':'BUILDING_FROM_SD','current_file':'/data/00_01_1m_part.gx','progress_percent':42}
    path.write_text(json.dumps(state))
    print('Uploaded and listed: 0:/user/00_01_1m_part.gx')
elif args[0] == 'status': print(json.dumps(state))
elif args[0] == 'position': print(json.dumps({'X':10,'Y':0,'Z':.5}))
elif args == ['profiles', 'list']: print(json.dumps(['same-connection']))
elif args == ['files', '--json']: print(json.dumps(['/data/00_01_1m_part.gx']))
elif args[0] == 'print':
    assert args[1] == '/data/00_01_1m_part.gx'
    path.write_text(json.dumps({'machine_status': 'BUILDING_FROM_SD', 'current_file': args[1]}))
    print('M24 ok')
elif args[0] == 'cancel':
    path.write_text(json.dumps({'machine_status':'READY'}))
    print('ok')
else: raise RuntimeError(args)
''')
    fake.chmod(0o700)
    monkeypatch.setenv('AD4_TEST_PRINTER_STATE', str(state))
    monkeypatch.setenv('FFADV4MANAGER_CONFIG', str(tmp_path / 'config.ini'))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.delenv('AD4_JOB_DOWNLOAD_ARGV', raising=False)
    monkeypatch.setattr(bridge, 'CLI', str(fake))
    monkeypatch.setattr(bridge, 'DATA_DIR', tmp_path / 'data')
    monkeypatch.setattr(bridge, 'FILE_METADATA_PATH', bridge.DATA_DIR / 'uploaded-files.json')
    monkeypatch.setattr(bridge, 'SELECTED', {'host': None, 'profile': None})
    monkeypatch.setattr(bridge, 'HOST', None)
    config.save_config({'host': '192.168.1.42'})
    profiles.add_profile('same-connection', {'host': '192.168.1.42'})
    server = ThreadingHTTPServer(('127.0.0.1', 0), bridge.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = 'http://127.0.0.1:' + str(server.server_port)
    def request(path, data=None, mime='application/json'):
        req = Request(base + path, data=data, headers={'Origin': base, 'Content-Type': mime})
        with urlopen(req, timeout=5) as response:
            return json.load(response)
    try:
        code = (b';TIME:10000\nM104 S205\nM140 S55\nG90\nM83\n'
                b';LAYER:0\nG1 Z.3\nG1 X10 E1\n;TIME_ELAPSED:4000\n'
                b';LAYER:1\nG1 Z.5\nG1 Y10 E1\n;TIME_ELAPSED:9000\n'
                b';LAYER:2\nG1 Z.8\nG1 X0 E1\n;TIME_ELAPSED:10000\n')
        sent = request('/api/printer/upload?name=part.gcode&start=true', code, 'application/octet-stream')
        assert sent['started'] is True
        assert sent['preview_error'] is None
        selected = request('/api/printer/selection', b'{"profile":"same-connection"}')
        assert selected['profile'] == 'same-connection'
        live = request('/api/printer/current-job')
        for sample in (live['status'], request('/api/printer/status')):
            assert sample['has_print_source'] is True
            assert 0 <= sample['elapsed_seconds'] < 10
            assert 'elapsed_seconds_estimate' not in sample
            assert 'remaining_seconds_estimate' not in sample
        files = request('/api/printer/files?details=1')
        assert files[0]['estimated_seconds'] == 10000
        assert live['source']['kind'] == 'server_upload'
        assert not live['source']['remote_verified']
        assert live['layer_total'] == 3
        geometry = request('/api/printer/current-job/toolpath?token=' + live['job_token'])
        assert geometry['layers'][1]['z'] == .5
        time.sleep(2.6)  # Real-time stability debounce must expire across separate observations.
        tracked = request('/api/printer/current-job')
        assert tracked['layer_current'] == 2
        for sample in (tracked['status'], request('/api/printer/status')):
            assert sample['remaining_seconds_estimate'] == 6000
            assert sample['print_started_at'] == live['status']['print_started_at']
        assert request('/api/printer/actions', b'{"action":"cancel"}')['detail'] == 'ok\n'
        stopped = request('/api/printer/current-job')
        assert stopped['active'] is False
        assert stopped['layer_current'] is None
        request('/api/printer/actions', b'{"action":"print","file":"/data/00_01_1m_part.gx"}')
        restarted = request('/api/printer/current-job')['status']
        assert restarted['print_started_at'] > live['status']['print_started_at']
        assert 'remaining_seconds_estimate' not in restarted
        events = request('/api/observability/events?category=printing&event_type=printer.print.start_acknowledged')
        assert [row['print_started_at'] for row in events['events']] == [
            restarted['print_started_at'], live['status']['print_started_at']]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
