"""Printer time estimates use stored uploads and existing status, never new TCP calls."""
import json

import pytest

from ffadv4manager import config, profiles
from server import ad4_bridge as bridge, current_job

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
    return bridge._metadata_scope(current_job.connection_values(bridge, bridge.SELECTED))


def remember(duration=2674, **fields):
    bridge.save_upload_metadata('part.gx', {'estimated_seconds': duration, **fields},
                                scope=metadata_scope())


def estimate(state):
    return bridge.with_estimated_print_times(state, scope=metadata_scope())


def assert_no_estimates(state):
    assert 'elapsed_seconds_estimate' not in state
    assert 'remaining_seconds_estimate' not in state


def test_estimated_elapsed_remaining_and_edge_percentages():
    remember()
    result = estimate(status())
    assert result['elapsed_seconds_estimate'] == pytest.approx(641.76)
    assert result['remaining_seconds_estimate'] == pytest.approx(2032.24)
    zero = estimate(status(progress_percent=0, sd_current=0))
    assert zero['elapsed_seconds_estimate'] == 0
    assert zero['remaining_seconds_estimate'] == 2674
    full = estimate(status(progress_percent=100, sd_current=1000))
    assert full['elapsed_seconds_estimate'] == 2674
    assert full['remaining_seconds_estimate'] == 0


def test_paused_keeps_approximation_while_progress_does_not_change():
    remember()
    paused = estimate(status(machine_status='PAUSED'))
    assert paused['elapsed_seconds_estimate'] == pytest.approx(641.76)
    assert paused['remaining_seconds_estimate'] == pytest.approx(2032.24)


@pytest.mark.parametrize('change', [
    {'machine_status': 'READY'},
    {'machine_status': 'HEATING'},
    {'machine_status': 'OFFLINE', 'status_available': False},
    {'stale': True},
    {'status_available': False},
    {'current_file': '/data/different.gx'},
    {'current_file': None},
    {'progress_percent': None},
    {'progress_percent': float('nan')},
    {'progress_percent': -1},
    {'progress_percent': 101},
    {'sd_current': -1, 'progress_percent': 0},
    {'sd_current': 1001, 'progress_percent': 100},
    {'sd_total': 0},
    {'sd_current': 600},
])
def test_invalid_or_unmatched_status_never_gets_estimates(change):
    remember()
    state = status()
    state.update(change)
    assert_no_estimates(estimate(state))


def test_missing_or_malformed_metadata_is_ignored():
    assert_no_estimates(estimate(status()))
    remember(duration=None)
    assert_no_estimates(estimate(status()))
    remember(duration=float('inf'))
    assert_no_estimates(estimate(status()))
    for corrupt in ([], {'part.gx': []}):
        bridge.FILE_METADATA_PATH.write_text(json.dumps({f'endpoint:["{HOST}",8899]': corrupt}))
        assert_no_estimates(estimate(status()))


def test_mismatched_gx_size_cannot_leak_estimates():
    remember(remote_size_bytes=1000)
    assert estimate(status())['remaining_seconds_estimate'] > 0
    assert_no_estimates(estimate(status(sd_total=900, sd_current=216)))


def test_same_endpoint_keeps_estimates_across_selections():
    remember(duration=43389)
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
        assert state['elapsed_seconds_estimate'] == 25165.62
        assert state['remaining_seconds_estimate'] == 18223.38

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
    remember()
    calls = []
    def fake_command(*args, **_kwargs):
        calls.append(args)
        return json.dumps(status())
    monkeypatch.setattr(bridge, 'command', fake_command)
    bridge.cached_status()  # One existing hardware observation.
    result = bridge.display_status()
    assert result['remaining_seconds_estimate'] == pytest.approx(2032.24)
    assert calls == [('status', '--json')]


def test_current_job_uses_same_cache_and_has_estimates(monkeypatch):
    remember()
    calls = []
    def fake_read(_bridge, _argv, *args):
        calls.append(args)
        return status()
    monkeypatch.setattr(current_job, '_read', fake_read)
    result = current_job.snapshot(bridge, include_position=False)
    assert result['status']['elapsed_seconds_estimate'] == pytest.approx(641.76)
    assert calls == [('status', '--json')]
