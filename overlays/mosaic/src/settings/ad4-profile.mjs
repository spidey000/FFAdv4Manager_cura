// The AD4 has one extruder. Keep exactly one editable owner per key, but
// consult that owner from BOTH stacks before Mosaic's quality/material layers.
// An absent value must fall through to Cura, including its Python expressions.
export const HARDWARE = Object.freeze({
  machine_width: 220, machine_depth: 200, machine_height: 250,
  machine_center_is_zero: true, machine_extruder_count: 1, machine_nozzle_size: 0.4,
  material_diameter: 1.75,
});
export const DEFAULTS = Object.freeze({
  layer_height: 0.2, speed_print: 40, speed_travel: 80,
  acceleration_print: 650, acceleration_travel: 950,
  material_print_temperature: 205, material_print_temperature_layer_0: 210,
  material_bed_temperature: 55, material_bed_temperature_layer_0: 55,
  adhesion_type: "skirt",
});

// A profile may explicitly opt into the original definition for compatible
// factory/quality literals. Store only this marker, never executable text.
// The generic travel formulas exceed the AD4 speed and acceleration limits.
export const FORMULA = "@cura";
const definitionOptions = new Set([
  "material_print_temperature", "material_print_temperature_layer_0",
  "material_bed_temperature", "material_bed_temperature_layer_0",
  "speed_layer_0", "cool_fan_speed",
]);
export const supportsFormula = id => definitionOptions.has(id);

export function initializeAD4(group) {
  const {global, extruders} = group.containers;
  // Mosaic already serializes custom and user in saved slice preferences.
  global.active_profiles.custom = {values: {}, selected: {process: "", material: ""}};
  extruders[0].active_profiles.custom = {values: {}};
}

export function owner(group, id) {
  const {global, extruders} = group.containers;
  const descriptor = extruders[0].settings[id] ?? global.settings[id];
  return (descriptor?.settable_per_extruder ? extruders[0] : global).active_profiles;
}

export function ad4Override(group, id) {
  if (Object.hasOwn(HARDWARE, id)) return HARDWARE[id];
  const {user, custom} = owner(group, id);
  return user.values[id] ?? custom?.values[id] ?? DEFAULTS[id];
}

export function selection(group) {
  return group.containers.global.active_profiles.custom.selected;
}

// Only sparse, explicit decisions belong to a profile. Clear the complete
// outgoing scope so omitted keys automatically inherit in the next profile.
export function replaceProfile(group, type, name, keys, values) {
  for (const id of keys) {
    const {user, custom} = owner(group, id);
    delete user.values[id];
    if (Object.hasOwn(values, id)) custom.values[id] = values[id];
    else delete custom.values[id];
  }
  selection(group)[type] = name;
}

export function captureProfile(group, keys) {
  const values = {};
  for (const id of keys) {
    const {user, custom} = owner(group, id);
    const value = user.values[id] ?? custom.values[id];
    if (value !== undefined) values[id] = value;
  }
  return values;
}

export function resetSetting(group, id) {
  const {user, custom} = owner(group, id);
  if (Object.hasOwn(user.values, id)) delete user.values[id];
  else delete custom.values[id];
}

export function inheritedRule(group, id) {
  const {global, extruders} = group.containers;
  const setting = extruders[0].resolve_setting_definition(id);
  if (supportsFormula(id)) return {source: "Default", expression: setting.value};
  for (const stack of [extruders[0], global]) {
    for (const layer of ["intent", "quality", "material", "variant"]) {
      const raw = stack.active_profiles[layer]?.values[id];
      if (raw != null) return {source: "Profile", expression: String(raw).startsWith("=") ? raw.slice(1) : ""};
    }
  }
  return {source: "Default", expression: typeof setting.value === "string" ? setting.value : ""};
}

export function settingOrigin(group, id) {
  const {user, custom} = owner(group, id);
  if (supportsFormula(id) && ad4Override(group, id) === FORMULA) return "Auto";
  if (Object.hasOwn(user.values, id)) return "Manual";
  if (Object.hasOwn(custom.values, id) || Object.hasOwn(DEFAULTS, id) || supportsFormula(id)) return "Profile";
  const {source, expression} = inheritedRule(group, id);
  return /[a-zA-Z_]\w+/.test(expression) && !["True", "False"].includes(expression) ? "Auto" : source;
}
