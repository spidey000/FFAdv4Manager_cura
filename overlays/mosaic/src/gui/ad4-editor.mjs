import {allowed, LIMITS, validate} from "./ad4-presets.mjs";
import {FORMULA, owner, resetSetting, settingOrigin, supportsFormula} from "../settings/ad4-profile.mjs";

export function profileScope(id) {
  if (allowed("process").has(id)) return "process";
  if (allowed("material").has(id)) return "material";
  return null;
}

// Inspect Cura's nested wall, skin and support speeds, not just direct children.
// Initial layer speed has its own branch and can opt into the print formula.
export function printSpeedWarning(group) {
  const stack = group.containers.extruders[0];
  const speeds = group.definitions.printer.settings.speed.children;
  const fixed = [];
  function visit(id, setting) {
    const origin = settingOrigin(group, id);
    if ((origin === "Manual" || origin === "Profile") && stack.is_setting_enabled(id)) {
      fixed.push(`${setting.label} (${origin})`);
    }
    for (const child in setting.children) visit(child, setting.children[child]);
  }
  const children = speeds.speed_print.children;
  for (const id in children) visit(id, children[id]);
  visit("speed_layer_0", speeds.speed_layer_0);
  return fixed.length ? `Not following Print Speed: ${fixed.join(", ")}. Review in Expert.` : "";
}
const display = x => String(Number(x.toPrecision(8)));
// These density controls drive spacing, which is the value the engine reads.
// Explain an explicit override instead of silently ignoring the density.
const spacing = new Map([
  ["support_infill_rate", "support_line_distance"],
  ["support_roof_density", "support_roof_line_distance"],
  ["support_bottom_density", "support_bottom_line_distance"],
  ["infill_sparse_density", "infill_line_distance"],
]);

function read(input, descriptor) {
  if (descriptor.type === "bool") return input.checked;
  if (descriptor.type === "str" || descriptor.type === "enum") return input.value;
  if (descriptor.type === "[int]") {
    try { return JSON.parse(input.value); }
    catch { throw Error("Enter a list of integers, e.g. [45, 135]."); }
  }
  if (!input.value.trim() || !Number.isFinite(Number(input.value))) throw Error("Enter a number.");
  return Number(input.value);
}

// Only evaluate expressions from the pinned Cura definition, in the same
// MicroPython context as value and enabled. A warning must never block slicing.
export function checkBounds(stack, descriptor, value, automatic = false) {
  const evaluate = key => {
    const raw = descriptor[key];
    return typeof raw === "string" ? stack.resolve_py_expression(raw, true, stack.name) : raw;
  };
  const warningValue = evaluate("warning_value");
  const warning = warningValue != null && warningValue === value ? "Check this option for the current profile." : "";
  if (!["int", "float"].includes(descriptor.type)) return {warning};
  if (!Number.isFinite(value)) return {error: "A finite number is required."};
  // Cura's explicit no-lines result is zero, despite a minimum count of
  // one when zigzags exist. A manual zero count is still invalid.
  if (automatic && value === 0 && descriptor.id === "support_zag_skip_count" &&
      stack.resolve_setting("support_line_distance") === 0) return {min: 0};
  const [low, high] = LIMITS[descriptor.id] ?? [-Infinity, Infinity];
  const min = Math.max(low, evaluate("minimum_value") ?? -Infinity);
  const max = Math.min(high, evaluate("maximum_value") ?? Infinity);
  const unit = descriptor.unit ? " " + descriptor.unit : "";
  const result = {min, max, warning};
  // Cura's expression results can differ at the last floating point digit.
  const epsilon = 1e-9 * Math.max(1, Math.abs(value));
  if (value < min - epsilon) result.error = "Minimum " + display(min) + unit;
  else if (value > max + epsilon) result.error = "Maximum " + display(max) + unit;
  else {
    const warnMin = evaluate("minimum_value_warning"), warnMax = evaluate("maximum_value_warning");
    if (typeof warnMin === "number" && value < warnMin - epsilon)
      result.warning = "Recommended minimum " + display(warnMin) + unit;
    else if (typeof warnMax === "number" && value > warnMax + epsilon)
      result.warning = "Recommended maximum " + display(warnMax) + unit;
  }
  return result;
}

let editor;
export function requireValidSettings() {
  editor?.flush();
  if (editor?.error) throw Error(editor.error);
}

export function installEditor(group, sections, refresh, invalidate) {
  const stack = group.containers.extruders[0];
  const drafts = new Map(), pending = new Map();
  const status = document.getElementById("ad4-validation");
  let timer;

  function render() {
    let first = "";
    for (const row of sections.querySelectorAll(".setting[data-setting_id]")) {
      const id = row.dataset.setting_id, bar = row.firstElementChild;
      const input = bar.querySelector(".setting-value > [name]");
      const reset = bar.querySelector(".ad4-setting-reset");
      if (!input || !reset) continue;
      const descriptor = stack.resolve_setting_definition(id);
      const fixed = !profileScope(id);
      input.disabled = fixed;
      const {user, custom} = owner(group, id);
      const manual = Object.hasOwn(user.values, id), preset = Object.hasOwn(custom.values, id);
      const origin = fixed ? "Fixed" : settingOrigin(group, id);
      const source = bar.querySelector(".ad4-source");
      if (source.textContent !== origin) source.textContent = origin;
      if (row.dataset.source !== origin) row.dataset.source = origin;
      const draft = drafts.get(id);
      reset.disabled = fixed || !(manual || preset || draft || pending.has(id));
      reset.classList.toggle("changed", !reset.disabled);
      reset.title = fixed ? "Fixed by the Adventurer 4" : draft ? "Discard invalid entry" :
        manual && preset ? "Restore saved profile value" : "Restore inherited value";
      const message = row.querySelector(":scope > .ad4-validation");
      const enabled = row.dataset.is_enabled === "true";
      // Expert can inspect inactive values and their help without editing them.
      input.closest(".setting-value").inert = !enabled;
      let bounds = {};
      if (!fixed && enabled) {
        try {
          bounds = checkBounds(stack, descriptor, stack.resolve_setting(id), origin === "Auto");
          if (id === "speed_print") {
            const warning = printSpeedWarning(group);
            if (warning) bounds.warning = bounds.warning ? bounds.warning + " " + warning : warning;
          }
          const child = spacing.get(id);
          if (child && settingOrigin(group, child) !== "Auto") {
            const label = stack.resolve_setting_definition(child).label;
            bounds.warning = label + " is fixed. In Expert, reset it with ↺ to follow density.";
          }
        } catch { bounds = {error: "Could not evaluate Cura limits."}; }
      }
      if (input.type === "number") {
        for (const side of ["min", "max"]) {
          if (Number.isFinite(bounds[side])) input[side] = bounds[side];
          else input.removeAttribute(side);
        }
      }
      const error = draft || bounds.error || "";
      if (error && !first) first = descriptor.label + " — " + error;
      input.setCustomValidity(error);
      input.setAttribute("aria-invalid", String(Boolean(error)));
      message.hidden = !error && !bounds.warning;
      message.textContent = error || bounds.warning || "";
      message.classList.toggle("error", Boolean(error));
    }
    editor.error = first;
    status.hidden = !first;
    status.textContent = first ? "Fix before slicing: " + first : "";
  }

  function flush() {
    clearTimeout(timer);
    if (!pending.size) return;
    const before = [];
    for (const [id, {input, formula}] of pending) {
      try {
        const raw = formula ? FORMULA : read(input, stack.resolve_setting_definition(id));
        const value = validate(id, raw);
        const target = owner(group, id).user.values;
        before.push([id, target, target[id], input]);
        target[id] = value;
        drafts.delete(id);
        if (formula || document.activeElement !== input) input.removeAttribute("data-ad4-draft");
      } catch (error) {
        input.setAttribute("data-ad4-draft", "");
        drafts.set(id, error.message);
      }
    }
    pending.clear();
    try { refresh(); }
    catch (error) {
      // A mathematically invalid edit (e.g. a zero divisor) must not poison
      // the caches or propagate NaNs to a future slice.
      for (const [id, target, old, input] of before) {
        if (old === undefined) delete target[id];
        else target[id] = old;
        input.setAttribute("data-ad4-draft", "");
        drafts.set(id, "Cura cannot calculate this combination. Change it or reset.");
      }
      refresh();
      console.warn("Cura calculation rejected", error);
    }
  }

  function edit(event) {
    const input = event.target, id = input.name;
    if (!profileScope(id) || input.disabled) return;
    if (!pending.size) invalidate();
    input.setAttribute("data-ad4-draft", "");
    pending.set(id, {input});
    clearTimeout(timer);
    // Both input and change fire for a single toggle/select. Commit once on
    // change, allowing number fields to update live while the user is typing.
    if (event.type === "change") {
      input.removeAttribute("data-ad4-draft");
      flush();
      if (drafts.has(id)) input.setAttribute("data-ad4-draft", "");
    } else timer = setTimeout(flush, 150);
  }
  sections.addEventListener("input", edit, true);
  sections.addEventListener("change", edit, true);
  sections.addEventListener("focusout", ({target}) => {
    if (!target.hasAttribute("data-ad4-draft")) return;
    flush();
    if (!drafts.has(target.name)) target.removeAttribute("data-ad4-draft");
  });
  function discard(keys) {
    for (const id of keys) {
      pending.delete(id);
      drafts.delete(id);
    }
    for (const input of sections.querySelectorAll("[data-ad4-draft]"))
      if (keys.has(input.name)) input.removeAttribute("data-ad4-draft");
  }
  function reset(id) {
    if (!profileScope(id)) return;
    const invalid = drafts.has(id) || pending.has(id);
    discard(new Set([id]));
    invalidate();
    if (invalid) return refresh();
    const {user, custom} = owner(group, id);
    const target = Object.hasOwn(user.values, id) ? user.values : custom.values;
    const previous = target[id];
    resetSetting(group, id);
    try { refresh(); }
    catch {
      target[id] = previous;
      drafts.set(id, "Cannot restore this value with the current settings.");
      refresh();
    }
  }
  function followFormula(id) {
    if (!profileScope(id) || !supportsFormula(id)) return;
    invalidate();
    pending.set(id, {input: sections.querySelector('[name="' + id + '"]'), formula: true});
    flush();
  }
  editor = {render, flush, reset, discard, followFormula, error: ""};
  return editor;
}
