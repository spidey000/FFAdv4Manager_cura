from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import threading

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"


class QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *_args):
        pass


def test_vercel_ui_demo_runs_without_any_backend_request():
    assert (DIST / "index.html").is_file(), "run scripts/build-vercel-ui-demo.sh first"
    assert (DIST / "ad4-ui-demo.js").is_file()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietStaticHandler, directory=str(DIST)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    browser = None
    api_requests = []
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=chrome,
                args=["--no-sandbox", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
            )
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(12000)

            def reject_real_api(route):
                api_requests.append(route.request.url)
                route.abort()

            page.route("**/api/**", reject_real_api)
            page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="domcontentloaded")
            page.wait_for_function("document.body.dataset.ad4EditorState === 'ready'", timeout=60000)
            page.locator("#ad4-strip-state").wait_for()
            assert page.locator("#ad4-ui-demo-banner").is_visible()
            assert "no real printer" in page.locator("#ad4-ui-demo-banner").inner_text().lower()
            assert "simulated" in page.locator("#ad4-version-api").inner_text().lower()
            assert page.evaluate("window.__AD4_UI_DEMO__ === true && window.__AD4_STATIC_PREVIEW__ === false")
            assert page.evaluate("window.AD4DemoBackend.calls.length > 0")

            page.locator("#ad4-v3-nav-file").click()
            page.locator("#ad4-v3-demo").click()
            page.wait_for_function(
                "Object.keys(window.app?.gui?.model_viewer?.models || {}).length > 0",
                timeout=30000,
            )
            page.locator("#ad4-v3-run-slice").click()
            page.wait_for_function(
                "document.querySelector('#slice-export-container')?.dataset.active === 'true'",
                timeout=30000,
            )
            assert page.evaluate(
                "window.AD4DemoBackend.calls.some(call => call.path.startsWith('/api/slice/jobs'))"
            )

            panel = page.locator("#ad4-ui-demo-panel")
            panel.locator("summary").click()
            panel.get_by_role("button", name="Printing").click()
            page.wait_for_function("document.querySelector('#ad4-strip-state')?.textContent.includes('printing')")
            initial = page.locator("#ad4-strip-percent").inner_text()
            page.wait_for_timeout(1200)
            later = page.locator("#ad4-strip-percent").inner_text()
            assert initial.endswith("%") and later.endswith("%")
            assert int(later[:-1]) >= int(initial[:-1])

            page.locator('button[data-route="printer"]').click()
            page.wait_for_function("document.querySelector('#ad4-manager')?.open === true")
            pause = page.locator("#ad4-pause")
            page.wait_for_function("document.querySelector('#ad4-pause')?.disabled === false")
            page.once("dialog", lambda dialog: dialog.accept())
            pause.click()
            page.wait_for_function("document.querySelector('#ad4-strip-state')?.textContent.includes('paused')")
            page.locator("#ad4-resume").click()
            page.wait_for_function("document.querySelector('#ad4-strip-state')?.textContent.includes('printing')")
            page.once("dialog", lambda dialog: dialog.accept())
            page.locator("#ad4-cancel").click()
            page.wait_for_function("document.querySelector('#ad4-strip-state')?.textContent.includes('ready')")

            assert page.evaluate("window.AD4DemoBackend.unknown.length === 0")
            assert api_requests == []
            assert page.evaluate("window.AD4DemoBackend.calls.every(call => call.mocked)")
            browser.close()
            browser = None
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
