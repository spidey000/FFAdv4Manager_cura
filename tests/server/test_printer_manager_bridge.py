"""Regression checks for the local printer manager bridge; no physical printer needed."""
import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from ffadv4manager.core.gcode_to_gx import GCODE_OFFSET
from server import ad4_bridge as bridge


def valid_test_gx():
    from ffadv4manager.core.gx_converter.gx_writer import encode_gx
    from ffadv4manager.core.gx_converter.metadata import PrintMetadata
    from ffadv4manager.core.gx_converter.thumbnail import extract_thumbnail_bmp
    return encode_gx(PrintMetadata(nozzle_right=205, bed_temp=55),
                     extract_thumbnail_bmp([]), "M104 S205\nG1 X1\n")


class BridgeChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), bridge.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=4)

    def request(self, route, obj=None, origin=None):
        url = 'http://127.0.0.1:' + str(self.port) + route
        headers = {'Origin': origin or 'http://127.0.0.1:' + str(self.port)}
        if obj is None:
            req = Request(url, headers=headers)
        else:
            headers['Content-Type'] = 'application/json'
            req = Request(url, data=json.dumps(obj).encode(), headers=headers)
        with urlopen(req, timeout=4) as response:
            return json.load(response)

    def test_safe_names_and_private_host(self):
        self.assertEqual(bridge.safe_filename('model.gcode'), 'model.gcode')
        self.assertEqual(bridge.safe_filename('Pieza ágil.gcode'), 'Pieza agil.gcode')
        with self.assertRaises(ValueError):
            bridge.safe_filename('../evil.gx')
        with self.assertRaises(ValueError):
            bridge.safe_filename('evil.exe')
        self.assertTrue(bridge.private_ip('192.168.1.5'))
        self.assertFalse(bridge.private_ip('8.8.8.8'))
        self.assertFalse(bridge.private_ip('127.0.0.1'))

    def test_session_endpoint_and_reject_cross_origin(self):
        self.assertIn('notifying', self.request('/api/printer/session'))
        with self.assertRaises(HTTPError) as ctx:
            self.request('/api/printer/actions', {'action': 'pause'}, 'https://untrusted.example')
        self.assertEqual(ctx.exception.code, 403)

    def test_status_and_whitelisted_action(self):
        def cmd(*args, **kwargs):
            if args == ('status', '--json'):
                return '{"machine_status":"READY","bed_current":25}'
            if args == ('pause',):
                return 'ok'
            raise AssertionError('unexpected command ' + repr(args))
        with patch.object(bridge, 'command', side_effect=cmd):
            import time
            self.request('/api/printer/status')  # Cold display read starts one worker.
            for _ in range(30):
                state = self.request('/api/printer/status')
                if not state.get('refreshing'):
                    break
                time.sleep(.01)
            self.assertEqual(state['machine_status'], 'READY')
            self.assertEqual(self.request('/api/printer/actions', {'action': 'pause'}), {'detail': 'ok'})
        with self.assertRaises(HTTPError) as ctx:
            self.request('/api/printer/actions', {'action': 'home'})
        self.assertEqual(ctx.exception.code, 502)

    def test_doctor_returns_failed_checks_as_structured_report(self):
        import subprocess
        report = {'checks': [{'name': 'camera_http', 'ok': False, 'error': 'offline'}]}
        result = subprocess.CompletedProcess([], 1, json.dumps(report), '')
        with patch.object(bridge.subprocess, 'run', return_value=result):
            response = self.request('/api/printer/diagnostics?kind=doctor')
        self.assertEqual(response['output'], report)

    def test_cancel_and_other_commands_do_not_wait_for_video_encoding(self):
        import time
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        def encode(_reason):
            entered.set()
            release.wait(3)
            finished.set()
        try:
            with patch.object(bridge, 'command', return_value='ok'), patch.object(bridge.TIMELAPSES, 'stop', side_effect=encode):
                started = time.monotonic()
                self.assertEqual(self.request('/api/printer/actions', {'action': 'cancel'}), {'detail': 'ok'})
                self.assertLess(time.monotonic() - started, 1)
                self.assertTrue(entered.wait(1))
                self.assertEqual(self.request('/api/printer/actions', {'action': 'pause'}), {'detail': 'ok'})
        finally:
            release.set()
            self.assertTrue(finished.wait(2))

    def test_urgent_controls_bypass_a_slow_transfer_lock(self):
        with patch.object(bridge, 'command', return_value='ok'):
            with bridge.PRINTER_WRITE_LOCK:
                for action in ('pause', 'resume'):
                    self.assertEqual(self.request('/api/printer/actions', {'action': action}), {'detail': 'ok'})

    def test_duplicate_transfer_is_rejected_instead_of_queued(self):
        with bridge.PRINTER_WRITE_LOCK:
            with patch.object(bridge, 'command') as command:
                with self.assertRaises(HTTPError) as ctx:
                    self.request('/api/printer/actions', {'action': 'print', 'file': '/data/test.gx'})
                self.assertEqual(ctx.exception.code, 409)
                self.assertEqual(json.load(ctx.exception)['outcome'], 'not_started')
                command.assert_not_called()

    def test_remote_print_requires_listed_filename(self):
        def cmd(*args, **kwargs):
            if args == ('files', '--json'):
                return '["/data/good.gx"]'
            if args == ('print', '/data/good.gx'):
                return 'started'
            raise AssertionError(args)
        with patch.object(bridge, 'command', side_effect=cmd):
            self.assertEqual(self.request('/api/printer/actions',
                              {'action': 'print', 'file': '/data/good.gx'})['detail'], 'started')
            with self.assertRaises(HTTPError):
                self.request('/api/printer/actions',
                             {'action': 'print', 'file': '/data/other.gx'})

    def test_discovery_replaces_the_old_ip_only_after_verifying_and_saving(self):
        old = '192.168.1.12'
        new = '192.168.1.42'
        device = {'name': 'Workshop', 'ip': new, 'port': 8899}
        discovery = bridge.printer_discovery
        with (patch.object(bridge, 'DISCOVERED', {old}),
              patch.object(bridge, 'SELECTED', {'host': old, 'profile': None}),
              patch.object(discovery, 'discover_adventurer4', return_value=[device]) as scan,
              patch.object(discovery, 'identify_adventurer4', return_value=None) as verify,
              patch.object(bridge, 'command') as command):
            with self.assertRaises(HTTPError) as ctx:
                self.request('/api/printer/discover', {}, 'https://untrusted.example')
            self.assertEqual(ctx.exception.code, 403)
            scan.assert_not_called()
            self.assertEqual(self.request('/api/printer/discover', {}), [device])

            for host in (old, '192.168.1.99'):
                with self.assertRaises(HTTPError):
                    self.request('/api/printer/selection', {'host': host})
            verify.assert_not_called()
            with self.assertRaises(HTTPError):
                self.request('/api/printer/selection', {'host': new})
            command.assert_not_called()
            self.assertEqual(bridge.cli_argv('status')[-3:], ['--host', old, 'status'])

            verify.return_value = device
            command.side_effect = OSError('Configuration is not writable')
            with self.assertRaises(HTTPError):
                self.request('/api/printer/selection', {'host': new})
            self.assertEqual(bridge.cli_argv('status')[-3:], ['--host', old, 'status'])

            command.reset_mock(side_effect=True)
            selection = self.request('/api/printer/selection', {'host': new})
            self.assertEqual(selection, {'host': new, 'profile': None})
            command.assert_called_once_with('config', 'set', '--host', new, '--port', '8899', selected=False)
            self.assertEqual(bridge.cli_argv('status')[-3:], ['--host', new, 'status'])


    def test_slicer_upload_and_download_use_same_checked_gx(self):
        calls = []
        code = b';nozzle_temperature=200\nM104 S210\nM140 S0\nG1 X10\nM104 S205\n'

        def fake_cli(*args, **kwargs):
            self.assertEqual(args[0], 'upload')
            temp = Path(args[1])
            calls.append((temp.name, temp.read_bytes()))
            return 'uploaded\nUploaded and listed: 0:/user/01_02_1.23m_Benchy.gx\n'

        url = 'http://127.0.0.1:' + str(self.port) + '/api/printer/jobs?start=false&name=Benchy.gcode'
        headers = {'Origin': 'http://127.0.0.1:' + str(self.port),
                   'Content-Type': 'text/plain; charset=utf-8'}
        with patch.object(bridge, 'command', side_effect=fake_cli):
            request = Request(url, data=code, headers=headers, method='POST')
            with urlopen(request, timeout=4) as response:
                result = json.load(response)
            headers['Content-Type'] = 'application/octet-stream'
            url = headers['Origin'] + '/api/printer/tools/convert?name=Benchy.gcode'
            with urlopen(Request(url, data=code, headers=headers), timeout=4) as response:
                gx = response.read()
        self.assertEqual(calls, [('Benchy.gx', gx)])
        self.assertEqual(struct.unpack_from('<2h', gx, 50), (0, 210))
        self.assertEqual(gx[GCODE_OFFSET:], code)
        self.assertEqual(result['remote_name'], '01_02_1.23m_Benchy.gx')
        self.assertEqual(result['remote_path'], '0:/user/01_02_1.23m_Benchy.gx')
        self.assertFalse(result['started'])

    def test_unsafe_final_gx_never_reaches_upload_or_download(self):
        base = 'http://127.0.0.1:' + str(self.port)
        headers = {'Origin': base, 'Content-Type': 'application/octet-stream'}
        # The converter drops invalid UTF-8 bytes, exposing an unsafe command.
        code = b'M104 S205\nM140 S55\nM1\xff04 S240\n'
        with patch.object(bridge, 'command') as command:
            for action in ('upload', 'tools/convert'):
                req = Request(base + '/api/printer/' + action + '?name=part.gcode', data=code, headers=headers)
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(req, timeout=4)
                self.assertEqual(ctx.exception.code, 422)
                self.assertIn('Artillery PLA', json.load(ctx.exception)['error'])
            command.assert_not_called()

    def test_confirmed_upload_with_missing_profile_reports_preview_error_without_archiving(self):
        base = 'http://127.0.0.1:' + str(self.port)
        req = Request(base + '/api/printer/upload?name=part.gcode', data=b';TIME:61\nM104 S205\nM140 S55\nG1 X5\n',
                      headers={'Origin': base, 'Content-Type': 'application/octet-stream'})
        with TemporaryDirectory() as directory:
            data_dir = Path(directory)
            metadata_path = data_dir / 'uploaded-files.json'
            with patch.dict('os.environ', {'XDG_CONFIG_HOME': directory,
                                           'FFADV4MANAGER_CONFIG': str(data_dir / 'config.ini')}), \
                    patch.object(bridge, 'DATA_DIR', data_dir), \
                    patch.object(bridge, 'FILE_METADATA_PATH', metadata_path), \
                    patch.object(bridge, 'SELECTED', {'host': None, 'profile': 'removed'}), \
                    patch.object(bridge, 'command', return_value='Uploaded and listed: 0:/user/part.gx'):
                with urlopen(req, timeout=4) as response:
                    result = json.load(response)
            self.assertEqual(result['remote_name'], 'part.gx')
            self.assertIn('removed', result['preview_error'])
            self.assertFalse(metadata_path.exists())
            self.assertFalse((data_dir / 'print-sources').exists())

    def test_failed_transfer_reports_phase_and_never_repeats_send(self):
        base = 'http://127.0.0.1:' + str(self.port)
        for stage in ('preflight', 'upload_and_verify', 'print_start'):
            with self.subTest(stage=stage):
                error = bridge.PrinterCommandError('missing response', {'stage': stage})
                with patch.object(bridge, 'command', side_effect=error) as command:
                    req = Request(base + '/api/printer/jobs?name=part.gcode&start=true',
                                  data=b'M104 S205\nM140 S55\nG1 X1\n', method='POST',
                                  headers={'Origin': base, 'Content-Type': 'text/plain'})
                    with self.assertRaises(HTTPError) as ctx:
                        urlopen(req, timeout=4)
                    result = json.load(ctx.exception)
                self.assertEqual(command.call_count, 1)
                self.assertEqual(result['stage'], stage)
                self.assertEqual(result['retry_safe'], stage == 'preflight')
                self.assertEqual(result['outcome'], 'not_started' if stage == 'preflight' else 'unknown')

    def test_gx_filename_preview_and_upload_use_same_tags_without_hardware(self):
        base = 'http://127.0.0.1:' + str(self.port)
        code = b';TIME:61\n;Filament used: 0.5m\n; nozzle_diameter = 0.4\nM104 S205\nM140 S55\nG1 X5\n'
        tags = 'model,nozzle,time'
        expected = 'part_nozzle-0.4mm_00_01.gx'
        with patch.object(bridge, 'command') as command:
            result = self.request('/api/printer/tools/gx-name', {
                'name': 'part.gcode', 'tags': tags, 'header': code.decode(),
            })
            self.assertEqual(result['name'], expected)
            command.assert_not_called()
            self.assertEqual(self.request('/api/printer/tools/gx-name', {'tags': 'model,infill'})['name'],
                             'demo-cube-20mm_20pct.gx')
        with patch.object(bridge, 'command', return_value='Uploaded and listed: 0:/user/' + expected) as command:
            req = Request(base + '/api/printer/jobs?name=part.gcode&gx_tags=' + tags, data=code,
                          headers={'Origin': base, 'Content-Type': 'text/plain'})
            with urlopen(req, timeout=4) as response:
                self.assertEqual(json.load(response)['remote_name'], expected)
            self.assertIn('--remote-name=' + expected, command.call_args.args)
            for invalid in ('', 'time,time'):
                req = Request(base + '/api/printer/jobs?name=part.gcode&gx_tags=' + invalid, data=code,
                              headers={'Origin': base, 'Content-Type': 'text/plain'})
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(req, timeout=4)
                self.assertEqual(ctx.exception.code, 422)
            self.assertEqual(command.call_count, 1)

    def test_uploaded_gx_filename_is_preserved_and_missing_job_name_rejected(self):
        def fake_cli(*args, **kwargs):
            self.assertEqual(Path(args[1]).name, 'my-part.gx')
            return 'Uploaded and listed: 0:/user/00_33_0.54m_my-part.gx\n'

        base = 'http://127.0.0.1:' + str(self.port)
        headers = {'Origin': base, 'Content-Type': 'application/octet-stream'}
        with patch.object(bridge, 'command', side_effect=fake_cli):
            req = Request(base + '/api/printer/upload?name=my-part.gx',
                          data=valid_test_gx(),
                          headers=headers, method='POST')
            with urlopen(req, timeout=4) as response:
                self.assertEqual(json.load(response)['remote_name'], '00_33_0.54m_my-part.gx')
        req = Request(base + '/api/printer/jobs?start=false', data=b'G28\n',
                      headers={'Origin': base, 'Content-Type': 'text/plain'}, method='POST')
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req, timeout=4)
        self.assertEqual(ctx.exception.code, 400)


    def test_stored_file_download_receives_bounded_post_and_returns_bytes(self):
        from server import stored_files
        from urllib.request import Request, urlopen
        payload = valid_test_gx()
        base = 'http://127.0.0.1:' + str(self.port)

        def fake_command(*args, **kwargs):
            if args == ('files', '--json'):
                return json.dumps(['/data/test.gx'])
            if args[:2] == ('files', 'download') and args[2] == '/data/test.gx':
                Path(args[args.index('--output') + 1]).write_bytes(payload)
                return str(args[args.index('--output') + 1])
            raise AssertionError(args)

        with patch.object(stored_files, '_selected_connection', return_value='192.168.1.42'), \
                patch.object(bridge, 'command', side_effect=fake_command):
            req = Request(base + '/api/printer/files/download',
                          data=json.dumps({'file': '/data/test.gx'}).encode(),
                          headers={'Origin': base, 'Content-Type': 'application/json'}, method='POST')
            with urlopen(req, timeout=6) as response:
                self.assertEqual(response.read(), payload)
                self.assertEqual(response.headers['Content-Type'], 'application/octet-stream')
                self.assertIn('test.gx', response.headers['Content-Disposition'])

    def test_stored_file_open_returns_validated_text_for_layers(self):
        from server import stored_files
        payload = valid_test_gx()

        def fake_command(*args, **kwargs):
            if args == ('files', '--json'):
                return json.dumps(['/data/test.gx'])
            if args[:2] == ('files', 'download') and args[2] == '/data/test.gx':
                Path(args[args.index('--output') + 1]).write_bytes(payload)
                return str(args[args.index('--output') + 1])
            raise AssertionError(args)

        with patch.object(stored_files, '_selected_connection', return_value='192.168.1.42'), \
                patch.object(stored_files.current_job, 'remember_download',
                             return_value={'kind': 'printer_download', 'remote_verified': True}), \
                patch.object(bridge, 'command', side_effect=fake_command):
            result = self.request('/api/printer/files/open', {'file': '/data/test.gx'})
        self.assertEqual(result['file'], '/data/test.gx')
        self.assertIn('G1 X1', result['text'])
        self.assertEqual(result['source']['kind'], 'printer_download')

    def test_stored_file_delete_requires_confirmation_and_listing(self):
        from server import stored_files
        calls = []

        def fake_command(*args, **kwargs):
            calls.append(args)
            if args == ('files', '--json'):
                return json.dumps(['/data/test.gx'])
            if args[:2] == ('files', 'delete') and args[2] == '/data/test.gx':
                return '/data/test.gx'
            raise AssertionError(args)

        with patch.object(bridge, 'command', side_effect=fake_command), \
                patch.object(stored_files.current_job, 'forget') as forget:
            for body in ({'file': '/data/test.gx'},
                         {'file': '/data/other.gx', 'confirm': True},
                         {'file': '/data/test.gx', 'confirm': False}):
                with self.assertRaises(HTTPError):
                    self.request('/api/printer/files/delete', body)
            result = self.request('/api/printer/files/delete',
                                  {'file': '/data/test.gx', 'confirm': True})
            self.assertEqual(result, {'deleted': '/data/test.gx'})
        self.assertIn(('files', 'delete', '/data/test.gx'), calls)
        forget.assert_called_once_with(bridge, '/data/test.gx')

    def test_chamber_fan_actions_are_whitelisted(self):
        def cmd(*args, **kwargs):
            self.assertEqual(args[:2], ('fan', 'chamber'))
            return 'ok'
        with patch.object(bridge, 'command', side_effect=cmd):
            self.assertEqual(self.request('/api/printer/actions',
                              {'action': 'chamber_fan_on'})['detail'], 'ok')
            self.assertEqual(self.request('/api/printer/actions',
                              {'action': 'chamber_fan_off'})['detail'], 'ok')

    def test_extruder_light_actions_are_whitelisted(self):
        def cmd(*args, **kwargs):
            self.assertEqual(args, ('light', 'on') if self.call == 0 else ('light', 'off'))
            self.call += 1
            return 'ok'
        self.call = 0
        with patch.object(bridge, 'command', side_effect=cmd):
            self.assertEqual(self.request('/api/printer/actions',
                              {'action': 'light_on'})['detail'], 'ok')
            self.assertEqual(self.request('/api/printer/actions',
                              {'action': 'light_off'})['detail'], 'ok')


if __name__ == '__main__':
    unittest.main()
