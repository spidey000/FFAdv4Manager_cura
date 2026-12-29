"""Authenticated remote file download and delete backed by the CLI commands.

The actual M28/M29 protocol work lives in `ffadv4manager files download` and
`ffadv4manager files delete`.  This module only validates the authenticated
request, invokes that CLI through the existing bridge, and returns the file.
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from ffadv4manager.core.client import GX_MAGIC, MAX_STORED_DOWNLOAD_BYTES
from . import current_job


def _listed_files(bridge):
    listed = json.loads(bridge.command("files", "--json"))
    if not isinstance(listed, list) or not all(isinstance(item, str) for item in listed):
        raise ValueError("Invalid printer file listing")
    return listed


def _selected_connection(bridge):
    with bridge.STATE_LOCK:
        selection = dict(bridge.SELECTED)
    values = current_job.connection_values(bridge, selection)
    host = values.get("host")
    if not isinstance(host, str) or not bridge.private_ip(host):
        raise ValueError("A configured private printer address is required")
    return host


def _attachment_name(remote_path: str) -> str:
    name = remote_path.rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9_. -]", "_", name)[:120]
    return name or "printer-file.gx"


def download(handler, body, bridge):
    if not isinstance(body, dict) or set(body) != {"file"}:
        raise ValueError("Expected {\"file\": \"/data/name.gx\"}")
    remote = body.get("file")
    if not isinstance(remote, str) or not remote.startswith("/data/"):
        raise ValueError("A /data/ file is required")
    listed = _listed_files(bridge)
    if remote not in listed:
        raise ValueError("File is not in the current printer listing")
    _selected_connection(bridge)
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "download.bin"
        bridge.command("files", "download", remote, "--output", str(output), timeout=120)
        if not output.is_file() or output.is_symlink():
            raise bridge.PrinterCommandError(
                "The CLI did not write the requested file", {"stage": "file_mutation"})
        if output.stat().st_size > MAX_STORED_DOWNLOAD_BYTES:
            raise bridge.PrinterCommandError(
                "Downloaded file exceeds the safe size limit", {"stage": "file_mutation"})
        payload = output.read_bytes()
    if not payload:
        raise bridge.PrinterCommandError("The printer sent an empty file", {"stage": "file_mutation"})
    if remote.lower().endswith(".gx") and not payload.startswith(GX_MAGIC):
        raise bridge.PrinterCommandError(
            "Downloaded file is not a valid GX archive", {"stage": "file_mutation"})
    from .manager_tools import reply_bytes
    return reply_bytes(handler, payload, "application/octet-stream", _attachment_name(remote))


def delete(handler, body, bridge):
    if not isinstance(body, dict) or set(body) != {"file", "confirm"} or body.get("confirm") is not True:
        raise ValueError("Deletion requires {\"file\": \"/data/name.gx\", \"confirm\": true}")
    remote = body.get("file")
    if not isinstance(remote, str) or not remote.startswith("/data/"):
        raise ValueError("A /data/ file is required")
    from . import print_scheduler
    if print_scheduler.is_scheduled_file(bridge, remote):
        return handler.json(409, {
            "error": "Este archivo está reservado por la impresión programada. Cancela la programación primero."})
    listed = _listed_files(bridge)
    if remote not in listed:
        raise ValueError("File is not in the current printer listing")
    bridge.command("files", "delete", remote, timeout=60)
    bridge.invalidate_status_cache()
    return handler.json(200, {"deleted": remote})
