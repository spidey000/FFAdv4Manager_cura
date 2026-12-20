"""Verify browser → real native slice → GX → deposited layers, without a printer."""
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ffadv4manager.core.gcode_to_gx import GCODE_OFFSET, HEADER_SIZE, convert_gcode_to_gx
from server.gcode_safety import require_safe_artillery_heating
from server.job_tracking import parse_toolpath
from server.mosaic_slicer import engine_binary


def verify(output):
    from playwright.sync_api import sync_playwright
    executable = engine_binary()
    output.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix='ad4-native-check-') as directory:
        env = {k: v for k, v in os.environ.items() if not k.startswith(('CF_ACCESS_', 'AD4_HOST'))}
        env.update(AD4_WEB_PORT=str(port), AD4_CURAENGINE_BIN=executable,
                   AD4_DATA_DIR=directory, FFADV4MANAGER_CONFIG=str(Path(directory) / 'config.ini'))
        log = (output / 'server.log').open('w')
        server = [sys.executable, '-m', 'server.cura_bridge']
        if dist := env.get('AD4_TEST_DIST'):
            server = [sys.executable, '-c',
                      'import sys; from pathlib import Path; from server import cura_bridge; '
                      'cura_bridge.DIST = Path(sys.argv.pop(1)); cura_bridge.main()',
                      str(Path(dist).resolve())]
        process = subprocess.Popen(server, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            base = 'http://127.0.0.1:' + str(port)
            for attempt in range(30):
                try:
                    with urlopen(base + '/api/slice/engine', timeout=2) as response:
                        assert json.load(response)['available'] is True
                    break
                except (URLError, OSError):
                    if process.poll() is not None:
                        raise RuntimeError('Native verification server exited')
                    time.sleep(.5)
            else:
                raise RuntimeError('Native verification server did not start')
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True,
                    executable_path=os.environ.get('CHROME_BIN') or shutil.which('google-chrome') or shutil.which('chromium') or None,
                    args=['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
                page = browser.new_page(viewport={'width': 1280, 'height': 900})
                # No printer operations are permitted by this test, even if the
                # machine running it has a saved or environmental printer host.
                page.route('**/api/printer/**', lambda route: route.fulfill(
                    status=503, content_type='application/json', body='{"error":"Hardware disabled during native verification"}'))
                page.route('**/api/printer/tools/gx-name', lambda route: route.continue_())
                page.route('**/api/printer/tools/convert?*', lambda route: route.continue_())
                page.goto(base, wait_until='networkidle')
                page.wait_for_function('globalThis.app?.gui?.file?.load_file && globalThis.app?.settings?.active_containers', timeout=30000)
                configure_gx_tags(page)
                page.locator('#stl-file').set_input_files({
                    'name': '_demo-cube-20mm.stl', 'mimeType': 'model/stl',
                    'buffer': (ROOT / 'overlays/mosaic/public/demo-cube-20mm.stl').read_bytes(),
                })
                page.wait_for_function('Object.keys(globalThis.app.gui.model_viewer.models).length === 1')
                page.get_by_role('button', name='Print', exact=True).click()
                page.locator('#ad4-presets-toggle').click()
                page.locator('#ad4-process-preset').select_option('builtin:0.30')
                page.once('dialog', lambda dialog: dialog.accept())
                page.locator('#ad4-settings-reset').click()
                page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()
                settings = page.evaluate('globalThis.app.settings.active_containers.export_settings()')
                (output / 'browser-settings.json').write_text(json.dumps(settings))
                print('Browser settings per group:', {key: len(value) for key, value in settings.items()}, flush=True)
                with page.expect_response(lambda response: '/api/slice/result?job_id=' in response.url, timeout=300000) as pending:
                    with page.expect_response(lambda response: response.url.endswith('/api/slice/jobs')) as receipt:
                        page.locator('#ad4-v3-run-slice').click()
                    assert receipt.value.status == 202
                    assert receipt.value.json()['job_id']
                    page.get_by_role('button', name='App', exact=True).click()
                response = pending.value
                payload = response.json()
                (output / 'slice-response.json').write_text(json.dumps(payload))
                if response.status != 200:
                    raise RuntimeError('Real native slicing failed: ' + str(payload))
                assert payload['engine'] == 'server'
                gcode = payload['gcode']
                assert ';LAYER:' in gcode, 'Native output has no layers'
                assert payload['time_seconds'] > 0 and payload['time_seconds'] != 6666
                assert payload['filament_mm'] > 0, 'Native finalized filament estimate missing'
                page.wait_for_function('typeof globalThis.app.gui.slicer.exported_gcode === "string"')
                assert page.evaluate('globalThis.app.gui.slicer.exported_gcode') == gcode
                page.wait_for_function('document.getElementById("slice-export-container")?.dataset.active === "true"')
                page.locator('#ad4-gx-preview-source').get_by_text('current slice', exact=False).wait_for()
                page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()
                page.locator('#ad4-v3-nav-slice').click()
                page.wait_for_function('globalThis.AD4GCodePreview?.count > 1 && document.body.dataset.ad4Screen === "sliced"')
                browser_layers = page.evaluate('globalThis.AD4GCodePreview.count')
                bounds = page.evaluate('globalThis.AD4GCodePreview.bounds')
                for axis in (0, 2):
                    assert abs((bounds['min'][axis] + bounds['max'][axis]) / 2) < 1, 'Native preview shifted off the centered bed'
                page.screenshot(path=str(output / 'native-slice.png'), full_page=True)
                verify_gx_downloads(page, gcode, settings, output)
                browser.close()
            source = output / 'native-cube.gcode'
            source.write_text(gcode)
            gx = convert_gcode_to_gx(source, output / 'native-cube.gx')
            gx_data = gx.read_bytes()
            assert gx_data[GCODE_OFFSET:] == gcode.encode('latin-1', 'replace')
            bmp_data = gx_data[HEADER_SIZE:GCODE_OFFSET]
            image = Image.open(BytesIO(bmp_data))
            assert image.format == 'BMP' and image.size == (80, 60)
            mask = image.convert('L').point(lambda value: 255 if value >= 40 else 0)
            left, top, right, bottom = mask.getbbox()
            assert 3 <= left < right <= 77 and right - left > 35
            assert 3 <= top < bottom <= 57 and bottom - top > 35
            (output / 'native-cube-thumbnail.bmp').write_bytes(bmp_data)
            require_safe_artillery_heating(source.read_bytes(), source.name)
            require_safe_artillery_heating(gx_data, gx.name)
            toolpath = parse_toolpath(gx_data, gx.name)
            assert toolpath['layer_total'] > 1
            assert toolpath['segment_count'] > 100
            report = {'native_engine_sha256': hashlib.sha256(Path(executable).read_bytes()).hexdigest(),
                      'gcode_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                      'gx_sha256': hashlib.sha256(gx_data).hexdigest(),
                      'gx_thumbnail_bounds': [left, top, right, bottom],
                      'layers': toolpath['layer_total'], 'deposited_segments': toolpath['segment_count'],
                      'browser_preview_layers': browser_layers,
                      'browser_preview_bounds': bounds,
                      'time_seconds': payload['time_seconds'], 'filament_mm': payload['filament_mm'],
                      'hardware_commands_sent': False}
            (output / 'verification.json').write_text(json.dumps(report, indent=2))
            print(json.dumps(report, indent=2))
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            log.close()


def configure_gx_tags(page):
    from playwright.sync_api import expect

    page.get_by_role('button', name='App', exact=True).click()
    preview = page.locator('#ad4-gx-preview')
    expect(preview).to_have_text('00_22_1.30m_demo-cube-20mm.gx')
    page.get_by_role('button', name='Remove Print time').click()
    page.get_by_role('button', name='Remove Filament length').click()
    expect(preview).to_have_text('demo-cube-20mm.gx')
    expect(page.get_by_role('button', name='Remove Model name')).to_be_disabled()
    for tag in ('layer', 'material', 'speed', 'walls'):
        page.get_by_label('Add tag').select_option(tag)
        page.get_by_role('button', name='Add', exact=True).click()
    page.get_by_role('button', name='Move earlier Material').click()
    expect(preview).to_have_text('demo-cube-20mm_PLA_0.20mm_50mms_2walls.gx')
    page.get_by_label('Installed nozzle').select_option('0.6')
    page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()


def verify_gx_downloads(page, gcode, settings, output):
    from playwright.sync_api import expect

    page.get_by_role('button', name='App', exact=True).click()
    expect(page.locator('#ad4-gx-preview-source')).to_contain_text('current slice')
    expected = 'demo-cube-20mm_PLA_0.20mm_50mms_2walls.gx'
    expect(page.locator('#ad4-gx-preview')).to_have_text(expected)
    page.locator('#ad4-job-files').screenshot(path=str(output / 'gx-tags.png'))
    page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()
    page.locator('#ad4-v3-nav-slice').click()
    primary = page.get_by_role('button', name='Download GX', exact=True)
    with page.expect_download() as downloaded:
        primary.click()
    job = downloaded.value
    assert job.suggested_filename == expected
    job.save_as(output / expected)
    gx = (output / expected).read_bytes()
    assert gx[GCODE_OFFSET:] == gcode.encode('latin-1', 'replace')
    assert struct.unpack_from('<2h', gx, 46) == (
        settings['global']['wall_line_count'], round(settings['global']['speed_print']),
    )
    assert '; nozzle_diameter = 0.4\n' in gcode
    assert '; ad4_process_preset = Conservative · 0.20 mm\n' in gcode

    # Mouse and keyboard disclosure on a narrow viewport; escape restores focus.
    viewport = page.viewport_size
    page.set_viewport_size({'width': 390, 'height': 844})
    assert primary.evaluate("(button) => button.scrollHeight <= button.clientHeight")
    toggle = page.get_by_role('button', name='More download options')
    gcode_button = page.get_by_role('button', name='Download G-code', exact=True)
    expect(gcode_button).to_be_hidden()
    toggle.press('Enter')
    expect(gcode_button).to_be_visible()
    page.screenshot(path=str(output / 'gx-split-mobile.png'))
    toggle.press('Tab')
    expect(gcode_button).to_be_focused()
    gcode_button.press('Escape')
    expect(toggle).to_be_focused()
    expect(gcode_button).to_be_hidden()
    toggle.click()
    with page.expect_download() as secondary:
        gcode_button.click()
    code_download = secondary.value
    assert code_download.suggested_filename.endswith('.gcode')
    assert Path(code_download.path()).read_bytes() == gcode.encode('utf-8')
    page.set_viewport_size(viewport)

    # Serve only a test status; all hardware mutations remain blocked above.
    page.route('**/api/printer/status', lambda route: route.fulfill(json={
        'machine_status': 'READY', 'ready_to_print': True, 'status_available': True,
    }))
    page.get_by_role('button', name='Send to printer without printing').click()
    review = page.get_by_role('dialog', name='Review printer upload')
    expect(review.get_by_text('Nozzle mismatch:', exact=False)).to_contain_text('0.6 mm')
    review.get_by_role('button', name='Cancel').click()

    page.route('**/api/printer/files?details=1', lambda route: route.fulfill(json=[{
        'path': '/data/retained.gx', 'name': 'retained.gx', 'nozzle_diameter': 0.4,
    }]))
    page.get_by_role('button', name='Printer', exact=True).click()
    printer_nav = page.get_by_role('navigation', name='Printer sections')
    if not printer_nav.is_visible():
        page.get_by_label('Printer status and navigation').click()
    printer_nav.get_by_role('button', name='Files', exact=True).click()
    page.get_by_role('button', name='Print retained.gx', exact=False).click()
    review = page.get_by_role('dialog', name='Review print job')
    expect(review.get_by_text('Nozzle mismatch:', exact=False)).to_contain_text('0.6 mm')
    review.get_by_role('button', name='Cancel').click()

    code = b';Layer height: 0.2\n; filament_type = PLA\nM104 S205\nM140 S55\nG1 X5\n'
    page.locator('#ad4-local-job').set_input_files({
        'name': 'part.gcode', 'mimeType': 'text/plain', 'buffer': code,
    })
    with page.expect_download() as downloaded:
        page.locator('#ad4-convert-job').click()
    assert downloaded.value.suggested_filename == 'part_PLA_0.20mm_60mms_2walls.gx'
    assert Path(downloaded.value.path()).read_bytes()[GCODE_OFFSET:] == code
    page.unroute('**/api/printer/status')
    page.unroute('**/api/printer/files?details=1')
    page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()
    page.locator('#ad4-v3-nav-slice').click()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    verify(parser.parse_args().output_dir.resolve())
