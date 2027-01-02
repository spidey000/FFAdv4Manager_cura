"""Verify browser → real native slice → GX → deposited layers, without a printer."""
import argparse
import hashlib
from io import BytesIO
import json
import math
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
from scripts.verify_cura_dependencies import verify_dependencies, verify_layer_navigation


def verify_saved_jobs_disclosure(page, output):
    from playwright.sync_api import expect

    library = page.locator('#ad4-saved-library')
    heading = library.locator('summary')
    search = library.get_by_role('searchbox', name='Find a job')
    page.get_by_role('button', name='App', exact=True).click()
    expect(heading).to_be_visible()
    expect(heading).to_contain_text('1')
    expect(search).to_be_hidden()
    library.screenshot(path=str(output / 'saved-jobs-collapsed.png'))

    heading.press('Enter')
    expect(search).to_be_visible()
    search.fill('no matching job')
    expect(library.get_by_text('No saved jobs match.')).to_be_visible()
    search.clear()
    expect(library.get_by_text('demo-cube-20mm.gcode')).to_be_visible()
    library.screenshot(path=str(output / 'saved-jobs-expanded.png'))
    heading.click()
    expect(search).to_be_hidden()

    page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()
    page.locator('#ad4-v3-nav-slice').click()
    page.get_by_role('button', name='Open saved jobs').click()
    expect(search).to_be_visible()
    expect(heading).to_be_focused()
    expect(library.locator('.ad4-saved-actions button')).to_have_count(3)
    expect(library.get_by_role('button', name='Restore')).to_be_enabled()
    expect(library.get_by_text('demo-cube-20mm.gcode')).to_be_visible()


def verify_print_costs(page, payload, output, configure=False):
    from playwright.sync_api import expect

    top = page.get_by_role('navigation', name='Main sections')
    info_button = page.get_by_role('button', name='Print info', exact=True)
    dialog = page.get_by_role('dialog', name='Print information from the current slice')
    estimate = dialog.get_by_role('region', name='Estimated print cost')

    if configure:
        info_button.click()
        expect(estimate).to_contain_text('Set spool price in App')
        expect(estimate).to_contain_text('Set electricity price in App')
        expect(estimate).to_contain_text('320 W PSU rating, not measured')
        dialog.get_by_role('button', name='Close').click()
        top.get_by_role('button', name='App').click()
        expect(page.locator('#ad4-gx-preview-source')).to_contain_text('current slice')
        section = page.locator('#ad4-print-costs')
        section.locator('summary').click()
        weight = section.get_by_role('spinbutton', name='Net spool weight (g)')
        save = section.get_by_role('button', name='Save print costs')
        weight.fill('0')
        save.click()
        assert not weight.evaluate('(el) => el.validity.valid')
        expect(section.get_by_role('status')).to_be_empty()
        weight.fill('750')
        section.get_by_role('spinbutton', name='Spool price').fill('32')
        section.get_by_role('spinbutton', name='Electricity price per kWh').fill('0.42')
        section.get_by_role('spinbutton', name='Power used for estimate (W)').fill('119')
        save.click()
        expect(section.get_by_role('status')).to_contain_text('Print costs saved')
        top.get_by_role('button', name='Preview').click()

    if page.locator('body').get_attribute('data-ad4-screen') != 'sliced':
        page.locator('#ad4-v3-nav-slice').click()
    info_button.click()
    expect(estimate).to_contain_text('119 W assumed print power')
    grams = payload['filament_mm'] * math.pi * 0.875**2 * 1.24 / 1000
    kwh = payload['time_seconds'] / 3600 * 0.119
    expect(estimate.locator('dt', has_text='Energy · estimated').locator('xpath=following-sibling::dd[1]')).to_have_text(
        f"{kwh:.3f}".rstrip('0').rstrip('.') + ' kWh')
    rows = [('Filament cost', grams / 750 * 32), ('Electricity cost', kwh * 0.42)]
    for label, amount in rows:
        number = f'{amount:.4f}'.rstrip('0') if 0 < amount < 0.01 else f'{amount:.2f}'
        expect(estimate.locator('dt', has_text=label).locator('xpath=following-sibling::dd[1]')).to_have_text(f'€{number}')
    if configure:
        dialog.screenshot(path=str(output / 'print-costs.png'))
    dialog.get_by_role('button', name='Close').click()


def verify_saved_model_recovery(page, payload, output):
    gcode = payload['gcode']
    from playwright.sync_api import expect

    prompt = page.get_by_role('dialog', name='Restore previous model?')
    saved_list = page.locator('#ad4-saved-list')
    expect(saved_list).to_contain_text('Model + G-code')

    def reload_with_prompt():
        page.reload(wait_until='domcontentloaded')
        expect(prompt).to_be_visible(timeout=15000)
        expect(prompt).to_contain_text('demo-cube-20mm.gcode')

    reload_with_prompt()
    viewer = page.locator('#viewer').bounding_box()
    notice = prompt.bounding_box()
    assert abs(notice['x'] - viewer['x'] - 9) < 3, (notice, viewer)
    assert abs(notice['y'] + notice['height'] - viewer['y'] - viewer['height'] + 9) < 3, (notice, viewer)
    prompt.screenshot(path=str(output / 'saved-model-prompt.png'))
    prompt.get_by_role('button', name='Discard', exact=True).click()
    verify_saved_jobs_disclosure(page, output)
    expect(prompt).to_be_hidden()
    assert page.evaluate('Object.keys(app.gui.model_viewer.models).length') == 0

    reload_with_prompt()
    started = time.monotonic()
    expect(prompt).to_be_hidden(timeout=12000)
    assert time.monotonic() - started >= 8, 'The restore prompt closed too early'
    assert page.evaluate('Object.keys(app.gui.model_viewer.models).length') == 0

    reload_with_prompt()
    prompt.get_by_role('button', name='Accept', exact=True).click()
    expect(prompt).to_be_hidden()
    page.wait_for_function('Object.keys(app.gui.model_viewer.models).length === 1')
    expect(page.locator('#ad4-v3-export')).to_be_enabled()
    assert page.evaluate('app.gui.slicer.exported_gcode') == gcode
    verify_print_costs(page, payload, output)

    # A legacy slice with no model must remain available without prompting.
    page.evaluate("""async gcode => {
        const storage = app.gui.last_slice;
        const [saved] = await storage.listSavedSlices();
        await storage.saveLastSlice({...saved, id: 'legacy', name: 'legacy.gcode'}, gcode);
        await storage.forgetLastSlice(saved.id);
    }""", gcode)
    page.reload(wait_until='domcontentloaded')
    expect(saved_list).to_contain_text('G-code only', timeout=15000)
    expect(prompt).to_be_hidden()


def verify(output, *, all_settings=False):
    from playwright.sync_api import expect, sync_playwright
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
                page = browser.new_page(viewport={'width': 1280, 'height': 900}, locale='en-US')
                # No printer operations are permitted by this test, even if the
                # machine running it has a saved or environmental printer host.
                page.route('**/api/printer/**', lambda route: route.fulfill(
                    status=503, content_type='application/json', body='{"error":"Hardware disabled during native verification"}'))
                page.route('**/api/printer/tools/gx-name', lambda route: route.continue_())
                page.route('**/api/printer/tools/convert?*', lambda route: route.continue_())
                page.goto(base, wait_until='networkidle')
                page.wait_for_function('globalThis.app?.gui?.file?.load_file && globalThis.app?.settings?.active_containers', timeout=30000)
                configure_gx_tags(page)
                expect(page.locator('#ad4-saved-count')).to_have_text('0', timeout=15000)
                expect(page.get_by_role('dialog', name='Restore previous model?')).to_be_hidden()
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
                page.locator('#ad4-v3-nav-slice').click()
                expect(page.get_by_role('button', name='Slice model', exact=True)).to_be_visible()
                page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()
                settings = page.evaluate('globalThis.app.settings.active_containers.export_settings()')
                assert settings['global']['infill_before_walls'] is False
                (output / 'browser-settings.json').write_text(json.dumps(settings))
                print('Browser settings per group:', {key: len(value) for key, value in settings.items()}, flush=True)
                with page.expect_response(lambda response: '/api/slice/result?job_id=' in response.url, timeout=300000) as pending:
                    with page.expect_response(lambda response: response.url.endswith('/api/slice/jobs')) as receipt:
                        page.get_by_role('button', name='Slice model', exact=True).click()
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
                # We navigated to App while slicing. The successful result must
                # open Layers on its own, without a second navigation click.
                page.wait_for_function('globalThis.AD4GCodePreview?.count > 1 && document.body.dataset.ad4Screen === "sliced"')
                expect(page.locator('#ad4-v3-nav-slice')).to_have_attribute('aria-pressed', 'true')
                expect(page.locator('#ad4-v3-export')).to_be_enabled()
                browser_layers = page.evaluate('globalThis.AD4GCodePreview.count')
                bounds = page.evaluate('globalThis.AD4GCodePreview.bounds')
                for axis in (0, 2):
                    assert abs((bounds['min'][axis] + bounds['max'][axis]) / 2) < 1, 'Native preview shifted off the centered bed'
                page.screenshot(path=str(output / 'native-slice.png'), full_page=True)
                verify_gx_downloads(page, gcode, settings, output)
                verify_print_costs(page, payload, output, configure=True)
                verify_saved_model_recovery(page, payload, output)
                verify_layer_navigation(browser, base, output)
                verify_dependencies(browser, base, output, all_settings=all_settings)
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
                      'automatic_layers': True, 'browser_preview_layers': browser_layers,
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
    expected = 'demo-cube-20mm_PLA_0.20mm_40mms_2walls.gx'
    expect(page.locator('#ad4-gx-preview')).to_have_text(expected)
    page.locator('#ad4-job-files').screenshot(path=str(output / 'gx-tags.png'))
    page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview', exact=True).click()
    page.locator('#ad4-v3-nav-slice').click()
    primary = page.get_by_role('button', name='download', exact=True)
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
    parser.add_argument('--all-settings', action='store_true',
                        help='Also exercise every editable Cura setting with the native engine.')
    args = parser.parse_args()
    verify(args.output_dir.resolve(), all_settings=args.all_settings)
