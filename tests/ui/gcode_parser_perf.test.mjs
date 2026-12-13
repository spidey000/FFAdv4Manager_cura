import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync, existsSync} from "node:fs";
import {resolve} from "node:path";
import {performance} from "node:perf_hooks";
import {parse,parseDetail} from "../../overlays/mosaic/src/gui/viewer/parser.mjs";
import {getLayerStack} from "../../overlays/mosaic/src/gui/viewer/ad4-layer-stack.mjs";
import {TOOLPATH_COLORS, colorForToolpathType} from "../../overlays/mosaic/src/gui/viewer/ad4-toolpath-colors.mjs";

test("original Benchy feature names each have an explicit, distinct visible color", () => {
  const benchyTypes = [
    "PERIMETER", "OVERHANG PERIMETER", "INTERNAL INFILL", "SOLID INFILL"
  ];
  const colors = benchyTypes.map(type => {
    assert.ok(TOOLPATH_COLORS[type], "Missing color for " + type);
    const color = colorForToolpathType(type);
    assert.match(color, /^#[0-9a-f]{6}$/);
    assert.equal(colorForToolpathType(type.toLowerCase()), color);
    return color;
  });
  assert.equal(new Set(colors).size, benchyTypes.length, "Benchy categories collapsed to the same color");
  assert.notEqual(colorForToolpathType("WALL-OUTER"), colorForToolpathType("WALL-INNER"));
  assert.notEqual(colorForToolpathType("SKIN"), colorForToolpathType("SUPPORT"));
});

test("unknown slicer feature names get deterministic, non-grey colors", () => {
  const a = colorForToolpathType("A CUSTOM FEATURE");
  const b = colorForToolpathType("ANOTHER CUSTOM FEATURE");
  assert.match(a, /^#[0-9a-f]{6}$/);
  assert.notEqual(a, TOOLPATH_COLORS.OTHER);
  assert.notEqual(a, b);
  assert.equal(a, colorForToolpathType("a custom feature"));
});

test("3D filament beads occupy the real Z interval between consecutive layers", async () => {
  const gcode=[
    "G90","M82","G92 E0",
    ";LAYER:0",";TYPE:WALL-OUTER",
    "G0 X0 Y0 Z0.30","G1 X10 Y0 E0.5",
    ";LAYER:1",
    "G0 X0 Y0 Z0.48","G1 X10 Y0 E1.0",
    ";LAYER:2",
    "G0 X0 Y0 Z0.72","G1 X10 Y0 E1.5"
  ].join("\n");
  const stack=getLayerStack(await parse(gcode));
  assert.equal(stack.length,3);
  assert.ok(Math.abs(stack[0].bottom)<1e-8,"First printed layer must rest on the bed");
  assert.ok(Math.abs(stack[0].height-0.30)<1e-8);
  assert.ok(Math.abs(stack[1].bottom-stack[0].top)<1e-8,
    "Layer two must touch the top of layer one");
  assert.ok(Math.abs(stack[2].bottom-stack[1].top)<1e-8,
    "Layer three must touch the top of layer two");
  assert.ok(Math.abs(stack[1].height-0.18)<1e-8);
  assert.ok(Math.abs(stack[2].height-0.24)<1e-8);
});

test("extrusion Z planes ignore nonprinted Z-hops and G-code travel", async () => {
  const gcode=[
    "G90","M82","G92 E0",
    ";LAYER:0","G0 X0 Y0 Z0.20","G1 X5 Y0 E0.5",
    "G0 Z0.8", // firmware Z-hop: NOT a new printed layer
    ";LAYER:1","G0 Z0.4","G1 X7 Y0 E1.0"
  ].join("\n");
  const stack=getLayerStack(await parse(gcode));
  assert.equal(stack.length,2);
  assert.ok(Math.abs(stack[1].bottom-0.2)<1e-8);
  assert.ok(Math.abs(stack[1].top-0.4)<1e-8);
});

test("an empty layer and an unrealistic Z jump do not create giant walls", () => {
  const print=z=>[{type:"print",vector:{x:0,y:0,z}}];
  const stack=getLayerStack([print(0.20),[],print(0.40),print(11)]);
  assert.equal(stack[1].top,null);
  assert.ok(Math.abs(stack[2].bottom-0.2)<1e-8);
  assert.ok(stack[3].height<0.81,"Z hop must not become a multi-millimeter extrusion");
});

// Built-in real Cura-shaped fixture from the public project, not G-code to print.
const cube = readFileSync(resolve("overlays/mosaic/public/demo-cube-20mm.gcode"), "utf8");

test("real public calibration-cube G-code retains all layer groups and types", async () => {
  const layers = await parse(cube);
  assert.ok(layers.length >= 5);
  assert.ok(layers.every(layer => layer.length > 0));
  const toolpath = layers.flat();
  assert.ok(toolpath.some(p => p.type === "print" && p.subtype === "WALL-OUTER"));
  assert.ok(toolpath.some(p => p.subtype === "FILL"));
});

test("relative coordinates, E retractions, G92 resets and travel classification", async () => {
  const lines = ";LAYER:0\nG90\nM82\nG92 E0\nG0 X0 Y0 Z0.2\n" +
    "G1 X4 Y0 E0.5\nG1 X5 Y0 E0.4\nM83\nG91\nG1 X1 Y1 E0.2\n";
  const layers = await parse(lines);
  assert.equal(layers.length, 1);
  assert.equal(layers[0].at(-1).type, "print");
  assert.equal(layers[0].at(-1).vector.x, 6);
  assert.equal(layers[0].at(-2).type, "travel");
});

test("sampled preview retains the real start and extrusion of a move after skipped travel", async () => {
  const moves = [
    ";LAYER:0", "M82", "G0 X0 Y0 Z0.2", "G1 X1 Y0 E0.05",
    "G1 X2 Y0 E0.10", "G0 X6 Y4", "G92 E0", "G1 X7 Y4 E0.05", "",
  ].join("\n");
  // Padding triggers the production size threshold without unrelated moves.
  const layers = await parse(moves + ";" + " ".repeat(14 * 1024 * 1024));
  assert.equal(layers.samplingStride, 2);
  assert.equal(layers[0].length, 4);
  const last = layers[0].at(-1);
  assert.equal(last.type, "print");
  assert.deepEqual(last.from, {x: 6, y: 4, z: 0.2, w: 0});
  assert.deepEqual(last.vector, {x: 7, y: 4, z: 0.2, w: 0.05});
});

test("first extrusion on a sampled layer survives; its origin includes unrecorded E-only moves", async () => {
  const data = ";LAYER:0\nM82\nG0 Z0.2\nG0 X1\nG1 E0.7\nG1 X2 E0.8\n;" +
    " ".repeat(14 * 1024 * 1024);
  const [layer] = await parse(data);
  assert.equal(layer.at(-1).type, "print");
  assert.deepEqual(layer.at(-1).from, {x: 1, y: 0, z: 0.2, w: 0.7});
  assert.equal(layer.at(-1).vector.x, 2);
});

test("travel-only preamble is not a physical layer or a live-monitor mismatch", async () => {
  const code="G0 X20\n;LAYER:0\nM83\nG0 Z0.2\nG1 X21 E0.5\n";
  const source=code+";"+" ".repeat(14*1024*1024);
  const parsed=await parse(source);
  assert.equal(parsed.length,1);
  assert.equal(parsed.index.length,1);
  assert.equal(getLayerStack(parsed)[0].top,0.2);
  assert.equal(parsed[0].filter(move=>move.type==="print").length,1);
  assert.equal((await parseDetail(source,parsed.index,0,0))[0].filter(move=>move.type==="print").length,1);
  assert.equal(await parseDetail(code,parsed.index,0,0),null,"Stale offsets must not loop past EOF");
});

test("large G-code preserves every deposited wall, skin and bridge move; only travels may be sampled", async () => {
  const lines=[";LAYER:0", "G0 Z0.2", "M83"];
  let x=0;
  for(const type of ["WALL-OUTER", "FILL", "BRIDGE INFILL"]){
    lines.push(`;TYPE:${type}`);
    for(let i=0;i<24;i++)lines.push(`G1 X${++x} E0.05`);
  }
  for(let i=0;i<24;i++)lines.push(`G0 X${++x}`);
  const text=lines.join("\n")+"\n;"+" ".repeat(14*1024*1024);
  const [layer]=await parse(text);
  const count=fn=>layer.filter(fn).length;
  assert.equal(count(p=>p.type==="print"&&p.subtype==="BRIDGE INFILL"),24);
  assert.equal(count(p=>p.type==="print"&&p.subtype==="WALL-OUTER"),24);
  assert.equal(count(p=>p.type==="print"&&p.subtype==="FILL"),24);
  assert.equal(count(p=>p.type==="travel"),5);
  const wall=layer.filter(p=>p.subtype==="WALL-OUTER");
  for(let i=1;i<wall.length;i++)assert.equal(wall[i].from.x,wall[i-1].vector.x,
    "Dropping a wall segment creates a visible hole in the preview");
});

test("layer window recovers every real move and the modal state at its offset", async () => {
  const text=["G90", "M82", ";LAYER:0", "G0 X9 Y4 Z0.2", "G1 X10 E1",
    "G91", "M83", ";LAYER:1", "G0 Z0.2", ";TYPE:WALL-OUTER", "G1 X1 E0.2",
    "G0 Y1", "G1 X1 E0.3", ";LAYER:2", "G0 Z0.2", "G1 Y1 E0.1", ""].join("\n");
  const large=text+";"+" ".repeat(14*1024*1024);
  const overview=await parse(large);
  const exact=await parse(text);
  const detail=await parseDetail(large,overview.index,1,2);
  assert.deepEqual(Array.from(detail),exact.slice(1,3));
  assert.equal(await parseDetail(large,overview.index,0,13),null);
  assert.equal(await parseDetail(large,[{firstMove:0,lastMove:32001}],0,0),null);
});

test("large multi-layer toolpath yields to UI while parsing", {timeout: 120000}, async () => {
  const lines = ["G90", "M82", "G92 E0"];
  let extrusion = 0;
  for (let layer = 0; layer < 240; layer++) {
    lines.push(";LAYER:" + layer, ";TYPE:WALL-OUTER",
      "G0 X0 Y0 Z" + (0.2 * (layer+1)).toFixed(3));
    for (let i = 1; i <= 800; i++) {
      extrusion += 0.01;
      lines.push("G1 X" + (i % 210) + " Y" + ((i * 3) % 190) +
        " E" + extrusion.toFixed(4) + " F2400");
    }
  }
  let ticks = 0;
  const interval = setInterval(() => ticks++, 1);
  const begin = performance.now();
  let layers;
  try { layers = await parse(lines.join("\n")); }
  finally { clearInterval(interval); }
  const elapsed = Math.round(performance.now() - begin);
  assert.equal(layers.length, 240);
  assert.ok(layers.reduce((sum, layer) => sum + layer.length, 0) >= 190000);
  assert.ok(ticks > 0, "The parser blocked the event loop instead of yielding");
  console.log("AD4 large G-code: 192,000 extrusion moves,", elapsed + "ms,", ticks + " event-loop ticks");
});

const benchy = process.env.AD4_UPSTREAM_GCODE;
test("upstream 3DBenchy G-code from xyz-tools/gcode-preview", {skip: !benchy}, async () => {
  assert.ok(existsSync(benchy), "External benchmark G-code missing");
  const source = readFileSync(benchy, "utf8");
  const start = performance.now();
  const layers = await parse(source);
  const duration = Math.round(performance.now() - start);
  assert.ok(layers.length > 10, "Expected real 3DBenchy layers");
  assert.ok(layers.flat().some(point => point.type === "print"));
  console.log("External 3DBenchy:", (source.length / 1024 / 1024).toFixed(1),
    "MiB,", layers.length, "layers,", duration + "ms");
});
