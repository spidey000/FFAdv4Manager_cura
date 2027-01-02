"""Unit and HTTP regression checks for the persistent print scheduler."""
from datetime import datetime, timedelta, timezone
import json
import threading

import pytest

from server import ad4_bridge as bridge
from server import print_scheduler as scheduler


def iso(value):
    return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(bridge, 'FILE_METADATA_PATH', tmp_path / 'uploaded-files.json')
    monkeypatch.setattr(bridge, 'SELECTED', {'host': '192.168.1.42', 'profile': None})
    monkeypatch.setattr(bridge, 'PRINTER_WRITE_LOCK', threading.RLock())
    monkeypatch.setattr(bridge, 'HOST', None)
    return tmp_path


def make_schedule(due, remote='0:/user/test.gx', name='test.gx'):
    now = datetime.now(timezone.utc)
    return scheduler.create(
        bridge, remote_path=remote, name=name, due_at=iso(due),
        selection={'host': '192.168.1.42', 'profile': None})


def test_create_persists_single_schedule_and_rejects_conflicts(isolated):
    due = datetime.now(timezone.utc) + timedelta(minutes=5)
    created = make_schedule(due)
    assert created['remote_path'] == '0:/user/test.gx'
    state = scheduler.state(bridge)
    assert state['scheduled']['id'] == created['id']
    assert state['unread'] == 0
    assert json.loads((isolated / 'print-schedule.json').read_text())['scheduled']['id'] == created['id']
    with pytest.raises(scheduler.ScheduleConflict):
        make_schedule(due, remote='0:/user/other.gx', name='other.gx')
    with pytest.raises(scheduler.ScheduleConflict):
        scheduler.cancel(bridge, 'wrong-id')
    assert scheduler.cancel(bridge, created['id'])['id'] == created['id']
    assert scheduler.state(bridge)['scheduled'] is None


@pytest.mark.parametrize('due_at', [
    '', 'not-a-date', '2026-01-01T10:00:00', '2020-01-01T10:00:00Z',
])
def test_create_rejects_invalid_or_past_times(isolated, due_at):
    with pytest.raises(ValueError):
        scheduler.create(bridge, remote_path='0:/user/test.gx', name='test.gx',
                         due_at=due_at, selection={'host': '192.168.1.42', 'profile': None})


def test_create_rejects_paths_outside_printer_namespaces(isolated):
    due = iso(datetime.now(timezone.utc) + timedelta(minutes=5))
    for remote in ('../test.gx', '/etc/passwd', '0:/user/nested/test.gx', '0:/user/test.gx\nM24'):
        with pytest.raises(ValueError):
            scheduler.create(bridge, remote_path=remote, name='test.gx', due_at=due,
                             selection={'host': '192.168.1.42', 'profile': None})


def test_reschedule_and_cancel_keep_identity(isolated):
    due = datetime.now(timezone.utc) + timedelta(minutes=5)
    created = make_schedule(due)
    later = due + timedelta(minutes=10)
    updated = scheduler.reschedule(bridge, created['id'], iso(later))
    assert updated['id'] == created['id']
    assert updated['due_at'] == iso(later)
    with pytest.raises(scheduler.ScheduleConflict):
        scheduler.reschedule(bridge, 'wrong-id', iso(later + timedelta(minutes=1)))


def test_due_job_starts_only_when_ready_and_listed(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = make_schedule(now + timedelta(seconds=5))
    calls = []

    def command(*args, **kwargs):
        calls.append((args, kwargs.get('_argv')))
        if args == ('status', '--json'):
            return json.dumps({'machine_status': 'READY', 'status_available': True})
        if args == ('files', '--json'):
            return json.dumps([created['remote_path']])
        if args == ('print', created['remote_path']):
            return 'M23 ok\nM24 ok\n'
        raise AssertionError(args)

    monkeypatch.setattr(bridge, 'command', command)
    assert scheduler.run_due(bridge, now=now + timedelta(seconds=6))['started'] is True
    assert scheduler.state(bridge)['scheduled'] is None
    notification = scheduler.state(bridge)['notifications'][0]
    assert notification['kind'] == 'scheduled_started'
    assert notification['read'] is False
    scheduler.clear(bridge)
    active = {'machine_status': 'BUILDING_FROM_SD', 'status_available': True,
              'current_file': '/data/test.gx', 'progress_percent': 13}
    scope = bridge.print_clock.endpoint(created['selection'])
    stamp = datetime.fromisoformat(notification['created_at'])
    sample = bridge.print_clock.elapsed(isolated, scope, active, now=stamp + timedelta(minutes=108))
    assert sample['elapsed_seconds'] == 6480
    assert sample['print_started_at'] == notification['created_at']
    assert calls[0][1][1:3] == ['--host', '192.168.1.42']
    assert calls[-1][0] == ('print', created['remote_path'])


def test_future_job_does_not_contact_printer(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = make_schedule(now + timedelta(minutes=5))
    def command(*args, **kwargs):
        raise AssertionError('Printer must not be contacted before the due time')
    monkeypatch.setattr(bridge, 'command', command)
    assert scheduler.run_due(bridge, now=now) is None
    assert scheduler.state(bridge)['scheduled']['id'] == created['id']


def test_unreachable_printer_creates_persistent_error_notification(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = make_schedule(now + timedelta(seconds=1))

    def command(*args, **kwargs):
        raise RuntimeError('connection refused')

    monkeypatch.setattr(bridge, 'command', command)
    result = scheduler.run_due(bridge, now=now + timedelta(seconds=2))
    assert result['started'] is False
    assert 'Printer status unavailable' in result['error']
    state = scheduler.state(bridge)
    assert state['scheduled'] is None
    notification = state['notifications'][0]
    assert notification['kind'] == 'scheduled_failed'
    assert notification['severity'] == 'error'
    assert notification['read'] is False
    assert notification['schedule_id'] == created['id']
    assert 'connection refused' in notification['message']


def test_busy_printer_fails_closed_with_error_notification(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = make_schedule(now + timedelta(seconds=1))

    def command(*args, **kwargs):
        if args == ('status', '--json'):
            return json.dumps({'machine_status': 'BUILDING_FROM_SD', 'status_available': True})
        raise AssertionError(args)

    monkeypatch.setattr(bridge, 'command', command)
    result = scheduler.run_due(bridge, now=now + timedelta(seconds=2))
    assert result['started'] is False
    assert 'BUILDING_FROM_SD' in result['error']
    assert scheduler.state(bridge)['scheduled'] is None
    notification = scheduler.state(bridge)['notifications'][0]
    assert notification['kind'] == 'scheduled_failed'
    assert notification['severity'] == 'error'
    assert 'BUILDING_FROM_SD' in notification['message']


def test_due_job_accepts_m661_data_namespace_on_the_saved_printer(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = scheduler.create(
        bridge, remote_path='0:/user/test.gx', name='test.gx',
        due_at=iso(now + timedelta(seconds=1)),
        selection={'profile': 'workshop', 'host': '192.168.1.42', 'port': 8900})
    monkeypatch.setattr(bridge, 'SELECTED', {'host': '192.168.1.99', 'profile': None})

    def command(*args, _argv, **kwargs):
        assert _argv[1:] == ['--host', '192.168.1.42', '--port', '8900']
        if args == ('status', '--json'):
            return json.dumps({'machine_status': 'READY', 'status_available': True})
        if args == ('files', '--json'):
            return json.dumps(['/data/test.gx'])
        if args == ('print', created['remote_path']):
            return 'M23 ok\nM24 ok\n'
        raise AssertionError(args)
    monkeypatch.setattr(bridge, 'command', command)
    assert scheduler.run_due(bridge, now=now + timedelta(seconds=2))['started'] is True


def test_due_job_without_a_saved_connection_does_not_contact_current_printer(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    scheduler.create(bridge, remote_path='/data/test.gx', name='test.gx',
                     due_at=iso(now + timedelta(seconds=1)), selection={})

    def command(*args, **kwargs):
        pytest.fail('A due job must not fall back to the currently selected printer')

    monkeypatch.setattr(bridge, 'command', command)
    assert scheduler.run_due(bridge, now=now + timedelta(seconds=2))['started'] is False
    assert scheduler.state(bridge)['notifications'][0]['kind'] == 'scheduled_failed'


def test_execution_lock_defers_due_job(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = make_schedule(now + timedelta(seconds=1))
    def command(*args, **kwargs):
        raise AssertionError('Printer must not be contacted while another operation holds the lock')
    monkeypatch.setattr(bridge, 'command', command)
    with scheduler.execution_lock(bridge, timeout=0):
        assert scheduler.run_due(bridge, now=now + timedelta(seconds=2)) is None
    assert scheduler.state(bridge)['scheduled']['id'] == created['id']


def test_missing_file_fails_without_starting_print(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    make_schedule(now + timedelta(seconds=1))

    def command(*args, **kwargs):
        if args == ('status', '--json'):
            return json.dumps({'machine_status': 'READY', 'status_available': True})
        if args == ('files', '--json'):
            return json.dumps(['0:/user/other.gx'])
        if args[0] == 'print':
            raise AssertionError('print must not be called for a missing file')
        raise AssertionError(args)

    monkeypatch.setattr(bridge, 'command', command)
    result = scheduler.run_due(bridge, now=now + timedelta(seconds=2))
    assert result['started'] is False
    assert 'no longer on the printer' in result['error']
    assert scheduler.state(bridge)['notifications'][0]['kind'] == 'scheduled_failed'


def test_missed_schedule_fails_without_contacting_printer(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = make_schedule(now + timedelta(seconds=1))
    def command(*args, **kwargs):
        raise AssertionError('Printer must not be contacted for a missed schedule')
    monkeypatch.setattr(bridge, 'command', command)
    result = scheduler.run_due(bridge, now=now + timedelta(minutes=10))
    assert result['started'] is False
    assert 'Missed scheduled time' in result['error']
    assert scheduler.state(bridge)['scheduled'] is None
    notification = scheduler.state(bridge)['notifications'][0]
    assert notification['kind'] == 'scheduled_failed'
    assert 'Missed scheduled time' in notification['message']
    assert created['id'] == notification['schedule_id']


def test_worker_lock_contention_leaves_schedule_pending(isolated, monkeypatch):
    now = datetime.now(timezone.utc)
    created = make_schedule(now + timedelta(seconds=1))
    class BusyLock:
        def acquire(self, timeout=0):
            return False
        def release(self):
            pass
    monkeypatch.setattr(bridge, 'PRINTER_WRITE_LOCK', BusyLock())
    assert scheduler.run_due(bridge, now=now + timedelta(seconds=2)) is None
    assert scheduler.state(bridge)['scheduled']['id'] == created['id']


def test_notifications_can_be_read_dismissed_and_cleared(isolated):
    scheduler.add_notification(bridge, kind='scheduled_failed', severity='error',
                               title='Failed', message='No printer')
    scheduler.add_notification(bridge, kind='scheduled_started', severity='info',
                               title='Started', message='File started')
    state = scheduler.state(bridge)
    assert state['unread'] == 2
    first = state['notifications'][0]['id']
    state = scheduler.dismiss(bridge, first)
    assert state['unread'] == 1
    state = scheduler.mark_read(bridge)
    assert state['unread'] == 0
    assert scheduler.state(bridge)['notifications'][0]['kind'] == 'scheduled_failed'
    assert scheduler.clear(bridge)['notifications'] == []
