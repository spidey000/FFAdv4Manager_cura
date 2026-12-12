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

export function saveLastSlice(info, gcode) {
  const blob = new Blob([gcode], {type: "text/plain"});
  if (!isCurrent(info)) return Promise.reject(new Error("Invalid slice metadata"));
  if (!blob.size || blob.size > LIMIT) return Promise.reject(new Error("G-code exceeds local storage limit"));
  return transaction("readwrite", (metadata, toolpath) => {
    const existing = metadata.get(KEY);
    existing.onsuccess = () => {
      if (isCurrent(existing.result) && existing.result.createdAt > info.createdAt) return;
      metadata.put(info, KEY);
      toolpath.put(blob, KEY);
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
        if (data.result instanceof Blob && data.result.size > 0 && data.result.size <= LIMIT) {
          done({info: request.result, data: data.result});
        }
      };
    };
  });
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
