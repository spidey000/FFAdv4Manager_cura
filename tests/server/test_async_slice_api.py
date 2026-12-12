import http.client
from http.server import ThreadingHTTPServer
import json
from threading import Event, Thread
import time

import pytest

from server import cura_bridge
from server.mosaic_slicer import SliceResult, SlicingError
from server.slice_jobs import SliceJobs


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(cura_bridge, "JOBS", SliceJobs())
    monkeypatch.setattr(cura_bridge.bridge, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cura_bridge, "parse_frame", lambda frame: (frame, {}))
    monkeypatch.setattr(cura_bridge.MosaicHandler, "request_authorized",
                        lambda self, write=False: self.headers.get("X-Test-Access") == "yes")
    with ThreadingHTTPServer(("127.0.0.1", 0), cura_bridge.MosaicHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield server.server_port
        server.shutdown()
        thread.join()


def request(port, method, path, *, job_id=None, authenticated=True):
    headers = {"Content-Type": "application/vnd.ffadv4-slice"}
    if authenticated:
        headers["X-Test-Access"] = "yes"
    if job_id:
        headers["X-AD4-Slice-Id"] = job_id
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request(method, path, body=b"a" * 88 if method == "POST" else None, headers=headers)
        response = conn.getresponse()
        return response.status, json.loads(response.read())
    finally:
        conn.close()


def wait_state(port, job_id, state):
    for _ in range(100):
        status, body = request(port, "GET", "/api/slice/progress?job_id=" + job_id)
        if status == 200 and body["state"] == state:
            return body
        time.sleep(0.01)
    pytest.fail(f"Job {job_id} did not reach {state}")


def test_short_receipt_and_result_on_new_connection(api, monkeypatch):
    ready = Event()

    def slice_model(*args, **kwargs):
        assert ready.wait(5)
        return SliceResult(";LAYER:0\nG1 X1", 60, 321)

    monkeypatch.setattr(cura_bridge, "slice_model", slice_model)
    status, receipt = request(api, "POST", "/api/slice/jobs")
    assert status == 202
    job_id = receipt["job_id"]
    result_path = "/api/slice/result?job_id=" + job_id
    pending = request(api, "GET", "/api/slice/progress?job_id=" + job_id)[1]
    assert pending["state"] == "running"
    assert pending["stage"] == "Waiting for CuraEngine"
    assert request(api, "GET", result_path)[0] == 409
    assert request(api, "POST", "/api/slice/jobs")[0] == 409
    ready.set()
    wait_state(api, job_id, "completed")
    assert request(api, "GET", result_path, authenticated=False)[0] in (401, 403)
    assert request(api, "GET", result_path) == (200, {
        "gcode": ";LAYER:0\nG1 X1", "time_seconds": 60, "filament_mm": 321, "engine": "server",
    })
    assert request(api, "GET", result_path)[0] == 200
    assert request(api, "GET", "/api/slice/result?job_id=deadbeef")[0] == 404


def test_cancellation_targets_only_the_active_job(api, monkeypatch):
    def slice_model(*args, cancelled, **kwargs):
        assert cancelled.wait(5)
        raise SlicingError("Process terminated")

    monkeypatch.setattr(cura_bridge, "slice_model", slice_model)
    _, receipt = request(api, "POST", "/api/slice/jobs")
    job_id = receipt["job_id"]
    path = "/api/slice/cancel"
    assert request(api, "POST", path, job_id="deadbeef") == (200, {"cancelled": False})
    assert request(api, "POST", path) == (200, {"cancelled": False})
    assert request(api, "POST", path, job_id=job_id) == (200, {"cancelled": True})
    assert wait_state(api, job_id, "cancelled")["error"] == "Slicing cancelled"


def test_failed_job_reports_error_and_legacy_api_remains_available(api, monkeypatch):
    def slice_model(*args, **kwargs):
        raise SlicingError("Native engine failed")

    monkeypatch.setattr(cura_bridge, "slice_model", slice_model)
    _, receipt = request(api, "POST", "/api/slice/jobs")
    assert wait_state(api, receipt["job_id"], "failed")["error"] == "Native engine failed"
    assert request(api, "POST", "/api/slice") == (422, {"error": "Native engine failed"})
