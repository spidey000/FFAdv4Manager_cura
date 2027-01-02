"""Actual bundled Three.js current-job renderer + camera with a simulated printer."""
import functools
import io
import json
import os
import re
import shutil
from pathlib import Path
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from server.job_tracking import parse_toolpath

ROOT = Path(__file__).resolve().parents[2]
CODE = b'G90\nM83\nG1 Z.3\nG1 X20 E1\nG1 Y20 E1\nG1 X0 E1\nG1 Y0 E1\nG1 Z.5\nG1 X20 E1\nG1 Y20 E1\nG1 X0 E1\nG1 Y0 E1\nG1 Z.8\nG1 X20 E1\nG1 Y20 E1\n'


def run():
    source = {'kind': 'server_upload', 'sha256': 'a' * 64, 'remote_verified': False, 'name': 'part.gcode'}
    state = {'status': {'machine_status': 'BUILDING_FROM_SD', 'current_file': '/data/part.gx', 'progress_percent': 42,
                        'has_print_source': True, 'elapsed_seconds': 6600, 'remaining_seconds_estimate': 6000},
             'position': {'X': 10, 'Y': 0, 'Z': .5}, 'active': True, 'source': source, 'job_token': 'fixture',
             'layer_current': 2, 'layer_total': 3, 'layer_estimated': True, 'geometry_available': True, 'download_supported': True}
    geometry = {**parse_toolpath(CODE, 'part.gcode'), 'job_token': 'fixture', 'source': source}
    live_renderer_source = (ROOT / 'overlays/mosaic/src/gui/ad4-live-renderer.mjs').read_text()
    assert 'new THREE.ConeGeometry(4,12,18)' in live_renderer_source
    assert 'color:0xff3344,depthTest:false' in live_renderer_source
    assert 'buildSegmentData' in live_renderer_source and 'makeToolpath' in live_renderer_source
    picture = io.BytesIO()
    Image.new('RGB', (320, 240), (33, 63, 51)).save(picture, 'JPEG')
    requests = []
    def printer(route):
        path = route.request.url.split('/api/printer', 1)[1]
        requests.append(path)
        if path in ('/camera/live', '/camera'):
            return route.fulfill(status=200, content_type='image/jpeg', headers={'Cache-Control': 'no-store'}, body=picture.getvalue())
        if path == '/files/open' and route.request.method == 'POST':
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({
                'file': '/data/part.gx', 'text': CODE.decode(),
                'source': {'kind': 'printer_download', 'sha256': 'b' * 64,
                           'remote_verified': True, 'name': 'part.gx'}}))
        if path == '/current-job/fetch' and route.request.method == 'POST':
            state.update({'source': source, 'job_token': 'fixture',
                          'geometry_available': True, 'layer_total': 3,
                          'layer_current': 2, 'layer_estimated': True})
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({'source': source}))
        if path.startswith('/current-job/toolpath'): data = geometry
        elif path == '/current-job': data = state
        elif path == '/status':
            data = dict(state['status'])
            if '/current-job' not in requests:
                data.pop('remaining_seconds_estimate', None)
        elif path.startswith('/files?'): data = [{'path':'/data/part.gx','name':'part.gx','viewable':True,'source_downloaded':False,
                                                    'uploaded_at':'2026-12-13T10:00:00+00:00','estimated_seconds':500}]
        elif path == '/files': data = ['/data/part.gx']
        elif path == '/profiles': data = []
        elif path == '/discover' and route.request.method == 'POST': data = []
        elif path == '/session': data = {'profile': None, 'notifying': False}
        elif path == '/timelapse': data = {'running': False, 'encoding': False}
        elif path == '/tools/telemetry': data = {'monitoring': False, 'records': [], 'waiting': False, 'wait_result': None}
        else: data = []
        route.fulfill(status=200, content_type='application/json', body=json.dumps(data))
    dist = os.environ.get('AD4_TEST_DIST') or ROOT / 'frontend/dist'
    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(SimpleHTTPRequestHandler, directory=str(dist)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path=os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium") or None, args=['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            for width in (320, 390, 1280):
                request_start = len(requests)
                page = browser.new_page(viewport={'width': width, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.route('**/api/printer/**', printer)
                page.route('**/api/slice/engine', lambda route: route.fulfill(status=503, content_type='application/json', body='{"available":false}'))
                page.goto('http://127.0.0.1:' + str(server.server_port), wait_until='domcontentloaded')
                page.wait_for_function('globalThis.AD4LiveRenderer && document.body.dataset.ad4EditorState==="ready" && document.querySelector("#ad4-v3-top [data-route=printer]")', timeout=45000)
                original = page.evaluate('globalThis.app.gui.slicer.exported_gcode')
                if width == 320:
                    # Cold start: the user has not opened Printer or enabled a camera.
                    strip = page.locator('#ad4-strip-times')
                    expect(strip).to_have_text('1h50m rem ≈1h40m', timeout=15000)
                    assert '/current-job' in requests
                    assert not any(path.startswith(('/camera', '/current-job/')) for path in requests)
                    page.screenshot(path='/tmp/ad4-cold-print-banner.png')
                page.locator('#ad4-v3-top [data-route="printer"]').click()
                assert page.locator("#ad4-printer-shell").get_attribute("open") is None
                page.wait_for_function('document.querySelector("#ad4-printer-progress-text").textContent === "42%"',timeout=15000)
                assert page.locator("#ad4-printer-job-name").inner_text()=="/data/part.gx"
                expect(page.locator('#ad4-printer-elapsed')).to_have_text('1h 50m')
                expect(page.locator('#ad4-printer-elapsed-label')).to_have_text('Elapsed')
                expect(page.locator('#ad4-printer-remaining')).to_have_text('≈ 1h 40m')
                expect(page.locator('#ad4-strip-times')).to_have_text('1h50m rem ≈1h40m')
                assert page.locator("#ad4-printer-progress-track").get_attribute("aria-valuenow")=="42"
                assert page.locator("#ad4-live-camera-toggle").locator("xpath=ancestor::*[contains(@class,'ad4-live-visual-head')]").count()==1
                assert page.locator("#ad4-live-toolpath-toggle").locator("xpath=ancestor::*[contains(@class,'ad4-live-visual-head')]").count()==1
                assert page.locator('#ad4-live-consult, #ad4-live-stop').count()==0
                controls = page.locator('[data-printer-feature="controls"]')
                groups = controls.locator('.ad4-printer-fan-group')
                expect(groups).to_have_count(3)
                for index in range(3):
                    pair = groups.nth(index).locator('button')
                    expect(pair).to_have_text(['On', 'Off'])
                    left, right = [pair.nth(i).bounding_box() for i in range(2)]
                    assert left['height'] >= 44 and abs(left['x'] + left['width'] - right['x']) < 1
                    if index:
                        assert left['y'] >= previous['y'] + previous['height']
                    previous = left
                controls.screenshot(path=f'/tmp/ad4-controls-{width}.png')
                if width == 390:
                    for action in ('pause', 'cancel'):
                        button = page.locator('#ad4-' + action)
                        prompts = []
                        def respond(dialog):
                            prompts.append((dialog.type, dialog.message))
                            if len(prompts) == 1:
                                dialog.dismiss()
                            else:
                                dialog.accept()
                        page.on('dialog', respond)
                        before = requests.count('/actions')
                        button.click()
                        assert len(prompts) == 1 and prompts[0][0] == 'confirm'
                        assert action in prompts[0][1].lower()
                        assert requests.count('/actions') == before
                        with page.expect_response('**/api/printer/actions', timeout=5000) as response:
                            button.click()
                        assert prompts == [prompts[0]] * 2
                        assert response.value.request.post_data_json == {'action': action}
                        assert requests.count('/actions') == before + 1
                        page.remove_listener('dialog', respond)
                page.on('dialog', lambda dialog: dialog.accept())
                page.wait_for_function('document.querySelector("#ad4-live-canvas canvas") !== null && document.querySelector("#ad4-live-camera").naturalWidth > 0',timeout=15000)
                for toggle_id in ('#ad4-live-toolpath-toggle', '#ad4-live-camera-toggle'):
                    toggle = page.locator(toggle_id)
                    expect(toggle).to_be_checked()
                    expect(toggle).to_have_css('background-color', 'rgb(10, 250, 117)')
                assert page.locator('#ad4-live-job > .ad4-section-title, #ad4-live-job h4, #ad4-live-source').count()==0
                assert page.locator('#ad4-live-status').is_hidden(), 'Routine telemetry should not repeat the current print'
                for switch,viewer in (('ad4-live-toolpath-toggle','ad4-live-canvas'),('ad4-live-camera-toggle','ad4-live-camera')):
                    header=page.locator('#'+switch).locator('xpath=ancestor::*[contains(@class,"ad4-live-visual-head")]').bounding_box()
                    toggle=page.locator('#'+switch).bounding_box()
                    visual=page.locator('#'+viewer).locator('xpath=ancestor::*[contains(@class,"ad4-live-visual")][1]').locator('.ad4-live-canvas, .ad4-live-camera-wrap').bounding_box()
                    assert toggle['x']>=header['x']-1 and toggle['x']+toggle['width']<=header['x']+header['width']+1
                    assert toggle['y']+toggle['height']<=visual['y']+1, f'{switch} overlaps its preview at {width}px'
                assert not any(path.startswith('/files') or path in ('/profiles', '/timelapses', '/tools/telemetry') for path in requests[request_start:]), 'Overview must not fetch hidden resources'
                camera = page.locator('#ad4-live-camera')
                camera_toggle = page.get_by_role('switch', name='Enable live camera')
                take_snapshot = page.get_by_role('button', name='Take snapshot')
                for initially_on in (True, False):
                    expect(camera_toggle).to_be_checked(checked=initially_on)
                    with page.expect_response('**/api/printer/camera'):
                        take_snapshot.click()
                    expect(camera).to_have_attribute('src', re.compile(r'^blob:'))
                    expect(camera).to_be_visible()
                    expect(page.locator('#ad4-live-camera-state')).to_have_text('Snapshot')
                    expect(camera_toggle).to_be_checked()
                    expect(camera_toggle).to_have_css('background-color', 'rgb(10, 250, 117)')
                    page.wait_for_function('document.getElementById("ad4-live-camera").naturalWidth === 320')
                    camera_toggle.uncheck()
                    expect(camera).to_be_hidden()
                    assert camera.get_attribute('src') is None
                with page.expect_response('**/api/printer/camera/live'):
                    camera_toggle.check()
                expect(camera).to_have_attribute('src', './api/printer/camera/live')
                page.locator('#ad4-live-toolpath-toggle').uncheck()
                page.wait_for_function('document.querySelector("#ad4-live-canvas canvas") === null')
                assert page.locator('#ad4-live-camera').get_attribute('src') is not None, 'Turning off toolpath must not stop camera'
                page.locator('#ad4-live-camera-toggle').uncheck()
                for toggle_id in ('#ad4-live-toolpath-toggle', '#ad4-live-camera-toggle'):
                    expect(page.locator(toggle_id)).to_have_css('background-color', 'rgb(116, 70, 75)')
                assert page.locator('#ad4-live-camera').get_attribute('src') is None
                tracked_before=requests.count('/current-job')
                page.wait_for_timeout(3300)
                assert requests.count('/current-job')==tracked_before, 'Hidden toolpath still polls printer position'
                page.locator('#ad4-live-toolpath-toggle').check()
                page.wait_for_function('document.querySelector("#ad4-live-canvas canvas") !== null',timeout=15000)
                assert not page.locator('#ad4-live-camera-toggle').is_checked()
                assert page.locator('#ad4-live-camera').get_attribute('src') is None
                with page.expect_response('**/api/printer/camera/live') as requested:
                    page.locator('#ad4-live-camera-toggle').check()
                requested.value.finished()
                page.wait_for_function('document.querySelector("#ad4-live-camera").naturalWidth > 0')
                cameras_before = requests.count('/camera/live')
                page.evaluate('Object.defineProperty(document,"hidden",{configurable:true,value:true});document.dispatchEvent(new Event("visibilitychange"))')
                assert page.locator('#ad4-live-camera').get_attribute('src') is None
                with page.expect_response('**/api/printer/camera/live') as resumed:
                    page.evaluate('Object.defineProperty(document,"hidden",{configurable:true,value:false});document.dispatchEvent(new Event("visibilitychange"))')
                resumed.value.finished()
                page.wait_for_function('document.querySelector("#ad4-live-camera").naturalWidth > 0 && !!document.querySelector("#ad4-live-camera").getAttribute("src")')
                assert requests.count('/camera/live') > cameras_before
                assert page.locator('#ad4-live-camera-toggle').is_checked()
                page.wait_for_function('document.querySelector("#ad4-live-position").textContent.includes("2 / 3")')
                assert page.locator('#ad4-live-status').is_hidden()
                assert page.locator('#ad4-live-fetch').is_enabled()
                assert not any('/current-job/fetch' in path for path in requests[request_start:]), 'Entering Printer must not automatically download from hardware'
                box = page.locator('.ad4-live-pair').evaluate('(e)=>({width:e.clientWidth,overflow:e.scrollWidth,cols:getComputedStyle(e).gridTemplateColumns})')
                assert box['overflow'] <= box['width'] + 1
                assert len(box['cols'].split()) == 2, box
                assert page.locator('#ad4-live-job > .ad4-printer-current').count()==1
                assert page.locator('#ad4-live-x').inner_text().endswith('mm')
                assert page.locator('#ad4-live-y').inner_text().endswith('mm')
                assert page.locator('#ad4-live-z').inner_text().endswith('mm')
                assert page.locator('#ad4-live-layer').inner_text()=='2 / 3'
                assert page.locator('#ad4-live-job details').count()==0
                assert page.locator('#ad4-live-associate, #ad4-live-source-file').count()==0
                assert not page.locator('[data-printer-feature="camera"]').is_visible()
                # The same WebGL canvas and MJPEG image are moved into a modal
                # and back, without cloning or restarting their data streams.
                canvas_identity=page.locator('#ad4-live-canvas canvas').evaluate('(el)=>{el.dataset.testIdentity="same-webgl";return el.dataset.testIdentity}')
                assert canvas_identity=='same-webgl'
                page.locator('#ad4-live-toolpath-expand').click()
                assert page.locator('#ad4-printer-monitor-modal').evaluate('(el)=>el.open')
                assert page.locator('#ad4-printer-monitor-modal #ad4-live-canvas canvas').get_attribute('data-test-identity')=='same-webgl'
                page.locator('#ad4-printer-modal-close').click()
                assert page.locator('#ad4-live-job #ad4-live-canvas canvas').get_attribute('data-test-identity')=='same-webgl'
                cameras_modal_before=requests.count('/camera/live')
                page.locator('#ad4-live-camera-expand').click()
                assert page.locator('#ad4-printer-monitor-modal #ad4-live-camera').get_attribute('src') is not None
                page.keyboard.press('Escape')
                assert not page.locator('#ad4-printer-monitor-modal').evaluate('(el)=>el.open')
                assert page.locator('#ad4-live-job #ad4-live-camera').get_attribute('src') is not None
                assert requests.count('/camera/live')==cameras_modal_before
                page.locator('#ad4-live-right').click()
                assert page.evaluate('globalThis.app.gui.slicer.exported_gcode') == original
                assert page.evaluate('document.body.dataset.ad4Screen') == 'printer'
                image=Image.open(io.BytesIO(page.screenshot()))
                bounds=page.locator('#ad4-live-canvas').bounding_box()
                crop=image.crop((int(bounds['x']),int(bounds['y']),int(bounds['x']+bounds['width']),int(bounds['y']+bounds['height']))).convert('RGB')
                orange=sum(r>130 and g>75 and r>g*1.4 and b<100 for r,g,b in crop.getdata())
                assert orange>8, f'Shared bead renderer drew no deposited toolpath: {orange} pixels'
                page.screenshot(path=f'/tmp/ad4-current-job-{width}.png')
                page.locator('#ad4-printer-shell').click()
                page.locator('#ad4-discover').click()
                page.locator('#ad4-printer-shell #ad4-discovered-printers').get_by_text(
                    'No Adventurer 4 found.', exact=False).wait_for()
                page.locator('[data-printer-go="files"]').click()
                page.wait_for_function('document.querySelector("#ad4-live-canvas canvas") === null')
                assert page.locator('#ad4-live-camera').get_attribute('src') is None
                page.locator('[data-printer-go="overview"]').click()
                page.wait_for_function('document.querySelector("#ad4-live-canvas canvas") !== null && document.querySelector("#ad4-live-camera").naturalWidth > 0',timeout=15000)
                assert page.locator('#ad4-live-toolpath-toggle').is_checked() and page.locator('#ad4-live-camera-toggle').is_checked()
                page.locator('#ad4-printer-shell').click()
                page.locator('[data-printer-go="files"]').click()
                page.wait_for_function('document.querySelector("#ad4-file-list button") !== null')
                page.locator('#ad4-file-list button',has_text='View').click()
                page.wait_for_function('document.body.dataset.ad4Screen === "sliced"',timeout=15000)
                assert page.locator('#ad4-v3-stored-print').is_visible()
                assert page.locator('#ad4-v3-stored-info').is_visible()
                assert page.locator('#ad4-v3-send').count()==0
                assert page.evaluate('globalThis.app.gui.slicer.exported_gcode') == original
                assert page.evaluate('globalThis.AD4StoredPreview?.file?.name') == 'part.gx'
                assert page.evaluate('globalThis.AD4StoredPreview?.downloaded') is True
                assert any(path == '/files/open' for path in requests[request_start:])
                assert not any('/tools/preview?' in path for path in requests), 'View must not substitute a thumbnail for G-code'
                page.locator('#ad4-v3-top [data-route="preview"]').click()
                assert page.evaluate('globalThis.AD4StoredPreview') is None
                assert page.locator('#ad4-live-camera').get_attribute('src') is None
                assert not errors, errors
                page.close()
                print(f'Simulated live job verified at {width}px',flush=True)
            state.clear()
            state.update({'status': {'machine_status': 'BUILDING_FROM_SD', 'current_file': '/data/part.gx', 'progress_percent': 42},
                          'position': {'X': 10, 'Y': 0, 'Z': .5}, 'active': True, 'source': None,
                          'job_token': None, 'layer_current': None, 'layer_total': None,
                          'layer_estimated': True, 'geometry_available': False,
                          'download_supported': True, 'source_error': 'No G-code source is available'})
            auto_start = len(requests)
            auto_page = browser.new_page(viewport={'width': 390, 'height': 1000})
            auto_errors = []
            auto_page.on('pageerror', lambda error: auto_errors.append(str(error)))
            auto_page.on('dialog', lambda dialog: dialog.accept())
            auto_page.route('**/api/printer/**', printer)
            auto_page.route('**/api/slice/engine', lambda route: route.fulfill(status=503, content_type='application/json', body='{"available":false}'))
            auto_page.goto('http://127.0.0.1:' + str(server.server_port), wait_until='domcontentloaded')
            auto_page.wait_for_function('globalThis.AD4LiveRenderer && document.body.dataset.ad4EditorState==="ready" && document.querySelector("#ad4-v3-top [data-route=printer]")', timeout=45000)
            auto_page.locator('#ad4-v3-top [data-route="printer"]').click()
            auto_page.wait_for_function('document.querySelector("#ad4-live-canvas canvas") !== null', timeout=20000)
            assert any('/current-job/fetch' in path for path in requests[auto_start:]), 'Missing G-code must trigger automatic download'
            assert auto_page.evaluate('globalThis.AD4StoredPreview') is None
            assert not auto_errors, auto_errors
            auto_page.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    assert '/current-job' in requests
    print('Actual bundled 3D live job and side-by-side camera passed at 320, 390 and 1280 px; editor state unchanged')


if __name__ == '__main__':
    run()

