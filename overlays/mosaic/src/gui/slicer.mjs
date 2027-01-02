/* MosaicSlicer GUI with CuraEngine executed ONLY in the Python LAN server.
 * AGPL-3.0-only MosaicSlicer original: https://github.com/ading2210/MosaicSlicer
 */
import { active_containers } from "../settings/index.mjs";
import { format_gcode } from "../settings/formatter.mjs";
import { requireValidSettings } from "./ad4-editor.mjs";
import { saveLastSlice } from "./ad4-last-slice.mjs";

export let exported_gcode = null;
let revision = 0;

// Only the matching persisted model and Cura profile may reactivate a slice.
export function restore_completed_slice(gcode, traceId = null) {
  if (activeJob || typeof gcode !== "string" || !gcode) throw Error("No completed slice to restore");
  revision++;
  exported_gcode = gcode;
  globalThis.AD4SliceTraceID = traceId;
}

export function load_demo_gcode(text) {
  if (globalThis.__AD4_STATIC_PREVIEW__ !== true && globalThis.__AD4_UI_DEMO__ !== true)
    throw Error('Demo toolpaths are available only in the static UI demo');
  if (typeof text !== 'string' || text.length > 70 * 1024 * 1024 || !/;\s*(?:LAYER\s*:\s*\d+|LAYER_CHANGE)\b/i.test(text)) throw Error('Invalid demo toolpath');
  revision++;
  exported_gcode = text;
  globalThis.AD4DemoBenchyLoaded = true;
}

let activeJob;
let latestJob;

export const cura_engine = {
  get revision() { return revision; },
  get active() { return Boolean(activeJob && !activeJob.controller.signal.aborted); },
  cancel() { cancel_slice(); }
};

function report(job, state, details = {}) {
  if (latestJob !== job) return;
  document.dispatchEvent(new CustomEvent("ad4:slice-progress", {
    detail: {state, startedAt: job.startedAt, ...details}
  }));
}

const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

async function confirmCancellation(job) {
  try {
    const response = await fetch("./api/slice/cancel", {
      method: "POST", headers: {"X-AD4-Slice-Id": job.id}, signal: AbortSignal.timeout(6000),
    });
    if ((await readJson(response)).cancelled !== true) throw Error("Cancel request was not accepted");
    // An acknowledgment only means cancellation was requested. The job must
    // reach its terminal state before we show “Cancelled”.
    const signal = AbortSignal.timeout(10000);
    while (!signal.aborted) {
      const status = await getJob("progress", job.id, signal);
      if (status.state === "cancelled") {
        report(job, "cancelled", {stage: "Cancelled"});
        return;
      }
      if (status.state !== "running") break;
      await pause(500);
    }
  } catch { /* The connection or job might have disappeared. */ }
  report(job, "cancel-unconfirmed", {stage: "Cancellation could not be confirmed"});
}

export function cancel_slice() {
  // Edits invalidate pending restorations even when no server job is running.
  revision++;
  exported_gcode = null;
  globalThis.AD4SliceTraceID = null;
  const job = activeJob;
  if (!job || job.controller.signal.aborted) return;
  activeJob = null;
  job.controller.abort();
  if (job.finishing) {
    report(job, "cancelled", {stage: "Cancelled"});
    return;
  }
  report(job, "cancelling", {stage: "Cancelling"});
  if (job.id) void confirmCancellation(job);
}

function toBlob(stl, settings) {
  const settingsBytes = new TextEncoder().encode(JSON.stringify(settings));
  if (settingsBytes.byteLength > 512 * 1024) throw Error("Settings exceed maximum size");
  const framing = new Uint8Array(4);
  new DataView(framing.buffer).setUint32(0, settingsBytes.byteLength, false);
  return new Blob([framing, settingsBytes, stl], {type: "application/vnd.ffadv4-slice"});
}

async function readJson(response) {
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw Error(data?.error || `Slicing request failed (HTTP ${response.status})`);
  return data;
}

async function getJob(resource, id, signal, onRetry) {
  const url = `./api/slice/${resource}?job_id=${encodeURIComponent(id)}`;
  // Retrying reads is safe; never submit the same model again on a network hiccup.
  for (let attempt = 0; ; attempt++) {
    signal.throwIfAborted();
    let response;
    try {
      const requestSignal = AbortSignal.any([signal, AbortSignal.timeout(resource === "result" ? 45000 : 6000)]);
      response = await fetch(url, {cache: "no-store", signal: requestSignal});
      if (response.ok) return await response.json();
    } catch (error) {
      signal.throwIfAborted();
      if (attempt === 4) throw Error("Lost contact with the slicing server; the job may still be running", {cause: error});
    }
    if (response && !response.ok && (response.status < 500 || attempt === 4)) return readJson(response);
    onRetry?.();
    await pause(1000);
  }
}

export async function slice(stl, modelName, onProgress, modelsSnapshot = null, prefsSnapshot = null) {
  requireValidSettings();
  cancel_slice();
  const job = {controller: new AbortController(), id: null, startedAt: performance.now()};
  const {signal} = job.controller;
  activeJob = latestJob = job;
  let stage = "Uploading model";
  let percent = null;
  const update = (nextStage, nextPercent = null) => {
    stage = nextStage;
    percent = nextPercent;
    onProgress?.(percent == null ? null : percent / 100, stage);
    report(job, "running", {stage, percent});
  };
  const reconnect = () => report(job, "reconnecting", {stage, percent});
  try {
    const settings = active_containers.export_settings();
    const rawSettings = structuredClone(settings);
    settings["/tmp/input/model.stl"] = {extruder_nr: "0"};
    const process = document.getElementById("ad4-process-preset")?.selectedOptions[0]?.text.trim();
    if (process) settings.ad4 = {process_preset: [...process].slice(0, 80).join("")};
    settings.global.machine_start_gcode = format_gcode(settings.global.machine_start_gcode);
    settings.global.machine_end_gcode = format_gcode(settings.global.machine_end_gcode);
    update(stage);
    // Read the receipt even if the user cancels during upload, so the accepted
    // job can be cancelled by its server-assigned ID. Do not retry this POST.
    let receipt;
    try {
      receipt = await fetch("./api/slice/jobs", {
        method: "POST", body: toBlob(stl, settings), signal: AbortSignal.timeout(120000),
      });
    } catch (error) {
      throw Error("Upload response lost; the server may still be slicing. Check status before trying again.", {cause: error});
    }
    job.id = (await readJson(receipt)).job_id;
    if (!job.id) throw Error("Missing slice job ID");
    if (signal.aborted) {
      void confirmCancellation(job);
      signal.throwIfAborted();
    }
    update("Waiting for CuraEngine");
    let lastPercent = 0;
    while (true) {
      const status = await getJob("progress", job.id, signal, reconnect);
      signal.throwIfAborted();
      if (status.state === "completed") break;
      if (status.state !== "running") throw Error(status.error || "Server slicing failed");
      const value = Number.isFinite(status.percent) ? Math.min(99, Math.max(lastPercent, status.percent)) : null;
      if (value != null) lastPercent = value;
      update(status.stage || "Engine running", value);
      await pause(1000);
    }
    update("Downloading G-code");
    const payload = await getJob("result", job.id, signal, reconnect);
    signal.throwIfAborted();
    const expectedEngine = globalThis.__AD4_UI_DEMO__ === true ? "demo" : "server";
    if (payload.engine !== expectedEngine || typeof payload.gcode !== "string" || !payload.gcode) {
      throw Error(globalThis.__AD4_UI_DEMO__ === true ?
        "Simulator did not return demo G-code" : "Server did not return valid G-code");
    }
    exported_gcode = payload.gcode;
    job.finishing = true;
    globalThis.AD4SliceTraceID = receipt.headers.get("X-Trace-ID");
    const name = (String(modelName || "Sliced model").split(/[\\/]/).pop().replace(/\.[^.]+$/, "").slice(0, 120) || "model") + ".gcode";
    const seconds = payload.time_seconds;
    const mm = payload.filament_mm;
    const info = {id: job.id, name, createdAt: Date.now(), seconds, filamentMm: mm,
      centered: settings.global.machine_center_is_zero !== false,
      width: Number(settings.global.machine_width), depth: Number(settings.global.machine_depth)};
    if (globalThis.__AD4_STATIC_PREVIEW__ !== true && globalThis.__AD4_UI_DEMO__ !== true) {
      update("Saving browser copy");
      try {
        const context = modelsSnapshot?.length && prefsSnapshot ? {
          models: modelsSnapshot, modelName, prefs: prefsSnapshot, settings: rawSettings,
          stlHash: await sha256(stl),
        } : null;
        await saveLastSlice(info, payload.gcode, context);
        document.dispatchEvent(new CustomEvent("ad4:last-slice-changed"));
      } catch {
        document.dispatchEvent(new CustomEvent("ad4:last-slice-storage-error"));
      }
    }
    signal.throwIfAborted();
    onProgress?.(1, "Complete");
    report(job, "completed", {stage: "G-code ready", percent: 100});
    return {
      time_estimate: seconds == null ? "Not reported by CuraEngine" : formatTime(seconds),
      material_estimate: mm == null ? "Not reported" : (mm / 1000).toFixed(2) + "m",
    };
  } catch (error) {
    if (signal.aborted) {
      if (!job.id) report(job, "cancel-unconfirmed", {stage: "Cancellation could not be confirmed; no job ID received"});
      signal.throwIfAborted();
    }
    report(job, "failed", {stage: error?.message || String(error), message: error?.message || String(error)});
    throw error;
  } finally {
    if (activeJob === job) activeJob = null;
  }
}

async function sha256(data) {
  const bytes = data instanceof Blob ? await data.arrayBuffer() : data;
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
}

function formatTime(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.ceil((seconds % 3600) / 60);
  return hours > 0 ? hours + "h " + minutes + "m" : minutes + " minutes";
}
