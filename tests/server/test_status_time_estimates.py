"""Print clocks use acknowledged starts, never percentages or extra printer reads."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from ffadv4manager import config, profiles
from server import ad4_bridge as bridge, current_job, print_clock

HOST = '192.168.1.42'


@pytest.fixture(autouse=True)
def isolated_metadata(monkeypatch, tmp_path):
    bridge.invalidate_status_cache()
    monkeypatch.setattr(bridge, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(bridge, 'FILE_METADATA_PATH', tmp_path / 'uploaded-files.json')
    monkeypatch.setenv('FFADV4MANAGER_CONFIG', str(tmp_path / 'config.ini'))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setattr(bridge, 'SELECTED', {'host': None, 'profile': None})
    config.save_config({'host': HOST})
    monkeypatch.setattr(bridge, 'HOST', None)
    yield
    bridge.invalidate_status_cache()


def status(**kwargs):
    result = {'machine_status': 'BUILDING_FROM_SD', 'status_available': True,
            'stale': False, 'current_file': '/data/part.gx', 'progress_percent': 24,
            'sd_current': 240, 'sd_total': 1000}
    result.update(kwargs)
    return result


def metadata_scope():
    return print_clock.endpoint(current_job.connection_values(bridge, bridge.SELECTED))


def remember(duration=2674, **fields):
    bridge.save_upload_metadata('part.gx', {'estimated_seconds': duration, **fields},
                                scope=metadata_scope())


def estimate(state, now=None):
    return print_clock.elapsed(bridge.DATA_DIR, metadata_scope(), state, now=now)


def assert_no_estimates(state):
    assert 'elapsed_seconds' not in state
    assert 'elapsed_seconds_estimate' not in state
    assert 'remaining_seconds_estimate' not in state


@pytest.fixture
def history(tmp_path):
    logs = tmp_path / 'logs'
    logs.mkdir()
    start = datetime(2027, 1, 2, 6, 0, 3, tzinfo=timezone.utc)
    upload = start - timedelta(hours=11)
    remote = '0:/user/part.gx'
    metadata = {metadata_scope(): {'part.gx': {'uploaded_at': upload.isoformat()}}}
    bridge.FILE_METADATA_PATH.write_text(json.dumps(metadata))
    (logs / 'operations.jsonl.1').write_text(json.dumps({
        'event': 'printer.upload.confirmed', 'remote_path': remote,
        'timestamp': (upload - timedelta(milliseconds=32)).isoformat()}))

    def record(event, seconds=0, **fields):
        with (logs / 'operations.jsonl').open('a') as stream:
            stamp = (start + timedelta(seconds=seconds)).isoformat()
            print(json.dumps({'event': event, 'timestamp': stamp, **fields}), file=stream)

    return start, remote, record


@pytest.mark.parametrize('event', ['printer.schedule.started', 'printer.print.start_acknowledged'])
def test_clock_recovers_legacy_start_once_across_rotated_logs(history, tmp_path, event):
    start, remote, record = history
    record(event, remote_path=remote, started=True)
    record('printer.status.observed', 30, **status(progress_percent=5))
    sample = status(current_file='part.gx', progress_percent=15)
    now = start + timedelta(minutes=110)
    assert estimate(sample, now)['elapsed_seconds'] == 6600
    (tmp_path / 'logs/operations.jsonl.1').unlink()
    assert estimate(sample, now + timedelta(minutes=1))['elapsed_seconds'] == 6660
    assert_no_estimates(estimate(status(machine_status='READY'), now + timedelta(minutes=2)))
    assert_no_estimates(estimate(sample, now + timedelta(minutes=3)))


@pytest.mark.parametrize('barrier', ['different_printer', 'idle', 'cancel', 'restart', 'different_file', 'cleared'])
def test_history_does_not_revive_ambiguous_or_retired_jobs(history, tmp_path, barrier):
    start, remote, record = history
    record('printer.schedule.started', remote_path=remote, started=True)
    if barrier == 'different_printer':
        bridge.save_upload_metadata('part.gx', {}, scope=print_clock.endpoint({'host': '192.168.1.55'}))
    elif barrier == 'idle':
        record('printer.status.observed', 5, **status(machine_status='READY'))
    elif barrier == 'cancel':
        record('printer.transaction.completed', 5, action='cancel')
    elif barrier == 'restart':
        record('printer.status.observed', 5, **status(progress_percent=60))
    elif barrier == 'different_file':
        record('printer.print.start_acknowledged', 5, filename='other.gx')
    else:
        print_clock.clear(tmp_path, metadata_scope())
    assert_no_estimates(estimate(status(), start + timedelta(minutes=110)))


@pytest.mark.parametrize('percent', [0, 13, 15, 100, None])
def test_elapsed_is_wall_time_not_sd_progress(percent):
    start = datetime(2027, 1, 2, 6, 0, 3, tzinfo=timezone.utc)
    remember(duration=23021)
    sample = status(progress_percent=percent)
    assert_no_estimates(estimate(sample))
    print_clock.start(bridge.DATA_DIR, metadata_scope(), '0:/user/part.gx', now=start)
    result = estimate(sample, now=start + timedelta(minutes=110))
    assert result['elapsed_seconds'] == 6600
    assert 'elapsed_seconds_estimate' not in result
    assert 'remaining_seconds_estimate' not in result
    paused = estimate({**sample, 'machine_status': 'PAUSED'}, now=start + timedelta(hours=2))
    assert paused['elapsed_seconds'] == 7200


@pytest.mark.parametrize('change', [
    {'machine_status': 'READY'}, {'machine_status': 'BUILDING_COMPLETED'},
    {'current_file': '/data/different.gx'}, {'progress_percent': 0},
])
def test_end_or_restarted_file_cannot_reuse_start(change):
    print_clock.start(bridge.DATA_DIR, metadata_scope(), 'part.gx')
    assert 'elapsed_seconds' in estimate(status())
    assert_no_estimates(estimate(status(**change)))
    assert_no_estimates(estimate(status()))


@pytest.mark.parametrize('change', [
    {'machine_status': 'HEATING'}, {'machine_status': 'OFFLINE', 'status_available': False},
    {'stale': True}, {'status_available': False}, {'current_file': None},
])
def test_unavailable_samples_hide_but_do_not_retire_clock(change):
    print_clock.start(bridge.DATA_DIR, metadata_scope(), 'part.gx')
    assert_no_estimates(estimate(status(**change)))
    assert 'elapsed_seconds' in estimate(status())


def test_pre_start_sample_cannot_retire_a_new_clock():
    before = datetime.now(timezone.utc)
    print_clock.start(bridge.DATA_DIR, metadata_scope(), 'part.gx', now=before + timedelta(seconds=1))
    assert_no_estimates(estimate(status(machine_status='READY', observed_at=before.isoformat())))
    assert estimate(status(), now=before + timedelta(seconds=10))['elapsed_seconds'] == 9


def test_same_endpoint_keeps_clock_across_selections():
    stamp = print_clock.start(bridge.DATA_DIR, metadata_scope(), 'part.gx')
    sample = status(progress_percent=58, sd_current=580)
    profiles.add_profile('same-endpoint', {'host': HOST, 'port': 8899, 'timeout': 17})
    profiles.add_profile('other-port', {'host': HOST, 'port': 8900})

    def display_for(*, host=None, profile=None):
        bridge.SELECTED.update(host=host, profile=profile)
        bridge.invalidate_status_cache()
        bridge.cached_status(reader=lambda: sample)
        return bridge.display_status()

    for selection in ({'host': HOST}, {'profile': 'same-endpoint'}):
        state = display_for(**selection)
        assert state['print_started_at'] == stamp
        assert 'remaining_seconds_estimate' not in state

    assert_no_estimates(display_for(profile='other-port'))
    assert_no_estimates(display_for(host='192.168.1.43'))
    config.unset_config(['host'])
    assert_no_estimates(display_for())


def test_legacy_buckets_are_not_read_or_rewritten():
    profiles.add_profile('same-endpoint', {'host': HOST})
    legacy = {key: {'part.gx': {'estimated_seconds': 43389}}
              for key in ('host:default', f'host:{HOST}', 'profile:same-endpoint')}
    bridge.FILE_METADATA_PATH.write_text(json.dumps(legacy))
    for selection in ({}, {'host': HOST}, {'host': None, 'profile': 'same-endpoint'}):
        bridge.SELECTED.update(selection)
        assert_no_estimates(estimate(status()))
    remember()
    saved = json.loads(bridge.FILE_METADATA_PATH.read_text())
    assert {key: saved[key] for key in legacy} == legacy
    assert saved[f'endpoint:["{HOST}",8899]']['part.gx']['estimated_seconds'] == 2674


@pytest.mark.parametrize('port', ['bad-port', 0, 65536])
def test_invalid_port_never_associates_upload_metadata(port):
    config.save_config({'port': port})
    remember()
    assert not bridge.FILE_METADATA_PATH.exists()
    assert_no_estimates(estimate(status()))


@pytest.mark.parametrize('broken_store', ['missing-profile', 'malformed-config'])
def test_unresolvable_connection_does_not_hide_cached_status(broken_store):
    remember()
    if broken_store == 'missing-profile':
        bridge.SELECTED.update(profile='removed-profile')
    else:
        config.config_path().write_text('not a valid INI file')
    bridge.cached_status(reader=status)
    result = bridge.display_status()
    assert result['machine_status'] == 'BUILDING_FROM_SD'
    assert result['progress_percent'] == 24
    assert_no_estimates(result)


def test_status_api_enriches_cached_sample_without_extra_printer_requests(monkeypatch):
    stamp = print_clock.start(bridge.DATA_DIR, metadata_scope(), 'part.gx')
    calls = []
    def fake_command(*args, **_kwargs):
        calls.append(args)
        return json.dumps(status())
    monkeypatch.setattr(bridge, 'command', fake_command)
    bridge.cached_status()  # One existing hardware observation.
    result = bridge.display_status()
    assert result['print_started_at'] == stamp
    assert 'remaining_seconds_estimate' not in result
    assert calls == [('status', '--json')]


def test_current_job_uses_same_clock_without_a_position(monkeypatch):
    stamp = print_clock.start(bridge.DATA_DIR, metadata_scope(), 'part.gx')
    calls = []
    def fake_read(_bridge, _argv, *args):
        calls.append(args)
        return status()
    monkeypatch.setattr(current_job, '_read', fake_read)
    result = current_job.snapshot(bridge, include_position=False)
    assert result['status']['print_started_at'] == stamp
    assert 'remaining_seconds_estimate' not in result['status']
    assert calls == [('status', '--json')]
