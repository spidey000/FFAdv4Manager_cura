"""Printer-safe GX filenames from an ordered list of job metadata tags."""
from __future__ import annotations

import os
import re
import struct
import unicodedata
from pathlib import Path

from .gx_converter.metadata import PrintMetadata, extract_metadata
from .gx_converter.printers.registry import get_profile
from .inspect_file import gcode_comment_metadata
from .job_file import GX_LAYOUT_PREFIX_SIZE, GX_MAGIC, gx_gcode_offset

DEFAULT_GX_TAGS = ("time", "filament", "model")
GX_TAGS = frozenset((*DEFAULT_GX_TAGS, "material", "layer", "nozzle", "speed",
                     "walls", "infill", "supports", "preset"))
GX_NAME_HEADER_LIMIT = 8192
_OLD_PREFIX = re.compile(r"^(?:[0-9]{2,}_[0-9]{2}|--_--)_(?:[0-9]+\.[0-9]{2}|unknown)m_")
_COMMENT_TAGS = frozenset(("material", "nozzle", "infill", "supports", "preset"))


def parse_gx_tags(value: str) -> tuple[str, ...]:
    tags = tuple(value.split(","))
    if not set(tags) <= GX_TAGS or len(set(tags)) != len(tags):
        raise ValueError("GX filename tags must be known, unique and nonempty")
    return tags


def _token(value: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Za-z0-9._-]+", "_", ascii_name).strip("._-")


def existing_gx_filename(source: str) -> str:
    """Preserve the selected basename of a ready-to-print GX, within printer limits."""
    stem = _token(Path(source).stem)[:96].rstrip("._-") or "unnamed"
    return stem + ".gx"


def _filename(source: str, tags: tuple[str, ...], metadata: PrintMetadata, comments: dict) -> str:
    model = _token(_OLD_PREFIX.sub("", Path(source).stem)) or "unnamed"
    hours, minutes = divmod(metadata.print_time // 60, 60)
    filament_mm = max(0, metadata.filament_right_mm) + max(0, metadata.filament_left_mm)
    height = f"{metadata.layer_height_um / 1000:.3f}".removesuffix("0")
    support = {"true": "supports", "false": "no-supports"}.get(comments.get("supports", "").lower())
    nozzle = _token(comments.get("nozzle_diameter", ""))
    infill = _token(comments.get("infill_percent", ""))
    parts = {
        "model": model,
        "time": f"{hours:02d}_{minutes:02d}" if metadata.print_time > 0 else "--_--",
        "filament": f"{filament_mm / 1000:.2f}m" if filament_mm else "unknownm",
        "layer": f"{height}mm" if metadata.layer_height_um > 0 else "layer-unknown",
        "speed": f"{metadata.print_speed}mms",
        "walls": f"{metadata.perimeter_shells}walls",
        "material": _token(comments.get("filament_type", "")) or "material-unknown",
        "nozzle": f"nozzle-{nozzle}mm" if nozzle else "nozzle-unknown",
        "infill": f"{infill}pct" if infill else "infill-unknown",
        "supports": support or "supports-unknown",
        "preset": _token(comments.get("process_preset", "")) or "preset-unknown",
    }
    tokens = [parts[tag] for tag in tags]
    # Keep every selected tag in the name, sharing the printer's 100-byte budget.
    remaining = 100 - len(".gx") - (len(tokens) - 1)
    for count, index in enumerate(sorted(range(len(tokens)), key=lambda i: len(tokens[i]))):
        tokens[index] = tokens[index][:remaining // (len(tokens) - count)].rstrip("._") or "_"
        remaining -= len(tokens[index])
    return "_".join(tokens) + ".gx"


def preview_gx_filename(source: str, tags: tuple[str, ...], gcode_header: str) -> str:
    metadata = extract_metadata(gcode_header.splitlines(), profile=get_profile("adventurer4"))
    comments = gcode_comment_metadata(gcode_header.encode("latin-1", "replace").decode("latin-1"))
    return _filename(source, tags, metadata, comments)


def gx_remote_filename(gx_path: str | Path, source_filename: str,
                       *, tags: tuple[str, ...] = DEFAULT_GX_TAGS) -> str:
    with Path(gx_path).open("rb") as stream:
        header = stream.read(GX_LAYOUT_PREFIX_SIZE)
        if len(header) != GX_LAYOUT_PREFIX_SIZE or not header.startswith(GX_MAGIC):
            raise ValueError("Cannot name a non-GX upload from GX metadata")
        seconds, right_mm, left_mm = struct.unpack_from("<iii", header, 28)
        layer, _, walls, speed = struct.unpack_from("<4h", header, 42)
        comments = {}
        if _COMMENT_TAGS.intersection(tags):
            stream.seek(gx_gcode_offset(header, os.fstat(stream.fileno()).st_size))
            comments = gcode_comment_metadata(stream.read(GX_NAME_HEADER_LIMIT).decode("latin-1"))
    metadata = PrintMetadata(print_time=seconds, filament_right_mm=right_mm, filament_left_mm=left_mm,
                             layer_height_um=layer, perimeter_shells=walls, print_speed=speed)
    return _filename(source_filename, tags, metadata, comments)
