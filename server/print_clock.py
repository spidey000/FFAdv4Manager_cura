"""Wall time since an acknowledged print start, shared by HTTP and cron."""
from datetime import datetime, timezone
import fcntl
import json
import os

from ffadv4manager.core.discovery import DEFAULT_PORT
from server.observability import legacy_print_start
from server.trace_logging import event


ACTIVE = {'PRINTING', 'BUILDING', 'BUILDING_FROM_SD', 'PAUSED', 'PAUSED_FROM_SD'}
FINISHED = {'READY', 'IDLE', 'BUILDING_COMPLETED', 'COMPLETED', 'CANCELLED'}
KNOWN_STATES = ACTIVE | FINISHED


def endpoint(values):
    host = values.get('host')
    if not isinstance(host, str) or not host.strip() or '\x00' in host:
        return None
    port = values.get('port', DEFAULT_PORT)
    if isinstance(port, bool) or not isinstance(port, (int, str)):
        return None
    try:
        port = int(port)
    except ValueError:
        return None
    if not 1 <= port <= 65535:
        return None
    return 'endpoint:' + json.dumps([host, port], separators=(',', ':'))


def _update(data_dir, scope, change):
    """Keep the last start per endpoint, independent of notification dismissal."""
    if scope is None:
        return
    path = data_dir / 'print-clocks.json'
    try:
        data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                clocks = json.loads(path.read_text(encoding='utf-8'))
            except (FileNotFoundError, ValueError):
                clocks = {}
            if not isinstance(clocks, dict):
                clocks = {}
            previous = clocks.get(scope)
            # An empty record marks an endpoint already checked or retired.
            # Deleting it would let the same historical start reappear.
            current = change(previous) or {}
            if current == previous:
                return current
            clocks[scope] = current
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(clocks), encoding='utf-8')
            os.replace(temporary, path)
            return current
    except OSError as error:
        # Failure to persist telemetry must never prompt a second physical start.
        event(data_dir, 'printer.clock.failed', error=str(error))


def start(data_dir, scope, remote_path, *, now=None):
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    record = {'file': remote_path.rsplit('/', 1)[-1], 'started_at': stamp}
    _update(data_dir, scope, lambda previous: record)
    return stamp


def clear(data_dir, scope):
    _update(data_dir, scope, lambda previous: None)


def _recover(data_dir, scope, filename, observed, progress):
    # Pre-clock logs have no endpoint. Require exactly one matching host:port
    # bucket, plus the corresponding upload event in the retained log window.
    try:
        uploads = json.loads((data_dir / 'uploaded-files.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(uploads, dict):
        return None
    owners = [key for key, files in uploads.items() if isinstance(files, dict) and filename in files]
    if owners != [scope]:
        return None
    fields = uploads[scope][filename]
    if not isinstance(fields, dict) or not isinstance(fields.get('uploaded_at'), str):
        return None
    start_at = legacy_print_start(data_dir, filename, fields['uploaded_at'], observed, progress)
    if start_at:
        return {'file': filename, 'started_at': start_at}
    return None


def elapsed(data_dir, scope, state, *, now=None):
    machine = str(state.get('machine_status')).upper()
    if (state.get('stale') or not state.get('status_available') or machine not in KNOWN_STATES
            or machine in FINISHED and not (data_dir / 'print-clocks.json').is_file()):
        return state
    name = state.get('current_file')
    if machine in ACTIVE and (not isinstance(name, str) or not name):
        return state
    now = now or datetime.now(timezone.utc)
    observed = state.get('observed_at') or now.astimezone(timezone.utc).isoformat()
    progress = state.get('progress_percent')
    progress = int(progress) if isinstance(progress, (int, float)) and 0 <= progress <= 100 else None

    def observe(record):
        if record is None and machine in ACTIVE:
            record = _recover(data_dir, scope, name.rsplit('/', 1)[-1], observed, progress)
        if not isinstance(record, dict) or not record.get('file') or not record.get('started_at'):
            return None
        # A cached pre-start READY response cannot retire a newer start.
        if observed < record.get('observed_at', record['started_at']):
            return record
        if machine in FINISHED or record['file'] != name.rsplit('/', 1)[-1]:
            return None
        if progress is None or progress == record.get('progress'):
            return record
        if progress < record.get('progress', 0):
            return None  # Another run of the same file, without a known start.
        return {**record, 'progress': progress, 'observed_at': observed}

    record = _update(data_dir, scope, observe)
    if not record or machine not in ACTIVE or observed < record.get('observed_at', record['started_at']):
        return state
    seconds = (now - datetime.fromisoformat(record['started_at'])).total_seconds()
    if seconds < 0:
        return state
    return {**state, 'print_started_at': record['started_at'], 'elapsed_seconds': int(seconds)}
