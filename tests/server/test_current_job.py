import io
import json
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit
import pytest

from server import current_job as jobs, job_tracking as tracking, ad4_bridge as bridge
from server.layer_capture import layer_from_position

GCODE = b'''G90
M82
G1 X0 Y0 Z0.3
G1 X10 Y0 E1
G1 Z1.3
G1 X0 Y10
G1 Z0.5
G1 X10 Y10 E2
G92 E0
G1 Z0.8
G1 X0 Y10 E1
'''


def test_actual_variable_layers_ignore_zhop_and_extrusion_reset():
    parsed = tracking.parse_toolpath(GCODE, 'test.gcode')
    assert [layer['z'] for layer in parsed['layers']] == [.3, .5, .8]
    assert parsed['segment_count'] == 3
    assert parsed['layers'][2]['segments'][-3:] == [0., 10., .8]
    assert layer_from_position({'Z': .5}, .2, [.3, .5, .8]) == 2


def test_relative_flashprint_extrusion_and_xy_arcs():
    code = b'G90\nM83\nG1 X0 Y0 Z.2\nG1 X10 A1\nG3 X0 Y10 I-10 J0 A1\n'
    parsed = tracking.parse_toolpath(code, 'part.g')
    assert parsed['layer_total'] == 1
    assert parsed['segment_count'] > 2
    assert parsed['layers'][0]['segments'][-3:] == [0., 10., .2]


@pytest.mark.parametrize('direction', ['G2', 'G3'])
@pytest.mark.parametrize('extruder', ['E', 'A'])
def test_full_circle_arcs_retain_geometry_and_layer_heights(direction, extruder):
    code = (f'G90\nM83\nG1 X10 Y0 Z.2\nG1 {extruder}1\n'
            f'{direction} I-10 J0 {extruder}5\nG1 Z.4\n'
            f'{direction} I-10 J0 {extruder}5\n').encode()
    parsed = tracking.parse_toolpath(code, 'circles.gcode')
    assert [layer['z'] for layer in parsed['layers']] == [.2, .4]
    for layer in parsed['layers']:
        points = layer['segments']
        assert points[:3] == points[-3:] == [10., 0., layer['z']]
        assert min(points[0::3]) < -9.9 and max(points[0::3]) == 10
        assert min(points[1::3]) < -9.9 and max(points[1::3]) > 9.9
        assert layer['moves'] > 20


def test_duplicate_markers_at_same_z_are_one_physical_layer():
    parsed = tracking.parse_toolpath(b'M83\nG1 Z.2\n;LAYER:-1\nG1 X10 E1\n;LAYER:0\nG1 Y10 E1\n', 'part.gcode')
    assert parsed['layer_total'] == 1


def test_current_shelf_preview_fits_matching_server_and_browser_limits():
    assert tracking.MAX_SEGMENTS >= 359336
    renderer = (Path(__file__).resolve().parents[2] /
                'overlays/mosaic/src/gui/ad4-live-renderer.mjs').read_text()
    assert f'const MAX_LIVE_SEGMENTS={tracking.MAX_SEGMENTS};' in renderer


def test_live_future_beads_use_grey_translucent_material():
    renderer = (Path(__file__).resolve().parents[2] /
                'overlays/mosaic/src/gui/ad4-live-renderer.mjs').read_text()
    assert 'vec4(vec3(0.72) * (0.55 + 0.45 * lambert), 0.28)' in renderer
    assert 'material.transparent=true;material.depthWrite=false;' in renderer
    assert 'pendingMesh.material.uniforms.uLayerLo.value=firstPending' in renderer
    assert 'toolpath.mesh.material.uniforms.uLayerHi.value=firstPending-1' in renderer


def test_live_toolpath_never_displays_sampled_walls(monkeypatch):
    monkeypatch.setattr(tracking, 'MAX_SEGMENTS', 10)
    code = 'M83\nG1 Z.2\n' + ''.join(f'G1 X{i} E1\n' for i in range(1, 40))
    complete = tracking.parse_toolpath(('M83\nG1 Z.2\n' + ''.join(f'G1 X{i} E1\n' for i in range(1, 11))).encode(), 'part.gcode')
    assert complete['preview_available'] is True
    assert complete['rendered_segment_count'] == complete['segment_count'] == 10
    assert len(complete['layers'][0]['segments']) == 60
    parsed = tracking.parse_toolpath(code.encode(), 'part.gcode')
    assert parsed['preview_available'] is False
    assert parsed['simplified'] is False
    assert parsed['segment_count'] == 39
    assert parsed['rendered_segment_count'] == 0
    assert parsed['layer_total'] == 1
    assert parsed['layers'][0]['z'] == .2
    assert parsed['layers'][0]['segments'] == []


def test_layer_tracker_requires_separated_stable_observations_and_resets_job(monkeypatch):
    now = [1.]
    monkeypatch.setattr(tracking.time, 'monotonic', lambda: now[0])
    tracker = tracking.LayerTracker()
    layers = [{'z': .3}, {'z': .5}, {'z': .8}]
    assert tracker.update('a', layers, {'Z': .5}) is None
    assert tracker.update('a', layers, {'Z': .5}) is None
    now[0] += 3
    assert tracker.update('a', layers, {'Z': .5}) == 2
    now[0] += 1
    assert tracker.update('a', layers, {'Z': 50}) == 2  # Parked head isn't layer 3.
    assert tracker.update('b', layers, {'Z': .3}) is None
    assert tracker.update('b', layers, {'Z': .3}, active=False) is None


def test_same_filename_restarted_job_resets_on_progress_drop(monkeypatch):
    now = [1.]
    monkeypatch.setattr(tracking.time, 'monotonic', lambda: now[0])
    tracker = tracking.LayerTracker()
    layers = [{'z': .3}, {'z': .5}]
    tracker.update('same-file', layers, {'Z': .5}, progress=98)
    now[0] += 3
    assert tracker.update('same-file', layers, {'Z': .5}, progress=98) == 2
    now[0] += 1
    assert tracker.update('same-file', layers, {'Z': .3}, progress=1) is None
    now[0] += 3
    assert tracker.update('same-file', layers, {'Z': .3}, progress=1) == 1


def test_short_zhop_and_paused_park_do_not_advance_layer(monkeypatch):
    now = [10.]
    monkeypatch.setattr(tracking.time, 'monotonic', lambda: now[0])
    tracker = tracking.LayerTracker()
    layers = [{'z': .3}, {'z': .5}, {'z': .8}]
    assert tracker.update('job', layers, {'Z': .3}) is None
    now[0] += 3
    assert tracker.update('job', layers, {'Z': .3}) == 1
    now[0] += 1
    assert tracker.update('job', layers, {'Z': .8}) == 1
    now[0] += 1
    assert tracker.update('job', layers, {'Z': .3}) == 1  # travel returned
    now[0] += 1
    assert tracker.update('job', layers, {'Z': .8}, printing=False) == 1
    now[0] += 3
    assert tracker.update('job', layers, {'Z': .8}) == 1  # fresh candidate
    now[0] += 3
    assert tracker.update('job', layers, {'Z': .8}) == 3


def test_automatic_timelapse_prefers_uploaded_layer_heights(monkeypatch):
    monkeypatch.setattr(bridge, 'cli_argv', lambda: ['ffadv4manager'])
    monkeypatch.setattr(bridge, 'source_layer_heights',
                        lambda _: (_ for _ in ()).throw(AssertionError('must not inspect previous job')))
    monkeypatch.setattr(bridge, 'selected_status_reader', lambda _: lambda: {})
    monkeypatch.setattr(bridge.TIMELAPSES, 'start', lambda *args, **kwargs: kwargs)
    capture = bridge.start_print_timelapse(mode='layer', layer_heights=[.3, .5, .8])
    assert capture['layer_heights'] == [.3, .5, .8]
    fallback = bridge.start_print_timelapse(mode='layer', layer_heights=[])
    assert 'layer_heights' not in fallback


@pytest.fixture
def setup_job(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(bridge, 'SELECTED', {'host': '192.168.1.42', 'profile': None})
    monkeypatch.setenv('FFADV4MANAGER_CONFIG', str(tmp_path / 'config.ini'))
    monkeypatch.delenv('AD4_JOB_DOWNLOAD_ARGV', raising=False)
    # Use an OrderedDict because production bounds tracker retention by recency.
    from collections import OrderedDict
    monkeypatch.setattr(jobs, 'TRACKERS', OrderedDict())
    status = {'current_file': '/data/test.gx', 'machine_status': 'BUILDING_FROM_SD'}
    def read(_bridge, argv, *args):
        return status if args[0] == 'status' else {'X': 5., 'Y': 0., 'Z': .3}
    monkeypatch.setattr(jobs, '_read', read)
    return status


@pytest.mark.parametrize(('markers', 'expected'), [
    ((b'12.75', b'81'), [120, 107.25, 39]),
    ((b'12.75', b''), [120, 107.25, 53.62]),
    ((b'', b'90'), [120, 75, 30]),
    ((b'bad', b'999'), [120, 80, 40]),
    ((b'', b''), [120, 80, 40]),
])
def test_layer_time_uses_completed_layer_boundaries(markers, expected):
    code = b';TIME:120\n' + GCODE
    for target, seconds in zip((b'G1 Z1.3', b'G92 E0'), markers):
        if seconds:
            code = code.replace(target, b';TIME_ELAPSED:' + seconds + b'\n' + target)
    layers = tracking.parse_toolpath(code, 'part.gcode')['layers']
    assert [layer['remaining_seconds'] for layer in layers] == expected


@pytest.fixture
def job_clock(setup_job, monkeypatch):
    now = [100.]
    monkeypatch.setattr(tracking.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(bridge, 'cached_status', lambda *args, **kwargs: dict(setup_job))
    monkeypatch.setattr(bridge.print_clock, 'elapsed', lambda root, endpoint, status: status)
    return now


@pytest.mark.parametrize('change', [
    {'print_started_at': '2027-01-02T03:00:00+00:00'},
    {'current_file': '/data/other.gx'},
    {'sd_total': 222},
    {'progress_percent': 2},
    {'machine_status': 'READY'},
    {'stale': True},
    {'status_available': False},
])
def test_remaining_requires_stable_z_and_same_fresh_run(setup_job, job_clock, monkeypatch, change):
    setup_job.update(status_available=True, print_started_at='2027-01-02T02:00:00+00:00',
                     progress_percent=90, sd_total=100)
    read = Mock(return_value={'Z': .5})
    monkeypatch.setattr(jobs, '_read', read)
    scope, _ = jobs.connection(bridge)
    code = b';TIME:120\n' + GCODE.replace(b'G1 Z1.3', b';TIME_ELAPSED:20\nG1 Z1.3')
    jobs.remember(bridge, scope, '/data/test.gx', code, 'part.gcode')
    assert 'remaining_seconds_estimate' not in jobs.snapshot(bridge)['status']
    job_clock[0] += 3
    live = jobs.snapshot(bridge)
    assert live['layer_current'] == 2
    assert live['status']['remaining_seconds_estimate'] == 100
    assert 'remaining_seconds_estimate' not in jobs.with_remaining(setup_job, 'other-printer')
    paused = {**setup_job, 'machine_status': 'PAUSED_FROM_SD', 'progress_percent': 91}
    assert jobs.with_remaining(paused, scope)['remaining_seconds_estimate'] == 100
    assert 'remaining_seconds_estimate' not in jobs.with_remaining({**setup_job, **change}, scope)
    assert read.call_count == 2
    assert 'remaining_seconds_estimate' not in jobs.snapshot(bridge)['status']


def test_status_polls_do_not_extend_the_lifetime_of_a_z_sample(setup_job, job_clock):
    scope, _ = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', b';TIME:120\n' + GCODE, 'part.gcode')
    jobs.snapshot(bridge)
    job_clock[0] += 3
    assert jobs.snapshot(bridge)['status']['remaining_seconds_estimate'] == 120
    job_clock[0] += 20
    assert jobs.snapshot(bridge, include_position=False)['status']['remaining_seconds_estimate'] == 120
    job_clock[0] += 11
    assert 'remaining_seconds_estimate' not in jobs.with_remaining(setup_job, scope)


def test_gx_header_duration_requires_matching_sd_size(setup_job, job_clock):
    from ffadv4manager.core.gx_converter.gx_writer import encode_gx
    from ffadv4manager.core.gx_converter.metadata import PrintMetadata
    from ffadv4manager.core.gx_converter.thumbnail import extract_thumbnail_bmp

    payload = encode_gx(PrintMetadata(print_time=180), extract_thumbnail_bmp([]), GCODE.decode())
    scope, _ = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', payload, 'test.gx')
    setup_job['sd_total'] = len(payload)
    jobs.snapshot(bridge)
    job_clock[0] += 3
    assert jobs.snapshot(bridge)['status']['remaining_seconds_estimate'] == 180
    setup_job['sd_total'] += 10
    jobs.snapshot(bridge)
    job_clock[0] += 3
    assert 'remaining_seconds_estimate' not in jobs.snapshot(bridge)['status']


def test_archived_copy_is_scoped_and_never_claims_remote_download(setup_job, monkeypatch):
    scope, _ = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', GCODE, 'original.gcode')
    state = jobs.snapshot(bridge)
    assert state['geometry_available'] is True
    assert state['source']['kind'] == 'server_upload'
    assert state['source']['remote_verified'] is False
    assert state['layer_total'] == 3
    assert 'remaining_seconds_estimate' not in state['status']
    monkeypatch.setattr(bridge, 'SELECTED', {'host': '192.168.1.43', 'profile': None})
    assert jobs.snapshot(bridge)['source'] is None


def test_retained_file_view_is_read_only_scoped_and_checksum_verified(setup_job, monkeypatch):
    monkeypatch.setattr(bridge, 'listed_files', lambda force=False, *, argv=None: ['/data/test.gx'])
    scope, _ = jobs.connection(bridge)
    source = jobs.remember(bridge, scope, '/data/test.gx', GCODE, 'original.gcode')
    details = bridge.printer_file_details()
    assert details[0]['viewable'] is True
    assert details[0]['source_downloaded'] is False
    handler = Mock()
    handler.wfile = io.BytesIO()
    jobs.stored_source(handler, '/data/test.gx', bridge)
    assert handler.wfile.getvalue() == GCODE
    assert handler.send_header.call_args_list[0].args[0] == 'Content-Type'
    with pytest.raises(ValueError, match='not in the current printer listing'):
        jobs.stored_source(handler, '/data/missing.gx', bridge)
    path = jobs.archive_root(bridge) / source['sha256']
    path.write_bytes(b'changed source')
    with pytest.raises(ValueError, match='checksum'):
        jobs.stored_source(handler, '/data/test.gx', bridge)
    monkeypatch.setattr(bridge, 'SELECTED', {'host': '192.168.1.43', 'profile': None})
    jobs.stored_source(handler, '/data/test.gx', bridge)
    assert handler.json.call_args.args[0] == 409


def test_retained_gx_uses_declared_offset_and_preserves_nozzle_and_latin1(setup_job, monkeypatch, tmp_path):
    import struct

    from ffadv4manager.core.gcode_to_gx import GCODE_OFFSET, convert_gcode_to_gx
    from ffadv4manager.core.inspect_file import inspect_file
    from ffadv4manager.core.upload_naming import gx_remote_filename

    text = "; nozzle_diameter = 0.4\n; ad4_process_preset = Café\nG1 X5\n"
    source = tmp_path / 'test.gcode'
    source.write_text(text, encoding='utf-8')
    gx = convert_gcode_to_gx(source, tmp_path / 'test.gx')
    payload = bytearray(gx.read_bytes())
    payload[GCODE_OFFSET:GCODE_OFFSET] = b'\0' * 24
    struct.pack_into("<II", payload, 20, GCODE_OFFSET + 24, GCODE_OFFSET + 24)
    struct.pack_into("<I", payload, 60, GCODE_OFFSET + 24 - 58)
    gx.write_bytes(payload)

    monkeypatch.setattr(bridge, 'FILE_METADATA_PATH', tmp_path / 'metadata.json')
    monkeypatch.setattr(bridge, 'listed_files', lambda force=False, *, argv=None: ['/data/test.gx'])
    scope, values = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', bytes(payload), 'test.gx')
    bridge.save_upload_metadata('test.gx', bridge.inspect_upload_metadata(payload),
                                scope=bridge.print_clock.endpoint(values))
    assert bridge.printer_file_details()[0]['nozzle_diameter'] == 0.4
    assert inspect_file(gx).metadata['process_preset'] == 'Café'
    assert gx_remote_filename(gx, 'test.gx', tags=('model', 'nozzle', 'preset')) == 'test_nozzle-0.4mm_Cafe.gx'
    handler = Mock()
    handler.wfile = io.BytesIO()
    jobs.stored_source(handler, '/data/test.gx', bridge)
    assert handler.wfile.getvalue() == text.encode('utf-8')


def test_file_details_with_multiple_stored_files_keeps_retained_index(setup_job, monkeypatch):
    paths = ['/data/test.gx', '/data/unknown.gx', '/data/second.gx']

    def list_files(*args, _argv):
        assert args == ('files', '--json')
        if _argv[-1] == '192.168.1.42':
            bridge.SELECTED['host'] = '192.168.1.43'
            return json.dumps(paths)
        return '["/data/other-printer.gx"]'

    monkeypatch.setattr(bridge, 'command', list_files)
    monkeypatch.setattr(bridge, 'READ_CACHE', {})
    monkeypatch.setattr(bridge, 'FILE_METADATA_PATH', bridge.DATA_DIR / 'uploaded-files.json')
    scope, values = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', GCODE, 'original.gcode')
    jobs.remember(bridge, scope, '/data/second.gx', GCODE, 'second.gcode')
    bridge.FILE_METADATA_PATH.write_text(json.dumps({bridge.print_clock.endpoint(values): {
        'test.gx': {'estimated_seconds': 100}, 'unknown.gx': [],
    }}))
    files = bridge.printer_file_details()
    assert [file['path'] for file in files] == paths
    assert [file['viewable'] for file in files] == [True, True, True]
    assert [file['estimated_seconds'] for file in files] == [100, None, None]
    assert files[1]['view_reason'] is None
    assert bridge.listed_files() == ['/data/other-printer.gx']


def test_file_details_infer_duration_and_upload_date_from_filename(setup_job, monkeypatch, tmp_path):
    monkeypatch.setattr(bridge, 'listed_files', lambda *args, **kwargs: [
        '/data/0h7m_0.01$_2gr_m_name_motor-ring_2026-03-07T175247_lw_0.4mm.gx',
        '/data/00_16_0.38m_Spider_1.gx',
        '/data/spool holder v1 time (1h38m) cost.gx',
    ])
    monkeypatch.setattr(bridge, 'FILE_METADATA_PATH', tmp_path / 'missing.json')
    files = bridge.printer_file_details()
    assert [file['estimated_seconds'] for file in files] == [420, 960, 5880]
    assert files[0]['uploaded_at'] == '2026-03-07T17:52:47+00:00'
    assert files[1]['uploaded_at'] is None


def test_stale_status_never_associates_an_old_file_with_a_live_print(setup_job, monkeypatch):
    scope, _ = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', GCODE, 'original.gcode')
    setup_job['stale'] = True
    state = jobs.snapshot(bridge, fresh=True)
    assert state['active'] is False
    assert state['source'] is None
    assert state['job_token'] is None
    assert state['geometry_available'] is False
    monkeypatch.setattr(bridge, 'cached_status', lambda *args, **kwargs: dict(setup_job))
    assert jobs.known_layer_heights(bridge) is None


def test_oversized_live_preview_is_unavailable_without_losing_layer_heights(setup_job, monkeypatch):
    from collections import OrderedDict
    monkeypatch.setattr(tracking, 'MAX_SEGMENTS', 1)
    monkeypatch.setattr(tracking, 'CACHE', OrderedDict())
    scope, _ = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', GCODE, 'original.gcode')
    state = jobs.snapshot(bridge)
    assert state['geometry_available'] is False
    assert state['layer_total'] == 3
    assert '3 deposited segments' in state['source_error']
    assert 'preview limit is 1' in state['source_error']
    assert 'No printed segments were skipped' in state['source_error']
    assert jobs.known_layer_heights(bridge) == [.3, .5, .8]
    handler = Mock()
    jobs.get(handler, '/api/printer/current-job/toolpath',
             urlsplit('/?token=' + state['job_token']), bridge)
    assert handler.json.call_args.args[0] == 422


def test_current_job_fetch_uses_integrated_files_download(setup_job, monkeypatch):
    from ffadv4manager.core.gx_converter.gx_writer import encode_gx
    from ffadv4manager.core.gx_converter.metadata import PrintMetadata
    from ffadv4manager.core.gx_converter.thumbnail import extract_thumbnail_bmp
    calls = []

    def download(*args, **kwargs):
        calls.append((args, kwargs))
        target = Path(args[args.index('--output') + 1])
        target.write_bytes(encode_gx(PrintMetadata(), extract_thumbnail_bmp([]), GCODE.decode()))
        return str(target)

    monkeypatch.setattr(bridge, 'command', download)
    handler = Mock()
    handler.data.return_value = {'current_file': '/data/test.gx'}
    jobs.post(handler, '/api/printer/current-job/fetch', urlsplit('/'), bridge)
    source = handler.json.call_args.args[1]['source']
    assert source['kind'] == 'printer_download'
    assert source['remote_verified'] is True
    assert source['remote_file'] == '/data/test.gx'
    assert calls[0][0][:3] == ('files', 'download', '/data/test.gx')


def test_current_job_fetch_without_private_transport_returns_501(setup_job, monkeypatch):
    monkeypatch.setattr(bridge, 'SELECTED', {'host': 'printer.local', 'profile': None})
    handler = Mock()
    handler.data.return_value = {'current_file': '/data/test.gx'}
    jobs.post(handler, '/api/printer/current-job/fetch', urlsplit('/'), bridge)
    assert handler.json.call_args.args[0] == 501


def test_current_job_change_rejects_association(setup_job, monkeypatch):
    handler = Mock()
    handler.headers = {'Content-Length': str(len(GCODE)), 'Content-Type': 'application/octet-stream'}
    handler.rfile = io.BytesIO(GCODE)
    monkeypatch.setattr(jobs, '_read', Mock(side_effect=[setup_job, {'current_file': 'another.gx'}]))
    with pytest.raises(ValueError, match='changed jobs'):
        jobs.post(handler, '/api/printer/current-job/associate',
                  urlsplit('/?current_file=/data/test.gx&name=original.gcode'), bridge)
    assert not jobs._index(bridge)


def test_user_association_provenance_and_stale_geometry_tokens(setup_job):
    handler = Mock()
    handler.headers = {'Content-Length': str(len(GCODE)), 'Content-Type': 'application/octet-stream'}
    handler.rfile = io.BytesIO(GCODE)
    jobs.post(handler, '/api/printer/current-job/associate',
              urlsplit('/?current_file=/data/test.gx&name=original.gcode'), bridge)
    state = jobs.snapshot(bridge)
    assert state['source']['kind'] == 'user_association'
    assert not state['source']['remote_verified']
    jobs.get(handler, '/api/printer/current-job/toolpath', urlsplit('/?token=stale'), bridge)
    assert handler.json.call_args.args[0] == 409


def test_configured_downloader_uses_argv_and_checks_job_after_download(setup_job, monkeypatch):
    from pathlib import Path
    import subprocess
    monkeypatch.setenv('AD4_JOB_DOWNLOAD_ARGV', json.dumps(['reader', '{host}', '{remote_file}', '{output}']))
    def download(argv, **kwargs):
        assert argv[1:3] == ['192.168.1.42', '/data/test.gx']
        from ffadv4manager.core.gx_converter.gx_writer import encode_gx
        from ffadv4manager.core.gx_converter.metadata import PrintMetadata
        from ffadv4manager.core.gx_converter.thumbnail import extract_thumbnail_bmp
        Path(argv[-1]).write_bytes(encode_gx(PrintMetadata(), extract_thumbnail_bmp([]), GCODE.decode()))
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(jobs.subprocess, 'run', download)
    handler = Mock()
    handler.data.return_value = {'current_file': '/data/test.gx'}
    jobs.post(handler, '/api/printer/current-job/fetch', urlsplit('/'), bridge)
    source = handler.json.call_args.args[1]['source']
    assert source['kind'] == 'printer_download'
    assert source['remote_verified'] is True
    assert source['remote_file'] == '/data/test.gx'



def test_association_bypasses_a_primed_display_cache(setup_job, monkeypatch):
    # Both validation samples occur within the cache TTL; neither may reuse the
    # display sample. The printer switches from test.gx to another.gx mid-request.
    bridge.invalidate_status_cache()
    argv = bridge.cli_argv()
    bridge.cached_status(argv, reader=lambda: dict(setup_job))
    reads = []
    def read(_bridge, _argv, *args):
        if args[0] == 'position':
            return {'Z': .3}
        reads.append(args)
        return dict(setup_job) if len(reads) == 1 else {'current_file': '/data/another.gx'}
    monkeypatch.setattr(jobs, '_read', read)
    handler = Mock()
    handler.headers = {'Content-Length': str(len(GCODE)), 'Content-Type': 'application/octet-stream'}
    handler.rfile = io.BytesIO(GCODE)
    try:
        with pytest.raises(ValueError, match='changed jobs'):
            jobs.post(handler, '/api/printer/current-job/associate',
                      urlsplit('/?current_file=/data/test.gx&name=original.gcode'), bridge)
        assert len(reads) == 2
        assert not jobs._index(bridge)
    finally:
        bridge.invalidate_status_cache()


def test_geometry_and_layer_metadata_do_not_sample_m114_again(setup_job, monkeypatch):
    bridge.invalidate_status_cache()
    scope, _ = jobs.connection(bridge)
    jobs.remember(bridge, scope, '/data/test.gx', GCODE, 'original.gcode')
    original_read = jobs._read
    read = Mock(side_effect=original_read)
    monkeypatch.setattr(jobs, '_read', read)
    try:
        state = jobs.snapshot(bridge)
        read.reset_mock()
        handler = Mock()
        jobs.get(handler, '/api/printer/current-job/toolpath',
                 urlsplit('/?token=' + state['job_token']), bridge)
        assert handler.json.call_args.args[0] == 200
        assert jobs.known_layer_heights(bridge) == [.3, .5, .8]
        assert not any(call.args[2:3] == ('position',) for call in read.call_args_list)
    finally:
        bridge.invalidate_status_cache()
