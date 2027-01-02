from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import threading

from playwright.sync_api import expect, sync_playwright
import pytest


DIST = Path(__file__).resolve().parents[1] / "dist"


class QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *_args):
        pass


@pytest.fixture(scope="module")
def static_url():
    assert (DIST / "index.html").is_file(), "run bash publish/build.sh first"
    handler = partial(QuietStaticHandler, directory=str(DIST))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def browser():
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=chrome,
            args=["--no-sandbox", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    api_requests = []

    def reject_real_api(route):
        api_requests.append(route.request.url)
        route.abort()

    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.set_default_timeout(12000)
    page.route("**/api/**", reject_real_api)
    yield page
    page.close()
    assert api_requests == []


def open_simulator(page):
    panel = page.locator("#ad4-ui-demo-panel")

    def check_centered():
        box = panel.bounding_box()
        assert abs(box["y"] + box["height"] / 2 - page.viewport_size["height"] / 2) < 1

    check_centered()
    panel.locator("summary").click()
    check_centered()
    return panel


def test_mobile_notice_expires_without_blocking_controls(page, static_url):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(static_url, wait_until="domcontentloaded")
    banner = page.locator("#ad4-ui-demo-banner")
    expect(banner).to_contain_text("No real printer")
    expect(banner).to_have_css("pointer-events", "none")
    move = page.get_by_text("Move", exact=True).filter(visible=True)
    expect(move).to_be_visible()
    bounds = move.bounding_box()
    assert bounds["x"] + bounds["width"] < banner.bounding_box()["x"]
    panel = open_simulator(page)
    panel.get_by_role("button", name="Heating").click()
    expect(panel.locator("#ad4-demo-current-state")).to_have_text("HEATING")
    panel.get_by_role("button", name="Ready").click()
    expect(panel.locator("#ad4-demo-current-state")).to_have_text("READY")
    page.keyboard.press("Escape")
    expect(panel.get_by_role("button", name="Ready")).to_be_hidden()
    page.wait_for_function("performance.now() - performance.getEntriesByType('navigation')[0].domContentLoadedEventStart >= 9000")
    assert banner.is_visible()
    banner.wait_for(state="detached", timeout=2000)


def test_vercel_ui_demo_runs_without_any_backend_request(page, static_url):
    page.goto(static_url, wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.ad4EditorState === 'ready'", timeout=60000)
    expect(page.locator("#ad4-version-api")).to_contain_text("simulated")
    assert page.evaluate("window.__AD4_UI_DEMO__ === true && window.AD4DemoBackend.state.simulated")
    page.locator("#ad4-v3-nav-file").click()
    page.locator("#ad4-v3-demo").click()
    page.wait_for_function("Object.keys(window.app?.gui?.model_viewer?.models || {}).length > 0", timeout=30000)
    page.locator("#ad4-v3-run-slice").click()
    page.wait_for_function("document.querySelector('#slice-export-container')?.dataset.active === 'true'", timeout=30000)
    assert page.evaluate("window.AD4DemoBackend.calls.some(call => call.path.startsWith('/api/slice/jobs'))")
    page.wait_for_function("window.AD4GCodePreview?.count === 40 && window.AD4GcodePreviewStats?.displayedSegments > 0")
    expect(page.locator("#ad4-viewer-error")).to_be_hidden()

    panel = open_simulator(page)
    panel.get_by_role("button", name="Printing").click()
    state = page.locator("#ad4-strip-state")
    expect(state).to_contain_text("printing")
    percent = page.locator("#ad4-strip-percent")
    initial = int(percent.inner_text().removesuffix("%"))
    before = page.evaluate("window.AD4DemoBackend.state")
    page.wait_for_function("start => parseInt(document.querySelector('#ad4-strip-percent').textContent) > start", arg=initial)
    after = page.evaluate("window.AD4DemoBackend.state")
    assert after["elapsed_seconds"] > before["elapsed_seconds"]
    assert after["remaining_seconds"] < before["remaining_seconds"]

    page.locator('button[data-route="printer"]').click()
    expect(panel.get_by_role("button", name="Printing")).to_be_hidden()
    page.wait_for_function("document.querySelector('#ad4-manager')?.open === true")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#ad4-pause").click()
    expect(state).to_contain_text("paused")
    page.locator("#ad4-resume").click()
    expect(state).to_contain_text("printing")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#ad4-cancel").click()
    expect(state).to_contain_text("ready")
    assert page.evaluate("window.AD4DemoBackend.unknown.length === 0")
    assert page.evaluate("window.AD4DemoBackend.calls.every(call => call.mocked)")
