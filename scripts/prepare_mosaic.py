#!/usr/bin/env python3
"""Reproducibly replace legacy frontend with the pinned MosaicSlicer + overlays."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]
UP=ROOT/"vendor/mosaic-slicer"
DEST=ROOT/"frontend"
OV=ROOT/"overlays/mosaic"

def cache_bust_relative_assets(html, revision):
    """Add the UI revision to same-origin relative src/href references."""
    def bust(match):
        prefix, quote, url = match.group(1), match.group(2), match.group(3)
        if (not url or url.startswith(("//", "#"))
                or re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", url)):
            return match.group(0)
        path, fragment_sep, fragment = url.partition("#")
        separator = "&amp;" if "&amp;" in path else "&"
        path += (separator if "?" in path else "?") + "rev=" + revision
        return prefix + quote + path + fragment_sep + fragment + quote

    return re.sub(r"(?<![\w:-])((?:src|href)\s*=\s*)(['\"])(.*?)\2",
                  bust, html, flags=re.I)

def patch(path, old, new):
    target=DEST/path
    text=target.read_text(encoding="utf-8")
    if old not in text: raise RuntimeError("Mosaic upstream API changed: "+path)
    target.write_text(text.replace(old,new,1),encoding="utf-8")

def build():
    ui_demo = os.environ.get("AD4_UI_DEMO") == "1"
    if not (UP/"src/index.mjs").is_file():
        raise RuntimeError("Missing MosaicSlicer git submodule")
    if DEST.is_symlink(): raise RuntimeError("Refusing frontend symlink")
    shutil.rmtree(DEST,ignore_errors=True)
    DEST.mkdir()
    for d in ("src","public","styles","scripts"):
        shutil.copytree(UP/d,DEST/d)
    for f in ("package.json","webpack.config.js"):
        shutil.copy2(UP/f,DEST/f)
    (DEST/"third_party").symlink_to((UP/"third_party").resolve(),target_is_directory=True)
    for name in ("slicer.mjs", "ad4-last-slice.mjs"):
        shutil.copy2(OV/"src/gui"/name, DEST/"src/gui"/name)
    # Keep performant viewer code as tracked overlays, never edit generated frontend.
    for name in ("ad4-plate-layout.mjs", "ad4-plate-operations.mjs", "renderer.mjs", "parser.mjs", "ad4-gcode-geometry.mjs", "ad4-toolpath-colors.mjs", "ad4-layer-stack.mjs", "ad4-bevel-profile.mjs", "ad4-gpu-seams.mjs", "ad4-stl-worker-client.mjs"):
        shutil.copy2(OV/"src/gui/viewer"/name, DEST/"src/gui/viewer"/name)
    # MIT-licensed ThreeSlicer viewer only, never its AGPL slicer kernel.
    shutil.copytree(OV/"src/gui/viewer/ad4-three-slicer",
                    DEST/"src/gui/viewer/ad4-three-slicer")
    shutil.copy2(OV/"src/gui/viewer/ad4-three-slicer/LICENSE",
                 DEST/"public/three-slicer-viewer-LICENSE.txt")
    shutil.copy2(OV/"public/ad4-manager.js",DEST/"public/ad4-manager.js")
    shutil.copy2(OV/"public/ad4-stl-worker.js", DEST/"public/ad4-stl-worker.js")
    if ui_demo:
        shutil.copy2(OV/"public/ad4-ui-demo.js", DEST/"public/ad4-ui-demo.js")
        shutil.copy2(OV/"public/ad4-ui-demo.css", DEST/"public/ad4-ui-demo.css")
    for name in ("ad4-requests.js", "ad4-schedule.js", "ad4-manager-tools.js", "ad4-manager-tools.css", "ad4-live-job.js", "ad4-live-job.css"):
        shutil.copy2(OV/"public"/name, DEST/"public"/name)
    shutil.copy2(OV/"public/ad4.css",DEST/"public/ad4.css")
    shutil.copy2(OV/"public/ad4-settings.css",DEST/"public/ad4-settings.css")
    shutil.copy2(OV/"public/ad4-studio.css",DEST/"public/ad4-studio.css")
    shutil.copy2(OV/"public/ad4-studio.js",DEST/"public/ad4-studio.js")
    shutil.copy2(OV/"public/ad4-v3.js",DEST/"public/ad4-v3.js")
    shutil.copy2(OV/"public/ad4-printer-dashboard.js",DEST/"public/ad4-printer-dashboard.js")
    shutil.copy2(OV/"public/ad4-v3.css",DEST/"public/ad4-v3.css")
    shutil.copy2(OV/"public/ad4-slide-ruler.js",DEST/"public/ad4-slide-ruler.js")
    # Download exact full-resolution Benchy from the original creators and the
    # pinned read-only G-code preview used for independent 3D viewer testing.
    from fetch_demo_benchy import download_demo
    download_demo(DEST/"public")
    shutil.copy2(OV/"src/gui/ad4-presets.mjs",DEST/"src/gui/ad4-presets.mjs")
    shutil.copy2(ROOT/"server/ad4_limits.json", DEST/"src/gui/ad4_limits.json")
    patch("src/gui/ad4-presets.mjs", "../../../../server/ad4_limits.json", "./ad4_limits.json")
    shutil.copy2(OV/"src/settings/ad4-profile.mjs",DEST/"src/settings/ad4-profile.mjs")
    shutil.copy2(OV/"src/gui/ad4-editor.mjs",DEST/"src/gui/ad4-editor.mjs")
    shutil.copy2(OV/"src/gui/ad4-settings.mjs",DEST/"src/gui/ad4-settings.mjs")
    shutil.copy2(OV/"src/gui/ad4-setting-help.mjs",DEST/"src/gui/ad4-setting-help.mjs")
    shutil.copy2(OV/"src/gui/ad4-live-renderer.mjs",DEST/"src/gui/ad4-live-renderer.mjs")
    # Offline SettingsGuide content, pinned as a git submodule for reproducible builds.
    guide=ROOT/"vendor/settings-guide"
    if not (guide/"resources/articles/resolution/layer_height.md").is_file():
        raise RuntimeError("Missing SettingsGuide submodule; run git submodule update --init vendor/settings-guide")
    guide_dest=DEST/"public/settings-guide"
    guide_dest.mkdir(parents=True,exist_ok=True)
    shutil.copytree(guide/"resources/articles",guide_dest/"articles")
    shutil.copy2(guide/"LICENSE.md",guide_dest/"LICENSE.md")
    guide_articles={}
    for article in sorted((guide_dest/"articles").glob("*/*.md")):
        key=article.stem
        if key in guide_articles:
            raise RuntimeError("Duplicate SettingsGuide article id: "+key)
        guide_articles[key]=article.relative_to(guide_dest/"articles").as_posix()
    if len(guide_articles)<600:
        raise RuntimeError("SettingsGuide content unexpectedly incomplete")
    (guide_dest/"index.json").write_text(json.dumps({
        "source":"Ghostkeeper/SettingsGuide",
        "revision":"d7d700427b45743845f0eac8dceec575bee19332",
        "license":"AGPL-3.0",
        "article_count":len(guide_articles),
        "articles":guide_articles
    },sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")
    shutil.copy2(OV/"src/gui/ad4-icon-pack.mjs",DEST/"src/gui/ad4-icon-pack.mjs")
    webpack=DEST/"webpack.config.js"
    cfg=(UP/"webpack.config.js").read_text()
    marker=',\n  {\n    name: "curaengine_worker"'
    if marker not in cfg: raise RuntimeError("Cannot remove client-side Cura worker")
    webpack.write_text(cfg[:cfg.index(marker)]+"\n];\n")
    (DEST/"src/engine/index.mjs").write_text('export const backend="server";\n')
    pkg=DEST/"package.json"
    data=json.loads(pkg.read_text())
    data["name"]="ffadv4manager-mosaic"
    data["dependencies"].pop("@mosaicslicer/curaengine",None)
    data["dependencies"]["markdown-it"]="14.1.0"
    data["dependencies"]["lucide"]="1.62.0"
    pkg.write_text(json.dumps(data,indent=2)+"\n")
    with (DEST/"src/gui/index.mjs").open("a",encoding="utf-8") as stream:
        stream.write('\nexport * as slicer from "./slicer.mjs";\n')
        # Safe read-only model scene visibility for 3D and upload smoke tests.
        stream.write('\nexport * as model_viewer from "./viewer/model_viewer.mjs";\n')
        stream.write('\nexport * as renderer from "./viewer/renderer.mjs";\n')
    # This build is a website, including the GitHub Pages demo. Mosaic's
    # extension-only import is not safe just because chrome.runtime exists.
    patch("src/gui/index.mjs", 'import { check_for_stl } from "./file.mjs";\n', "")
    patch("src/gui/index.mjs", 'import * as utils from "../utils.mjs";\n\n', "")
    patch("src/gui/index.mjs", '''
  //hardcoded sleeps are bad practice usually,
  //but in this case there are some layout shifts with the three.js canvas that need to be hidden
  await utils.sleep(100);
  document.getElementById("loading").style.animation = "blur-out 0.25s";
  await utils.sleep(250);
  document.getElementById("loading").style.display = "none";

  check_for_stl();
''', "")
    patch("styles/index.scss", '@use "gcode_viewer";\n', "")
    sheet = DEST / "styles/index.scss"
    style = sheet.read_text()
    start = style.index("\n#loading {")
    end = style.index("\n#notifications {", start)
    sheet.write_text(style[:start] + style[end:])
    patch("src/gui/file.mjs", "export let stl_file_name = null;",
          '''export let stl_file_name = null;
export function restore_model_name(name) { stl_file_name = name; }''')
    with (DEST/"src/gui/index.mjs").open("a") as stream:
        stream.write('\nexport * as last_slice from "./ad4-last-slice.mjs";\n')
        stream.write('export * as saved_preview from "./viewer/gcode_viewer.mjs";\n')
    app_entry=DEST/"src/index.mjs"
    app_code=app_entry.read_text()
    app_code='import "./gui/ad4-live-renderer.mjs";\n'+app_code
    app_code=app_code.replace('import * as resources from "./resources.mjs";',
      'import * as resources from "./resources.mjs";\\nimport {install_ad4_features} from "./gui/ad4-settings.mjs";\\nimport {install_ad4_icon_pack} from "./gui/ad4-icon-pack.mjs";'.replace('\\n','\n'))
    app_code=app_code.replace('  console.log("Loaded GUI");', '''  install_ad4_features();
  // The separate AD4 shell module can finish before or after the Cura editor.
  if (!document.body.hasAttribute("data-ad4-shell-ready")) {
    if (document.readyState !== "complete")
      await new Promise(resolve => addEventListener("load", resolve, {once: true}));
    if (!document.body.hasAttribute("data-ad4-shell-ready"))
      throw Error("The AD4 Studio interface could not be loaded.");
  }
  document.body.dataset.ad4EditorState = "ready";
  document.getElementById("ad4-editor-startup").hidden = true;
  document.dispatchEvent(new Event("ad4:editor-ready"));
  console.log("Loaded GUI");''')
    # Replace the inline progress indicator with a recoverable error on failure.
    app_code=app_code.replace('main();', '''
install_ad4_icon_pack();
main().catch(error => {
  console.error("AD4 Studio startup failed", error);
  document.body.dataset.ad4EditorState = "failed";
  document.getElementById("ad4-editor-startup").hidden = true;
  const problem=document.createElement("aside");
  problem.id="ad4-startup-error";
  problem.setAttribute("role","alert");
  problem.style.cssText="position:fixed;z-index:200;inset:70px 14px auto;max-width:680px;margin:auto;padding:20px;background:#39282b;border:1px solid #e5a2a2;border-radius:13px;color:#fff;";
  const title=document.createElement("h2");
  title.textContent="Model editor could not start";
  const msg=document.createElement("p");
  msg.textContent=error?.message || String(error);
  const link=document.createElement("button");
  link.type="button";link.textContent="Reload editor";
  link.onclick=()=>location.reload();
  problem.append(title,msg,link);document.body.append(problem);
});
''')
    app_entry.write_text(app_code)
    # On a single-nozzle AD4, both 0 and Cura's automatic extruder (-1)
    # refer to the same nozzle. Only the presence of infill gates this option.
    patch("src/settings/definitions.mjs",
          "  printer.inheritance_chain = printer_inheritance;",
          """  printer.inheritance_chain = printer_inheritance;
  if (printer_id === "flashforge_adventurer4") {
    printer.overrides.infill_before_walls = {
      default_value: false,
      enabled: "infill_sparse_density > 0"
    };
  }""")
    settings=DEST/"src/settings/index.mjs"
    source=settings.read_text()
    start=source.index("export function apply_prefs() {")
    stop=source.index("export function export_prefs()",start)
    replacement="""export function apply_prefs() {
  prefs.active_printer = null;
  prefs.printers = {};
  loaded_printers.length = 0;
  const printer = load_container("flashforge_adventurer4");
  set_active_printer(printer);
  initializeAD4(printer);
  printer.update_settings();
}

"""
    settings.write_text('import {initializeAD4} from "./ad4-profile.mjs";\n'+source[:start]+replacement+source[stop:])
    # Keep upstream Cura expressions and aggregations. The AD4 override is
    # typed data, never a Python expression supplied by the editor or a file.
    patch("src/settings/containers.mjs", 'import * as utils from "../utils.mjs";',
          'import * as utils from "../utils.mjs";\nimport {ad4Override, FORMULA, supportsFormula} from "./ad4-profile.mjs";')
    patch("src/settings/containers.mjs", "    //we've run out of profiles to check on this container stack",
          """    if (profile_num === 0 && this.parent.printer_id === "flashforge_adventurer4"
        && this.parent.containers?.extruders[0]) {
      const override = ad4Override(this.parent, setting_id);
      if (override !== undefined) {
        const definition = this.resolve_setting_definition(setting_id);
        if (call_resolve && definition.resolve) return this.resolve_py_expression(definition.resolve, true, ctx);
        if (override === FORMULA && supportsFormula(setting_id))
          return this.resolve_value(definition.value, definition, call_resolve, ctx);
        return override;
      }
    }

    //we've run out of profiles to check on this container stack""")
    patch("src/settings/containers.mjs", "    return this.parent.containers.global.resolve_setting(key);",
          """    if (this.parent.printer_id === "flashforge_adventurer4")
      return this.parent.containers.extruders[0].resolve_setting(key);
    return this.parent.containers.global.resolve_setting(key);""")
    # A global expression can read the extruder while the global cache is
    # being populated. Clear both contexts first so neither sees a prior edit.
    patch("src/settings/containers.mjs", "      extruder_stack.clear_cache();\n", "")
    patch("src/settings/containers.mjs", "    global_stack.clear_cache();",
          """    global_stack.clear_cache();
    for (const stack of Object.values(this.containers.extruders)) stack.clear_cache();""")
    patch("src/settings/containers.mjs", "    return settings;\n  }\n\n  update_settings()",
          """    if (this.printer_id === "flashforge_adventurer4") {
      for (const key of ["material_bed_temperature", "material_bed_temperature_layer_0", "material_diameter"])
        settings["extruder.0"][key] = settings.global[key];
    }
    return settings;
  }

  update_settings()""")
    # AD4 delegates all edits to a single controller on #sections. Remove the
    # native per-field timer so it cannot overwrite a later preset or reset.
    editor = DEST/"src/gui/settings.mjs"
    code = editor.read_text()
    code = code[:code.index("  let input_callback =")] + code[code.index("  if (setting.children)"):]
    code = code[:code.index("function setting_changed(")] + code[code.index("export function update_values("):]
    editor.write_text(code)
    patch("src/gui/settings.mjs", "      setting_element.dataset.is_enabled = is_enabled;",
          """      setting_element.dataset.is_enabled = is_enabled;
      if (input_element.hasAttribute("data-ad4-draft")) continue;""")

    # Match the exact AD4 Studio UI accent for the unsliced STL model, while
    # keeping the G-code feature palette independent.
    model_file=DEST/"src/gui/viewer/model_viewer.mjs"
    model_code=model_file.read_text()
    model_code=model_code.replace(
      "  color: 0x1a5f5a,","  color: 0x20e37c,",1
    ).replace(
      "  emissive: 0x1a5f5a,","  emissive: 0x20e37c,"
    )
    model_file.write_text(model_code)

    # Adventurer 4 metadata omits exclude_materials. Upstream Mosaic assumes
    # it is always a list and crashes on undefined.includes().
    # Adventurer 4 has no upstream Cura build-plate mesh. A missing
    # metadata.platform previously caused a 404 and undefined.endsWith().
    # Render a geometrically correct 220 x 200 mm build plate instead.
    # Give the Studio two real G-code visibility bounds; no fake geometry.
    gcode_file=DEST/"src/gui/viewer/gcode_viewer.mjs"
    patch("src/gui/viewer/gcode_viewer.mjs",
          '''const layer_slider_container = document.getElementById("layer-slider");
const layer_slider = document.getElementById("layer-number");''',
          "let activeLayer = 0;")
    patch("src/gui/viewer/gcode_viewer.mjs", '''  if (gcode_mesh) {
    layer_slider_container.style.display = "block";
    return;
  }''', '''  if (gcode_mesh)
    return;''')
    patch("src/gui/viewer/gcode_viewer.mjs", '''  layer_slider_container.style.display = "block";
  layer_slider.max = parsed_data.length;
  layer_slider.value = parsed_data.length;''', "  activeLayer = layers.length;")
    patch("src/gui/viewer/gcode_viewer.mjs", '''
layer_slider.addEventListener("input", () => {
  if (!layers)
    return;
  for (let i in layers) {
    if (i <= parseInt(layer_slider.value))
      layers[i].visible = true;
    else
      layers[i].visible = false;
  }
});''', "")
    viewer_source=gcode_file.read_text()
    start=viewer_source.index("  for (let layer of parsed_data) {")
    stop=viewer_source.index("  let machine_settings =",start)
    viewer_source=viewer_source[:start]+"""
  // True MIT ThreeSlicer GPU renderer: 8-vertex mitered bead template,
  // Lambert face lighting, zero-cost layer range and 2/4 LOD.
  // G-code itself remains untouched and printable only through CuraEngine.
  const built = await buildGcodeLayers(parsed_data);
  mesh.add(built.mesh);
  if (generation !== previewGeneration) {
    mesh.userData.ad4Toolpath = built;
    disposeGcodeLayers(mesh);
    return;
  }
  mesh.userData.ad4Toolpath = built;
  mesh.userData.ad4RangeDetail = createRangeDetail(mesh,built,source_gcode,parsed_data,renderer.invalidate);
  layers = built.layers;
  globalThis.__AD4_GCODE_CATEGORIES__ = built.categories;
  globalThis.AD4GcodePreviewStats = {
    sourceSegments: built.segmentCount,
    displayedSegments: built.displayed,
    solidSegments: built.solidSegments,
    solidPreview: built.solidPreview,
    threeSlicerViewer: built.threeSlicerViewer,
    gpuInstanced: built.gpuInstanced,
    instanceBytes: built.instanceBytes,
    minLayerHeight: Math.min(...built.layerHeights),
    maxLayerHeight: Math.max(...built.layerHeights),
    simplified: parsed_data.samplingStride > 1
  };
  renderer.invalidate();
""" + viewer_source[stop:]
    gcode_file.write_text(
        'import {buildGcodeLayers, createRangeDetail, disposeGcodeLayers} from "./ad4-gcode-geometry.mjs";\n'
        'import {colorForToolpathType} from "./ad4-toolpath-colors.mjs";\n'
        + viewer_source
    )
    patch("src/gui/viewer/gcode_viewer.mjs",
          "  scene.remove(gcode_mesh);\n  gcode_mesh = null;\n  layers = [];",
          "  scene.remove(gcode_mesh);\n  gcode_mesh.userData.ad4RangeDetail?.dispose();\n  disposeGcodeLayers(gcode_mesh);\n"
          "  gcode_mesh = null;\n  layers = [];\n  activeLayer = 0;\n"
          "  globalThis.AD4GcodePreviewStats = null;\n  renderer.invalidate();")

    gcode_file.write_text(gcode_file.read_text()+"""
// AD4 layer controls render through a single ThreeSlicer instanced mesh.
globalThis.AD4GCodePreview = {
  get handle(){return gcode_mesh?.userData?.ad4Toolpath||null},
  get count(){return layers.length},
  get activeLayer(){return activeLayer},
  get bounds(){
    if(!gcode_mesh)return null;
    const box=new THREE.Box3().setFromObject(gcode_mesh);
    return {min:box.min.toArray(),max:box.max.toArray()};
  },
  get types(){return [...new Set([...(globalThis.__AD4_GCODE_CATEGORIES__||[]), ...(this.handle?.categories||[])])].sort()},
  get detailed(){return this.handle?.detailed===true},
  colorForType(type){return colorForToolpathType(type)},
  get renderedColors(){
    return Object.fromEntries(this.types.map(t=>[t,colorForToolpathType(t)]));
  },
  get hiddenTypes(){return this.handle?.hiddenTypes||new Set()},
  get viewMode(){return this.handle?.viewMode||"feature"},
  get moveCount(){
    const data=this.handle?.handle?.data;
    if(!data)return 0;
    const top=Math.min(data.layerCount-1,Math.max(0,activeLayer-1));
    return data.movePrefix[top+1]-data.movePrefix[top];
  },
  setMoveRange(at){
    const selected=Math.min(this.count-1,Math.max(0,activeLayer-1));
    const result=this.handle?.showMove(at,selected);
    renderer.invalidate();
    return result;
  },
  setViewMode(mode){this.handle?.setViewMode(mode);renderer.invalidate()},

  get threeSlicerStats(){
    const h=this.handle, data=h?.handle?.data;
    if(!data)return null;
    const mesh=h.handle.mesh;
    return {segments:data.nSeg,layers:data.layerCount,
      vertices:mesh.geometry.getAttribute("tpl").count,
      indices:mesh.geometry.index.count,
      instances:mesh.geometry.instanceCount,
      drawMeshes:1,lod:h.handle.lodLevel(),
      instanceBytes:h.instanceBytes,
      hasNaN:data.hasNaN,
      shader:mesh.material.isRawShaderMaterial};
  },
  get solidMeshStats(){
    const data=this.handle?.handle?.data;
    if(!data)return {indexed:0,solid:0,minThickness:0,maxThickness:0};
    const heights=data.meta.vHeight;
    let min=Infinity,max=0;
    for(let i=0;i<heights.length;i++){
      min=Math.min(min,heights[i]);max=Math.max(max,heights[i]);
    }
    return {indexed:1,solid:1,minThickness:min===Infinity?0:min,maxThickness:max};
  },
  setTypeVisible(type,visible){
    this.handle?.setTypeVisible(type,visible);
    renderer.invalidate();
  },
  refreshTypes(){renderer.invalidate()},
  setRange(from,to){
    const a=Math.max(1,Math.min(layers.length,Math.round(Number(from)||1)));
    const b=Math.max(a,Math.min(layers.length,Math.round(Number(to)||1)));
    const detail=gcode_mesh?.userData?.ad4RangeDetail;
    if(detail)detail.setRange(a-1,b-1);
    else this.handle?.setRange(a-1,b-1);
    activeLayer=b;
    renderer.invalidate();
    return {from:a,to:b,count:layers.length};
  },
  updateLod(camera,height){if(!this.detailed)this.handle?.updateLod(camera,height)}
};
""")
    patch("src/gui/viewer/gcode_viewer.mjs", """  mesh.position.set(
    -machine_settings.machine_width.default_value / 2,
    0,
    machine_settings.machine_width.default_value / 2
  );""", """  // Native AD4 slices use a bed-centered origin. Apply an offset only for
  // machines whose G-code origin is at the corner, using resolved dimensions.
  const stack=active_containers.containers.global;
  const centered=stack.resolve_setting("machine_center_is_zero");
  mesh.position.set(
    centered ? 0 : -stack.resolve_setting("machine_width") / 2,
    0,
    centered ? 0 : stack.resolve_setting("machine_depth") / 2
  );""")

    # An external 3DBenchy toolpath was sliced for a different printer bed;
    # center ONLY its visualization in static Pages. Do not mutate G-code.
    patch("src/gui/viewer/gcode_viewer.mjs",
          "  mesh.rotation.set(-Math.PI / 2, 0, 0);",
          """  mesh.rotation.set(-Math.PI / 2, 0, 0);
  if (globalThis.__AD4_STATIC_PREVIEW__ && globalThis.AD4DemoBenchyLoaded) {
    let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
    for (const layer of parsed_data) for (const point of layer) {
      if (point.type !== "print") continue;
      const p=point.vector;
      minX=Math.min(minX,p.x);maxX=Math.max(maxX,p.x);
      minY=Math.min(minY,p.y);maxY=Math.max(maxY,p.y);
    }
    if (Number.isFinite(minX) && Number.isFinite(minY)) {
      mesh.position.x=-(minX+maxX)/2;
      mesh.position.z=(minY+maxY)/2;
    }
  }""")

    patch("src/gui/viewer/viewer.mjs",
          '    let res = await fetch("resources/meshes/" + model_filename);',
          """    if (!model_filename) {
      buildplate_mesh = new THREE.Mesh(new THREE.BoxGeometry(220, 1, 200), buildplate_material);
      buildplate_mesh.position.set(0, -0.5, 0);
      scene.add(buildplate_mesh);
      const bedSize = new THREE.Vector3(220, 1, 200);
      const shell = new THREE.Mesh(new THREE.BoxGeometry(bedSize.x, 0.5, bedSize.z), buildplate_shell_material);
      shell.position.y = -1.25;
      scene.add(shell);
      const axes = new AxesBoxesGroup(20);
      axes.position.set(-110, 0.1, 100);
      scene.add(axes);
      return;
    }
    let res = await fetch("resources/meshes/" + model_filename);""")
    # Also fix Mosaic's square default build-volume outline: AD4 is 220x200.
    patch("src/gui/viewer/viewer.mjs",
          """    machine_settings.machine_width.default_value,
    machine_settings.machine_height.default_value,
    machine_settings.machine_width.default_value""",
          """    machine_settings.machine_width.default_value,
    machine_settings.machine_height.default_value,
    machine_settings.machine_depth.default_value""")
    patch("src/gui/viewer/viewer.mjs",
          "  gridHelperBig.position.y += 0.01;",
          """  gridHelperBig.position.y += 0.01;
  gridHelperSmall.scale.z = machine_settings.machine_depth.default_value / machine_settings.machine_width.default_value;
  gridHelperBig.scale.z = machine_settings.machine_depth.default_value / machine_settings.machine_width.default_value;""")
    patch("src/settings/containers.mjs",
          "let excluded_materials = this.parent_meta.exclude_materials;",
          "let excluded_materials = this.parent_meta.exclude_materials ?? [];")
    patch("src/gui/options.mjs","filament_name.innerText = material_name;",
          'filament_name.innerText = "Artillery PLA Basic";')
    # The GPU must repaint when drag transforms change a heavy mesh; do not
    # fall back to the old continuous 60 FPS render loop.
    patch("src/gui/viewer/model_viewer.mjs",
          "model_controls.enabled = false;",
          "model_controls.enabled = false;\nmodel_controls.addEventListener('change', renderer.invalidate);")
    # Upstream only removes the Three.js mesh but leaves it registered; fix
    # both the scene bookkeeping and stale imported filename at the source.
    patch("src/gui/viewer/model_viewer.mjs",
          "    scene.remove(models[focused].mesh);\n    delete interactions.scene_objects[focused];\n    focused = null;",
          """    remove_model(focused);
    focused = null;
    clear_slice_state();
    notify_models_changed();""")
    patch("src/gui/file.mjs",
          "export let stl_file_name = null;",
          "export let stl_file_name = null;\n"
          "document.addEventListener('ad4:models-changed', event => {\n"
          "  if (event.detail.count === 0) stl_file_name = null;\n"
          "});")
    # Expose stable named model operations to the mobile model-list UI.
    # They operate on Mosaic's authoritative registry and selection, not a
    # second, disconnected UI-side collection.
    patch("src/gui/file.mjs",
          "    stl_file_name = reader.file_name;\n",
          "")
    patch("src/gui/file.mjs",
          '    load_model(array_buffer, stl_file_name.endsWith(".stl") ? "stl" : "3mf");',
          '    Promise.resolve(load_model(array_buffer, reader.file_name.toLowerCase().endsWith(".stl") ? "stl" : "3mf", reader.file_name))\n'
          '      .then(mesh => { if (mesh) stl_file_name = reader.file_name; })\n'
          '      .catch(error => document.dispatchEvent(new CustomEvent("ad4:viewer-error",\n'
          '        {detail:{code:"MODEL_LOAD_FAILED",message:"Could not load “"+reader.file_name+"”: "+error.message}})));\n')
    patch("src/gui/viewer/model_viewer.mjs",
          'export function load_model(raw_data, model_type) {',
          '''export async function load_model(raw_data, model_type, file_name = "") {
  const mesh = await parse_model(raw_data, model_type);
  if (mesh) return register_model(mesh, raw_data, file_name);
}

// Restoring a job must not touch the live plate until verification finishes.
export async function parse_model(raw_data, model_type) {''')
    patch("src/gui/viewer/model_viewer.mjs",
          'import * as THREE from "three";',
          'import * as THREE from "three";\n'
          'import {parseStlGeometry} from "./ad4-stl-worker-client.mjs";')
    patch("src/gui/viewer/model_viewer.mjs",
          '      viewer.stl_loader.parse(raw_data),',
          '      await parseStlGeometry(raw_data, viewer.stl_loader),')
    patch("src/gui/viewer/model_viewer.mjs",
          '  models[mesh.uuid] = {\n    mesh: mesh,\n    data: raw_data\n  };',
          '  mesh.name = file_name || ("Model " + (Object.keys(models).length + 1));\n'
          '  models[mesh.uuid] = {\n    mesh: mesh,\n    data: raw_data,\n'
          '    name: mesh.name\n  };')
    patch("src/gui/viewer/model_viewer.mjs",
          '  focus_stl(mesh.uuid);\n\n  let sceneobj',
          "  if (notify) {\n"
          "    focus_stl(mesh.uuid);\n"
          "    notify_models_changed();\n"
          "  }\n\n"
          "  let sceneobj")
    # Hidden models remain part of the exported slicing geometry even if
    # a future STLExporter starts honoring the source mesh's visible flag.
    patch("src/gui/viewer/model_viewer.mjs",
          "    let mesh = models[model].mesh.clone();",
          "    let mesh = models[model].mesh.clone();\n    mesh.visible = true;")
    # Always register a loaded STL/3MF, even outside the bed or overlapping.
    # Validation only prevents Slice and STL export, never further editing.
    patch("src/gui/viewer/model_viewer.mjs",
          "  scene.add(mesh);\n\n  mesh.name =",
          "  return mesh;\n}\n\n"
          "function register_model(mesh, raw_data, file_name, notify = true) {\n"
          "  ad4Plate.acceptNewModel(mesh, file_name);\n"
          "  scene.add(mesh);\n\n  mesh.name =")
    patch("src/gui/viewer/model_viewer.mjs",
          "export function export_stl() {\n",
          "export function export_stl() {\n"
          """  if (!ad4Plate.isValid()) throw new Error('Cannot slice overlapping or out-of-bounds models');
  return serialize_stl(models);
}

export function export_saved_stl(records) {
  const result = ad4Plate.check(records.map(record => record.mesh));
  if (!result.valid) throw new Error(result.reason);
  return serialize_stl(records);
}

function serialize_stl(models) {
""")
    # Mosaic's native Move inputs assign HTML input.value (a STRING) to
    # Three.Vector3 coordinates. Coerce to numbers, especially important when
    # an intentionally out-of-bounds STL is edited back into the bed.
    patch("src/gui/viewer/transform_menu.mjs",
          "models[focused].mesh.position.x = movement_x_value.value;",
          "models[focused].mesh.position.x = Number(movement_x_value.value);")
    patch("src/gui/viewer/transform_menu.mjs",
          "models[focused].mesh.position.z = movement_y_value.value;",
          "models[focused].mesh.position.z = Number(movement_y_value.value);")
    patch("src/gui/viewer/transform_menu.mjs",
          "get_half_height(models[focused].mesh) + parseInt(movement_z_value.value);",
          "get_half_height(models[focused].mesh) + Number(movement_z_value.value);")
    patch("src/gui/viewer/transform_menu.mjs",
          "models[focused].mesh.position.y = movement_z_value.value + get_half_height(models[focused].mesh);",
          "models[focused].mesh.position.y = Number(movement_z_value.value) + get_half_height(models[focused].mesh);")
    # Numeric Z editing must not invoke an undefined drop_model() or
    # automatically reject movement below the bed; that is a Slice warning.
    patch("src/gui/viewer/transform_menu.mjs",
          "  drop_model();\n  movement_z_value.value",
          "  movement_z_value.value")
    # Validate import parameters before creating expensive geometry. FileReader
    # and worker exceptions are announced to the same viewport error surface.
    patch("src/gui/file.mjs",
          "export function load_file(file) {\n",
          '''export function load_file(file) {
  if (!file || !/\\.(stl|3mf)$/i.test(file.name || "")) {
    document.dispatchEvent(new CustomEvent("ad4:viewer-error",{
      detail:{code:"FILE_UNSUPPORTED",message:"Select an STL or 3MF file."}
    }));
    return;
  }
  if (file.size > 250 * 1024 * 1024) {
    document.dispatchEvent(new CustomEvent("ad4:viewer-error",{
      detail:{code:"FILE_TOO_LARGE",message:"Model exceeds the 250 MB import limit."}
    }));
    return;
  }
''')
    patch("src/gui/file.mjs",
          "  reader.readAsArrayBuffer(file);",
          '''  reader.onerror = () => document.dispatchEvent(new CustomEvent("ad4:viewer-error",{
    detail:{code:"FILE_READ_FAILED",message:"Cannot read “"+file.name+"” from device storage."}
  }));
  reader.readAsArrayBuffer(file);''')
    patch("src/gui/viewer/gcode_viewer.mjs",
          "export function clear_gcode() {",
          '''let savedPreview = null;
let previewGeneration = 0;

// A recovered toolpath is a read-only viewer source, not exported_gcode.
export function set_saved_preview(record) {
  clear_gcode();
  savedPreview = record;
}
document.addEventListener("ad4:slice-progress", event => {
  if (event.detail?.stage === "Uploading model") set_saved_preview(null);
});

export function clear_gcode() {
  previewGeneration++;''')
    patch("src/gui/viewer/gcode_viewer.mjs",
          "  if (!exported_gcode) {",
          "  if (!savedPreview?.text && !exported_gcode) {")
    patch("src/gui/viewer/gcode_viewer.mjs",
          '  const centered=stack.resolve_setting("machine_center_is_zero");\n  mesh.position.set(\n    centered ? 0 : -stack.resolve_setting("machine_width") / 2,\n    0,\n    centered ? 0 : stack.resolve_setting("machine_depth") / 2\n  );',
          '''  const centered = restored?.centered ?? stack.resolve_setting("machine_center_is_zero");
  const width = restored?.width ?? stack.resolve_setting("machine_width");
  const depth = restored?.depth ?? stack.resolve_setting("machine_depth");
  mesh.position.set(centered ? 0 : -width / 2, 0, centered ? 0 : depth / 2);''')
    # Report toolpath failures in the SAME warning spot as model errors; never
    # silently leave an empty layer scene following a failed parser promise.
    patch("src/gui/viewer/gcode_viewer.mjs",
          "  let parsed_data = await gcode.parse(exported_gcode);",
          '''  const generation = previewGeneration;
  const restored = savedPreview;
  const source_gcode = restored?.text ?? exported_gcode;
  let parsed_data;
  try {
    parsed_data = await gcode.parse(source_gcode);
    if (generation !== previewGeneration) return;
    if (!Array.isArray(parsed_data) || !parsed_data.length)
      throw Error("The toolpath contains no printable layers");
    document.dispatchEvent(new CustomEvent("ad4:viewer-recovered",{
      detail:{code:"GCODE_PARSE_FAILED"}
    }));
  } catch (error) {
    if (generation !== previewGeneration) return;
    document.dispatchEvent(new CustomEvent("ad4:viewer-error",{
      detail:{code:"GCODE_PARSE_FAILED",
        message:"Cannot display G-code layers: "+(error?.message || String(error))}
    }));
    return;
  }''')
    patch("src/gui/viewer/gcode_viewer.mjs",
          '    notify("No G-Code to show", "Slice a model to generate G-Code");',
          '''    notify("No G-Code to show", "Slice a model to generate G-Code");
    document.dispatchEvent(new CustomEvent("ad4:viewer-error",{
      detail:{code:"GCODE_MISSING",message:"There is no G-code yet. Slice a model first."}
    }));''')
    patch("src/gui/viewer/gcode_viewer.mjs",
          "    show_gcode_viewer();",
          '''    const generation = ++previewGeneration;
    document.dispatchEvent(new CustomEvent("ad4:preview-progress", {detail: {busy: !gcode_mesh}}));
    show_gcode_viewer().catch(error => {
      if (generation !== previewGeneration) return;
      document.dispatchEvent(new CustomEvent("ad4:viewer-error",{
        detail:{code:"LAYER_RENDER_FAILED",
          message:"Unable to build layer preview: "+(error?.message || String(error))}
      }));
    }).finally(() => {
      if (generation === previewGeneration) {
        document.dispatchEvent(new CustomEvent("ad4:preview-progress", {detail: {busy: false}}));
      }
    });''')
    patch("src/gui/viewer/gcode_viewer.mjs",
          '    layer_slider_container.style.display = "none";\n  }\n});',
          '''    previewGeneration++;
    document.dispatchEvent(new CustomEvent("ad4:preview-progress", {detail: {busy: false}}));
  }
});''')
    model_source = DEST / "src/gui/viewer/model_viewer.mjs"
    model_source.write_text(model_source.read_text() + """
// Install plate rules in Mosaic's real model registry, not in the visual shell.
import {installPlateOperations} from "./ad4-plate-operations.mjs";
const ad4Plate = installPlateOperations({
  models, scene, interactions, controls:model_controls, renderer,
  focusModel:focus_stl, updateOverlays:update_overlays,
  clearSliceState:clear_slice_state
});
ad4Plate.setFocusedGetter(()=>focused);
export const ad4_auto_arrange = () => ad4Plate.arrange();
export const ad4_clone_selected = () => ad4Plate.cloneSelected();
export const ad4_plate_valid = () => ad4Plate.isValid();
export const ad4_plate_status = () => ad4Plate.status();
export const ad4_begin_transform = () => ad4Plate.beginTransform();
export const ad4_commit_transform = () => ad4Plate.commitTransform();

function notify_models_changed() {
  document.dispatchEvent(new CustomEvent('ad4:models-changed', {detail:{count:Object.keys(models).length}}));
}

function remove_model(focused) {
  scene.remove(models[focused].mesh);
  // Clones share their source geometry.
  if (!Object.values(models).some(m => m.mesh !== models[focused].mesh &&
      m.mesh.geometry === models[focused].mesh.geometry))
    models[focused].mesh.geometry.dispose();
  models[focused].mesh.material.dispose();
  renderer.invalidate();
  delete interactions.scene_objects[focused];
  delete models[focused];
}

// Public model-list operations, bound to Mosaic's own selected mesh.
export function ad4_select_model(uuid) {
  if (!Object.prototype.hasOwnProperty.call(models, uuid)) return false;
  if (focused !== uuid) focus_stl(uuid);
  return true;
}
export function ad4_set_model_visible(uuid, visible) {
  const model = models[uuid];
  if (!model) return false;
  model.mesh.visible = Boolean(visible); // export_stl() still includes all models.\n  renderer.invalidate();
  if (!visible && focused === uuid && model_controls.enabled) {
    model_controls.detach();
    scene.remove(model_controls.getHelper());
    model_controls.enabled = false;
  }
  return true;
}
export function ad4_delete_model(uuid) {
  if (!Object.prototype.hasOwnProperty.call(models, uuid)) return false;
  if (focused !== uuid) focus_stl(uuid);
  if (model_controls.enabled) {
    model_controls.detach();
    scene.remove(model_controls.getHelper());
    model_controls.enabled = false;
  }
  delete_model(); // existing source-patched deletion also prunes the registry.
  return true;
}

// Keep original meshes and their GPU resources until the entire job is active.
export function replace_models(records, activate) {
  const previous = Object.keys(models);
  const selection = focused;
  try {
    for (const {mesh, data, name} of records) register_model(mesh, data, name, false);
    focus_stl(records.at(-1).mesh.uuid);
    activate();
  } catch (error) {
    unfocus_stl();
    for (const {mesh} of records) if (models[mesh.uuid]) remove_model(mesh.uuid);
    if (selection) focus_stl(selection);
    throw error;
  }
  for (const uuid of previous) remove_model(uuid);
  notify_models_changed();
}
""")
    # Network failures/cancellations must restore the Slice button instead of
    # leaving MosaicSlicer's progress state stuck indefinitely.
    actions=DEST/"src/gui/actions.mjs"
    action_code='import {requireValidSettings} from "./ad4-editor.mjs";\n'+actions.read_text()
    start='  let slice_info = await slicer.slice(export_stl(), (progress) => {'
    finish='  set_active_state(slice_export_div);\n});'
    if start not in action_code or finish not in action_code or '  set_active_state(slice_progress_div);' not in action_code:
        raise RuntimeError("Mosaic slice button implementation changed")
    action_code=action_code.replace(
        '  set_active_state(slice_progress_div);',
        '  try {\n  requireValidSettings();\n  set_active_state(slice_progress_div);', 1)
    action_code=action_code.replace(start,
        '''  const modelSnapshot = Object.values(models).map(({mesh, data, name}) => ({
    name, type: name.toLowerCase().endsWith(".3mf") ? "3mf" : "stl", data,
    position: mesh.position.toArray(),
    rotation: [mesh.rotation.x, mesh.rotation.y, mesh.rotation.z, mesh.rotation.order],
    scale: mesh.scale.toArray(),
  }));
  const prefsSnapshot = structuredClone(active_containers.export_prefs());
  let slice_info = await slicer.slice(export_stl(), stl_file_name, (progress) => {''', 1)
    action_code=action_code.replace(
        '  });\n  gcode_time_estimate.innerText = slice_info.time_estimate;',
        '  }, modelSnapshot, prefsSnapshot);\n  gcode_time_estimate.innerText = slice_info.time_estimate;', 1)
    if '}, modelSnapshot, prefsSnapshot);' not in action_code:
        raise RuntimeError("Mosaic slice callback changed")
    action_code=action_code.replace(finish,
        '  set_active_state(slice_export_div);\n'
        '  document.dispatchEvent(new Event("ad4:new-slice-ready"));\n'
        '  } catch (error) {\n'
        '    if (error?.name === "AbortError") return;\n'
        '    clear_slice_state();\n'
        '    document.dispatchEvent(new CustomEvent("ad4:viewer-error",{\n'
        '      detail:{code:"SLICE_FAILED",message:error?.message || String(error)}\n'
        '    }));\n'
        '  }\n'
        '});', 1)
    # The percentage must come from CuraEngine, not a simulated timer.
    action_code=action_code.replace(
        '  slice_progress_bar.style.width = "0%";',
        '''  slice_progress_bar.style.width = "0%";
  slice_progress_bar.setAttribute("role", "progressbar");
  slice_progress_bar.setAttribute("aria-label", "CuraEngine slicing progress");
  slice_progress_bar.setAttribute("aria-valuemin", "0");
  slice_progress_bar.setAttribute("aria-valuemax", "100");''', 1)
    action_code=action_code.replace(
        '    slice_progress_bar.style.width = `${progress * 100}%`;',
        '''    if (Number.isFinite(progress)) {
      const value = Math.round(progress * 100);
      slice_progress_bar.style.width = value + "%";
      slice_progress_bar.setAttribute("aria-valuenow", String(value));
      slice_progress_bar.classList.remove("ad4-indeterminate");
    } else {
      slice_progress_bar.removeAttribute("aria-valuenow");
      slice_progress_bar.classList.add("ad4-indeterminate");
    }''', 1)
    if 'classList.add("ad4-indeterminate")' not in action_code:
        raise RuntimeError("Mosaic progress bar callback changed")
    actions.write_text(action_code)
    # Stamp the UI with the source revision actually being compiled, not the
    # running Python backend's version. Source installations without git still
    # show the independently maintained UI semantic version.
    frontend_js = DEST / "public/ad4-v3.js"
    revision = os.environ.get("GITHUB_SHA", "")
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", revision):
        try:
            result = subprocess.run(["git", "rev-parse", "--verify", "HEAD"],
                                    cwd=ROOT, capture_output=True, text=True,
                                    timeout=3, check=False)
            revision = result.stdout.strip() if result.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            revision = ""
    revision = revision[:8] if re.fullmatch(r"[0-9a-fA-F]{7,40}", revision) else "unavailable"
    frontend_source = frontend_js.read_text(encoding="utf-8")
    if frontend_source.count("__AD4_FRONTEND_REV__") != 1:
        raise RuntimeError("Missing unique frontend revision placeholder")
    frontend_js.write_text(frontend_source.replace("__AD4_FRONTEND_REV__", revision),
                           encoding="utf-8")
    patch("public/index.html", '''
    <div class="fullscreen" id="loading">
      <div class="flex-spacer"></div>
      <h1><img src="img/logo.svg">MosaicSlicer</h1>
      <p>Loading...</p>
      <div class="flex-spacer"></div>
    </div>
''', "")
    patch("public/index.html", """
        <div id="layer-slider">
          <input type="range" id="layer-number">
        </div>
""", "")
    patch("public/index.html", "<title>MosaicSlicer</title>", "<title>AD4 Studio</title>")
    patch("public/index.html", "<body>", '<body data-ad4-editor-state="loading">')
    patch("public/index.html", '<div id="viewer">\n',
          '<div id="viewer">\n        <p id="ad4-editor-startup" role="status">Preparing the model editor…</p>\n')
    html=DEST/"public/index.html"
    source=html.read_text()
    if "</body>" not in source or "<h1>MosaicSlicer</h1>" not in source:
        raise RuntimeError("Unexpected Mosaic HTML")
    source=source.replace("<h1>MosaicSlicer</h1>","<h1>AD4 Studio</h1>")
    source=source.replace('id="stl-file" accept=".stl"', 'id="stl-file" accept=".stl,.3mf"')
    source=source.replace('<link rel="stylesheet" href="main.css">',
          '<link rel="stylesheet" href="main.css"><link rel="stylesheet" href="ad4.css"><link rel="stylesheet" href="ad4-settings.css"><link rel="stylesheet" href="ad4-studio.css"><link rel="stylesheet" href="ad4-v3.css">')
    source=source.replace('<div class="flex-spacer"></div>\n      <a class="info-link"',
          '<div class="flex-spacer"></div>\n      <button id="ad4-open-manager" type="button" aria-label="Open Adventurer 4 printer manager">AD4 · Printer</button>\n      <a class="info-link"',1)
    dialog="""<dialog id="ad4-manager" aria-label="Adventurer 4 printer manager">
  <header class="ad4-head">
    <div><h2>Adventurer 4</h2><small>Authenticated LAN printer controls</small></div>
    <button type="button" id="ad4-close-manager" aria-label="Close printer manager">×</button>
  </header>
  <p id="ad4-manager-status" role="status" aria-live="polite">Connecting to printer…</p>
  <div class="ad4-grid">
    <div class="ad4-stat"><span>Machine</span><strong id="ad4-machine">—</strong></div>
    <div class="ad4-stat"><span>Nozzle</span><strong id="ad4-nozzle">—</strong></div>
    <div class="ad4-stat"><span>Bed</span><strong id="ad4-bed">—</strong></div>
    <div class="ad4-stat"><span>Progress</span><strong id="ad4-progress">—</strong></div>
    <div class="ad4-stat"><span>Layer (if reported)</span><strong id="ad4-layer">—</strong></div>
    <div class="ad4-stat"><span>Current file</span><strong id="ad4-file">—</strong></div>
  </div>
  <section class="ad4-section">
    <h3>Print controls</h3>
    <div class="ad4-tools">
      <button id="ad4-refresh">Refresh</button><button id="ad4-discover">Discover</button>
      <button id="ad4-pause">Pause</button><button id="ad4-resume">Resume</button>
      <button id="ad4-cancel" class="ad4-destructive">Cancel print</button>
    </div>
    <div id="ad4-fan-controls" class="ad4-printer-fan-controls" role="group" aria-label="Fan controls">
      <div class="ad4-printer-fan-group"><span class="ad4-printer-fan-name">Layer fan</span><button id="ad4-fan_on" type="button" aria-label="Turn layer fan on">On</button><button id="ad4-fan_off" type="button" aria-label="Turn layer fan off">Off</button></div>
      <div class="ad4-printer-fan-group"><span class="ad4-printer-fan-name">Chamber fan</span><button id="ad4-chamber_fan_on" type="button" aria-label="Turn chamber fan on">On</button><button id="ad4-chamber_fan_off" type="button" aria-label="Turn chamber fan off">Off</button></div>
    </div>
    <div id="ad4-light-controls" class="ad4-printer-fan-controls" role="group" aria-label="Light controls">
      <div class="ad4-printer-fan-group"><span class="ad4-printer-fan-name">Extruder light</span><button id="ad4-light_on" type="button" aria-label="Turn extruder light on">On</button><button id="ad4-light_off" type="button" aria-label="Turn extruder light off">Off</button></div>
    </div>
  </section>
  <section class="ad4-section">
    <div class="ad4-section-title"><h3>Printer files</h3><button id="ad4-refresh-files">Refresh files</button></div>
    <div class="ad4-file-filters">
      <label>Sort <select id="ad4-file-sort"><option value="date" selected>Date · newest first</option><option value="name">Name</option><option value="duration">Duration · shortest first</option></select></label>
      <label>Per page <select id="ad4-page-size"><option>5</option><option selected>10</option><option>20</option></select></label>
    </div>
    <div id="ad4-file-list" class="ad4-file-list" aria-label="Stored printer files"></div>
    <div class="ad4-pagination"><button type="button" id="ad4-files-prev" aria-label="Previous page">Previous</button><span id="ad4-files-page">0 / 0</span><button type="button" id="ad4-files-next" aria-label="Next page">Next</button></div>
    <div class="ad4-tools">
      <button id="ad4-upload">Upload sliced GX only</button>
      <button id="ad4-send-print" class="ad4-primary">Upload &amp; print</button>
    </div>
    <label class="ad4-option ad4-printer-switch"><span>Record timelapse when printing</span><input id="ad4-auto-timelapse" type="checkbox" role="switch" aria-label="Record timelapse when printing"></label>
    <label class="ad4-option">Capture mode <select id="ad4-capture-mode"><option value="interval">Every 10 seconds</option><option value="layer">Estimated layer (M114, experimental)</option></select></label>
    <p class="ad4-help">Only saves a frame when the bed reports Y = 0 ±1 mm. Capture does not move the printer.</p>
  </section>
  <section class="ad4-section">
    <h3>Camera</h3>
    <div class="ad4-tools"><button id="ad4-snapshot">Take snapshot</button><button id="ad4-live-toggle" aria-pressed="false">Start live video</button></div>
    <img id="ad4-camera" alt="Adventurer 4 camera image" hidden>
    <p class="ad4-help">Video is fetched only when enabled and proxied through the authenticated bridge.</p>
  </section>
  <section class="ad4-section">
    <div class="ad4-section-title"><h3>Timelapses</h3><button id="ad4-gallery-refresh">Refresh gallery</button></div>
    <p id="ad4-timelapse-status">No recording</p>
    <div class="ad4-tools"><button id="ad4-timelapse-start">Start manual recording</button><button id="ad4-timelapse-stop">Stop &amp; encode MP4</button></div>
    <div id="ad4-gallery" class="ad4-file-list" aria-label="Saved timelapses"></div>
    <video id="ad4-timelapse-preview" controls playsinline preload="metadata" hidden></video>
  </section>
  <details class="ad4-section">
    <summary>Printer connections and diagnostics</summary>
    <p class="ad4-help">Connection profiles select a network address, not a different printer model.</p>
    <label class="ad4-option">Saved connection <select id="ad4-connection-profiles"></select></label>
    <div class="ad4-tools"><button id="ad4-profile-use">Use profile</button><button id="ad4-profile-delete" class="ad4-destructive">Delete profile</button></div>
    <div class="ad4-tools"><input id="ad4-profile-name" placeholder="Profile name" maxlength="64" aria-label="Connection profile name"><input id="ad4-profile-host" placeholder="192.168.x.x" aria-label="Printer LAN IPv4"><button id="ad4-profile-add">Save connection</button></div>
    <div class="ad4-tools"><button id="ad4-diagnostic-doctor">Doctor</button><button id="ad4-diagnostic-info">Printer info</button><button id="ad4-diagnostic-position">M114 position</button></div>
    <pre id="ad4-diagnostic-result"></pre>
  </details>
</dialog>
<link rel="stylesheet" href="ad4-manager-tools.css"><link rel="stylesheet" href="ad4-live-job.css">
<script src="ad4-requests.js"></script>
<script type="module" src="ad4-schedule.js"></script><script type="module" src="ad4-manager.js"></script><script type="module" src="ad4-manager-tools.js"></script><script type="module" src="ad4-live-job.js"></script>\n<script type="module" src="ad4-studio.js"></script>\n<script src="ad4-slide-ruler.js"></script><script type="module" src="ad4-v3.js"></script>\n<script type="module" src="ad4-printer-dashboard.js"></script>
"""
    source = source.replace("</body>",dialog+"</body>")
    if ui_demo:
        marker = '<script src="ad4-requests.js"></script>'
        if source.count(marker) != 1:
            raise RuntimeError("Cannot install browser-only UI simulator")
        source = source.replace(
            marker,
            '<link rel="stylesheet" href="ad4-ui-demo.css"><script src="ad4-ui-demo.js"></script>' + marker,
            1,
        )
    html.write_text(cache_bust_relative_assets(source, revision))
    built=html.read_text()
    if ui_demo and ("ad4-ui-demo.js" not in built or "ad4-ui-demo.css" not in built):
        raise RuntimeError("Browser-only UI simulator was not injected")
    for required in ("ad4-settings.css", "ad4-studio.css", "ad4-studio.js", "ad4-v3.js", "ad4-v3.css", "ad4-slide-ruler.js", "ad4-manager.js", "ad4-printer-dashboard.js", "ad4-schedule.js"):
        if required not in built:
            raise RuntimeError("Required AD4 overlay missing: "+required)
    print("AD4 Studio UI demo generated; printer and slicing APIs are browser-simulated" if ui_demo
          else "AD4 Studio generated with native preset controls; slicing remains server-only")
if __name__=="__main__":build()
