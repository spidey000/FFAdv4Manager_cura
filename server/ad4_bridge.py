"""Same-origin, loopback-only FFAD4Manager bridge for ThreeSlicer.

The GitHub Pages demo has no printer API. Protected remote access must use
Cloudflare Access JWT verification at this loopback-only origin.
"""
import atexit
from configparser import Error as ConfigError
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import http.client
import struct
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from ffadv4manager.core.discovery import DEFAULT_PORT

if __package__:
    from . import observability, printer_discovery, print_scheduler
    from .timelapse_service import TimelapseService
    from .gcode_safety import require_safe_artillery_heating
    from .cloudflare_access import load_access_config, verify_access_jwt, _jwks_client
    from .trace_logging import event as trace_event, begin_request, end_request, set_incoming_trace_id, trace_id, bind_trace_id
else:
    import observability
    import printer_discovery
    import print_scheduler
    from timelapse_service import TimelapseService
    from gcode_safety import require_safe_artillery_heating
    from cloudflare_access import load_access_config, verify_access_jwt, _jwks_client
    from trace_logging import event as trace_event, begin_request, end_request, set_incoming_trace_id, trace_id, bind_trace_id

ACCESS_CONFIG = load_access_config(os.environ)

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'frontend' / 'dist'
BASE = '/'
CLI = os.environ.get('AD4_CLI', 'ffadv4manager')
HOST = os.environ.get('AD4_HOST')
MAX_GCODE = 100 * 1024 * 1024
FILE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,119}\Z')
PROFILE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,63}\Z')
STATE_LOCK = threading.RLock()
PRINTER_WRITE_LOCK = threading.RLock()
SELECTED = {'host': None, 'profile': None}
DISCOVERED = set()
DISCOVERY_LOCK = threading.Lock()
WORKERS = {'notifications': None}
DATA_DIR = Path(os.environ.get('AD4_DATA_DIR', Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'ffadv4manager-cura'))
TIMELAPSE_ROOT = DATA_DIR / 'timelapses'
FILE_METADATA_PATH = DATA_DIR / 'uploaded-files.json'
TIMELAPSES = TimelapseService(TIMELAPSE_ROOT)
STATUS_CACHE_LOCK = threading.RLock()
STATUS_CACHE = {}
STATUS_INFLIGHT = {}
STATUS_EPOCH = 0
STATUS_CACHE_TTL = 3.0
STATUS_ERROR_TTL = 15.0
STATUS_MAX_AGE = 15.0
ADMISSION_TIMEOUT = 0.05
READ_CACHE = {}
READ_INFLIGHT = set()
CURRENT_JOB_READ_LOCK = threading.Lock()


class PrinterCommandError(RuntimeError):
    def __init__(self, message, transaction=None):
        super().__init__(message)
        self.transaction = transaction or {}


class PrinterReadBusy(RuntimeError):
    pass


@contextmanager
def read_slot(lock):
    if not lock.acquire(timeout=ADMISSION_TIMEOUT):
        raise PrinterReadBusy('Printer query already running; no request was queued')
    try:
        yield
    finally:
        lock.release()


def invalidate_status_cache():
    global STATUS_EPOCH
    with STATUS_CACHE_LOCK:
        STATUS_EPOCH += 1
        STATUS_CACHE.clear()
        READ_CACHE.clear()
        # Keep running readers registered until they finish. Invalidating must
        # never create a second worker for a connection already being sampled.


def _status_view(key):
    cached = STATUS_CACHE.get(key)
    age = time.monotonic() - cached[0] if cached else None
    refreshing = key in STATUS_INFLIGHT
    if cached and age <= STATUS_MAX_AGE:
        return {**cached[1], 'cached_for_ms': round(age * 1000),
                'sample_age_ms': round(age * 1000), 'refreshing': refreshing, 'stale': False}
    return {'machine_status': None, 'status_available': False, 'ready_to_print': False,
            'connection_status': 'unavailable', 'refreshing': refreshing, 'stale': True,
            'observed_at': cached[1].get('observed_at') if cached else None,
            'sample_age_ms': round(age * 1000) if age is not None else None,
            'cached_for_ms': round(age * 1000) if age is not None else None,
            'status_errors': {'query': 'Status sample expired' if cached else 'Checking printer status'}}


def _reserve_status(key):
    cached = STATUS_CACHE.get(key)
    ttl = STATUS_CACHE_TTL if cached and cached[1].get('status_available') else STATUS_ERROR_TTL
    if cached and time.monotonic() - cached[0] < ttl:
        return None
    if key in STATUS_INFLIGHT or len(STATUS_INFLIGHT) >= 2:
        return None  # Bounded workers; there is deliberately no pending queue.
    token = object()
    STATUS_INFLIGHT[key] = token
    return token, STATUS_EPOCH


def _sample_status(key, argv, reader, reservation):
    token, epoch = reservation
    try:
        try:
            value = reader() if reader else json.loads(command('status', '--json', _argv=argv))
            if not isinstance(value, dict):
                raise ValueError('Invalid printer status response')
            machine = str(value.get('machine_status') or '').upper()
            available = bool(machine and machine not in {
                'UNKNOWN', 'OFFLINE', 'DISCONNECTED', 'UNAVAILABLE', 'ERROR', 'NOT CONNECTED'})
            value = {**value, 'status_available': available,
                     'ready_to_print': available and machine in ('READY', 'IDLE'),
                     'connection_status': value.get('connection_status') or ('online' if available else 'unavailable')}
        except (OSError, RuntimeError, ValueError, TypeError, subprocess.TimeoutExpired) as error:
            value = {'machine_status': None, 'status_available': False,
                     'ready_to_print': False, 'connection_status': 'unavailable',
                     'status_errors': {'query': str(error)}}
        value['observed_at'] = datetime.now(timezone.utc).isoformat()
        with STATUS_CACHE_LOCK:
            if epoch == STATUS_EPOCH:
                if len(STATUS_CACHE) >= 8:
                    STATUS_CACHE.pop(next(iter(STATUS_CACHE)))
                STATUS_CACHE[key] = (time.monotonic(), value)
        trace_event(DATA_DIR, 'printer.status.observed', **value)
    finally:
        with STATUS_CACHE_LOCK:
            if STATUS_INFLIGHT.get(key) is token:
                STATUS_INFLIGHT.pop(key, None)
    with STATUS_CACHE_LOCK:
        return _status_view(key)


def cached_status(argv=None, reader=None):
    """Internal sampler: reuse an active read immediately instead of queueing.

    Source association and print preflight deliberately bypass this cache.
    """
    argv = list(cli_argv() if argv is None else argv)
    key = tuple(argv)
    with STATUS_CACHE_LOCK:
        reservation = _reserve_status(key)
        if reservation is None:
            return _status_view(key)
    return _sample_status(key, argv, reader, reservation)


def display_status(force=False):
    """HTTP never waits for TCP: at most one background sample per connection."""
    with STATE_LOCK:
        selection = dict(SELECTED)
        argv = cli_argv()
    key = tuple(argv)
    # No status subprocess while a transfer owns the server transaction lock.
    if not PRINTER_WRITE_LOCK.acquire(timeout=ADMISSION_TIMEOUT):
        return {'machine_status': None, 'status_available': False, 'ready_to_print': False,
                'connection_status': 'unavailable', 'refreshing': False, 'stale': True,
                'status_errors': {'query': 'Printer transaction in progress'}}
    PRINTER_WRITE_LOCK.release()
    with STATUS_CACHE_LOCK:
        if force:
            STATUS_CACHE.pop(key, None)
        reservation = _reserve_status(key)
        if reservation is not None:
            identifier = trace_id()
            def sample():
                with bind_trace_id(identifier):
                    _sample_status(key, argv, None, reservation)
            threading.Thread(target=sample, daemon=True, name='AD4-status-sample').start()
        state = {**_status_view(key), 'selection': selection}
    # Local metadata only: no additional TCP queries or hardware pollers.
    if not state['status_available'] or not state.get('current_file'):
        return state
    from server import current_job
    try:
        values = current_job.connection_values(sys.modules[__name__], selection)
    except (OSError, ConfigError, ValueError, KeyError):
        return state
    return with_estimated_print_times(state, scope=_metadata_scope(values))


def cached_read(name, reader, ttl=30, force=False, *, argv=None):
    if argv is None:
        argv = cli_argv()
    key = (*argv, name)
    with STATUS_CACHE_LOCK:
        if force:
            READ_CACHE.pop(key, None)
        cached = READ_CACHE.get(key)
        if cached and time.monotonic() - cached[0] < ttl:
            return cached[1]
        if key in READ_INFLIGHT:
            raise PrinterReadBusy('Printer query already running; no request was queued')
        if len(READ_INFLIGHT) >= 2:
            raise PrinterReadBusy('Printer read capacity occupied; no request was queued')
        READ_INFLIGHT.add(key)
        epoch = STATUS_EPOCH
    try:
        value = reader()
        with STATUS_CACHE_LOCK:
            if epoch == STATUS_EPOCH:
                if len(READ_CACHE) >= 8:
                    READ_CACHE.pop(next(iter(READ_CACHE)))
                READ_CACHE[key] = (time.monotonic(), value)
        return value
    finally:
        with STATUS_CACHE_LOCK:
            READ_INFLIGHT.discard(key)


def private_ip(value):
    try:
        ip = ipaddress.ip_address(value)
        return (ip.version == 4 and ip.is_private and not ip.is_loopback
                and not ip.is_link_local and not ip.is_multicast)
    except ValueError:
        return False


def cli_argv(*args, selected=True):
    argv = [CLI]
    if selected:
        with STATE_LOCK:
            profile, host = SELECTED['profile'], SELECTED['host']
        if profile:
            argv += ['--profile', profile]
        elif host or HOST:
            argv += ['--host', host or HOST]
    argv.extend(args)
    return argv


def command(*args, timeout=30, selected=True, accepted_codes=(0,), _argv=None):
    argv = [*_argv, *args] if _argv is not None else cli_argv(*args, selected=selected)
    if args and (args[0] in ('upload', 'print', 'pause', 'resume', 'cancel', 'printer') or
                 (args[0] in ('profiles', 'config') and args[1:2] in (('add',), ('update',), ('delete',), ('set',), ('unset',)))):
        invalidate_status_cache()
    started = time.monotonic()
    trace_event(DATA_DIR, 'printer.command.started', command=list(args), timeout_seconds=timeout)
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        trace_event(DATA_DIR, 'printer.command.failed', command=list(args),
                    duration_ms=round((time.monotonic() - started) * 1000, 1),
                    error=str(error))
        raise
    trace_event(DATA_DIR, 'printer.command.completed', command=list(args),
                return_code=result.returncode,
                duration_ms=round((time.monotonic() - started) * 1000, 1),
                stdout=result.stdout[-2000:], stderr=result.stderr[-1000:])
    if result.returncode not in accepted_codes:
        transaction = {}
        for line in result.stderr.splitlines():
            if line.startswith('AD4_TRANSACTION_ERROR '):
                try:
                    transaction = json.loads(line[len('AD4_TRANSACTION_ERROR '):])
                except ValueError:
                    pass
        raise PrinterCommandError((result.stderr or result.stdout).strip()[:1000]
                                  or 'CLI exit ' + str(result.returncode), transaction)
    return result.stdout


def safe_filename(name):
    # Do not turn path traversal into a harmless-looking filename. Check the
    # original first, then transliterate common accented model names into ASCII
    # compatible with the FlashForge M28 command grammar.
    if (not isinstance(name, str) or len(name) > 120 or
            any(ch in name for ch in ('/', '\\\\', ':')) or
            any(ord(ch) < 32 or ord(ch) == 127 for ch in name)):
        raise ValueError('Nombre de archivo no válido')
    normalized = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode('ascii')
    normalized = re.sub(r'[^A-Za-z0-9_. -]', '_', normalized)
    if not FILE_NAME.fullmatch(normalized) or normalized in ('.', '..'):
        raise ValueError('Nombre de archivo no válido')
    if Path(normalized).suffix.lower() not in ('.gx', '.gcode', '.gco', '.g'):
        raise ValueError('Solo se admiten archivos .gx, .gcode, .gco y .g')
    return normalized


def worker_running(name):
    with STATE_LOCK:
        worker = WORKERS[name]
    return bool(worker and worker.poll() is None)


def timelapse_state():
    return TIMELAPSES.state()


def selected_status_reader(argv):
    """Pin a session to its initial printer, even if the UI selection changes."""
    def get_status():
        return cached_status(argv)
    return get_status


def source_layer_heights(mode):
    layer_heights = None
    if mode == 'layer':
        try:
            from server.current_job import known_layer_heights
            layer_heights = known_layer_heights(sys.modules[__name__])
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired):
            pass  # Uniform-height estimation remains available without a source file.
    return layer_heights


def start_print_timelapse(mode='interval', layer_height=0.2, fps=10, interval=10, layer_heights=None):
    argv = cli_argv()
    if layer_heights is None:
        layer_heights = source_layer_heights(mode)
    return TIMELAPSES.start(argv, selected_status_reader(argv), auto=True,
                            mode=mode, layer_height=layer_height, fps=fps, interval=interval,
                            **({'layer_heights': layer_heights} if layer_heights else {}))


def estimated_layer_height(payload):
    """Read explicit layer-height metadata; use a documented default otherwise."""
    if not isinstance(payload, (bytes, bytearray)):
        return 0.2
    match = re.search(rb'(?im)^;\s*layer[ _]height\s*[:=]\s*(0\.\d{1,3})\s*$',
                      payload[:1024 * 1024])
    if match:
        value = float(match.group(1))
        if 0.06 <= value <= 0.4:
            return value
    return 0.2


def _metadata_scope(values):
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


def _read_file_metadata():
    try:
        content = json.loads(FILE_METADATA_PATH.read_text(encoding='utf-8'))
        return content if isinstance(content, dict) else {}
    except (OSError, ValueError):
        return {}


def _metadata_for_scope(scope):
    if scope is None:
        return {}
    # Legacy host/profile buckets do not establish which port received the upload.
    scoped = _read_file_metadata().get(scope)
    return scoped if isinstance(scoped, dict) else {}


def with_estimated_print_times(state, *, scope):
    """Attach explicitly approximate times from stored upload metadata and SD bytes.

    This is a local-only decoration of an already-observed printer status.
    Unavailable, stale, inactive, inconsistent or unmatched jobs have no estimates.
    """
    if (scope is None or not isinstance(state, dict) or state.get('stale')
            or state.get('status_available') is not True
            or str(state.get('machine_status') or '').upper()
            not in ('PRINTING', 'BUILDING', 'BUILDING_FROM_SD', 'PAUSED')):
        return state
    remote = state.get('current_file')
    progress = state.get('progress_percent')
    if (not isinstance(remote, str) or not remote.strip()
            or not isinstance(progress, (int, float)) or isinstance(progress, bool)
            or not math.isfinite(progress) or not 0 <= progress <= 100):
        return state

    # M27 reports byte position. Check the raw counters as well: the CLI
    # deliberately clamps progress_percent, which can otherwise hide corruption.
    current, total = state.get('sd_current'), state.get('sd_total')
    if current is not None or total is not None:
        if (not isinstance(current, (int, float)) or isinstance(current, bool)
                or not isinstance(total, (int, float)) or isinstance(total, bool)
                or not math.isfinite(current) or not math.isfinite(total)
                or total <= 0 or not 0 <= current <= total
                or abs(100 * current / total - progress) > 1):
            return state

    filename = remote.rsplit('/', 1)[-1]
    if not filename:
        return state
    fields = _metadata_for_scope(scope).get(filename)
    if not isinstance(fields, dict):
        return state
    duration = fields.get('estimated_seconds')
    if (not isinstance(duration, (int, float)) or isinstance(duration, bool)
            or not math.isfinite(duration) or not 1 < duration < 30 * 86400):
        return state

    # For GX files uploaded directly, compare their original byte length with
    # M27's SD total; a reused filename with different bytes is not this job.
    uploaded_size = fields.get('remote_size_bytes')
    if uploaded_size is not None and total is not None and uploaded_size != total:
        return state
    elapsed = duration * progress / 100
    return {**state, 'elapsed_seconds_estimate': round(elapsed, 2),
            'remaining_seconds_estimate': round(duration - elapsed, 2)}


def _print_seconds(value):
    value = value.strip().lower()
    if value.isdecimal():
        return int(value)
    parts = re.findall(r'(\d+)\s*([hms])\b', value)
    if not parts:
        return None
    units = {'h': 3600, 'm': 60, 's': 1}
    return sum(int(amount) * units[unit] for amount, unit in parts)


def inspect_upload_metadata(file):
    """Read recognized source-file metadata, never claim the printer reported it."""
    with file.open('rb') as handle:
        prefix = handle.read(1024 * 1024)
    metadata = {'estimated_seconds': None, 'hotend': None, 'bed': None,
                'remote_size_bytes': None, 'nozzle_diameter': None}
    offset = 0
    if prefix.startswith(b'xgcode 1.0\n\0') and len(prefix) >= 58:
        metadata['remote_size_bytes'] = file.stat().st_size
        seconds = struct.unpack_from('<i', prefix, 28)[0]
        gx_values = struct.unpack_from('<8h', prefix, 42)
        if 1 < seconds < 30 * 86400:
            metadata['estimated_seconds'] = seconds
        if 0 < gx_values[5] <= 350:
            metadata['hotend'] = gx_values[5]
        if 0 < gx_values[4] <= 150:
            metadata['bed'] = gx_values[4]
        from ffadv4manager.core.job_file import gx_gcode_offset
        offset = gx_gcode_offset(prefix, metadata['remote_size_bytes'])
    nozzle = re.search(rb'(?im)^;\s*nozzle_diameter\s*=\s*(\d{1,2}(?:\.\d{1,4})?)\s*$',
                       prefix[offset:offset + 65536])
    if nozzle:
        metadata['nozzle_diameter'] = float(nozzle[1])
    if offset or b'\0' in prefix:
        return metadata
    body = prefix.decode('utf-8', errors='replace')
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith(';'):
            comment = stripped[1:].strip()
            for pattern in (r'estimated printing time \(normal mode\)\s*=\s*(.+)',
                            r'(?:print time|estimated_print_time)\s*=\s*(.+)',
                            r'TIME\s*:\s*(\d+)'):
                match = re.fullmatch(pattern, comment, flags=re.I)
                if match:
                    seconds = _print_seconds(match.group(1))
                    if seconds and 1 < seconds < 30 * 86400:
                        metadata['estimated_seconds'] = seconds
            for key, pattern in (('hotend', r'(?:nozzle_temperature|first_layer_temperature)\s*=\s*(\d+)'),
                                 ('bed', r'(?:bed_temperature|first_layer_bed_temperature)\s*=\s*(\d+)')):
                match = re.fullmatch(pattern, comment, flags=re.I)
                if match and metadata[key] is None:
                    value = int(match.group(1))
                    if 0 < value <= (350 if key == 'hotend' else 150):
                        metadata[key] = value
        else:
            match = re.match(r'^M(?:104|109|140|190)\b.*?\bS(\d+(?:\.\d+)?)', stripped, flags=re.I)
            if match:
                key = 'hotend' if stripped.upper().startswith(('M104', 'M109')) else 'bed'
                if metadata[key] is None:
                    value = round(float(match.group(1)))
                    if 0 < value <= (350 if key == 'hotend' else 150):
                        metadata[key] = value
        if all(metadata.values()):
            break
    return metadata


def save_upload_metadata(filename, metadata, *, scope):
    if scope is None:
        return
    with STATE_LOCK:
        values = _read_file_metadata()
        scoped = values.get(scope)
        if not isinstance(scoped, dict):
            scoped = values[scope] = {}
        scoped[filename] = {
            **metadata, 'uploaded_at': datetime.now(timezone.utc).isoformat()
        }
        DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = FILE_METADATA_PATH.with_suffix('.tmp')
        temporary.write_text(json.dumps(values, ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, FILE_METADATA_PATH)


def _inferred_filename_metadata(filename):
    """Best-effort duration/date encoded in FlashForge-generated filenames.

    M661 only returns names, so older files without local upload metadata would
    otherwise sort as unknown despite carrying these prefixes.
    """
    seconds = None
    for pattern in (
        r'^(\d{1,3})h(\d{1,2})m(?:_|$)',
        r'^(\d{2})_(\d{2})_',
        r'\btime\s*\((\d{1,2})h(\d{1,2})m\)',
    ):
        match = re.search(pattern, filename, flags=re.I)
        if not match:
            continue
        hours, minutes = int(match.group(1)), int(match.group(2))
        total = hours * 3600 + minutes * 60
        if minutes < 60 and 0 < total < 30 * 86400:
            seconds = total
            break
    uploaded_at = None
    match = re.search(
        r'(?<!\d)(\d{4})-(\d{2})-(\d{2})T(\d{2})(\d{2})(\d{2})(?!\d)',
        filename,
    )
    if match:
        try:
            uploaded_at = datetime(*map(int, match.groups()), tzinfo=timezone.utc).isoformat()
        except ValueError:
            pass
    return {'estimated_seconds': seconds, 'uploaded_at': uploaded_at}


def listed_files(force=False, *, argv=None):
    if argv is None:
        argv = cli_argv()
    return cached_read('files', lambda: json.loads(command('files', '--json', _argv=argv)),
                       force=force, argv=argv)


def printer_file_details(force=False):
    from server import current_job
    bridge = sys.modules[__name__]
    with STATE_LOCK:
        selection = dict(SELECTED)
        argv = cli_argv()
    scope, values = current_job.connection(bridge, selection=selection)
    names = listed_files(force, argv=argv)
    if not isinstance(names, list):
        raise ValueError('Invalid printer file listing')
    metadata = _metadata_for_scope(_metadata_scope(values))
    source_index = current_job._index(bridge)
    result = []
    for name in names:
        if not isinstance(name, str):
            continue
        basename = name.rsplit('/', 1)[-1]
        fields = metadata.get(basename, {})
        if not isinstance(fields, dict):
            fields = {}
        inferred = _inferred_filename_metadata(basename)
        seconds = fields.get('estimated_seconds')
        if (not isinstance(seconds, (int, float)) or isinstance(seconds, bool)
                or not math.isfinite(seconds) or not 1 < seconds < 30 * 86400):
            seconds = inferred['estimated_seconds']
        uploaded_at = fields.get('uploaded_at')
        if not isinstance(uploaded_at, str) or not uploaded_at.strip():
            uploaded_at = inferred['uploaded_at']
        source = source_index.get(scope + ':' + basename)
        digest = source.get('sha256', '') if isinstance(source, dict) else ''
        valid_digest = (isinstance(digest, str) and len(digest) == 64
                        and all(c in '0123456789abcdef' for c in digest))
        local = current_job.archive_root(bridge) / digest if valid_digest else None
        has_retained_source = (isinstance(source, dict) and source.get('remote_file') == name
                               and local is not None and local.is_file() and not local.is_symlink())
        too_large = has_retained_source and local.stat().st_size > current_job.MAX_STORED_VIEW_BYTES
        viewable = not too_large
        reason = 'Retained source exceeds the 70 MiB safe preview limit' if too_large else None
        result.append({'path': name, 'name': basename,
                       'estimated_seconds': seconds,
                       'hotend': fields.get('hotend'), 'bed': fields.get('bed'),
                       'nozzle_diameter': fields.get('nozzle_diameter') if has_retained_source else None,
                       'uploaded_at': uploaded_at,
                       'viewable': viewable, 'view_reason': reason,
                       'source_downloaded': viewable and isinstance(source, dict)
                       and source.get('remote_verified') is True})
    return result


def timelapse_folder(value):
    return TIMELAPSES.folder_for(value)


def timelapse_frames(folder):
    from_timelapse = folder.glob('frame-*.jpg')
    return sorted(f for f in from_timelapse if f.is_file() and not f.is_symlink())


def list_timelapses():
    return TIMELAPSES.list()


def cleanup():
    TIMELAPSES.shutdown()
    print_scheduler.stop_worker()
    worker = WORKERS.get('notifications')
    if worker and worker.poll() is None:
        worker.terminate()


atexit.register(cleanup)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        self._trace_started = None
        self._trace_status = None
        self._trace_identifier = None
        super().__init__(*args, directory=str(DIST), **kwargs)

    def handle_one_request(self):
        self._trace_started = None
        self._trace_status = None
        self._trace_identifier = None
        set_incoming_trace_id(None)
        try:
            super().handle_one_request()
        finally:
            if self._trace_started is not None:
                end_request(DATA_DIR, getattr(self, 'command', ''),
                            urlsplit(getattr(self, 'path', '/')).path,
                            self._trace_started, self._trace_status)
                self._trace_started = None

    def parse_request(self):
        parsed = super().parse_request()
        if (parsed and urlsplit(self.path).path.startswith('/api/')
                and not urlsplit(self.path).path.startswith('/api/observability/')):
            # A client may propagate an existing trace ID between slice and upload.
            set_incoming_trace_id(self.headers.get('X-Trace-ID'))
            self._trace_identifier, self._trace_started = begin_request(
                DATA_DIR, self.command, urlsplit(self.path).path,
                int(self.headers.get('Content-Length', '0') or 0))
        return parsed

    def send_response(self, code, message=None):
        self._trace_status = code
        super().send_response(code, message)
        if self._trace_identifier:
            self.send_header('X-Trace-ID', self._trace_identifier)

    def end_headers(self):
        # SimpleHTTPRequestHandler serves the UI files directly; unlike our
        # JSON helpers, its responses otherwise remain cacheable. Also cover
        # 304 responses so an old browser cache cannot retain an earlier bundle.
        has_cache_control = any(
            header.lower().startswith(b'cache-control:')
            for header in self._headers_buffer[1:]
        )
        if (self.command == 'GET' and not urlsplit(self.path).path.startswith('/api/')
                and not has_cache_control):
            self.send_header('Cache-Control', 'private, no-store')
        super().end_headers()

    def json(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def picture(self, data):
        self.send_response(200)
        self.send_header('Content-Type', 'image/jpeg')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(data)

    def send_video(self, folder, download=False):
        """Authenticated MP4 response with seek support for HTML5 <video>."""
        video = folder / 'timelapse.mp4'
        if not video.is_file() or video.is_symlink():
            raise ValueError('MP4 not ready; recording/encoding may still be in progress')
        size = video.stat().st_size
        start, end = 0, size - 1
        range_header = self.headers.get('Range')
        if range_header:
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header.strip())
            if not match or (not match.group(1) and not match.group(2)):
                self.send_error(416)
                return
            if not match.group(1):
                suffix = int(match.group(2))
                start = max(0, size - suffix)
            else:
                start = int(match.group(1))
                if match.group(2):
                    end = min(size - 1, int(match.group(2)))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header('Content-Range', 'bytes */' + str(size))
                self.end_headers()
                return
        self.send_response(206 if range_header else 200)
        self.send_header('Content-Type', 'video/mp4')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        if range_header:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        if download:
            self.send_header('Content-Disposition', 'attachment; filename="timelapse-' + folder.name + '.mp4"')
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        with video.open('rb') as stream:
            stream.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                block = stream.read(min(64 * 1024, remaining))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)

    def camera_live(self):
        # Resolve camera on the protected bridge; never expose its private URL to the browser.
        camera_url = command('camera', 'url', timeout=10).strip()
        target = urlsplit(camera_url)
        if (target.scheme != 'http' or not private_ip(target.hostname)
                or target.username or target.password or not target.port
                or target.fragment or len(camera_url) > 2048):
            raise ValueError('Camera URL must point to a private IPv4 HTTP camera')
        connection = http.client.HTTPConnection(target.hostname, target.port, timeout=15)
        try:
            connection.request('GET', target.path + ('?' + target.query if target.query else ''),
                               headers={'Accept': 'multipart/x-mixed-replace'})
            stream = connection.getresponse()
            mime = stream.getheader('Content-Type', '')
            if stream.status != 200 or not re.fullmatch(
                    r'multipart/x-mixed-replace\s*;\s*boundary="?[-\w]+"?', mime, re.I):
                raise ValueError('The printer camera did not return an MJPEG stream')
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Cache-Control', 'no-store, no-transform')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.close_connection = True
            while chunk := stream.read(16 * 1024):
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass  # Browser closed the feed.
        finally:
            connection.close()

    def request_authorized(self, write=False):
        host = self.headers.get('Host', '').lower()
        origin = self.headers.get('Origin')
        if ACCESS_CONFIG:
            # Access enabled: no loopback authentication bypass. Public requests
            # need the exact Host and a valid signed Access JWT for this user.
            if host != ACCESS_CONFIG['public_host']:
                return False
            if origin and origin != ACCESS_CONFIG['public_origin']:
                return False
            if write and origin != ACCESS_CONFIG['public_origin']:
                return False
            return verify_access_jwt(
                self.headers.get('Cf-Access-Jwt-Assertion'), ACCESS_CONFIG)
        # Development / local-only mode, never accessible from another host.
        if not re.fullmatch(r'(?:localhost|127\.0\.0\.1):\d{1,5}', host):
            return False
        if not write or not origin:
            return True
        return origin in ('http://' + host, 'http://localhost:5173',
                          'http://127.0.0.1:5173')

    def data(self, limit=4096):
        size = int(self.headers.get('Content-Length', '0'))
        if not 0 < size <= limit:
            raise ValueError('Tamaño de petición no válido')
        if 'application/json' not in self.headers.get('Content-Type', ''):
            raise ValueError('Se requiere JSON')
        return json.loads(self.rfile.read(size))

    def do_HEAD(self):
        # Do not leak static file metadata through an unauthenticated inherited handler.
        self.send_error(405, 'HEAD not supported')

    def do_GET(self):
        if not self.request_authorized():
            return self.json(401 if ACCESS_CONFIG else 403, {'error': 'Unauthorized request'})
        url = urlsplit(self.path)
        path = url.path
        try:
            if path in ('/api/observability/summary', '/api/observability/events'):
                query = parse_qs(url.query)
                try:
                    result = (observability.summary(DATA_DIR, query) if path.endswith('/summary')
                              else observability.query_events(DATA_DIR, query))
                except ValueError as error:
                    return self.json(400, {'error': str(error)})
                return self.json(200, result)
            if path in ('/api/printer/current-job', '/api/printer/current-job/toolpath'):
                from server import current_job
                with read_slot(CURRENT_JOB_READ_LOCK):
                    return current_job.get(self, path, url, sys.modules[__name__])
            if path.startswith('/api/printer/tools/'):
                from server import manager_tools
                return manager_tools.get(self, path.rsplit('/', 1)[-1], url, sys.modules[__name__])
            if path == '/api/printer/session':
                with STATE_LOCK:
                    selection = dict(SELECTED)
                return self.json(200, {**selection, 'notifying': worker_running('notifications')})
            if path == '/api/printer/schedule':
                return self.json(200, print_scheduler.state(sys.modules[__name__]))
            if path == '/api/printer/status':
                return self.json(200, display_status(force=self.headers.get('X-AD4-Refresh') == '1'))
            if path == '/api/printer/files':
                if parse_qs(url.query).get('details') == ['1']:
                    return self.json(200, printer_file_details(force=self.headers.get('X-AD4-Refresh') == '1'))
                return self.json(200, listed_files(force=self.headers.get('X-AD4-Refresh') == '1'))
            if path == '/api/printer/files/source':
                from server import current_job
                return current_job.stored_source(self, parse_qs(url.query).get('file', [''])[0], sys.modules[__name__])
            if path == '/api/printer/profiles':
                return self.json(200, json.loads(command('profiles', 'list', selected=False)))
            if path == '/api/printer/diagnostics':
                kind = parse_qs(url.query).get('kind', ['doctor'])[0]
                if kind not in ('doctor', 'info', 'position'):
                    raise ValueError('Diagnóstico no compatible')
                output = command(kind, *(['--json'] if kind in ('info', 'position') else []),
                                 timeout=45, accepted_codes=(0, 1) if kind == 'doctor' else (0,))
                return self.json(200, {'output': json.loads(output)})
            if path == '/api/printer/timelapse':
                return self.json(200, timelapse_state())
            if path == '/api/printer/timelapses':
                return self.json(200, list_timelapses())
            if path == '/api/printer/timelapses/frame':
                query = parse_qs(url.query)
                folder = timelapse_folder(query.get('id', [''])[0])
                index = int(query.get('index', ['0'])[0])
                frames = timelapse_frames(folder)
                if not 0 <= index < len(frames):
                    raise ValueError('Invalid frame index')
                return self.picture(frames[index].read_bytes())
            if path in ('/api/printer/timelapses/video', '/api/printer/timelapses/download'):
                query = parse_qs(url.query)
                return self.send_video(timelapse_folder(query.get('id', [''])[0]),
                                       download=path.endswith('/download'))
            if path == '/api/printer/camera/live':
                return self.camera_live()

            if path == '/api/printer/camera':
                with tempfile.TemporaryDirectory() as directory:
                    frame = Path(directory) / 'frame.jpg'
                    command('camera', 'snapshot', str(frame), timeout=25)
                    data = frame.read_bytes()
                return self.picture(data)
        except PrinterReadBusy as error:
            return self.json(503, {'error': str(error), 'retry_after_ms': 3000})
        except (OSError, RuntimeError, ValueError, TypeError, subprocess.TimeoutExpired,
                json.JSONDecodeError) as error:
            return self.json(502, {'error': str(error)})
        # Integrated frontend is served at /, and API routes never expose static files.
        if path.startswith('/api/'):
            return self.json(404, {'error': 'Unknown API route'})
        return super().do_GET()

    def printer_write(self, operation):
        # Never queue a second physical operation behind an upload. The caller
        # gets an explicit rejection and can check state before trying again.
        # A tiny hand-off window covers the previous HTTP response being
        # delivered just before its handler releases the transaction lock.
        if not PRINTER_WRITE_LOCK.acquire(timeout=ADMISSION_TIMEOUT):
            return self.json(409, {'error': 'Printer transaction already running; request was not queued',
                                   'outcome': 'not_started', 'retry_safe': True})
        try:
            try:
                with print_scheduler.execution_lock(sys.modules[__name__], timeout=0):
                    return operation()
            except BlockingIOError:
                return self.json(409, {'error': 'Scheduled print is running; request was not queued',
                                       'outcome': 'not_started', 'retry_safe': True})
        finally:
            PRINTER_WRITE_LOCK.release()

    def do_POST(self):
        url = urlsplit(self.path)
        path = url.path
        if path == '/api/printer/discover':
            if not self.request_authorized(write=True):
                return self.json(401 if ACCESS_CONFIG else 403, {'error': 'Unauthorized request'})
            try:
                if self.data() != {}:
                    raise ValueError('Discovery only searches the Linux server’s LAN.')
                with read_slot(DISCOVERY_LOCK):
                    with STATE_LOCK:
                        DISCOVERED.clear()
                    devices = printer_discovery.discover_adventurer4()
                    with STATE_LOCK:
                        DISCOVERED.update(device['ip'] for device in devices)
                return self.json(200, devices)
            except PrinterReadBusy as error:
                return self.json(503, {'error': str(error)})
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                return self.json(502, {'error': str(error)})
        if path in ('/api/printer/current-job/fetch', '/api/printer/current-job/associate'):
            if not self.request_authorized(write=True):
                return self.json(401 if ACCESS_CONFIG else 403, {'error': 'Unauthorized request'})
            from server import current_job
            try:
                return self.printer_write(lambda: current_job.post(self, path, url, sys.modules[__name__]))
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
                return self.json(422, {'error': str(error)})
        if path.startswith('/api/printer/tools/'):
            if not self.request_authorized(write=True):
                return self.json(401 if ACCESS_CONFIG else 403, {'error': 'Unauthorized request'})
            from server import manager_tools
            action = path.rsplit('/', 1)[-1]
            def run_tool():
                return manager_tools.post(self, action, url, sys.modules[__name__])
            try:
                if action in ('inspect', 'convert'):
                    return manager_tools.file_tool(self, run_tool)
                if action == 'gx-name':
                    return run_tool()
                return self.printer_write(run_tool)
            except (BrokenPipeError, ConnectionResetError):
                return
            except (OSError, ValueError, RuntimeError, TypeError, subprocess.TimeoutExpired) as error:
                return self.json(422, {'error': str(error)})
        if path not in ('/api/printer/jobs', '/api/printer/upload', '/api/printer/actions',
                        '/api/printer/selection', '/api/printer/profiles',
                        '/api/printer/profiles/delete', '/api/printer/timelapse',
                        '/api/printer/timelapses/delete', '/api/printer/files/download',
                        '/api/printer/files/delete', '/api/printer/files/open',
                        '/api/printer/notifications', '/api/printer/schedule'):
            return self.send_error(404)
        if not self.request_authorized(write=True):
            return self.json(401 if ACCESS_CONFIG else 403, {'error': 'Unauthorized request'})
        # Server-only recording/encoding must not hold the physical-printer write lock.
        if path in ('/api/printer/timelapse', '/api/printer/timelapses/delete', '/api/printer/notifications'):
            return self.printer_post(path, url)
        body = None
        if path == '/api/printer/actions':
            try:
                body = self.data()
            except (ValueError, TypeError) as error:
                return self.json(422, {'error': str(error)})
            # Bypass only the server bookkeeping lock. The core control-port lock
            # still prevents overlapping TCP sessions and fails busy within 2 s.
            if isinstance(body, dict) and body.get('action') in ('pause', 'resume', 'cancel'):
                return self.printer_post(path, url, body)
        if path == '/api/printer/schedule':
            try:
                body = self.data()
            except (ValueError, TypeError) as error:
                return self.json(422, {'error': str(error)})
            if not isinstance(body, dict):
                return self.json(422, {'error': 'Formato JSON no válido'})
            if body.get('action') in ('mark_read', 'dismiss', 'clear'):
                return self.printer_post(path, url, body)
        # Pin the connection and serialize writes through the whole transaction.
        return self.printer_write(lambda: self.printer_post(path, url, body))

    def printer_post(self, path, url, body=None):
        query = parse_qs(url.query, keep_blank_values=True)
        bridge = sys.modules[__name__]
        is_upload = path in ('/api/printer/jobs', '/api/printer/upload')
        is_stored_file_action = path in ('/api/printer/files/download', '/api/printer/files/delete',
                                         '/api/printer/files/open')
        schedule_at = query.get('schedule_at', [None])[0] if is_upload else None
        if is_upload:
            if schedule_at is not None:
                if query.get('start', ['false'])[0] == 'true':
                    return self.json(422, {'error': 'start=true no se puede combinar con schedule_at'})
                if query.get('timelapse', ['false'])[0] == 'true':
                    return self.json(422, {'error': 'La captura de timelapse no está disponible al programar una impresión'})
                try:
                    print_scheduler.validate_due(schedule_at)
                except ValueError as error:
                    return self.json(422, {'error': str(error)})
            if print_scheduler.has_scheduled(bridge):
                return self.json(409, {
                    'error': 'Hay una impresión programada. Cancélala en Printer antes de enviar o imprimir otro trabajo.',
                    'outcome': 'not_started', 'retry_safe': True})
        operation = path.rsplit('/', 1)[-1]
        if is_upload:
            if schedule_at is not None:
                operation = 'upload_and_schedule'
            elif query.get('start', ['false'])[0] == 'true':
                operation = 'upload_and_print'
            else:
                operation = 'upload'
        filename = query.get('name', [None])[0] if is_upload else (
            body.get('file') if isinstance(body, dict) else None)
        trace_event(DATA_DIR, 'printer.transaction.started', operation=operation,
                    action=body.get('action') if isinstance(body, dict) else None,
                    filename=filename)
        transaction_stage = 'preflight'
        try:
            if path in ('/api/printer/jobs', '/api/printer/upload'):
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= MAX_GCODE:
                    return self.json(413, {'error': 'Archivo vacío o superior a 100 MB'})
                legacy = path.endswith('/jobs')
                expected_type = 'text/plain' if legacy else 'application/octet-stream'
                if not self.headers.get('Content-Type', '').startswith(expected_type):
                    return self.json(415, {'error': 'Tipo de archivo no admitido'})
                data = self.rfile.read(size)
                if len(data) != size or not data.strip(b'\x00\r\n\t '):
                    raise ValueError('Archivo vacío o incompleto')
                # Preserve the real source name supplied by the slicer or file picker.
                # Never silently replace an uploaded model with a generic filename.
                try:
                    name = safe_filename(parse_qs(url.query).get('name', [''])[0])
                except ValueError as exc:
                    return self.json(400, {'error': str(exc)})
                trace_event(DATA_DIR, 'printer.upload.received', filename=name, bytes=len(data),
                            sha256=hashlib.sha256(data).hexdigest())
                # The server independently verifies the single supported Artillery PLA
                # temperature envelope; POSTs cannot bypass the browser preflight.
                try:
                    require_safe_artillery_heating(data, name)
                except ValueError as exc:
                    return self.json(422, {'error': str(exc)})
                gx_tags = query.get('gx_tags', [None])[0]
                if gx_tags is not None:
                    from ffadv4manager.core.upload_naming import parse_gx_tags
                    try:
                        parse_gx_tags(gx_tags)
                    except ValueError as exc:
                        return self.json(422, {'error': str(exc)})
                start = query.get('start', ['false'])[0] == 'true'
                auto_timelapse = start and query.get('timelapse', ['false'])[0] == 'true'
                capture_mode = query.get('timelapse_mode', ['interval'])[0]
                capture_fps = int(query.get('timelapse_fps', ['10'])[0])
                capture_interval = int(query.get('timelapse_interval', ['10'])[0])
                if not 1 <= capture_fps <= 60 or not 2 <= capture_interval <= 300:
                    raise ValueError('Invalid timelapse FPS or interval')
                if capture_mode not in ('interval', 'layer'):
                    raise ValueError('Invalid capture mode')
                if auto_timelapse:
                    TIMELAPSES.require_encoder()
                    if TIMELAPSES.state()['id'] or TIMELAPSES.state()['encoding']:
                        raise ValueError('A timelapse session is already active')
                # Extract heights from THIS upload before starting the print. Querying
                # M114/current_file immediately after M24 may still return the old job.
                upload_layer_heights = []
                if auto_timelapse and capture_mode == 'layer':
                    try:
                        from server.job_tracking import parse_toolpath
                        upload_layer_heights = [layer['z'] for layer in parse_toolpath(data, name)['layers']]
                    except ValueError:
                        pass  # Explicit uniform-height fallback, never the previous job.
                from server import current_job
                bridge = sys.modules[__name__]
                preview_error = None
                metadata_scope = None
                with tempfile.TemporaryDirectory() as directory:
                    filename = Path(directory) / name
                    filename.write_bytes(data)
                    transaction_stage = 'upload_and_verify'
                    options = []
                    if gx_tags is not None:
                        options.extend(('--gx-tags', gx_tags))
                    if start:
                        options.append('--start')
                    with STATE_LOCK:
                        selection = dict(SELECTED)
                        argv = cli_argv()
                    try:
                        source_scope, values = current_job.connection(bridge, selection=selection)
                        metadata_scope = _metadata_scope(values)
                        if metadata_scope is None:
                            preview_error = 'No valid printer host and port for upload metadata'
                    except (OSError, ConfigError, ValueError, KeyError) as exc:
                        preview_error = str(exc)
                    if schedule_at is not None:
                        if metadata_scope is None:
                            return self.json(422, {'error': 'No hay una conexión de impresora válida para programar.'})
                        host, port = values['host'], int(values.get('port', DEFAULT_PORT))
                        selection.update(host=host, port=port)
                        argv.extend(('--host', host, '--port', str(port)))
                    output = command('upload', str(filename), *options, timeout=3600, _argv=argv)
                    if metadata_scope is not None:
                        metadata = inspect_upload_metadata(filename)
                # The CLI chooses the printer filename using GX header metadata;
                # report the actual destination returned by the CLI, not the
                # temporary name used to pass the file to the converter.
                match = re.search(r'Uploaded and listed:\s*([^\r\n]+)', output)
                if not match:
                    raise RuntimeError('The CLI did not report a confirmed remote upload')
                remote_path = match.group(1).strip()
                trace_event(DATA_DIR, 'printer.upload.confirmed', filename=name,
                            remote_path=remote_path, started=start)
                if metadata_scope is not None:
                    try:
                        current_job.remember(bridge, source_scope, remote_path, data, name)
                    except (OSError, ValueError, KeyError) as exc:
                        preview_error = str(exc)  # Transfer/print already succeeded.
                    save_upload_metadata(remote_path.rsplit('/', 1)[-1], metadata, scope=metadata_scope)
                scheduled = None
                if schedule_at is not None:
                    try:
                        scheduled = print_scheduler.create(
                            bridge, remote_path=remote_path,
                            name=remote_path.rsplit('/', 1)[-1],
                            due_at=schedule_at, selection=selection)
                    except (OSError, ValueError, RuntimeError) as exc:
                        trace_event(DATA_DIR, 'printer.schedule.create_failed',
                                    filename=name, remote_path=remote_path, error=str(exc))
                        return self.json(502, {
                            'error': f'Archivo subido como {remote_path}, pero no se pudo guardar la programación: {exc}',
                            'remote_name': remote_path.rsplit('/', 1)[-1],
                            'remote_path': remote_path, 'started': False, 'scheduled': None})
                timelapse_capture = None
                timelapse_error = None
                if auto_timelapse:
                    try:
                        timelapse_capture = start_print_timelapse(mode=capture_mode,
                            layer_height=estimated_layer_height(data), fps=capture_fps,
                            interval=capture_interval, layer_heights=upload_layer_heights)
                    except (OSError, ValueError, RuntimeError) as exc:
                        # The physical print already started; report capture failure honestly.
                        timelapse_error = str(exc)
                if start:
                    trace_event(DATA_DIR, 'printer.print.start_acknowledged', filename=name,
                                remote_path=remote_path, verification='command_acknowledged_only')
                trace_event(DATA_DIR, 'printer.transaction.completed', operation=operation,
                            filename=name, remote_path=remote_path, started=start,
                            scheduled=bool(scheduled), timelapse_error=timelapse_error,
                            preview_error=preview_error)
                return self.json(200, {'remote_name': remote_path.rsplit('/', 1)[-1],
                                       'remote_path': remote_path, 'started': start,
                                       'scheduled': scheduled,
                                       'timelapse': timelapse_capture,
                                       'timelapse_error': timelapse_error,
                                       'preview_error': preview_error,
                                       'detail': output[-1000:]})
            body = self.data() if body is None else body
            if not isinstance(body, dict):
                raise ValueError('Formato JSON no válido')
            if is_stored_file_action:
                from server import stored_files
                if operation == 'download':
                    return stored_files.download(self, body, bridge)
                if operation == 'delete':
                    return stored_files.delete(self, body, bridge)
                return stored_files.open_for_review(self, body, bridge)
            if path == '/api/printer/schedule':
                action = body.get('action')
                try:
                    if action == 'cancel':
                        canceled = print_scheduler.cancel(bridge, body.get('id'))
                        return self.json(200, {'canceled': canceled, **print_scheduler.state(bridge)})
                    if action == 'reschedule':
                        scheduled = print_scheduler.reschedule(bridge, body.get('id'), body.get('due_at'))
                        return self.json(200, {'scheduled': scheduled, **print_scheduler.state(bridge)})
                    if action == 'mark_read':
                        return self.json(200, print_scheduler.mark_read(bridge, body.get('id')))
                    if action == 'dismiss':
                        return self.json(200, print_scheduler.dismiss(bridge, body.get('id')))
                    if action == 'clear':
                        return self.json(200, print_scheduler.clear(bridge))
                except print_scheduler.ScheduleConflict as error:
                    return self.json(409, {'error': str(error)})
                except (ValueError, TypeError) as error:
                    return self.json(422, {'error': str(error)})
                raise ValueError('Acción de programación inválida')
            if path == '/api/printer/actions':
                action = body.get('action')
                simple = {'pause': ('pause',), 'resume': ('resume',), 'cancel': ('cancel',),
                          'fan_on': ('fan', 'on'), 'fan_off': ('fan', 'off'),
                          'chamber_fan_on': ('fan', 'chamber', 'on'),
                          'chamber_fan_off': ('fan', 'chamber', 'off'),
                          'light_on': ('light', 'on'), 'light_off': ('light', 'off')}
                if action == 'print':
                    if print_scheduler.has_scheduled(bridge):
                        return self.json(409, {
                            'error': 'Hay una impresión programada. Cancélala en Printer antes de iniciar otro trabajo.',
                            'outcome': 'not_started', 'retry_safe': True})
                    auto_timelapse = body.get('timelapse') is True
                    capture_mode = body.get('timelapse_mode', 'interval')
                    capture_fps = body.get('timelapse_fps', 10)
                    capture_interval = body.get('timelapse_interval', 10)
                    if type(capture_fps) is not int or not 1 <= capture_fps <= 60 or type(capture_interval) is not int or not 2 <= capture_interval <= 300:
                        raise ValueError('Invalid timelapse FPS or interval')
                    if capture_mode not in ('interval', 'layer'):
                        raise ValueError('Invalid capture mode')
                    if auto_timelapse:
                        TIMELAPSES.require_encoder()
                        if TIMELAPSES.state()['id'] or TIMELAPSES.state()['encoding']:
                            raise ValueError('A timelapse session is already active')
                    filename = body.get('file')
                    listed = json.loads(command('files', '--json'))
                    if not isinstance(filename, str) or filename not in listed:
                        raise ValueError('El archivo no está en el listado actual')
                    transaction_stage = 'print_start'
                    output = command('print', filename, timeout=50)
                    trace_event(DATA_DIR, 'printer.print.start_acknowledged', filename=filename,
                                verification='command_acknowledged_only')
                    if auto_timelapse:
                        try:
                            start_print_timelapse(mode=capture_mode, fps=capture_fps,
                                interval=capture_interval)
                        except (OSError, ValueError, RuntimeError) as exc:
                            return self.json(200, {'detail': output[-1000:], 'timelapse_error': str(exc)})
                elif action in simple:
                    output = command(*simple[action], timeout=50)
                else:
                    raise ValueError('Acción no admitida')
                if action == 'cancel':
                    threading.Thread(target=TIMELAPSES.stop, args=('print_cancelled',),
                                     daemon=True, name='AD4-cancel-encode').start()
                trace_event(DATA_DIR, 'printer.transaction.completed', operation=operation,
                            action=action, filename=body.get('file'),
                            response=output[-1000:] if output else '')
                return self.json(200, {'detail': output[-1000:]})
            if path == '/api/printer/selection':
                if print_scheduler.has_scheduled(bridge):
                    return self.json(409, {
                        'error': 'Cancela la impresión programada antes de cambiar la conexión de impresora.'})
                profile = body.get('profile')
                host = body.get('host')
                if bool(profile) == bool(host):
                    raise ValueError('Selecciona un host o un perfil')
                if profile:
                    profiles = json.loads(command('profiles', 'list', selected=False))
                    if profile not in profiles:
                        raise ValueError('Perfil inexistente')
                    with STATE_LOCK:
                        SELECTED.update(profile=profile, host=None)
                else:
                    with STATE_LOCK:
                        eligible = isinstance(host, str) and host in DISCOVERED
                    if not eligible or not printer_discovery.identify_adventurer4(host):
                        raise ValueError('Run Discover again. This address is not a verified Adventurer 4.')
                    command('config', 'set', '--host', host, '--port',
                            str(printer_discovery.DEFAULT_PORT), selected=False)
                    with STATE_LOCK:
                        SELECTED.update(host=host, profile=None)
                invalidate_status_cache()
                return self.json(200, dict(SELECTED))
            if path == '/api/printer/profiles':
                name, host = body.get('name'), body.get('host')
                if not isinstance(name, str) or not PROFILE_NAME.fullmatch(name):
                    raise ValueError('Nombre de perfil inválido')
                if not isinstance(host, str) or not private_ip(host):
                    raise ValueError('Se requiere una IPv4 privada válida')
                command('profiles', 'add', name, '--host', host, selected=False)
                return self.json(200, {'added': name})
            if path == '/api/printer/profiles/delete':
                name = body.get('name')
                if not isinstance(name, str) or not PROFILE_NAME.fullmatch(name):
                    raise ValueError('Perfil inválido')
                if print_scheduler.has_scheduled(bridge):
                    scheduled = print_scheduler.state(bridge).get('scheduled') or {}
                    if (scheduled.get('selection') or {}).get('profile') == name:
                        return self.json(409, {
                            'error': 'Cancela la impresión programada antes de borrar su perfil de conexión.'})
                command('profiles', 'delete', name, selected=False)
                with STATE_LOCK:
                    if SELECTED['profile'] == name:
                        SELECTED.update(host=None, profile=None)
                return self.json(200, {'deleted': name})
            if path == '/api/printer/timelapses/delete':
                return self.json(200, TIMELAPSES.delete(body.get('id')))
            if path == '/api/printer/timelapse':
                action = body.get('action')
                if action == 'stop':
                    return self.json(200, TIMELAPSES.stop('manual'))
                if action == 'start':
                    # Manual recordings made during a print also stop at print completion.
                    argv = cli_argv()
                    capture_mode = body.get('mode', 'interval')
                    layer_heights = source_layer_heights(capture_mode)
                    return self.json(200, TIMELAPSES.start(
                        argv, selected_status_reader(argv), auto=False, mode=capture_mode,
                        fps=body.get('fps', 10), interval=body.get('interval', 10),
                        **({'layer_heights': layer_heights} if layer_heights else {})))
                raise ValueError('Acción de timelapse inválida')
            if path == '/api/printer/notifications':
                action = body.get('action')
                with STATE_LOCK:
                    worker = WORKERS['notifications']
                    if action == 'stop':
                        if worker and worker.poll() is None:
                            worker.terminate()
                    elif action == 'start':
                        if not shutil.which('notify-send'):
                            raise ValueError('notify-send no está instalado en el equipo Linux')
                        if not worker or worker.poll() is not None:
                            WORKERS['notifications'] = subprocess.Popen(
                                cli_argv('notify', '--events', 'paused,offline,printing,ready'),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
                    else:
                        raise ValueError('Acción de notificaciones inválida')
                return self.json(200, {'running': worker_running('notifications')})
        except (OSError, RuntimeError, ValueError, TypeError, subprocess.TimeoutExpired,
                json.JSONDecodeError) as error:
            transaction = getattr(error, 'transaction', {})
            stage = transaction.get('stage', transaction_stage)
            uncertain = (is_upload or is_stored_file_action or
                         (isinstance(body, dict) and body.get('action') == 'print')) and stage != 'preflight'
            detail = {'error': str(error), 'stage': stage,
                      'outcome': 'unknown' if uncertain else 'not_started',
                      'retry_safe': not uncertain}
            if uncertain:
                detail['error'] += ' · Transfer/start outcome unknown. Check the printer before retrying.'
            trace_event(DATA_DIR, 'printer.transaction.failed', operation=operation,
                        action=body.get('action') if isinstance(body, dict) else None,
                        **detail)
            return self.json(502, detail)


def serve(*, require_access=False):
    """Serve the integrated frontend and API on loopback only."""
    if not (DIST / 'index.html').is_file():
        raise RuntimeError('Missing frontend/dist/: run cd frontend && npm ci && npm run build')
    if require_access and not ACCESS_CONFIG:
        raise RuntimeError('Cloudflare Access configuration is required')
    if ACCESS_CONFIG:
        _jwks_client(ACCESS_CONFIG['jwks_url'])
        print('Cloudflare Access validation enabled: ' + ACCESS_CONFIG['public_origin'], flush=True)
    else:
        print('Local-only mode: Cloudflare authentication disabled; do NOT publish a Tunnel route', flush=True)
    TIMELAPSES.recover()
    port = int(os.environ.get('AD4_WEB_PORT', '8765'))
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    try:
        print_scheduler.start_worker(sys.modules[__name__])
        print('FFAdv4Manager: http://127.0.0.1:' + str(port) + '/', flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        print_scheduler.stop_worker()
        server.server_close()


if __name__ == '__main__':
    try:
        serve()
    except (RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
