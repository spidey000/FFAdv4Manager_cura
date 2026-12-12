"""One active slice and one short-lived result, independent of HTTP requests."""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time

from . import mosaic_slicer as engine

RESULT_TTL = 600


@dataclass
class SliceJob:
    id: str
    asynchronous: bool
    cancel: threading.Event = field(default_factory=threading.Event)
    state: str = "running"
    result: engine.SliceResult | None = None
    error: str | None = None
    expires: float = 0


class SliceJobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.latest: SliceJob | None = None

    def reserve(self, job_id, *, asynchronous):
        with self.lock:
            if self.latest and self.latest.state == "running":
                return None
            self.latest = SliceJob(job_id, asynchronous)
            return self.latest

    def finish(self, job, *, result=None, error=None):
        with self.lock:
            if job.cancel.is_set():
                job.state, job.error = "cancelled", "Slicing cancelled"
            elif error is not None:
                job.state, job.error = "failed", error
            else:
                job.state, job.result = "completed", result
            job.expires = time.monotonic() + RESULT_TTL

    def lookup(self, job_id):
        """Return a snapshot plus its result, never the mutable job itself."""
        with self.lock:
            job = self.latest
            if job and job.expires and job.expires <= time.monotonic():
                self.latest = job = None
            if not job or (job_id and job.id != job_id):
                return None, None
            if job.state == "running":
                if job.cancel.is_set():
                    return {"state": "running", "stage": "Cancelling", "percent": None}, None
                status = engine.progress_snapshot(job.id)
                # The native process can finish before the result is published here.
                if status["state"] == "pending":
                    status["state"] = "running"
                elif status["state"] != "running":
                    status = {"state": "running", "stage": "Preparing result", "percent": None}
                return status, None
            stage = {"completed": "Complete", "cancelled": "Cancelled", "failed": "Failed"}[job.state]
            status = {"state": job.state, "stage": stage, "percent": 100 if job.result else None}
            if job.error:
                status["error"] = job.error
            return status, job.result

    def cancel(self, job_id):
        with self.lock:
            job = self.latest
            if not job or job.state != "running":
                return False
            if job_id != job.id and (job_id or job.asynchronous):
                return False
            job.cancel.set()
            engine.cancel_slice(job.id)
            return True
