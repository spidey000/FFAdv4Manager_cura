"""Chromium regression check for the real App panel and Cura settings bundle."""
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.environ.get('AD4_TEST_DIST') or Path(__file__).resolve().parents[2] / 'frontend/dist')
AT = '2026-01-01T10:00:00+00:00'
SUMMARY = {'window_hours': 24, 'events_total': 3, 'levels': {'error': 1, 'info': 2},
           'slices': {'completed': 0, 'failed': 1}, 'uploads': {'confirmed': 0},
           'printer_command_failures': 0, 'http_latency_ms': {'p95': 45},
           'uptime_seconds': 3600, 'server': {'memory_rss_bytes': 12000000, 'disk_free_bytes': 1000000000},
           'observed_at': AT, 'hourly': [{'hour': AT, 'count': 3}], 'log_bytes': 2048}
SCHEDULED = 'printer.schedule.started'
MANUAL = 'printer.print.start_acknowledged'
EVENTS = [{'event': 'slice.failed', 'category': 'slicing', 'level': 'error', 'trace_id': 'example-trace-id',
           'timestamp': AT, 'error': 'Engine rejected the model'},
          {'event': SCHEDULED, 'category': 'printing', 'level': 'info', 'timestamp': AT},
          {'event': MANUAL, 'category': 'printing', 'level': 'info', 'timestamp': AT}]
ON, OFF = 'rgb(10, 250, 117)', 'rgb(116, 70, 75)'


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/api/observability/events':
            status = self.server.activity_status
            if status == 302:
                self.send_response(302)
                self.send_header('Location', f'http://localhost:{self.server.server_port}/access-login')
                self.end_headers()
                return
            if status == 401 and self.headers.get('X-Requested-With') != 'XMLHttpRequest':
                self.send_error(400, 'Missing AJAX identification')
                return
            if status != 200:
                self.send_error(status)
                return
            params = parse_qs(urlsplit(self.path).query)
            types, categories = params.get('event_type'), params.get('category')
            available = [row for row in EVENTS if not categories or row['category'] in categories]
            rows = [row for row in available if not types or row['event'] in types]
            value = {'events': rows, 'total': len(rows), 'offset': 0, 'limit': 100,
                     'event_types': sorted(row['event'] for row in available)}
        elif path == '/api/observability/summary':
            value = SUMMARY
        elif path.startswith('/api/'):
            self.send_error(503)
            return
        else:
            return super().do_GET()
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def verify_boot(page, origin, width):
    pending = []
    page.route('**/resources/cura_data.tar.gz', lambda route: pending.append(route))
    page.goto(origin, wait_until='domcontentloaded')
    pill = page.locator('#ad4-editor-startup')
    expect(page).to_have_title('AD4 Studio')
    expect(pill).to_be_visible()
    expect(page.locator('#ad4-empty-hint')).to_be_hidden()
    expect(page.locator('#loading')).to_have_count(0)
    expect(page.get_by_role('button', name='Open model')).to_be_disabled()
    nav = page.get_by_role('navigation', name='Main sections')
    nav.get_by_role('button', name='App').click()
    expect(page.get_by_role('heading', name='App settings')).to_be_visible()
    nav.get_by_role('button', name='Preview').click()
    page.screenshot(path=f'/tmp/ad4-pages-startup-{width}.png')
    pending[0].continue_()
    page.unroute('**/resources/cura_data.tar.gz')
    expect(page.locator('body')).to_have_attribute('data-ad4-editor-state', 'ready', timeout=30000)
    expect(pill).to_be_hidden()
    expect(page.get_by_role('button', name='Open model')).to_be_enabled()
    page.route('**/resources/cura_data.tar.gz', lambda route: route.fulfill(status=503), times=1)
    page.reload(wait_until='domcontentloaded')
    expect(page.get_by_role('alert').filter(has_text='Model editor could not start')).to_be_visible()
    expect(pill).to_be_hidden()
    page.get_by_role('button', name='Reload editor').click()
    expect(page.locator('body')).to_have_attribute('data-ad4-editor-state', 'ready', timeout=30000)
    expect(page.get_by_role('button', name='Open model')).to_be_enabled()


def chevron(element):
    return element.evaluate("""el => {
        const css = getComputedStyle(el, '::after');
        return [css.content, css.width, css.borderBottomWidth, css.transform];
    }""")


def verify_activity(page, server, origin, width):
    page.get_by_role('button', name='App', exact=True).click()
    panel = page.locator('#ad4-observability')
    heading, refresh = panel.locator(':scope > summary'), panel.get_by_role('button', name='Refresh')
    status = panel.get_by_role('status')
    sign_in = panel.get_by_role('button', name='Reload to sign in')
    expect(refresh).to_be_hidden()
    page.screenshot(path=f'/tmp/ad4-pages-activity-closed-{width}.png')
    closed_arrow = chevron(heading)
    heading.press('Enter')
    opened_arrow = chevron(heading)
    expect(status).to_contain_text('Cloudflare Access sign-in required')
    expect(sign_in).to_be_visible()
    assert page.url == origin + '/'
    page.screenshot(path=f'/tmp/ad4-pages-activity-auth-{width}.png')

    for code, message, can_sign_in in ((302, 'Cloudflare Access sign-in required', True),
                                       (403, 'Access denied (HTTP 403)', True),
                                       (502, 'Server activity failed (HTTP 502)', False)):
        server.activity_status = code
        with page.expect_response(lambda response: '/api/observability/events?' in response.url and response.status == code):
            refresh.click()
        expect(status).to_contain_text(message)
        if can_sign_in:
            expect(sign_in).to_be_visible()
        else:
            expect(sign_in).to_be_hidden()
    pattern = '**/api/observability/events?*'
    page.route(pattern, lambda route: route.abort('failed'))
    refresh.click()
    expect(status).to_contain_text('Could not reach AD4 Studio')
    expect(sign_in).to_be_hidden()
    page.unroute(pattern)

    server.activity_status = 401
    refresh.click()
    expect(sign_in).to_be_visible()
    server.activity_status = 200
    with page.expect_navigation(wait_until='domcontentloaded'):
        sign_in.click()
    page.get_by_role('button', name='App', exact=True).click()
    heading.click()
    expect(panel.get_by_role('heading', name='Server overview')).to_be_visible()
    log = panel.get_by_role('region', name='Event log')
    row = log.locator('summary', has_text='slice.failed')
    expect(row).to_contain_text('Trace example-trac')
    row.press('Enter')
    expect(log.get_by_text('Engine rejected the model', exact=False)).to_be_visible()
    picker = log.get_by_role('combobox', name='Events')
    labels = log.locator('.ad4-obs-event-label strong')
    category = log.get_by_role('combobox', name='Category')
    category.select_option('printing')
    expect(labels).to_have_text([SCHEDULED, MANUAL])
    expect(picker.locator('option[value="slice.failed"]')).to_have_count(0)
    picker.select_option(SCHEDULED)
    expect(labels).to_have_text([SCHEDULED])
    picker.select_option(MANUAL)
    expect(labels).to_have_text([SCHEDULED, MANUAL])
    scheduled_tag = log.get_by_role('button', name='Remove ' + SCHEDULED)
    manual_tag = log.get_by_role('button', name='Remove ' + MANUAL)
    expect(scheduled_tag).to_contain_text('×')
    expect(manual_tag).to_contain_text('×')
    assert panel.evaluate('(el) => el.scrollWidth <= el.clientWidth + 1'), 'Activity panel overflows'
    log.scroll_into_view_if_needed()
    page.screenshot(path=f'/tmp/ad4-pages-activity-events-{width}.png')
    scheduled_tag.press('Enter')
    expect(manual_tag).to_be_focused()
    expect(labels).to_have_text([MANUAL])
    manual_tag.click()
    expect(picker).to_be_focused()
    expect(labels).to_have_text([SCHEDULED, MANUAL])
    category.select_option('')
    expect(labels).to_have_text(['slice.failed', SCHEDULED, MANUAL])
    heading.click()
    expect(refresh).to_be_hidden()
    assert opened_arrow != closed_arrow
    return closed_arrow, opened_arrow


def verify_cura_settings(page, arrows):
    nav = page.get_by_role('navigation', name='Main sections')
    complexity = page.get_by_role('navigation', name='Slicing complexity')
    basic = complexity.get_by_role('button', name='Basic')
    advanced_row = page.locator('.setting[data-setting_id="xy_offset"]')
    nav.get_by_role('button', name='Print', exact=True).click()
    expect(basic).to_have_attribute('aria-pressed', 'true')
    presets = page.get_by_role('button', name='Profiles & filters', exact=True)
    summary = page.locator('#ad4-preset-summary')
    expect(summary).to_be_visible()
    parts = summary.inner_text().split(' ; ')
    assert [part.split(' ', 1)[0] for part in parts] == ['Layer', 'Walls', 'Infill', 'Speed', 'Nozzle', 'Bed', 'Supports']
    toggle, text = presets.bounding_box(), summary.bounding_box()
    assert toggle['y'] + toggle['height'] <= text['y'] + 1
    assert chevron(presets) == arrows[0]
    presets.press('Enter')
    expect(page.get_by_role('combobox', name='process profile')).to_be_visible()
    assert chevron(presets) == arrows[1]
    presets.press('Enter')
    expect(page.get_by_role('combobox', name='process profile')).to_be_hidden()
    expect(advanced_row).to_have_attribute('hidden', '')
    page.get_by_role('textbox', name='Search Cura settings at this level').fill('xy_offset')
    expect(advanced_row).to_have_attribute('hidden', '')
    complexity.get_by_role('button', name='Advanced').click()
    expect(advanced_row).not_to_have_attribute('hidden', '')
    page.get_by_role('button', name='Clear settings search').click()
    nav.get_by_role('button', name='Filament', exact=True).click()
    expect(basic).to_have_attribute('aria-pressed', 'true')
    complexity.get_by_role('button', name='Expert', exact=True).click()
    nav.get_by_role('button', name='Print', exact=True).click()
    expect(basic).to_have_attribute('aria-pressed', 'true')
    page.get_by_role('button', name='Support', exact=True).click()
    support = page.locator('#sections > .section:not([hidden]) .section-title-container').first
    support.click()
    switch = page.locator('.setting[data-setting_id="support_enable"] > .setting-bar').get_by_role('switch')
    switch.check()
    expect(switch).to_have_css('background-color', ON)
    expect(summary).to_contain_text(' ; Supports On')
    switch.uncheck()
    expect(switch).to_have_css('background-color', OFF)
    expect(summary).to_contain_text(' ; Supports Off')
    page.screenshot(path=f"/tmp/ad4-profile-summary-{page.viewport_size['width']}.png")


def verify_viewer_popups(page, width):
    page.get_by_role('navigation', name='Main sections').get_by_role('button', name='Preview').click()
    viewer = page.locator('#viewer')
    tools = viewer.get_by_role('navigation', name='Model transforms')
    move = tools.get_by_role('button', name='Move selected model', exact=True)
    move.click()
    notice = viewer.get_by_role('status').filter(has_text='Select a model on the plate')
    expect(notice).to_be_visible()
    surface, message = viewer.bounding_box(), notice.bounding_box()
    assert abs(message['x'] - surface['x'] - 9) < 3, (message, surface)
    assert abs(message['y'] + message['height'] - surface['y'] - surface['height'] + 9) < 3, (message, surface)
    notice.get_by_role('button', name='Dismiss notification').click()
    model = Path(__file__).resolve().parents[2] / 'overlays/mosaic/public/demo-cube-20mm.stl'
    page.locator('#stl-file').set_input_files(str(model))
    page.wait_for_function('Object.keys(app.gui.model_viewer.models).length === 1')
    page.evaluate('app.gui.model_viewer.ad4_select_model(Object.keys(app.gui.model_viewer.models)[0])')
    last_icon = tools.get_by_role('button', name='Clone selected model and auto arrange when possible')
    editor = viewer.locator('#ad4-viewer-editor-box')
    for name in ('Move', 'Rotate', 'Scale'):
        tool = tools.get_by_role('button', name=f'{name} selected model', exact=True)
        tool.click()
        expect(tool).to_have_attribute('aria-pressed', 'true')
        expect(editor.get_by_role('spinbutton', name='X transform value')).to_be_visible()
        popup, icon = editor.bounding_box(), last_icon.bounding_box()
        assert abs(popup['x'] - icon['x']) < 2, (popup, icon)
        assert 0 <= popup['y'] - icon['y'] - icon['height'] <= 6, (popup, icon)
        assert popup['y'] + popup['height'] <= surface['y'] + surface['height'] + 1, (popup, surface)
    units = editor.get_by_role('switch', name='Scale in percent')
    x = editor.get_by_role('spinbutton', name='X transform value')
    y = editor.get_by_role('spinbutton', name='Y transform value')
    expect(x).to_have_value('20')
    units.check()
    expect(x).to_have_value('100')
    x.fill('137.5')
    x.press('Enter')
    expect(x).to_have_value('137.5')
    expect(y).to_have_value('137.5')
    viewer.screenshot(path=f'/tmp/ad4-viewer-popups-{width}.png')
    units.uncheck()
    expect(x).to_have_value('27.5')
    expect(y).to_have_value('27.5')
    units.check()
    expect(x).to_have_value('137.5')
    editor.get_by_role('button', name='Reset size · 100%').click()
    expect(x).to_have_value('100')
    units.uncheck()
    expect(x).to_have_value('20')
    tool.click()
    expect(editor).to_be_hidden()


def run():
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(DIST))) as server:
        origin = f'http://127.0.0.1:{server.server_port}'
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=os.environ.get('CHROME_BIN') or shutil.which('google-chrome') or shutil.which('chromium'),
                    args=['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
                for width in (390, 1280):
                    server.activity_status = 401
                    page = browser.new_page(viewport={'width': width, 'height': 850}, reduced_motion='reduce')
                    verify_boot(page, origin, width)
                    arrows = verify_activity(page, server, origin, width)
                    verify_cura_settings(page, arrows)
                    if width == 390:
                        page.set_viewport_size({'width': width, 'height': 640})
                    verify_viewer_popups(page, width)
                    page.close()
                browser.close()
        finally:
            server.shutdown()
            worker.join()
    print('Startup, Server activity, Access, Cura settings, summary and viewer popup placement passed at 390 and 1280 px')


if __name__ == '__main__':
    run()
