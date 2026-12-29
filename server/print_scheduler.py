"""Persistent single-job print scheduler and its user-visible notifications.

The scheduler never polls the printer while idle. It only checks once a saved
job's due time is reached, under the same write lock as uploads and print
actions, and fails closed with a notification if the printer is not ready.
"""
from datetime import datetime, timedelta, timezone
import json
import os
import re
import threading
import uuid

LOCK = threading.RLock()
WORKER = None
STOP_EVENT = threading.Event()
MAX_NOTIFICATIONS = 40
MAX_HORIZON = timedelta(days=366)
MISSED_GRACE = timedelta(minutes=5)
UNAVAILABLE_STATES = {'', 'UNKNOWN', 'OFFLINE', 'DISCONNECTED', 'UNAVAILABLE', 'ERROR',
                      'NOT CONNECTED'}
REMOTE_PATH = re.compile(r'(?:/data/|0:/user/)[^\x00-\x1f\x7f/]+\Z')


class ScheduleConflict(RuntimeError):
    """The requested operation conflicts with the single pending schedule."""


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def _parse_time(value, label='due_at'):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(label + ' is required')
    try:
        parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError as exc:
        raise ValueError(label + ' must be an ISO-8601 timestamp') from exc
    if parsed.tzinfo is None:
        raise ValueError(label + ' must include a timezone')
    return parsed.astimezone(timezone.utc)


def _path(bridge):
    return bridge.DATA_DIR / 'print-schedule.json'


def _empty():
    return {'scheduled': None, 'notifications': []}


def _load(bridge):
    try:
        value = json.loads(_path(bridge).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return _empty()
    if not isinstance(value, dict):
        return _empty()
    scheduled = value.get('scheduled')
    if not isinstance(scheduled, dict):
        scheduled = None
    notifications = value.get('notifications')
    if not isinstance(notifications, list):
        notifications = []
    return {'scheduled': scheduled, 'notifications': notifications[:MAX_NOTIFICATIONS]}


def _save(bridge, value):
    path = _path(bridge)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True), encoding='utf-8')
    os.replace(temporary, path)


def _selection(bridge):
    with bridge.STATE_LOCK:
        selected = dict(bridge.SELECTED)
    return {'profile': selected.get('profile'), 'host': selected.get('host')}


def _argv_for(bridge, selection, *args):
    argv = [bridge.CLI]
    profile = selection.get('profile') if isinstance(selection, dict) else None
    host = selection.get('host') if isinstance(selection, dict) else None
    if isinstance(profile, str) and profile:
        argv += ['--profile', profile]
    elif isinstance(host, str) and host:
        argv += ['--host', host]
    elif getattr(bridge, 'HOST', None):
        argv += ['--host', bridge.HOST]
    argv.extend(args)
    return argv


def validate_due(value, now=None):
    parsed = _parse_time(value)
    now = _now() if now is None else now
    if parsed <= now:
        raise ValueError('La fecha de inicio debe ser futura')
    if parsed > now + MAX_HORIZON:
        raise ValueError('La fecha de inicio no puede superar un año')
    return parsed


def validate_remote_path(value):
    if not isinstance(value, str) or not REMOTE_PATH.fullmatch(value):
        raise ValueError('Ruta remota no válida para programar la impresión')
    return value


def state(bridge, *, now=None):
    with LOCK:
        data = _load(bridge)
        notifications = data['notifications']
        return {
            'scheduled': data['scheduled'],
            'notifications': notifications,
            'unread': sum(1 for item in notifications
                          if isinstance(item, dict) and not item.get('read')),
            'server_time': _iso(_now() if now is None else now),
        }


def has_scheduled(bridge):
    with LOCK:
        return isinstance(_load(bridge).get('scheduled'), dict)


def is_scheduled_file(bridge, remote_path):
    with LOCK:
        scheduled = _load(bridge).get('scheduled')
    return isinstance(scheduled, dict) and scheduled.get('remote_path') == remote_path


def ensure_available(bridge):
    if has_scheduled(bridge):
        raise ScheduleConflict(
            'Hay una impresión programada. Cancélala en Printer antes de enviar o imprimir otro trabajo.')


def create(bridge, *, remote_path, name, due_at, selection):
    due = validate_due(due_at)
    remote_path = validate_remote_path(remote_path)
    if not isinstance(name, str) or not name.strip():
        name = remote_path.rsplit('/', 1)[-1]
    if not isinstance(selection, dict):
        raise ValueError('Selección de impresora no válida')
    clean_selection = {
        'profile': selection.get('profile') if isinstance(selection.get('profile'), str) else None,
        'host': selection.get('host') if isinstance(selection.get('host'), str) else None,
    }
    now = _now()
    record = {
        'id': uuid.uuid4().hex,
        'remote_path': remote_path,
        'name': name,
        'due_at': _iso(due),
        'created_at': _iso(now),
        'selection': clean_selection,
    }
    with LOCK:
        data = _load(bridge)
        if isinstance(data.get('scheduled'), dict):
            raise ScheduleConflict(
                'Ya hay una impresión programada. Cancélala en Printer antes de programar otra.')
        data['scheduled'] = record
        _save(bridge, data)
    return record


def cancel(bridge, schedule_id=None):
    with LOCK:
        data = _load(bridge)
        scheduled = data.get('scheduled')
        if not isinstance(scheduled, dict):
            raise ScheduleConflict('No hay ninguna impresión programada')
        if schedule_id is not None and scheduled.get('id') != schedule_id:
            raise ScheduleConflict('La impresión programada cambió; actualiza antes de cancelar')
        data['scheduled'] = None
        _save(bridge, data)
    return scheduled


def reschedule(bridge, schedule_id, due_at):
    due = validate_due(due_at)
    with LOCK:
        data = _load(bridge)
        scheduled = data.get('scheduled')
        if not isinstance(scheduled, dict):
            raise ScheduleConflict('No hay ninguna impresión programada')
        if scheduled.get('id') != schedule_id:
            raise ScheduleConflict('La impresión programada cambió; actualiza antes de reprogramar')
        scheduled = {**scheduled, 'due_at': _iso(due), 'updated_at': _iso(_now())}
        data['scheduled'] = scheduled
        _save(bridge, data)
    return scheduled


def add_notification(bridge, *, kind, severity, title, message, schedule_id=None):
    notification = {
        'id': uuid.uuid4().hex,
        'kind': kind,
        'severity': severity,
        'title': title,
        'message': message,
        'created_at': _iso(_now()),
        'read': False,
        'schedule_id': schedule_id,
    }
    with LOCK:
        data = _load(bridge)
        data['notifications'] = [notification, *data['notifications']][:MAX_NOTIFICATIONS]
        _save(bridge, data)
    return notification


def mark_read(bridge, notification_id=None):
    with LOCK:
        data = _load(bridge)
        changed = False
        for item in data['notifications']:
            if not isinstance(item, dict):
                continue
            if notification_id is None or item.get('id') == notification_id:
                if not item.get('read'):
                    item['read'] = True
                    changed = True
        if changed:
            _save(bridge, data)
    return state(bridge)


def dismiss(bridge, notification_id):
    if not isinstance(notification_id, str) or not notification_id:
        raise ValueError('Notificación no válida')
    with LOCK:
        data = _load(bridge)
        data['notifications'] = [item for item in data['notifications']
                                 if not (isinstance(item, dict) and item.get('id') == notification_id)]
        _save(bridge, data)
    return state(bridge)


def clear(bridge):
    with LOCK:
        data = _load(bridge)
        data['notifications'] = []
        _save(bridge, data)
    return state(bridge)


def _finish(bridge, scheduled, *, success, detail):
    with LOCK:
        data = _load(bridge)
        current = data.get('scheduled')
        if not isinstance(current, dict) or current.get('id') != scheduled.get('id'):
            return None
        data['scheduled'] = None
        if success:
            data['notifications'] = [{
                'id': uuid.uuid4().hex,
                'kind': 'scheduled_started',
                'severity': 'info',
                'title': 'Scheduled print started',
                'message': scheduled.get('name', 'Scheduled file') + ' started automatically.',
                'created_at': _iso(_now()),
                'read': False,
                'schedule_id': scheduled.get('id'),
            }, *data['notifications']][:MAX_NOTIFICATIONS]
        else:
            data['notifications'] = [{
                'id': uuid.uuid4().hex,
                'kind': 'scheduled_failed',
                'severity': 'error',
                'title': 'Scheduled print failed',
                'message': scheduled.get('name', 'Scheduled file') + ' could not start: ' + detail,
                'created_at': _iso(_now()),
                'read': False,
                'schedule_id': scheduled.get('id'),
                'detail': detail,
            }, *data['notifications']][:MAX_NOTIFICATIONS]
        _save(bridge, data)
    if hasattr(bridge, 'trace_event'):
        bridge.trace_event(bridge.DATA_DIR,
                           'printer.schedule.started' if success else 'printer.schedule.failed',
                           filename=scheduled.get('name'), remote_path=scheduled.get('remote_path'),
                           started=success, detail=detail[:1000])
    return detail


def _fail(bridge, scheduled, reason):
    reason = str(reason or 'Printer did not confirm the scheduled start')[:500]
    _finish(bridge, scheduled, success=False, detail=reason)
    return {'started': False, 'error': reason, 'filename': scheduled.get('name')}


def _execute_locked(bridge, scheduled):
    argv = _argv_for(bridge, scheduled.get('selection'))
    try:
        status = json.loads(bridge.command('status', '--json', timeout=20, _argv=argv))
    except Exception as exc:
        return _fail(bridge, scheduled, 'Printer status unavailable: ' + str(exc))
    if not isinstance(status, dict):
        return _fail(bridge, scheduled, 'Invalid printer status response')
    machine = str(status.get('machine_status') or '').upper()
    available = status.get('status_available') is not False and machine not in UNAVAILABLE_STATES
    if not available:
        return _fail(bridge, scheduled, 'Printer status unavailable')
    if machine not in ('READY', 'IDLE'):
        return _fail(bridge, scheduled, 'Printer was ' + (machine or 'not ready') +
                     ' instead of READY')
    try:
        listed = json.loads(bridge.command('files', '--json', timeout=20, _argv=argv))
    except Exception as exc:
        return _fail(bridge, scheduled, 'Could not verify the stored file: ' + str(exc))
    if not isinstance(listed, list) or scheduled.get('remote_path') not in listed:
        return _fail(bridge, scheduled, 'The scheduled file is no longer on the printer')
    try:
        output = bridge.command('print', scheduled['remote_path'], timeout=50, _argv=argv)
    except Exception as exc:
        return _fail(bridge, scheduled, str(exc) or 'Printer print command failed')
    detail = str(output or '')[-1000:]
    _finish(bridge, scheduled, success=True, detail=detail)
    return {'started': True, 'filename': scheduled.get('name'), 'detail': detail}


def run_due(bridge, *, now=None):
    """Execute the pending schedule if due; never waits behind an active write."""
    now = _now() if now is None else now
    with LOCK:
        scheduled = _load(bridge).get('scheduled')
        if not isinstance(scheduled, dict):
            return None
        try:
            due = _parse_time(scheduled.get('due_at'))
        except ValueError as exc:
            _fail(bridge, scheduled, 'Invalid scheduled time: ' + str(exc))
            return {'started': False, 'error': str(exc), 'filename': scheduled.get('name')}
        if due > now:
            return None
        if now - due > MISSED_GRACE:
            minutes = int((now - due).total_seconds() // 60)
            return _fail(bridge, scheduled,
                         f'Missed scheduled time by {minutes} min; printer was not started')
    if not bridge.PRINTER_WRITE_LOCK.acquire(timeout=0):
        return None
    try:
        with LOCK:
            current = _load(bridge).get('scheduled')
            if not isinstance(current, dict) or current.get('id') != scheduled.get('id'):
                return None
            try:
                current_due = _parse_time(current.get('due_at'))
                if current_due > now:
                    return None
                if now - current_due > MISSED_GRACE:
                    minutes = int((now - current_due).total_seconds() // 60)
                    return _fail(bridge, current,
                                 f'Missed scheduled time by {minutes} min; printer was not started')
            except ValueError:
                return _fail(bridge, current, 'Invalid scheduled time')
        return _execute_locked(bridge, current)
    finally:
        bridge.PRINTER_WRITE_LOCK.release()


def _worker_loop(bridge):
    while not STOP_EVENT.wait(1.0):
        try:
            run_due(bridge)
        except Exception as exc:  # noqa: BLE001 - keep the single scheduler alive.
            try:
                bridge.trace_event(bridge.DATA_DIR, 'printer.schedule.worker_failed',
                                   error=str(exc)[:1000])
            except Exception:
                pass


def start_worker(bridge):
    global WORKER
    with LOCK:
        if WORKER is not None and WORKER.is_alive():
            return WORKER
        STOP_EVENT.clear()
        WORKER = threading.Thread(target=_worker_loop, args=(bridge,), daemon=True,
                                  name='AD4-print-scheduler')
        WORKER.start()
        return WORKER


def stop_worker():
    global WORKER
    STOP_EVENT.set()
    worker = WORKER
    if worker is not None and worker.is_alive():
        worker.join(timeout=2)
    WORKER = None
