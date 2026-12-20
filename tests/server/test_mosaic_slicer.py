import json
import struct

import pytest

from ffadv4manager.core.gx_converter.metadata import extract_metadata
from server.mosaic_slicer import (
    START, SlicingError, _profile_comments, check_settings, finalized_gcode, is_valid_stl, parse_frame,
)


def dummy_stl():
    header = b"Server test".ljust(80, b" ")
    return header + struct.pack("<I", 1) + b"\0" * 50


def test_frame_extracts_valid_stl_and_locks_printer():
    settings = {
        "global": {"machine_width": 999, "machine_start_gcode": "M112", "layer_height": 0.2},
        "extruder.0": {"material_diameter": 3},
        "/tmp/input/model.stl": {"extruder_nr": "0"},
    }
    body = json.dumps(settings).encode()
    stl, values = parse_frame(len(body).to_bytes(4, "big") + body + dummy_stl())
    assert stl == dummy_stl()
    assert values["global"]["machine_width"] == 220
    assert values["global"]["machine_start_gcode"] == START
    assert values["extruder.0"]["material_diameter"] == 1.75
    assert values["global"]["material_bed_temperature"] == 55


def test_refuses_other_printers_and_overheated_materials():
    data = {"global": {}, "extruder.0": {}, "/tmp/input/model.stl": {}}
    with pytest.raises(SlicingError):
        check_settings({**data, "extruder.1": {}})
    with pytest.raises(SlicingError):
        check_settings({**data, "global": {"speed_print": 900}})


def test_only_valid_stl_binary_and_ascii():
    assert is_valid_stl(dummy_stl())
    assert not is_valid_stl(b"not a model")


def test_native_final_header_replaces_only_initial_metadata():
    body = "\n;Generated with Cura\nM104 S210\n;LAYER:0\nG1 X1 E1\n"
    original = ";FLAVOR:Marlin\n;TIME:6666\n;Filament used: 0m\n" + body
    header = ";FLAVOR:Marlin\n;TIME:1341\n;Filament used: 1.29896m\n"
    log = "[info] Gcode header after slicing: " + header + "\n[info] Done\n"
    assert finalized_gcode(original, log) == header + body
    assert finalized_gcode(original, "no final metadata") == original
    assert finalized_gcode("G1 X1 E1\n", log) == "G1 X1 E1\n"


def test_native_profile_metadata_uses_resolved_extruder_and_preserves_commands():
    settings = check_settings({
        "global": {"speed_print": 60, "wall_line_count": 2, "support_enable": False},
        "extruder.0": {"speed_print": 47.4, "wall_line_count": 4,
                       "machine_nozzle_size": 0.6, "infill_sparse_density": 15},
        "/tmp/input/model.stl": {},
        "ad4": {"process_preset": "Draft"},
    })
    gcode = finalized_gcode(";TIME:22\nG1 X5 E1\n", "", comments=_profile_comments(settings))
    meta = extract_metadata(gcode.splitlines())
    assert (meta.print_speed, meta.perimeter_shells, meta.print_time) == (47, 4, 22)
    assert "; nozzle_diameter = 0.4\n" in gcode
    assert "; infill_sparse_density = 15\n" in gcode
    assert "; support_enable = false\n" in gcode
    assert "; ad4_process_preset = Draft\n" in gcode
    assert "\n".join(line for line in gcode.splitlines() if not line.startswith(";")) == "G1 X5 E1"


@pytest.mark.parametrize("value", ["Good\nG28", "a" * 81])
def test_process_label_cannot_inject_commands_or_overrun_header(value):
    with pytest.raises(SlicingError, match="Invalid process preset"):
        check_settings({"global": {}, "extruder.0": {}, "/tmp/input/model.stl": {},
                        "ad4": {"process_preset": value}})

