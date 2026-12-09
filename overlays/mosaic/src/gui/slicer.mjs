/* MosaicSlicer GUI with CuraEngine executed ONLY in the Python LAN server.
 * No Cura WASM import, no slicer WebWorker, no fallback to browser slicing.
 * AGPL-3.0-only MosaicSlicer original: https://github.com/ading2210/MosaicSlicer
 */
import { active_containers } from "../settings/index.mjs";
import { format_gcode } from "../settings/formatter.mjs";

export let exported_gcode = null;
// Read-only showcase toolpath for GitHub Pages; never produced by CuraEngine.
export function load_demo_gcode(text) {
  if (globalThis.__AD4_STATIC_PREVIEW__ !== true) throw Error('Demo toolpaths are Pages-only');
  if (typeof text !== 'string' || text.length > 70 * 1024 * 1024 || !/;\s*(?:LAYER\s*:\s*\d+|LAYER_CHANGE)\b/i.test(text)) throw Error('Invalid demo toolpath');
  exported_gcode = text;
  globalThis.AD4DemoBenchyLoaded = true; // visual-only, never enabled for printing
}

let active_job = null;

export const cura_engine = {
  get active() { return Boolean(active_job); },
  cancel() { cancel_slice(); }
};

function cancel_job(jobId) {
  return fetch("./api/slice/cancel", {
    method: "POST", headers: {"X-AD4-Slice-Id": jobId},
  }).catch(() => {});
}

export function cancel_slice() {
  exported_gcode = null;
  if (!active_job) return;
  const {controller, id} = active_job;
  active_job = null;
  controller.abort();
  if (id) cancel_job(id);
  document.dispatchEvent(new CustomEvent("ad4:slice-progress", {detail: {state: "cancelled"}}));
}

function to_blob({stl, settings}) {
  const settings_blob = new TextEncoder().encode(JSON.stringify(settings));
  const len = settings_blob.byteLength;
  if (len > 512 * 1024) throw Error("Settings exceed maximum size");
  const framing = new Uint8Array(4);
  new DataView(framing.buffer).setUint32(0, len, false);
  return new Blob([framing, settings_blob, stl], {type: "application/vnd.ffadv4-slice"});
}

async function read_json(response) {
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw Error(data?.error || `Slicing request failed (HTTP ${response.status})`);
  return data;
}

async function get_job(resource, jobId, signal) {
  // Retrying reads is safe: never submit the same model again on a network hiccup.
  for (let attempt = 0; ; attempt++) {
    let response;
    try {
      response = await fetch(`./api/slice/${resource}?job_id=${encodeURIComponent(jobId)}`, {
        cache: "no-store", signal,
      });
    } catch (error) {
      if (signal.aborted || attempt === 4) throw error;
    }
    if (response && (response.status < 500 || attempt === 4)) return read_json(response);
    await new Promise(resolve => setTimeout(resolve, 1000));
    signal.throwIfAborted();
  }
}

export async function slice(stl, on_progress) {
  exported_gcode = null;
  globalThis.AD4SliceTraceID = null;
  if (active_job) cancel_slice();
  const job = {controller: new AbortController(), id: null};
  const {signal} = job.controller;
  active_job = job;
  try {
    const settings = active_containers.export_settings();
    settings["/tmp/input/model.stl"] = {extruder_nr: "0"};
    settings.global.machine_start_gcode = format_gcode(settings.global.machine_start_gcode);
    settings.global.machine_end_gcode = format_gcode(settings.global.machine_end_gcode);
    let lastPercent = 0;
    const report = (percent, stage) => {
      on_progress?.(percent == null ? null : percent / 100, stage);
      document.dispatchEvent(new CustomEvent("ad4:slice-progress", {
        detail: {percent, stage, state: "running"}
      }));
    };
    report(0, "Preparing");
    // Finish reading the short receipt even if the user cancels during upload,
    // so the accepted job can be cancelled by its server-assigned ID.
    const receipt = await fetch("./api/slice/jobs", {
      method: "POST", body: to_blob({stl, settings}),
    });
    job.id = (await read_json(receipt)).job_id;
    if (!job.id) throw Error("Missing slice job ID");
    if (signal.aborted) {
      cancel_job(job.id);
      signal.throwIfAborted();
    }
    while (true) {
      const status = await get_job("progress", job.id, signal);
      if (status.state === "completed") break;
      if (status.state !== "running") throw Error(status.error || "Server slicing failed");
      const percent = Number.isFinite(status.percent)
        ? Math.max(lastPercent, Math.min(99, status.percent)) : null;
      if (percent != null) lastPercent = percent;
      report(percent, status.stage || "Slicing");
      await new Promise(resolve => setTimeout(resolve, 1000));
      signal.throwIfAborted();
    }
    const payload = await get_job("result", job.id, signal);
    signal.throwIfAborted();
    if (payload.engine !== "server") throw Error("Server engine verification failed");
    exported_gcode = payload.gcode;
    // Carry this server trace through the subsequent upload/print transaction.
    globalThis.AD4SliceTraceID = receipt.headers.get("X-Trace-ID");
    on_progress?.(1, "Complete");
    document.dispatchEvent(new CustomEvent("ad4:slice-progress", {
      detail: {percent: 100, stage: "Complete", state: "completed"}
    }));
    const seconds = payload.time_seconds;
    const metres = payload.filament_mm == null ? null : payload.filament_mm / 1000;
    return {
      time_estimate: seconds == null ? "Not reported by CuraEngine" : format_time(seconds),
      material_estimate: metres == null ? "Not reported" : metres.toFixed(2) + "m",
    };
  } catch (error) {
    if (signal.aborted) signal.throwIfAborted();
    if (error.name !== "AbortError") {
      document.dispatchEvent(new CustomEvent("ad4:slice-progress", {detail: {state: "failed", message:error?.message || String(error)}}));
    }
    throw error;
  } finally {
    if (active_job === job) active_job = null;
  }
}

function format_time(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.ceil((seconds % 3600) / 60);
  return hours > 0 ? hours + "h " + minutes + "m" : minutes + " minutes";
}
