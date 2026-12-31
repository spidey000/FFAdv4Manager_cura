"""Bounded one-shot HTTP receiver for printer-initiated file transfers."""
from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .client import MAX_STORED_DOWNLOAD_BYTES


def local_ip_for(host: str, port: int) -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((host, int(port)))
        return sock.getsockname()[0]


class TransferReceiver:
    """Receive exactly one bounded PUT/POST on a private LAN address."""

    def __init__(self, local_ip: str, token: str, port: int = 0):
        self.token = token
        self.path = "/" + token
        self.received = threading.Event()
        self.payload = None
        self.error = None
        self._lock = threading.Lock()
        owner = self

        class ReceiverHandler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_POST(self):
                self._receive()

            def do_PUT(self):
                self._receive()

            def _receive(self):
                if self.path != owner.path:
                    self.send_error(404)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_STORED_DOWNLOAD_BYTES:
                    self.send_error(413, "Invalid or oversized file")
                    return
                data = self.rfile.read(length)
                if len(data) != length:
                    self.send_error(400, "Incomplete file")
                    return
                with owner._lock:
                    if owner.received.is_set():
                        self.send_error(409, "Transfer already received")
                        return
                    owner.payload = data
                    owner.received.set()
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

        self.server = ThreadingHTTPServer((local_ip, port), ReceiverHandler)
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.05),
            daemon=True, name="AD4-file-receiver",
        )
        self.thread.start()

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}{self.path}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
