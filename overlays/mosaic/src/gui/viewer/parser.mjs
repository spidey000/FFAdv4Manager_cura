/* AD4 toolpath parser: bounded intermediary allocations and cooperative yielding.
 * Input is generated G-code, not executable JS. Never evaluates commands.
 * The authoritative full G-code string is preserved for export/printing.
 */
const PARAM = /(?:^|\s)([XYZEF])\s*(-?(?:\d+(?:\.\d*)?|\.\d+))/gi;
const YIELD_EVERY = 6000;

const DETAIL_LIMIT = 32000;
export const MAX_DETAIL_LAYERS = 12;

export async function parse(gcode) {
  if (typeof gcode !== "string") throw new TypeError("G-code text required");
  const stride = Math.max(1, Math.ceil(gcode.length / (14 * 1024 * 1024)));
  globalThis.AD4GcodeParserInfo = {simplified: stride > 1, samplingStride: stride};
  return scan(gcode, stride);
}

export async function parseDetail(gcode, index, lo, hi) {
  if (hi - lo + 1 > MAX_DETAIL_LAYERS || !index?.[lo] || !index[hi]) return null;
  const first = index[lo], last = index[hi];
  if (!Number.isSafeInteger(first.offset) || first.offset < 0 ||
      !Number.isSafeInteger(last.end) || last.end > gcode.length ||
      last.lastMove - first.firstMove > DETAIL_LIMIT) return null;
  return scan(gcode, 1, first, last.end);
}

async function scan(gcode, stride, initial = {}, limit = gcode.length) {
  limit = Math.min(limit, gcode.length);
  const layers = [];
  layers.samplingStride = stride;
  layers.index = stride > 1 ? [] : null;
  let layer = [], hasPrint = false;
  let {x=0, y=0, z=0, e=0, subtype="OTHER", absoluteXYZ=true, absoluteE=true} = initial;
  let cursor = initial.offset ?? 0, lineNumber = 0, moves = 0;
  let start = null;
  let travelCount = 0;
  function mark(offset) {
    if (layers.index) start = {offset, x, y, z, e, subtype, absoluteXYZ, absoluteE, firstMove: moves};
  }
  function finish(end) {
    // A preamble (or a marker-only group) containing only travels is not a
    // deposited layer. Otherwise its phantom slider step desynchronizes live
    // physical layer estimates from the sliced preview.
    if (hasPrint) {
      layers.push(layer);
      if (start) layers.index.push({...start, end, lastMove: moves});
    }
    layer = [];
  }
  mark(cursor);
  // Parse directly against the source, avoiding gcode.split("\n") which
  // transiently creates an array of hundreds of thousands of strings.
  while (cursor < limit) {
    const offset = cursor;
    const end = gcode.indexOf("\n", cursor);
    const next = end < 0 ? gcode.length : end;
    const line = gcode.slice(cursor, next);
    cursor = next + 1;
    const semicolon = line.indexOf(";");
    const command = (semicolon < 0 ? line : line.slice(0, semicolon)).trim();
    const comment = semicolon < 0 ? "" : line.slice(semicolon + 1).trim();
    if (/^(?:LAYER\s*:?\s*\d+(?:\s+Z\s*[-+\d.]+)?|LAYER_CHANGE)\b/i.test(comment)) {
      finish(offset);
      mark(offset);
      hasPrint = false;
    } else if (/^TYPE\s*:/i.test(comment)) {
      subtype = comment.slice(comment.indexOf(":") + 1).trim().toUpperCase() || "OTHER";
    }

    const op = command.split(/\s/, 1)[0].toUpperCase();
    if (op === "G90") absoluteXYZ = true;
    else if (op === "G91") absoluteXYZ = false;
    else if (op === "M82") absoluteE = true;
    else if (op === "M83") absoluteE = false;
    else if (op === "G92" || op === "G0" || op === "G00" || op === "G1" || op === "G01") {
      const lastX = x, lastY = y, lastZ = z, lastE = e;
      let hasExtrusion = false, moved = false;
      PARAM.lastIndex = op.length;
      let match;
      while ((match = PARAM.exec(command)) !== null) {
        const value = Number(match[2]);
        if (!Number.isFinite(value)) continue;
        switch (match[1].toUpperCase()) {
          case "X": x = op === "G92" ? value : absoluteXYZ ? value : x + value; moved = true; break;
          case "Y": y = op === "G92" ? value : absoluteXYZ ? value : y + value; moved = true; break;
          case "Z": z = op === "G92" ? value : absoluteXYZ ? value : z + value; moved = true; break;
          case "E": e = op === "G92" ? value : absoluteE ? value : e + value; hasExtrusion = true; break;
        }
      }
      if (op !== "G92" && moved) {
        const print = hasExtrusion && e > lastE + 1e-7;
        moves++;
        // Never skip deposited plastic: thinning even alternating wall moves
        // creates false gaps around holes in large sliced models. Travels are
        // non-extruding and hidden by default, so only those may be sampled.
        const keep = print || stride === 1 || travelCount++ % (stride * 3) === 0;
        if (keep || layer.length === 0 || (print && !hasPrint)) {
          // Sample whole moves, never connect points across skipped commands.
          const previous = layer.at(-1)?.vector;
          const from = previous?.x === lastX && previous.y === lastY &&
            previous.z === lastZ && previous.w === lastE
            ? previous : {x: lastX, y: lastY, z: lastZ, w: lastE};
          layer.push({type: print ? "print" : "travel", subtype, from, vector: {x, y, z, w: e}});
          hasPrint ||= print;
        }
      }
    }
    if (++lineNumber % YIELD_EVERY === 0) {
      // A complex G-code must not freeze orbit controls or the UI for seconds.
      await new Promise(resolve => setTimeout(resolve, 0));
    }
  }
  finish(limit);
  return layers;
}
