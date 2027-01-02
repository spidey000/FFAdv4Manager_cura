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


@pytest.mark.parametrize("group", ["global", "extruder.0"])
def test_single_nozzle_temperatures_are_resolved_once_per_phase(group):
    phases = {"material_bed_temperature": 58, "material_bed_temperature_layer_0": 60,
              "material_print_temperature": 200, "material_print_temperature_layer_0": 215}
    payload = {"global": {}, "extruder.0": {}, "/tmp/input/model.stl": {}}
    payload[group] = dict(phases)
    checked = check_settings(payload)
    for target in ("global", "extruder.0"):
        assert {k: checked[target][k] for k in phases} == phases
        assert checked[target]["material_diameter"] == 1.75


def test_conflicting_bed_values_do_not_silently_change_the_job():
    with pytest.raises(SlicingError, match="Conflicting temperatures"):
        check_settings({"global": {"material_bed_temperature": 58},
                        "extruder.0": {"material_bed_temperature": 55}, "/tmp/input/model.stl": {}})


@pytest.mark.parametrize("key,value", [
    ("material_bed_temperature", False), ("material_bed_temperature_layer_0", 66),
    ("support_line_distance", float("nan")), ("support_infill_rate", float("inf")),
    ("support_infill_angles", [0, float("nan")]), ("infill_angles", [[None]]),
    ("infill_angles", [[{"x": 1}]]), ("infill_angles", [[["0"]]]),
    ("speed_print", 66), ("speed_travel", 101), ("acceleration_print", 1201),
    ("speed_travel_layer_0", 160), ("speed_wall_x", 80), ("speed_infill", 66),
    ("bridge_skin_speed_2", 66), ("raft_base_speed", 66), ("acceleration_travel_layer_0", 1201),
    ("layer_height", .4), ("layer_height_0", .4),
    ("print_sequence", "one_at_a_time"), ("user_defined_print_order_enabled", True),
])
def test_bad_material_or_calculated_numbers_are_rejected(key, value):
    with pytest.raises(SlicingError):
        check_settings({"global": {key: value}, "extruder.0": {}, "/tmp/input/model.stl": {}})
