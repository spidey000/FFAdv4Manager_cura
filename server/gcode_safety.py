"""Fail-closed Artillery PLA Basic limits for web uploads and GX downloads."""
from io import BytesIO, TextIOWrapper
import re
import struct
from pathlib import Path

from ffadv4manager.core.gcode_to_gx import convert_gcode_to_gx
from ffadv4manager.core.gx_converter.metadata import (
    BED_KEYS, HEATER_COMMAND, HEATER_TARGET, NOZZLE_KEYS,
)
from ffadv4manager.core.job_file import executable_gcode

NOZZLE_MAX = 220
BED_MAX = 65


def _temperature(raw, limit, index):
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"Artillery PLA: line {index} invalid temperature") from None
    if not 0 <= value <= limit:
        raise ValueError(f"Artillery PLA: line {index} temperature outside 0–{limit} °C")
    return value


def require_safe_artillery_heating(payload, filename):
    """Check every target, not just the value that ends up in the GX header."""
    body = executable_gcode(payload, filename)
    gx = Path(filename).suffix.lower() == '.gx'
    comments = {}
    peaks = {}
    lines = TextIOWrapper(BytesIO(body), encoding='latin-1' if gx else 'utf-8', errors='replace')
    for index, line in enumerate(lines, 1):
        line = line.lstrip()
        if not line or line[0] not in ';MmNn(':
            continue
        if line.startswith(';'):
            key, separator, raw = line[1:].partition('=' if '=' in line else ':')
            if not separator:
                continue
            key = key.strip().lower()
            if key not in BED_KEYS and key not in NOZZLE_KEYS:
                continue
            heater = 'bed' if key in BED_KEYS else 'nozzle'
            limit = BED_MAX if heater == 'bed' else NOZZLE_MAX
            for position, field in enumerate(raw.split(',')):
                value = _temperature(field, limit, index)
                if position == 0:
                    comments[heater] = value
            continue
        code = re.sub(r'\([^)]*\)', '', line.split(';', 1)[0]).strip()
        code = re.sub(r'^N\d+\s*', '', code, flags=re.I)
        command = HEATER_COMMAND.match(code)
        if not command:
            continue
        heater = 'bed' if command[1].upper() in ('M140', 'M190') else 'nozzle'
        limit = BED_MAX if heater == 'bed' else NOZZLE_MAX
        targets = HEATER_TARGET.findall(code)
        if not targets or re.search(r'[SR]', HEATER_TARGET.sub('', code), re.I):
            raise ValueError(f'Artillery PLA: line {index} missing heater target')
        for raw in targets:
            peaks[heater] = max(peaks.get(heater, 0), _temperature(raw, limit, index))

    if not gx:
        return
    bed, nozzle, left = struct.unpack_from('<3h', payload, 50)
    if not 0 < nozzle <= NOZZLE_MAX or not 0 <= bed <= BED_MAX or left != 0:
        raise ValueError(f'GX temperatures outside single-nozzle Artillery PLA limits: {nozzle}/{left}, bed {bed} °C')
    for heater, header in (('bed', bed), ('nozzle', nozzle)):
        target = peaks.get(heater, comments.get(heater))
        # Zero is also the converter's missing-value sentinel. Only an explicit
        # zero target can distinguish an unheated bed from an unknown one.
        if header == 0 and target != 0:
            raise ValueError('Artillery PLA: GX bed temperature is missing or not explicitly off')
        if target is not None and round(target) != header:
            raise ValueError(f'Artillery PLA: GX {heater} temperature disagrees with G-code')


def prepare_safe_gx(payload: bytes, source: Path) -> tuple[Path, bytes]:
    """Return the exact checked GX in a caller-owned private directory."""
    require_safe_artillery_heating(payload, source.name)
    source.write_bytes(payload)
    if source.suffix.lower() == '.gx':
        return source, payload
    output = convert_gcode_to_gx(source, source.with_suffix('.gx'))
    result = output.read_bytes()
    require_safe_artillery_heating(result, output.name)
    return output, result
