// Only one completed native slice per browser origin. Separate metadata keeps
// startup from cloning the toolpath just to show the recovery notice.
const DATABASE = "ad4-last-slice";
const KEY = "latest";
const TTL = 7 * 24 * 60 * 60 * 1000;
const LIMIT = 100 * 1024 * 1024;

function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore("metadata");
      request.result.createObjectStore("toolpath");
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function transaction(mode, run) {
  const db = await openDatabase();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(["metadata", "toolpath"], mode);
      let value;
      tx.oncomplete = () => resolve(value);
      tx.onabort = () => reject(tx.error || new Error("Last-slice storage transaction aborted"));
      run(tx.objectStore("metadata"), tx.objectStore("toolpath"), result => { value = result; });
    });
  } finally {
    db.close();
  }
}

function isCurrent(entry) {
  return typeof entry?.id === "string" && typeof entry.name === "string" &&
    typeof entry.centered === "boolean" && Number.isFinite(entry.width) &&
    Number.isFinite(entry.depth) && entry.width > 0 && entry.depth > 0 &&
    Number.isFinite(entry.createdAt) && entry.createdAt <= Date.now() &&
    Date.now() - entry.createdAt < TTL;
}

export function saveLastSlice(info, gcode, context = null) {
  const blob = new Blob([gcode], {type: "text/plain"});
  if (!isCurrent(info)) return Promise.reject(new Error("Invalid slice metadata"));
  if (!blob.size || blob.size > LIMIT) return Promise.reject(new Error("G-code exceeds local storage limit"));
  const modelBytes = context?.models?.reduce((sum, item) => sum + item.data.byteLength, 0) || 0;
  if (modelBytes > 100 * 1024 * 1024) return Promise.reject(new Error("Model exceeds local storage limit"));
  return transaction("readwrite", (metadata, toolpath) => {
    const existing = metadata.get(KEY);
    existing.onsuccess = () => {
      if (isCurrent(existing.result) && existing.result.createdAt > info.createdAt) return;
      metadata.put(info, KEY);
      toolpath.put({gcode: blob, context}, KEY);
    };
  });
}

export function lastSliceInfo() {
  return transaction("readwrite", (metadata, toolpath, done) => {
    const request = metadata.get(KEY);
    request.onsuccess = () => {
      if (isCurrent(request.result)) done(request.result);
      else if (request.result) {
        metadata.delete(KEY);
        toolpath.delete(KEY);
      }
    };
  });
}

export function readLastSlice(id) {
  return transaction("readonly", (metadata, toolpath, done) => {
    const request = metadata.get(KEY);
    request.onsuccess = () => {
      if (!isCurrent(request.result) || request.result.id !== id) return;
      const data = toolpath.get(KEY);
      data.onsuccess = () => {
        const value = data.result;
        const gcode = value instanceof Blob ? value : value?.gcode;
        if (gcode instanceof Blob && gcode.size > 0 && gcode.size <= LIMIT) {
          done({info: request.result, data: gcode, context: value?.context || null});
        }
      };
    };
  });
}

async function sha256(data) {
  const hash = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
}

// A model + profile must reproduce the exact bytes sliced by CuraEngine.
// A legacy G-code-only record remains available for read-only inspection.
export async function restoreLastSlice(app, id) {
  const saved = await readLastSlice(id);
  const context = saved?.context;
  if (!context || app.gui.slicer.cura_engine.active ||
      Object.keys(app.gui.model_viewer.models).length ||
      context.prefs?.printer_id !== "flashforge_adventurer4" ||
      !Array.isArray(context.models) || !context.models.length || context.models.length > 32 ||
      !/^[0-9a-f]{64}$/.test(context.stlHash || "") ||
      !context.settings?.global || !context.settings?.["extruder.0"]) return false;
  for (const part of context.models) {
    if (!(part.data instanceof ArrayBuffer) || !["stl", "3mf"].includes(part.type) ||
        typeof part.name !== "string" || part.name.length > 150 ||
        ![part.position, part.rotation, part.scale].every(Array.isArray) ||
        part.position.length !== 3 || part.rotation.length !== 4 || part.scale.length !== 3 ||
        ![...part.position, ...part.rotation.slice(0, 3), ...part.scale].every(Number.isFinite)) return false;
  }
  const settings = app.settings.active_containers;
  const original = settings.export_prefs();
  try {
    settings.import_prefs(context.prefs);
    settings.update_settings();
    if (JSON.stringify(settings.export_settings()) !== JSON.stringify(context.settings)) {
      throw Error("Stored Cura settings no longer match the current profile");
    }
    for (const part of context.models) {
      const model = await app.gui.model_viewer.load_model(part.data, part.type, part.name);
      if (!model) throw Error("Stored model cannot be loaded");
      model.position.fromArray(part.position);
      model.rotation.set(...part.rotation);
      model.scale.fromArray(part.scale);
      model.updateMatrixWorld(true);
    }
    if (await sha256(app.gui.model_viewer.export_stl()) !== context.stlHash) {
      throw Error("Stored model geometry differs from the original slice");
    }
    app.gui.file.restore_model_name(context.modelName || "Restored.stl");
    app.gui.update_gui();
    app.gui.slicer.restore_completed_slice(await saved.data.text());
    document.getElementById("gcode-time-estimate").textContent = saved.info.seconds == null
      ? "Not reported by CuraEngine" : formatTime(saved.info.seconds);
    document.getElementById("material-estimate").textContent = saved.info.filamentMm == null
      ? "Not reported" : (saved.info.filamentMm / 1000).toFixed(2) + "m";
    app.gui.actions.set_active_state(app.gui.actions.slice_export_div);
    return true;
  } catch (error) {
    // Never mark stale geometry/profile printable. Keep the saved G-code for
    // read-only use, and restore the previous settings if we changed them.
    settings.import_prefs(original);
    settings.update_settings();
    console.warn("Saved slice could not be activated:", error);
    return false;
  }
}

function formatTime(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.ceil((seconds % 3600) / 60);
  return hours > 0 ? hours + "h " + minutes + "m" : minutes + " minutes";
}

export function forgetLastSlice(id) {
  return transaction("readwrite", (metadata, toolpath) => {
    const request = metadata.get(KEY);
    request.onsuccess = () => {
      if (request.result?.id !== id) return;
      metadata.delete(KEY);
      toolpath.delete(KEY);
    };
  });
}
