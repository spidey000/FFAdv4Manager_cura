"""HTTP contract checks for scheduling uploads and blocking concurrent jobs."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import threading
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from server import ad4_bridge as bridge
from server import current_job
from server import print_scheduler as scheduler


def iso(value):
    return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


class TestSchedulerHTTP(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = bridge.ThreadingHTTPServer(('127.0.0.1', 0), bridge.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=4)

    def request(self, route, obj=None, method=None, body=None, headers=None):
        base = 'http://127.0.0.1:' + str(self.port)
        request_headers = {'Origin': base, **(headers or {})}
        data = body
        if obj is not None:
            request_headers['Content-Type'] = 'application/json'
            data = json.dumps(obj).encode()
        req = Request(base + route, data=data, headers=request_headers,
                      method=method or ('POST' if data is not None else 'GET'))
        with urlopen(req, timeout=4) as response:
            return json.load(response)

    def post_upload(self, route, payload=b'M104 S205\nM140 S55\nG1 X1\n'):
        base = 'http://127.0.0.1:' + str(self.port)
        req = Request(base + route, data=payload, method='POST',
                      headers={'Origin': base, 'Content-Type': 'text/plain'})
        with urlopen(req, timeout=4) as response:
            return json.load(response)

    def test_schedule_upload_blocks_other_prints_and_can_be_cancelled(self):
        due = iso(datetime.now(timezone.utc) + timedelta(minutes=10))
        with TemporaryDirectory() as directory, \
                patch.object(bridge, 'DATA_DIR', Path(directory)), \
                patch.object(bridge, 'FILE_METADATA_PATH', Path(directory) / 'uploaded-files.json'), \
                patch.object(bridge, 'HOST', None), \
                patch.object(bridge, 'SELECTED', {'host': None, 'profile': None}), \
                patch.object(current_job.config, 'load_config',
                             return_value={'host': '192.168.1.42', 'port': 8900}):
            self.assertEqual(self.request('/api/printer/schedule')['scheduled'], None)

            calls = []
            def fake_cli(*args, **kwargs):
                calls.append(args)
                if args[0] == 'upload':
                    self.assertNotIn('--start', args)
                    self.assertEqual(kwargs['_argv'][1:], ['--host', '192.168.1.42', '--port', '8900'])
                    return 'Uploaded and listed: 0:/user/00_01_part.gx\n'
                raise AssertionError(args)

            route = '/api/printer/jobs?start=false&name=part.gcode&schedule_at=' + quote(due)
            with patch.object(bridge, 'command', side_effect=fake_cli):
                with self.assertRaises(HTTPError) as ctx:
                    self.post_upload(route, b'M104 S205\nG1 X1\n')
                self.assertEqual(ctx.exception.code, 422)
                result = self.post_upload(route)
            self.assertFalse(result['started'])
            self.assertEqual(result['scheduled']['remote_path'], '0:/user/00_01_part.gx')
            self.assertEqual(result['scheduled']['due_at'], due)
            self.assertEqual(len(calls), 1)

            state = self.request('/api/printer/schedule')
            self.assertEqual(state['scheduled']['id'], result['scheduled']['id'])
            self.assertEqual(state['scheduled']['selection'],
                             {'host': '192.168.1.42', 'port': 8900, 'profile': None})

            with patch.object(bridge, 'command') as command:
                for route, obj in (
                    ('/api/printer/jobs?start=false&name=other.gcode', None),
                    ('/api/printer/upload?name=other.gcode', None),
                    ('/api/printer/actions', {'action': 'print', 'file': '/data/other.gx'}),
                    ('/api/printer/selection', {'host': '192.168.1.99'}),
                    ('/api/printer/files/delete', {'file': '/data/00_01_part.gx', 'confirm': True}),
                ):
                    with self.subTest(route=route):
                        with self.assertRaises(HTTPError) as ctx:
                            if route.endswith(('jobs?start=false&name=other.gcode',
                                               'upload?name=other.gcode')):
                                self.post_upload(route)
                            else:
                                self.request(route, obj)
                        self.assertEqual(ctx.exception.code, 409)
                command.assert_not_called()

            new_due = iso(datetime.now(timezone.utc) + timedelta(minutes=20))
            updated = self.request('/api/printer/schedule', {
                'action': 'reschedule', 'id': result['scheduled']['id'], 'due_at': new_due})
            self.assertEqual(updated['scheduled']['due_at'], new_due)

            canceled = self.request('/api/printer/schedule', {
                'action': 'cancel', 'id': result['scheduled']['id']})
            self.assertIsNone(canceled['scheduled'])
            self.assertEqual(canceled['canceled']['id'], result['scheduled']['id'])
            with self.assertRaises(HTTPError) as ctx:
                self.request('/api/printer/schedule', {'action': 'cancel'})
            self.assertEqual(ctx.exception.code, 409)

    def test_schedule_upload_rejects_invalid_time_before_upload(self):
        past = iso(datetime.now(timezone.utc) - timedelta(minutes=1))
        with TemporaryDirectory() as directory, \
                patch.object(bridge, 'DATA_DIR', Path(directory)), \
                patch.object(bridge, 'FILE_METADATA_PATH', Path(directory) / 'uploaded-files.json'), \
                patch.object(bridge, 'command') as command:
            for value in (past, 'not-a-timestamp', ''):
                route = '/api/printer/jobs?start=false&name=part.gcode&schedule_at=' + quote(value)
                with self.assertRaises(HTTPError) as ctx:
                    self.post_upload(route)
                self.assertEqual(ctx.exception.code, 422)
            command.assert_not_called()

    def test_schedule_upload_rejects_start_and_timelapse_combinations(self):
        due = iso(datetime.now(timezone.utc) + timedelta(minutes=10))
        with TemporaryDirectory() as directory, \
                patch.object(bridge, 'DATA_DIR', Path(directory)), \
                patch.object(bridge, 'FILE_METADATA_PATH', Path(directory) / 'uploaded-files.json'), \
                patch.object(bridge, 'command') as command:
            for query in ('start=true&', 'start=false&timelapse=true&'):
                route = ('/api/printer/jobs?name=part.gcode&' + query +
                         'schedule_at=' + quote(due))
                with self.assertRaises(HTTPError) as ctx:
                    self.post_upload(route)
                self.assertEqual(ctx.exception.code, 422)
            command.assert_not_called()

    def test_notifications_actions_are_persisted_and_clearable(self):
        with TemporaryDirectory() as directory, \
                patch.object(bridge, 'DATA_DIR', Path(directory)):
            scheduler.add_notification(bridge, kind='scheduled_failed', severity='error',
                                       title='Scheduled print failed', message='Printer offline')
            state = self.request('/api/printer/schedule')
            self.assertEqual(state['unread'], 1)
            notification = state['notifications'][0]
            self.assertEqual(notification['message'], 'Printer offline')
            state = self.request('/api/printer/schedule', {
                'action': 'mark_read', 'id': notification['id']})
            self.assertEqual(state['unread'], 0)
            state = self.request('/api/printer/schedule', {'action': 'clear'})
            self.assertEqual(state['notifications'], [])
