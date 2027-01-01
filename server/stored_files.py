"""Authenticated remote file download, open-for-review and delete.

The protocol work lives in `ffadv4manager files download` and
`ffadv4manager files delete`; this module validates the authenticated request,
invokes that CLI through the existing bridge, and returns the result.
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from ffadv4manager.core.client import GX_MAGIC, MAX_STORED_DOWNLOAD_BYTES
from ffadv4manager.core.job_file import executable_gcode
from . import current_job, print_scheduler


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


def _remote_from_body(body, keys):
    if not isinstance(body, dict) or set(body) != set(keys):
        raise ValueError('Expected {"file": "/data/name.gx"}')
    remote = body.get("file")
    if not isinstance(remote, str) or not remote.startswith("/data/"):
        raise ValueError("A /data/ file is required")
    return remote


def _attachment_name(remote_path: str) -> str:
    name = remote_path.rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9_. -]", "_", name)[:120]
    return name or "printer-file.gx"


def _download_payload(bridge, remote):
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
    return payload


def download(handler, body, bridge):
    remote = _remote_from_body(body, ("file",))
    listed = _listed_files(bridge)
    if remote not in listed:
        raise ValueError("File is not in the current printer listing")
    _selected_connection(bridge)
    payload = _download_payload(bridge, remote)
    from .manager_tools import reply_bytes
    return reply_bytes(handler, payload, "application/octet-stream", _attachment_name(remote))


def open_for_review(handler, body, bridge):
    remote = _remote_from_body(body, ("file",))
    listed = _listed_files(bridge)
    if remote not in listed:
        raise ValueError("File is not in the current printer listing")
    _selected_connection(bridge)
    payload = _download_payload(bridge, remote)
    name = remote.rsplit("/", 1)[-1]
    executable_gcode(payload, name)
    source = current_job.remember_download(bridge, remote, payload, name)
    text = current_job.executable_text(payload, name)
    if len(text.encode("utf-8")) > current_job.MAX_STORED_VIEW_BYTES:
        raise ValueError("Downloaded G-code exceeds the 70 MiB browser preview limit")
    return handler.json(200, {"file": remote, "text": text, "source": source})


def delete(handler, body, bridge):
    if not isinstance(body, dict) or set(body) != {"file", "confirm"} or body.get("confirm") is not True:
        raise ValueError('Deletion requires {"file": "/data/name.gx", "confirm": true}')
    remote = body.get("file")
    if not isinstance(remote, str) or not remote.startswith("/data/"):
        raise ValueError("A /data/ file is required")
    if print_scheduler.is_scheduled_file(bridge, remote):
        return handler.json(409, {
            "error": "Este archivo está reservado por la impresión programada. Cancela la programación primero."})
    listed = _listed_files(bridge)
    if remote not in listed:
        raise ValueError("File is not in the current printer listing")
    bridge.command("files", "delete", remote, timeout=60)
    current_job.forget(bridge, remote)
    bridge.invalidate_status_cache()
    return handler.json(200, {"deleted": remote})
