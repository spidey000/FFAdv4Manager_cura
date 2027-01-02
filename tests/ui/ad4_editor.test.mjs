import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {printSpeedWarning, profileScope} from "../../overlays/mosaic/src/gui/ad4-editor.mjs";
import {allowed, configureCatalog} from "../../overlays/mosaic/src/gui/ad4-presets.mjs";
import {FORMULA, captureProfile, owner, replaceProfile, resetSetting} from "../../overlays/mosaic/src/settings/ad4-profile.mjs";

const printer = JSON.parse(readFileSync(new URL(
  "../../vendor/mosaic-slicer/third_party/Cura/resources/definitions/fdmprinter.def.json", import.meta.url
)));
configureCatalog(printer);

function editorGroup() {
  const settings = {};
  function collect(children) {
    for (const id in children) {
      settings[id] = children[id];
      collect(children[id].children);
    }
  }
  collect(printer.settings.speed.children);
  collect(printer.settings.cooling.children);
  const stack = () => ({
    settings, active_profiles: {user: {values: {}}, custom: {values: {}, selected: {}}},
    resolve_setting_definition: id => settings[id], is_setting_enabled: id => id !== "speed_support",
  });
  return {definitions: {printer}, containers: {global: stack(), extruders: [stack()]}};
}

test("saving and resetting cooling from Speed leaves process edits intact", () => {
  const group = editorGroup();
  owner(group, "speed_print").user.values.speed_print = 50;
  owner(group, "cool_fan_speed").user.values.cool_fan_speed = 75;
  const type = profileScope("cool_fan_speed");
  assert.equal(type, "material");
  assert.deepEqual(captureProfile(group, allowed(type)), {cool_fan_speed: 75});
  replaceProfile(group, type, "", allowed(type), {});
  assert.deepEqual(captureProfile(group, allowed(type)), {});
  assert.equal(profileScope("speed_print"), "process");
  assert.deepEqual(captureProfile(group, allowed("process")), {speed_print: 50});
});

test("Print Speed identifies nested manual and saved overrides, not inherited or inactive speeds", () => {
  const group = editorGroup();
  replaceProfile(group, "process", "Draft", allowed("process"), {
    speed_layer_0: FORMULA, speed_wall_0: 25, speed_support: 30,
  });
  owner(group, "speed_infill").user.values.speed_infill = 50;
  const warning = printSpeedWarning(group);
  assert.match(warning, /Outer Wall Speed \(Profile\)/);
  assert.match(warning, /Infill Speed \(Manual\)/);
  resetSetting(group, "speed_wall_0");
  resetSetting(group, "speed_infill");
  assert.equal(printSpeedWarning(group), "");
});
