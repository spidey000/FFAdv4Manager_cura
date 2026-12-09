"""MosaicSlicer frontend served locally; all slicing takes place on this server."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from . import ad4_bridge as bridge
from .mosaic_slicer import MAX_FRAME, SlicingError, engine_binary, parse_frame, slice_model
from .slice_jobs import SliceJobs
from .trace_logging import event as trace_event, trace_id
from .version import backend_version_info

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist"
JOBS = SliceJobs()
JOB_ID = re.compile(r"[0-9a-fA-F-]{1,64}")


def result_payload(result):
    return {"gcode": result.gcode, "time_seconds": result.seconds,
            "filament_mm": result.filament_mm, "engine": "server"}


def run_slice(job, model, settings, identifier):
    started = time.monotonic()
    fields = {"job_id": job.id, "identifier": identifier}
    trace_event(bridge.DATA_DIR, "slice.started", **fields,
                model_bytes=len(model), model_sha256=hashlib.sha256(model).hexdigest(),
                settings_groups=len(settings), settings_count=sum(map(len, settings.values())))
    result = error = None
    try:
        result = slice_model(model, settings, job_id=job.id, cancelled=job.cancel)
    except (ValueError, OSError, SlicingError) as exc:
        error = str(exc)
    finally:
        JOBS.finish(job, result=result, error=error or ("Unexpected slicer error" if result is None else None))
        fields["duration_ms"] = round((time.monotonic() - started) * 1000, 1)
        if job.state == "completed":
            trace_event(bridge.DATA_DIR, "slice.completed", **fields,
                        time_seconds=result.seconds, filament_mm=result.filament_mm)
        else:
            trace_event(bridge.DATA_DIR, f"slice.{job.state}", **fields, error=job.error)


class MosaicHandler(bridge.Handler):
    def do_GET(self):
        if urlsplit(self.path).path == "/api/version":
            if not self.request_authorized():
                return self.json(401 if bridge.ACCESS_CONFIG else 403, {"error": "Unauthorized"})
            return self.json(200, backend_version_info())
        path = urlsplit(self.path).path
        if path in ("/api/slice/progress", "/api/slice/result"):
            if not self.request_authorized():
                return self.json(401 if bridge.ACCESS_CONFIG else 403, {"error": "Unauthorized"})
            requested = parse_qs(urlsplit(self.path).query).get("job_id", [""])[0]
            if (requested or path.endswith("/result")) and not JOB_ID.fullmatch(requested):
                return self.json(400, {"error": "Invalid job identifier"})
            status, result = JOBS.lookup(requested)
            if path.endswith("/progress"):
                if status is None and not requested:
                    return self.json(200, {"state": "idle", "stage": "", "percent": None})
                if status is not None:
                    return self.json(200, status)
            elif result is not None:
                return self.slice_json(200, result_payload(result), requested)
            elif status is not None:
                return self.json(409, {"error": status.get("error", "Slice result is not ready")})
            return self.json(404, {"error": "Slice job not found or expired"})
        if urlsplit(self.path).path == "/api/slice/engine":
            if not self.request_authorized():
                return self.json(401 if bridge.ACCESS_CONFIG else 403, {"error": "Unauthorized"})
            try:
                engine_binary()
                return self.json(200, {"available": True, "location": "server"})
            except SlicingError as error:
                return self.json(503, {"available": False, "error": str(error)})
        return super().do_GET()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/api/slice", "/api/slice/jobs", "/api/slice/cancel"):
            return super().do_POST()
        if not self.request_authorized(write=True):
            return self.json(401 if bridge.ACCESS_CONFIG else 403, {"error": "Unauthorized"})
        requested = self.headers.get("X-AD4-Slice-Id", "")
        if requested and not JOB_ID.fullmatch(requested):
            return self.json(400, {"error": "Invalid job identifier"})
        if path == "/api/slice/cancel":
            cancelled = JOBS.cancel(requested)
            trace_event(bridge.DATA_DIR, "slice.cancel.requested", job_id=requested, cancelled=cancelled)
            return self.json(200, {"cancelled": cancelled})
        if not self.headers.get("Content-Type", "").startswith("application/vnd.ffadv4-slice"):
            return self.json(415, {"error": "Unsupported slice media type"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 88 or size > MAX_FRAME:
                return self.json(413, {"error": "Invalid model or settings size"})
            frame = self.rfile.read(size)
            if len(frame) != size:
                raise ValueError("Incomplete slice request")
            model, settings = parse_frame(frame)
        except (ValueError, OSError, SlicingError) as error:
            trace_event(bridge.DATA_DIR, "slice.request.failed", error=str(error))
            return self.json(422, {"error": str(error)})

        asynchronous = path == "/api/slice/jobs"
        job_id = (requested if not asynchronous else "") or uuid.uuid4().hex
        job = JOBS.reserve(job_id, asynchronous=asynchronous)
        if job is None:
            return self.json(409, {"error": "Another server-side slice is in progress"})
        args = (job, model, settings, trace_id())
        if asynchronous:
            worker = threading.Thread(target=run_slice, args=args, daemon=True)
            try:
                worker.start()
            except RuntimeError as error:
                JOBS.finish(job, error=str(error))
                return self.json(503, {"error": "Unable to start slicer"})
            return self.slice_json(202, {"job_id": job.id}, job.id)

        # Keep the original API available for older clients.
        run_slice(*args)
        if job.result is not None:
            return self.slice_json(200, result_payload(job.result), job.id)
        return self.slice_json(422, {"error": job.error}, job.id)

    def slice_json(self, status, payload, job_id):
        try:
            return self.json(status, payload)
        except (BrokenPipeError, ConnectionResetError):
            trace_event(bridge.DATA_DIR, "slice.response.disconnected", job_id=job_id)


def serve(*, require_access=False):
    if not (DIST / "index.html").is_file():
        raise RuntimeError("MosaicSlicer missing. Run bash scripts/install.sh")
    bridge.DIST = DIST
    if not os.environ.get("AD4_CLI"):
        bridge.CLI = str(Path(sys.executable).with_name("ffadv4manager"))
    bridge.Handler = MosaicHandler
    bridge.serve(require_access=require_access)


def main():
    parser = argparse.ArgumentParser(description="MosaicSlicer UI and server-side CuraEngine")
    parser.add_argument("--require-access", action="store_true")
    args = parser.parse_args()
    serve(require_access=args.require_access)


if __name__ == "__main__":
    main()
