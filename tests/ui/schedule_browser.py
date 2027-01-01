"""Browser regression check for the print scheduler without a physical printer."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from server import ad4_bridge as bridge
from server import current_job
from server import print_scheduler as scheduler
from server.cura_bridge import MosaicHandler

ROOT = Path(__file__).resolve().parents[2]


def run():
    with tempfile.TemporaryDirectory() as directory:
        data_dir = Path(directory)
        os.environ['FFADV4MANAGER_CONFIG'] = str(data_dir / 'missing.ini')
        with patch.object(bridge, 'DATA_DIR', data_dir), \
                patch.object(bridge, 'FILE_METADATA_PATH', data_dir / 'uploaded-files.json'), \
                patch.object(bridge, 'SELECTED', {'host': None, 'profile': None}), \
                patch.object(bridge, 'HOST', '192.0.2.42'):
            scheduler.add_notification(
                bridge, kind='scheduled_failed', severity='error',
                title='Scheduled print failed', message='Printer offline at scheduled time.')

            def command(*args, **kwargs):
                if args == ('status', '--json'):
                    return json.dumps({
                        'machine_status': 'READY', 'status_available': True,
                        'ready_to_print': True, 'connection_status': 'online',
                        'nozzle_current': 25, 'nozzle_target': 0,
                        'bed_current': 25, 'bed_target': 0, 'current_file': ''})
                if args == ('files', '--json'):
                    return json.dumps(['0:/user/00_01_test.gx'])
                if args and args[0] == 'upload':
                    return 'Uploaded and listed: 0:/user/00_01_test.gx\n'
                if args and args[0] == 'print':
                    return 'ok\n'
                if args == ('camera', 'url'):
                    return 'invalid'
                raise AssertionError(args)

            def fake_read(_bridge, _argv, *args):
                if args == ('status', '--json'):
                    return {'machine_status': 'READY', 'status_available': True,
                            'ready_to_print': True, 'connection_status': 'online',
                            'current_file': '', 'progress_percent': 0}
                if args == ('position', '--json'):
                    return {}
                raise AssertionError(args)

            server = ThreadingHTTPServer(('127.0.0.1', 0), MosaicHandler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.object(bridge, 'command', side_effect=command), \
                        patch.object(current_job, '_read', side_effect=fake_read):
                    with sync_playwright() as p:
                        browser = p.chromium.launch(
                            headless=True,
                            executable_path=os.environ.get('CHROME_BIN') or shutil.which('google-chrome') or shutil.which('chromium') or None,
                            args=['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
                                  '--enable-unsafe-swiftshader'])
                        page = browser.new_page(viewport={'width': 1280, 'height': 900})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.on('dialog', lambda dialog: dialog.accept())
                        page.goto(f'http://127.0.0.1:{port}/', wait_until='domcontentloaded')
                        page.wait_for_function("document.body.dataset.ad4EditorState === 'ready'", timeout=30000)
                        page.wait_for_function('globalThis.AD4Schedule !== undefined')
                        page.wait_for_function(
                            "document.getElementById('ad4-v3-toast')?.hidden === false")
                        expect(page.locator('#ad4-v3-toast')).to_contain_text('Scheduled print failed')
                        expect(page.locator('#ad4-v3-toast')).to_contain_text('Printer offline at scheduled time.')
                        expect(page.locator('#ad4-v3-top button[data-route="app"] .ad4-notification-bubble')).to_have_text('1')
                        page.screenshot(path='/tmp/ad4-schedule-return.png')

                        page.locator('#ad4-v3-top button[data-route="app"]').click()
                        page.locator('#ad4-notifications > summary').click()
                        expect(page.locator('#ad4-notifications-list')).to_contain_text('Scheduled print failed')
                        expect(page.locator('#ad4-notifications-list')).to_contain_text('Printer offline at scheduled time.')
                        page.locator('#ad4-notifications-read').click()
                        page.wait_for_function('globalThis.AD4Schedule.unread === 0')
                        expect(page.locator('#ad4-v3-top button[data-route="app"] .ad4-notification-bubble')).to_have_count(0)
                        page.locator('#ad4-v3-toast button').click()
                        page.locator('#ad4-v3-top button[data-route="preview"]').click()
                        page.locator('#stl-file').set_input_files(
                            str(ROOT / 'overlays/mosaic/public/demo-cube-20mm.stl'))
                        page.wait_for_function(
                            'Object.keys(app.gui.model_viewer.models).length === 1', timeout=15000)

                        page.evaluate("""() => {
                          const wasPreview = globalThis.__AD4_STATIC_PREVIEW__;
                          globalThis.__AD4_STATIC_PREVIEW__ = true;
                          app.gui.slicer.load_demo_gcode(';TIME:61\\n;Filament used: 0.1m\\n;LAYER:0\\nG1 X1 Y2 E1\\n');
                          globalThis.__AD4_STATIC_PREVIEW__ = wasPreview;
                          document.getElementById('slice-export-container').dataset.active = 'true';
                        }""")
                        page.locator('#ad4-v3-nav-slice').click()
                        expect(page.locator('#ad4-v3-send')).to_be_visible()
                        page.locator('#ad4-v3-send-options').click()
                        expect(page.locator('#ad4-v3-send-schedule')).to_be_visible()
                        page.locator('#ad4-v3-send-schedule').click()
                        dialog = page.locator('dialog.ad4-schedule-dialog')
                        expect(dialog).to_be_visible()
                        date_field = dialog.get_by_label('Start date (DD/MM/YYYY)')
                        expect(date_field).to_have_value(re.compile(r'^\d{2}/\d{2}/\d{4}$'))
                        default_date = date_field.input_value()
                        expect(dialog.locator('#ad4-schedule-time')).not_to_have_value('')
                        submit = dialog.get_by_role('button', name='Send and schedule', exact=True)
                        date_field.fill('31/02/2099')
                        submit.click()
                        expect(dialog.get_by_role('status')).to_contain_text('Enter a valid date')
                        date_field.fill('01/01/2000')
                        submit.click()
                        expect(dialog.get_by_role('status')).to_contain_text('must be in the future')
                        date_field.fill(default_date.replace('/', ''))
                        submit.click()

                        page.wait_for_function('globalThis.AD4Schedule.isLocked() === true')
                        expect(page.locator('#ad4-v3-send')).to_be_disabled()
                        expect(page.locator('#ad4-v3-print')).to_be_disabled()
                        expect(page.locator('#ad4-v3-send .ad4-schedule-bubble')).to_have_count(1)
                        expect(page.locator('#ad4-v3-print .ad4-schedule-bubble')).to_have_count(1)
                        expect(page.locator('#ad4-v3-top button[data-route="printer"] .ad4-schedule-bubble')).to_have_count(1)
                        assert page.evaluate('globalThis.AD4Schedule.scheduled.name') == '00_01_test.gx'
                        page.screenshot(path='/tmp/ad4-schedule-actions-1280.png')

                        page.locator('#ad4-v3-top button[data-route="printer"]').click()
                        expect(page.locator('#ad4-printer-job-status')).to_have_text('Scheduled')
                        expect(page.locator('#ad4-printer-scheduled')).to_be_visible()
                        expect(page.locator('#ad4-schedule-job-name')).to_have_text('00_01_test.gx')
                        expect(page.locator('#ad4-schedule-job-time')).to_contain_text(f'Starts {default_date} ')
                        new_date = page.get_by_label('New date (DD/MM/YYYY)')
                        new_time = page.get_by_label('New time', exact=True)
                        expect(new_date).to_have_value(default_date)
                        page.screenshot(path='/tmp/ad4-schedule-scheduled-1280.png')
                        future = page.evaluate("""() => {
                          const due = new Date();
                          due.setDate(due.getDate() + 2);
                          due.setHours(16, 5, 0, 0);
                          const pad = n => String(n).padStart(2, '0');
                          return {date: `${pad(due.getDate())}/${pad(due.getMonth() + 1)}/${due.getFullYear()}`,
                                  iso: due.toISOString()};
                        }""")
                        new_date.fill(future['date'])
                        new_time.fill('16:05')
                        page.evaluate('globalThis.AD4Schedule.refresh()')
                        expect(new_date).to_have_value(future['date'])
                        page.locator('#ad4-schedule-reschedule').click()
                        page.wait_for_function(
                            'iso => Date.parse(globalThis.AD4Schedule.scheduled?.due_at) === Date.parse(iso)',
                            arg=future['iso'])
                        expect(page.locator('#ad4-schedule-job-time')).to_contain_text(
                            f"Starts {future['date']} 16:05")

                        page.locator('#ad4-v3-top button[data-route="app"]').click()
                        page.locator('#ad4-notifications > summary').click()
                        expect(page.locator('#ad4-notifications-list')).to_contain_text('Scheduled print failed')

                        page.locator('#ad4-v3-top button[data-route="printer"]').click()
                        page.locator('#ad4-schedule-cancel').click()
                        page.wait_for_function('globalThis.AD4Schedule.isLocked() === false')
                        expect(page.locator('#ad4-printer-scheduled')).to_be_hidden()
                        expect(page.locator('#ad4-v3-top button[data-route="printer"] .ad4-schedule-bubble')).to_have_count(0)
                        page.screenshot(path='/tmp/ad4-schedule-desktop.png')
                        assert not errors, errors

                        due = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace('+00:00', 'Z')
                        scheduler.create(bridge, remote_path='0:/user/mobile.gx', name='mobile.gx',
                                         due_at=due, selection={'host': None, 'profile': None})
                        mobile = browser.new_page(viewport={'width': 390, 'height': 844})
                        mobile_errors = []
                        mobile.on('pageerror', lambda error: mobile_errors.append(str(error)))
                        mobile.on('dialog', lambda dialog: dialog.accept())
                        mobile.goto(f'http://127.0.0.1:{port}/', wait_until='domcontentloaded')
                        mobile.wait_for_function("document.body.dataset.ad4EditorState === 'ready'", timeout=30000)
                        mobile.wait_for_function('globalThis.AD4Schedule?.isLocked?.() === true')
                        expect(mobile.locator('#ad4-v3-top button[data-route="printer"] .ad4-schedule-bubble')).to_have_count(1)
                        mobile.locator('#ad4-v3-top button[data-route="printer"]').click()
                        expect(mobile.locator('#ad4-printer-job-status')).to_have_text('Scheduled')
                        expect(mobile.locator('#ad4-printer-scheduled')).to_be_visible()
                        mobile.screenshot(path='/tmp/ad4-schedule-mobile.png')
                        assert mobile.locator('#ad4-v3-printer-page').evaluate(
                            '(el) => el.scrollWidth <= el.clientWidth + 1'), 'Scheduled printer overview overflows'
                        mobile.locator('#ad4-v3-top button[data-route="preview"]').click()
                        mobile.locator('#stl-file').set_input_files(
                            str(ROOT / 'overlays/mosaic/public/demo-cube-20mm.stl'))
                        mobile.wait_for_function(
                            'Object.keys(app.gui.model_viewer.models).length === 1', timeout=15000)
                        mobile.evaluate("""() => {
                          const wasPreview = globalThis.__AD4_STATIC_PREVIEW__;
                          globalThis.__AD4_STATIC_PREVIEW__ = true;
                          app.gui.slicer.load_demo_gcode(';TIME:61\\n;Filament used: 0.1m\\n;LAYER:0\\nG1 X1 Y2 E1\\n');
                          globalThis.__AD4_STATIC_PREVIEW__ = wasPreview;
                          document.getElementById('slice-export-container').dataset.active = 'true';
                        }""")
                        mobile.locator('#ad4-v3-nav-slice').click()
                        expect(mobile.locator('#ad4-v3-send')).to_be_disabled()
                        expect(mobile.locator('#ad4-v3-print')).to_be_disabled()
                        expect(mobile.locator('#ad4-v3-send .ad4-schedule-bubble')).to_have_count(1)
                        for action, label in [('export', 'download'), ('send', 'send'), ('print', 'send&print')]:
                            expect(mobile.locator(f'#ad4-v3-{action}')).to_have_text(label)
                        for action, icon in [('send', 'upload'), ('print', 'send')]:
                            button = mobile.locator(f'#ad4-v3-{action}')
                            expect(button.locator(f':scope > [data-ad4-icon="{icon}"] svg')).to_be_visible()
                            badge = button.locator('.ad4-schedule-bubble [data-ad4-icon="clock"] svg')
                            expect(badge).to_be_visible()
                            expect(badge).to_have_css('stroke', 'rgb(245, 165, 36)')
                        layers = mobile.locator('#ad4-v3-nav-slice')
                        layers.press('Shift+Tab')
                        mobile.keyboard.press('Tab')
                        expect(layers).to_be_focused()
                        expect(layers).to_have_css('outline-style', 'none')
                        expect(layers.get_by_text('Layers', exact=True)).to_have_css(
                            'text-decoration-line', 'underline')
                        assert mobile.locator('#ad4-v3-action-row').evaluate(
                            '(el) => el.scrollWidth <= el.clientWidth + 1'), 'Scheduled send actions overflow on mobile'
                        bounds = mobile.evaluate("""() => [...document.querySelectorAll(
                          '#ad4-v3-action-row > button:not([hidden]), #ad4-v3-action-row > div:not([hidden])')]
                          .filter(el => el.offsetParent !== null)
                          .map(el => { const r = el.getBoundingClientRect();
                            return {text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 30),
                                    left: r.left, right: r.right, width: r.width}; })""")
                        assert all(item['left'] >= 0 and item['right'] <= 390 for item in bounds), bounds
                        mobile.evaluate("document.getElementById('ad4-slice-progress-hud').hidden = true")
                        mobile.screenshot(path='/tmp/ad4-schedule-actions-390.png')
                        mobile.locator('#ad4-v3-top button[data-route="printer"]').click()
                        mobile.locator('#ad4-schedule-cancel').click()
                        mobile.wait_for_function('globalThis.AD4Schedule.isLocked() === false')
                        assert not mobile_errors, mobile_errors
                        mobile.close()
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)
    print('Print scheduler UI: notifications, split send-and-schedule, locks, overview management passed')


if __name__ == '__main__':
    run()
