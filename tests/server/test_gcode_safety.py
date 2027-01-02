import struct

import pytest

from ffadv4manager.core.gx_converter.gx_writer import encode_gx
from ffadv4manager.core.gx_converter.metadata import PrintMetadata
from ffadv4manager.core.gx_converter.thumbnail import extract_thumbnail_bmp
from server.gcode_safety import require_safe_artillery_heating as check


def gx(body='G1 X1\n', *, nozzle=205, bed=55, left=0):
    meta = PrintMetadata(nozzle_right=nozzle, nozzle_left=left, bed_temp=bed)
    return encode_gx(meta, extract_thumbnail_bmp([]), body)


def test_safe_commands_ignore_comments_and_allow_multiple_phases():
    check(b'; M104 S240\n; nozzle_temperature: 205\nM140 S55\nM104 S210\nM109 T0 S205\nM190 R55\n', 'part.gco')
    check(gx(), 'part.gx')
    check(gx('M104 S205\nM140 S0 T0\n', bed=0), 'part.gx')
    check(gx('; platform_temperature = 0\nM104 S205\n', bed=0), 'part.gx')


@pytest.mark.parametrize('line', [
    'M104S240', 'M109 S240', 'M140 S105', 'N12M190R105', 'M104 (comment) S240',
    'M140 S-1', 'M140 Sunknown', 'M140 S0.0.5', '; nozzle_temperature = 240', '; bed_temperature: 105',
    '; temperature = 200,240', '; platform_temperature = 65.1', '; right_extruder_temperature = 230,0',
])
def test_unsafe_targets_are_blocked_even_if_overridden(line):
    with pytest.raises(ValueError, match='Artillery PLA'):
        check((line + '\nM104 S205\nM140 S55\n').encode(), 'part.gcode')


@pytest.mark.parametrize('fields', [
    {'nozzle': 240}, {'bed': 105}, {'left': 240}, {'nozzle': 0}, {'bed': 0},
    {'body': 'M104S240'}, {'body': 'M140 S60'}, {'body': 'M104 S210'},
    {'bed': 0, 'body': 'M140 S55\nM140 S0'}, {'bed': 0, 'body': '; M140 S0'},
])
def test_gx_rejects_unsafe_unknown_and_inconsistent_targets(fields):
    with pytest.raises(ValueError, match='Artillery PLA'):
        check(gx(**fields), 'part.gx')


def test_gx_requires_valid_layout():
    broken = bytearray(gx())
    struct.pack_into('<I', broken, 20, 0)
    for payload in (bytes(broken), b'xgcode 1.0\n\0'):
        with pytest.raises(ValueError, match='GX'):
            check(payload, 'part.gx')
