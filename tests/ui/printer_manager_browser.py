"""Exercise the actual manager controllers with a simulated API, never hardware."""
import ast
import functools
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def run():
    tree = ast.parse((ROOT / 'scripts/prepare_mosaic.py').read_text())
    markup = next(ast.literal_eval(node.value) for node in ast.walk(tree)
                  if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'dialog' for t in node.targets))
    markup = markup[:markup.index('<script')]
    calls = []
    session = {'profile': 'AD4', 'host': None, 'notifying': False}
    discovered = []
    state = {'machine_status': 'READY', 'bed_current': 25}
    record = {'running': False, 'encoding': False}
    file_text = ';LAYER:0\nG1 X1 Y2 E1\n'
    files = [{'path': '/data/test.gx', 'name': 'test.gx', 'estimated_seconds': 120, 'viewable': True, 'source_downloaded': False}]
    def api(route):
        req = route.request
        path = req.url.split('/api/printer', 1)[1]
        calls.append((req.method, path, req.post_data))
        if path == '/files/open' and req.method == 'POST':
            if json.loads(req.post_data) != {'file': '/data/test.gx'}:
                return route.fulfill(status=422, content_type='application/json', body='{"error":"Unexpected file"}')
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({
                'file': '/data/test.gx', 'text': file_text,
                'source': {'kind': 'printer_download', 'remote_verified': True}}))
        if path == '/files/delete' and req.method == 'POST':
            body = json.loads(req.post_data)
            files[:] = [item for item in files if item['path'] != body.get('file')]
            return route.fulfill(status=200, content_type='application/json',
                                 body=json.dumps({'deleted': body.get('file')}))
        if path == '/status': data = state
        elif path.startswith('/files?'): data = files
        elif path == '/files': data = [item['path'] for item in files]
        elif path == '/timelapse': data = record
        elif path == '/timelapses': data = []
        elif path == '/profiles': data = ['AD4']
        elif path == '/session': data = session
        elif path == '/discover' and req.method == 'POST': data = discovered
        elif path == '/selection' and req.method == 'POST':
            session.update(host=req.post_data_json['host'], profile=None)
            data = session
        elif path.startswith('/tools/profile?'): data = {'host': '192.168.1.42', 'port': 8899, 'timeout': 12, 'camera_port': 8080}
        elif path == '/tools/config': data = {'values': {'host': '192.168.1.88', 'timeout': '9'}, 'path': '/tmp/defaults.ini'}
        elif path == '/tools/telemetry': data = {'monitoring': False, 'records': [], 'waiting': False, 'wait_result': None}
        elif path.startswith('/tools/inspect'): data = {'format': 'gcode', 'sha256': 'test-sha', 'size_bytes': 28}
        elif path.startswith('/upload?'): data = {'remote_name': 'test.gx', 'started': False}
        else: data = {'detail': 'ok'}
        route.fulfill(status=200, content_type='application/json', body=json.dumps(data))
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for path in (ROOT / 'overlays/mosaic/public').glob('*'):
            if path.suffix in ('.js', '.css'):
                shutil.copy2(path, root / path.name)
        (root / 'index.html').write_text('<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<link rel="stylesheet" href="ad4.css"><link rel="stylesheet" href="ad4-studio.css"><link rel="stylesheet" href="ad4-v3.css"><link rel="stylesheet" href="ad4-manager-tools.css">'
            '<button id="ad4-open-manager">Printer</button>' + markup +
            '<script type="module" src="ad4-manager.js"></script><script type="module" src="ad4-manager-tools.js"></script>')
        server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(SimpleHTTPRequestHandler, directory=directory))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, executable_path=os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium") or None, args=['--no-sandbox'])
                for width in (320, 390, 1280):
                    session.update(profile='AD4', host=None)
                    discovered.clear()
                    files[:] = [{'path': '/data/test.gx', 'name': 'test.gx', 'estimated_seconds': 120, 'viewable': True, 'source_downloaded': False}]
                    page = browser.new_page(viewport={'width': width, 'height': 900})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.on('dialog', lambda dialog: dialog.accept())
                    page.route('**/api/printer/**', api)
                    page.goto('http://127.0.0.1:' + str(server.server_port))
                    page.wait_for_function('globalThis.AD4Tools !== undefined')
                    page.locator('#ad4-open-manager').click()
                    page.wait_for_function('document.getElementById("ad4-machine").textContent === "READY"')
                    assert page.locator('#ad4-manager-status').is_hidden(), 'Routine loading banner must not persist'
                    assert page.locator('#ad4-timelapse-stop').is_disabled()
                    discover = page.locator('#ad4-discover')
                    results = page.locator('#ad4-discovered-printers')
                    discover.click()
                    results.get_by_text('No Adventurer 4 found.', exact=False).wait_for()
                    page.wait_for_function('!globalThis.AD4Printer.busy')
                    assert session['host'] is None

                    discovered.extend([{'name': 'Workshop', 'ip': '192.168.1.42', 'port': 8899},
                                       {'name': 'Office', 'ip': '192.168.1.43', 'port': 8899}])
                    discover.click()
                    choice = results.get_by_role('button', name='Workshop · 192.168.1.42')
                    choice.wait_for()
                    assert session['host'] is None
                    choice.click()
                    results.get_by_text('Workshop · 192.168.1.42 saved as the default printer.').wait_for()
                    assert session['host'] == '192.168.1.42'
                    page.wait_for_function('!globalThis.AD4Printer.busy')

                    discovered[:] = [{'name': 'Workshop', 'ip': '192.168.1.61', 'port': 8899}]
                    discover.click()
                    results.get_by_text('Workshop · 192.168.1.61 saved as the default printer.').wait_for()
                    assert session['host'] == '192.168.1.61'
                    page.wait_for_function('!globalThis.AD4Printer.busy')
                    page.get_by_text('Printer connections and diagnostics', exact=True).click()
                    page.locator('#ad4-profile-detail').click()
                    page.wait_for_function('document.getElementById("ad4-conn-timeout").value === "12"')
                    page.locator('#ad4-profile-update').click()
                    page.wait_for_function('document.getElementById("ad4-manager-status").textContent.includes("completed")')
                    page.locator('#ad4-config-show').click()
                    page.wait_for_function('document.getElementById("ad4-conn-timeout").value === "9"')
                    page.evaluate('document.addEventListener("ad4:stored-file-preview", e => window.testStoredFile=e.detail)')
                    page.locator('#ad4-file-list strong').click()
                    assert not any('/tools/preview?' in path for _,path,_ in calls), 'Filename must not fetch a thumbnail'
                    page.locator('#ad4-file-list button', has_text='View').click()
                    page.wait_for_function('window.testStoredFile?.text?.includes("G1 X1")')
                    assert page.evaluate('window.testStoredFile.file.source_downloaded') is True
                    assert any(method == 'POST' and path == '/files/open' for method, path, _ in calls)
                    assert 'Loading printer status' not in page.locator('#ad4-manager-status').inner_text()
                    for fan_id in ('#ad4-fan_on', '#ad4-fan_off', '#ad4-chamber_fan_on', '#ad4-chamber_fan_off', '#ad4-light_on', '#ad4-light_off'):
                        assert page.locator(fan_id).is_visible(), fan_id
                    page.get_by_role('button', name='Delete test.gx from printer memory').click()
                    page.wait_for_function('document.getElementById("ad4-file-list").textContent.includes("No files stored on the printer")')
                    assert any(method == 'POST' and path == '/files/delete' for method, path, _ in calls)
                    page.locator('#ad4-local-job').set_input_files({'name': 'part.gcode', 'mimeType': 'text/plain', 'buffer': b'M104 S205\nM140 S55\nG1 X1\n'})
                    page.locator('#ad4-inspect-job').click()
                    page.wait_for_function('document.getElementById("ad4-inspect-result").textContent.includes("test-sha")')
                    page.locator('#ad4-upload-job').click()
                    # Preflight checks live printer status again before resolving. A prior
                    # operation can already say "completed"; wait for the actual upload.
                    with page.expect_request(lambda request: request.method == 'POST' and '/api/printer/upload?' in request.url):
                        page.get_by_role('button', name='Send only', exact=True).click()
                    page.wait_for_function('document.getElementById("ad4-manager-status").textContent.includes("completed")')
                    assert any(method == 'POST' and path.startswith('/upload?') for method, path, body in calls)
                    assert not errors, errors
                    assert page.locator('#ad4-manager').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'), 'Horizontal overflow in printer manager'
                    page.screenshot(path=f'/tmp/ad4-manager-tools-{width}.png')
                    page.close()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
    print('Actual printer manager: discovery, profile editing, file open/delete, fans, inspection and upload passed at 320, 390 and 1280 px')


if __name__ == '__main__':
    run()

