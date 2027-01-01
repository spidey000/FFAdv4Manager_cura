"""Optional exhaustive single-edit pass for verify_native_slicing.py.

The browser is isolated from hardware. Exercise hidden children as well as
visible controls so inactive expressions are covered without enabling another
extruder. Never reuse these synthetic settings as a print profile.
"""

import json

from server.mosaic_slicer import SlicingError, check_settings, slice_model

# Exercise a different, type-correct input for each editable ID. Pick a value
# inside the live bounds rather than hardcoding hundreds of fake defaults.
PROBES = """() => {
  const {global, extruders} = app.settings.active_containers.containers;
  const stack = extruders[0];
  const descriptors = {...global.settings, ...stack.settings};
  const examples = {
    speed_print:60, speed_travel:90, layer_height:.3, layer_height_0:.22,
    wall_thickness:1.6, line_width:.5, infill_sparse_density:40,
    material_print_temperature:210, material_print_temperature_layer_0:215,
    material_bed_temperature:58, material_bed_temperature_layer_0:60,
    support_infill_rate:30, support_interface_density:50, support_roof_density:50,
    support_bottom_density:50, material_flow_temp_graph:'[[3,200],[7,215]]',
    mesh_rotation_matrix:'[[0,-1,0],[1,0,0],[0,0,1]]',
    cross_infill_density_image:'example.png', cross_support_density_image:'example.png',
    adhesion_type:'brim', cool_fan_full_at_height:1.1, retraction_speed:32,
    skirt_gap:0, wall_line_width_0:.3, material_flow:95, acceleration_print:800,
    acceleration_travel:1000
  };
  function alternate(key) {
    const s = descriptors[key], v = stack.resolve_setting(key);
    const input = document.querySelector('#sections [name="'+key+'"]');
    if (!input || input.disabled) return null;
    if (Object.hasOwn(examples, key) && examples[key] !== v) return examples[key];
    if (s.type === 'bool') return !v;
    if (s.type === 'enum') return Object.keys(s.options).find(a => a !== v);
    if (s.type === 'optional_extruder') return Number(v) === 0 ? -1 : 0;
    if (s.type === '[int]') return [45,90];
    const bound = x => stack.resolve_py_expression(String(x), true, stack.name);
    const min = s.minimum_value == null ? -Infinity : bound(s.minimum_value);
    const max = s.maximum_value == null ? Infinity : bound(s.maximum_value);
    const delta = s.type === 'int' ? 1 : Math.max(.01, Math.abs(v)*.1);
    const x = Number((v + delta > max ? v - delta : v + delta).toFixed(5));
    if (!(x >= min && x <= max) || x === v || !Number.isFinite(x))
      throw Error('Need an explicit probe for ' + key);
    return x;
  }
  return Object.fromEntries(Object.keys(descriptors).map(k => [k, alternate(k)]));
}"""

PROBE = """([key, value]) => {
  testSettings.edit({[key]:value});
  const state = testSettings.snapshot();
  const origin = document.getElementById('ad4-source-'+key).textContent;
  if (origin !== 'Manual') throw Error('Edit was lost for ' + key);
  testSettings.reset(key);
  const after = testSettings.snapshot();
  if (JSON.stringify(after) !== window.beforeProbe) throw Error('Failed to reset ' + key);
  return state;
}"""

MODIFIERS = {"anti_overhang_mesh", "support_mesh", "infill_mesh", "cutting_mesh"}


def verify_catalog(page, output, model):
    """Compare every field, condition and export, then slice each edit."""
    before = page.evaluate("""() => {
      testSettings.preset('process','builtin:0.30');
      testSettings.preset('process','');
      testSettings.preset('material','');
      const state = testSettings.snapshot();
      window.beforeProbe = JSON.stringify(state);
      return state;
    }""")
    probes = page.evaluate(PROBES)
    assert len(probes) == 710 and sum(v is not None for v in probes.values()) == 615
    results = {}
    for key, value in probes.items():
        if value is None:
            results[key] = {"fixed": True}
            continue
        state = page.evaluate(PROBE, [key, value])
        exported = state["exported"]
        original = before["exported"]["global"]
        resolved = exported["global"]
        if state["enabled"][key]:
            assert resolved[key] == value, (key, value, resolved[key])
        payload = check_settings({**exported, "/tmp/input/model.stl": {"extruder_nr": "0"}})
        for group, values in exported.items():
            assert payload[group] == values, (key, group)
        result = {
            "input": value, "resolved": resolved[key], "enabled": state["enabled"][key],
            "changed": [k for k in resolved if original[k] != resolved[k]],
            "toggled": [k for k, v in state["enabled"].items() if before["enabled"][k] != v],
        }
        try:
            sliced = slice_model(model, payload)
        except SlicingError as exc:
            if key not in MODIFIERS or "no printable layers" not in str(exc):
                raise AssertionError(f"Native slice failed for {key}={value!r}") from exc
            result["modifier_only"] = True
        else:
            assert key not in MODIFIERS
            result["layers"] = sliced.gcode.count(";LAYER:")
            assert result["layers"] > 0
        results[key] = result
        if len(results) % 50 == 0:
            print("Checked", len(results), "of", len(probes), flush=True)
    (output / "catalog.json").write_text(json.dumps(results, indent=2))
    print("Cura catalog:", len(results), "settings,",
          sum("layers" in item for item in results.values()), "printable edits,",
          sum("modifier_only" in item for item in results.values()), "modifier-only edits", flush=True)
