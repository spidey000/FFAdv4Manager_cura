// Browser-local completed slices. Separate metadata avoids loading G-code
// and model blobs just to render the library on a phone.
const DATABASE = "ad4-last-slice";
const KEY = "latest";
const TTL = 7 * 24 * 60 * 60 * 1000;
const LIMIT = 100 * 1024 * 1024;
const MAX_ENTRIES = 20;
const MAX_BYTES = 250 * 1024 * 1024;

function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 2);
    request.onupgradeneeded = event => {
      const db = request.result;
      if (event.oldVersion === 0) {
        db.createObjectStore("metadata");
        db.createObjectStore("toolpath");
      } else if (event.oldVersion === 1) {
        // Move the existing latest-only record without decoding its G-code.
        const metadata = request.transaction.objectStore("metadata");
        const toolpath = request.transaction.objectStore("toolpath");
        metadata.get(KEY).onsuccess = entry => {
          const info = entry.target.result;
          if (!info || typeof info.id !== "string") return;
          toolpath.get(KEY).onsuccess = data => {
            if (data.target.result) {
              metadata.put({...info, hasModel: Boolean(data.target.result?.context?.models?.length)}, info.id);
              toolpath.put(data.target.result, info.id);
              metadata.delete(KEY);
              toolpath.delete(KEY);
            }
          };
        };
      }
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
  const bytes = blob.size + modelBytes;
  if (!Number.isFinite(bytes) || bytes > MAX_BYTES) return Promise.reject(new Error("Slice exceeds local storage limit"));
  return transaction("readwrite", (metadata, toolpath) => {
    const request = metadata.getAll();
    request.onsuccess = () => {
      const entries = request.result.filter(item => item.id !== info.id && isCurrent(item));
      entries.push({...info, bytes, hasModel: Boolean(context?.models?.length)});
      entries.sort((a, b) => b.createdAt - a.createdAt);
      let total = 0;
      const keep = new Set();
      for (const entry of entries) {
        const size = Number.isFinite(entry.bytes) ? entry.bytes : LIMIT;
        if (keep.size < MAX_ENTRIES && total + size <= MAX_BYTES) {
          keep.add(entry.id);
          total += size;
        }
      }
      if (!keep.has(info.id)) {
        request.transaction.abort(); // Do not falsely claim this tab saved a copy.
        return;
      }
      for (const entry of request.result) {
        if (!keep.has(entry.id)) {
          metadata.delete(entry.id);
          toolpath.delete(entry.id);
        }
      }
      metadata.put({...info, bytes, hasModel: Boolean(context?.models?.length)}, info.id);
      toolpath.put({gcode: blob, context}, info.id);
    };
  });
}

export function listSavedSlices() {
  return transaction("readwrite", (metadata, toolpath, done) => {
    const request = metadata.getAll();
    request.onsuccess = () => {
      const current = [];
      for (const entry of request.result) {
        if (isCurrent(entry)) current.push(entry);
        else if (typeof entry.id === "string") {
          metadata.delete(entry.id);
          toolpath.delete(entry.id);
        }
      }
      done(current.sort((a, b) => b.createdAt - a.createdAt));
    };
  });
}

export async function lastSliceInfo() {
  return (await listSavedSlices())[0];
}

export function readLastSlice(id) {
  return transaction("readonly", (metadata, toolpath, done) => {
    const request = metadata.get(id);
    request.onsuccess = () => {
      if (!isCurrent(request.result) || request.result.id !== id) return;
      const data = toolpath.get(id);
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
export async function restoreLastSlice(app, id, {replace = false} = {}) {
  const saved = await readLastSlice(id);
  const context = saved?.context;
  if (!context || app.gui.slicer.cura_engine.active ||
      (Object.keys(app.gui.model_viewer.models).length && !replace) ||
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
    if (replace) {
      for (const id of Object.keys(app.gui.model_viewer.models)) app.gui.model_viewer.ad4_delete_model(id);
      app.gui.actions.clear_slice_state();
    }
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
    document.dispatchEvent(new Event("ad4:profiles-restored"));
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
    for (const id of Object.keys(app.gui.model_viewer.models)) app.gui.model_viewer.ad4_delete_model(id);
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
    metadata.delete(id);
    toolpath.delete(id);
  });
}
