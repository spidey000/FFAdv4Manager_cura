/* Browser-only AD4 simulator for the isolated Vercel UI preview. */
(() => {
 "use strict";
 globalThis.__AD4_UI_DEMO__ = true;
 globalThis.__AD4_STATIC_PREVIEW__ = false;

 const nativeFetch = globalThis.fetch.bind(globalThis);
 const calls = [];
 const unknown = [];
 const speed = {multiplier: 60};
 const printer = {
  machine: "READY",
  available: true,
  job: null,
  nozzleTarget: 205,
  bedTarget: 55,
  fan: true,
  chamberFan: false,
  light: true,
  name: "AD4 Studio UI simulator",
  selected: {host: "printer.demo.local", profile: "UI demo printer"},
  files: [
   {name: "3DBenchy_demo.gx", path: "/simulated/3DBenchy_demo.gx", estimated_seconds: 2700, hotend: 205, bed: 55, nozzle_diameter: 0.4, material: "PLA", uploaded_at: new Date(Date.now() - 3600000).toISOString(), viewable: true},
   {name: "Calibration_cube.gx", path: "/simulated/Calibration_cube.gx", estimated_seconds: 720, hotend: 205, bed: 55, nozzle_diameter: 0.4, material: "PLA", uploaded_at: new Date(Date.now() - 86400000).toISOString(), viewable: true},
   {name: "PETG_bracket.gx", path: "/simulated/PETG_bracket.gx", estimated_seconds: 1860, hotend: 240, bed: 75, nozzle_diameter: 0.4, material: "PETG", uploaded_at: new Date(Date.now() - 172800000).toISOString(), viewable: true}
  ],
  timelapse: {id: null, running: false, encoding: false, mode: "interval", frames: 0, error: null},
  gallery: [],
  scheduled: null,
  notifications: [{id: "demo-ready", kind: "printer", severity: "info", title: "Simulator ready", message: "No physical printer or backend is connected.", created_at: new Date().toISOString(), read: false}],
  monitoring: false,
  waiting: false,
  notifying: false,
  profileValues: {host: "printer.demo.local", port: 8899, timeout: 8, camera_port: 8080, camera_path: "/?action=stream"}
 };
 let sliceJob = null;
 let eventSequence = 0;
 const now = () => Date.now();
 const iso = value => new Date(value).toISOString();
 const copy = value => JSON.parse(JSON.stringify(value));
 const active = () => printer.machine === "PRINTING" || printer.machine === "PAUSED";

 function makeGcode() {
  const lines = [
   "; AD4 UI DEMO · simulated G-code · NOT FOR PRINTING",
   "; layer_height = 0.20",
   "; nozzle_diameter = 0.4",
   "; material_print_temperature = 205",
   "; material_bed_temperature = 55",
   "; estimated_time = 00:45:00",
   "; filament used [mm] = 1234",
   ";LAYER_COUNT:40", "G21", "G90", "M83"
  ];
  // The viewer counts only paths with positive extrusion, not travel moves.
  for (let layer = 0; layer < 40; layer++) {
   const z = ((layer + 1) * 0.2).toFixed(2);
   const r = (20 - layer * 0.05).toFixed(2);
   lines.push(
    `;LAYER:${layer}`, ";TYPE:WALL-OUTER", `G0 Z${z} F3000`,
    `G0 X-${r} Y-${r}`, `G1 X${r} E1 F1800`, `G1 Y${r} E1`,
    `G1 X-${r} E1`, `G1 Y-${r} E1`
   );
  }
  return lines.join("\n") + "\n";
 }
 const gcode = makeGcode();
 const cameraSvg = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360"><rect width="640" height="360" fill="#18211f"/><path d="M88 270h464M122 95h396v174H122z" fill="none" stroke="#6e8b82" stroke-width="8"/><path d="M230 135h180v112H230z" fill="#263a33" stroke="#4fda9c" stroke-width="5"/><path d="M242 220h156M254 202h132M269 184h102M284 166h74" stroke="#f2bd6d" stroke-width="6" stroke-linecap="round"/><circle cx="320" cy="113" r="10" fill="#4fda9c"/><text x="320" y="320" fill="#d5e0dc" font-family="sans-serif" font-size="20" text-anchor="middle">SIMULATED AD4 CAMERA</text></svg>'
 );

 function printElapsed() {
  const job = printer.job;
  if (!job) return 0;
  const current = printer.machine === "PRINTING" ? (now() - job.segmentStartedAt) / 1000 * speed.multiplier : 0;
  return Math.min(job.totalSeconds, job.elapsedBefore + current);
 }
 function printProgress() {
  return printer.job ? Math.min(100, printElapsed() / printer.job.totalSeconds * 100) : null;
 }
 function record(event, detail = {}) {
  printer.notifications.unshift({id: "demo-" + now() + "-" + (++eventSequence), kind: "printer", severity: "info", title: event, message: detail.message || event, created_at: iso(now()), read: false});
  printer.notifications.length = Math.min(printer.notifications.length, 20);
 }
 function status() {
  const progress = printProgress();
  const elapsed = printer.job ? Math.floor(printElapsed()) : null;
  const remaining = printer.job ? Math.max(0, Math.ceil(printer.job.totalSeconds - printElapsed())) : null;
  const warming = printer.machine === "HEATING";
  const warmSeconds = warming ? Math.min(1, (now() - printer.heatStartedAt) / 7000) : 1;
  const nozzleCurrent = printer.available ? Math.round(25 + (printer.nozzleTarget - 25) * warmSeconds) : null;
  const bedCurrent = printer.available ? Math.round(24 + (printer.bedTarget - 24) * warmSeconds) : null;
  return {
   machine_status: printer.machine,
   status_available: printer.available,
   ready_to_print: printer.available && (printer.machine === "READY" || printer.machine === "IDLE"),
   connection_status: printer.available ? "connected" : "unavailable",
   nozzle_current: nozzleCurrent,
   nozzle_target: printer.available ? printer.nozzleTarget : null,
   bed_current: bedCurrent,
   bed_target: printer.available ? printer.bedTarget : null,
   progress_percent: active() ? Math.round(progress) : null,
   elapsed_seconds: active() ? elapsed : null,
   remaining_seconds: active() ? remaining : null,
   remaining_seconds_estimate: active() ? remaining : null,
   current_file: printer.job?.name || null,
   layer_current: active() ? Math.max(1, Math.floor(progress / 100 * 40)) : null,
   layer_total: active() ? 40 : null,
   fan_on: printer.fan,
   chamber_fan_on: printer.chamberFan,
   light_on: printer.light,
   selection: copy(printer.selected),
   status_errors: printer.available ? {} : {connection: "Simulated disconnect"}
  };
 }
 function currentJob() {
  const value = status();
  return {
   active: active(), status: value, position: {x: 112.4, y: 108.2, z: (Math.max(1, value.layer_current || 1) * 0.2)},
   layer_current: value.layer_current, layer_total: 40, geometry_available: false,
   download_supported: false, source_error: active() ? "Toolpath is simulated; no printer file is attached." : null,
   source: null, job_token: null
  };
 }
 function session() {
  return {...copy(printer.selected), notifying: printer.notifying};
 }
 function files() { return copy(printer.files); }
 function startPrint(name = "3DBenchy_demo.gx") {
  printer.available = true;
  printer.machine = "PRINTING";
  printer.job = {name: String(name || "3DBenchy_demo.gx").split("/").pop(), totalSeconds: 2700, elapsedBefore: 0, segmentStartedAt: now()};
  record("Print started", {message: printer.job.name + " · simulated 45-minute print"});
  emitStatus();
 }
 function setScenario(scenario) {
  if (scenario === "ready") {
   printer.available = true; printer.machine = "READY"; printer.job = null;
  } else if (scenario === "printing") {
   startPrint("3DBenchy_demo.gx"); return;
  } else if (scenario === "paused") {
   if (!printer.job) startPrint("3DBenchy_demo.gx");
   printer.job.elapsedBefore = printElapsed(); printer.machine = "PAUSED";
  } else if (scenario === "offline") {
   printer.available = false; printer.machine = "OFFLINE";
  } else if (scenario === "error") {
   printer.available = true; printer.machine = "ERROR";
  } else if (scenario === "heating") {
   printer.available = true; printer.machine = "HEATING"; printer.heatStartedAt = now();
   printer.nozzleTarget = 205; printer.bedTarget = 55;
  } else if (scenario === "complete") {
   if (!printer.job) startPrint("3DBenchy_demo.gx");
   printer.job.elapsedBefore = printer.job.totalSeconds; printer.machine = "BUILDING_COMPLETED";
   record("Print complete", {message: "Simulated print finished"});
  }
  record("Printer state changed", {message: "Simulator state: " + printer.machine});
  emitStatus();
 }
 function emitStatus() {
  document.dispatchEvent(new CustomEvent("ad4:printer-state", {detail: status()}));
  renderPanel();
 }
 function renderPanel() {
  const mode = document.getElementById("ad4-demo-current-state");
  if (mode) mode.textContent = printer.available ? printer.machine : "OFFLINE";
  const progress = document.getElementById("ad4-demo-current-progress");
  if (progress) progress.textContent = active() ? Math.round(printProgress()) + "%" : "—";
  const clock = document.getElementById("ad4-demo-clock");
  if (clock) clock.textContent = "Clock " + speed.multiplier + "×";
 }
 function scheduleState() {
  return {scheduled: copy(printer.scheduled), notifications: copy(printer.notifications), unread: printer.notifications.filter(item => !item.read).length, server_time: iso(now())};
 }
 function json(value, statusCode = 200, headers = {}) {
  return new Response(JSON.stringify(value), {status: statusCode, headers: {"Content-Type": "application/json; charset=utf-8", "X-AD4-Demo": "hardcoded-browser-simulator", ...headers}});
 }
 function binary(value, type = "application/octet-stream", name = "simulated.gx") {
  return new Response(new Blob([value], {type}), {status: 200, headers: {"Content-Type": type, "Content-Disposition": `attachment; filename="${name}"`, "X-AD4-Demo": "hardcoded-browser-simulator"}});
 }
 function readJsonBody(init) {
  if (typeof init?.body !== "string") return {};
  try { return JSON.parse(init.body); } catch { return {}; }
 }
 function delay(ms, signal) {
  return new Promise((resolve, reject) => {
   if (signal?.aborted) return reject(new DOMException("Request cancelled", "AbortError"));
   const timer = setTimeout(() => { signal?.removeEventListener("abort", cancel); resolve(); }, ms);
   function cancel() { clearTimeout(timer); reject(new DOMException("Request cancelled", "AbortError")); }
   signal?.addEventListener("abort", cancel, {once: true});
  });
 }
 function requestSummary(method, url, statusCode) {
  calls.push({method, path: url.pathname + url.search, status: statusCode, time: now(), mocked: true});
  if (calls.length > 200) calls.shift();
 }
 function addFile(name) {
  let file = printer.files.find(item => item.name === name);
  if (file) return file;
  file = {name, path: "/simulated/" + name, estimated_seconds: 2700, hotend: 205, bed: 55, nozzle_diameter: 0.4, material: "PLA", uploaded_at: iso(now()), viewable: true};
  printer.files.unshift(file);
  return file;
 }
 function beginTimelapse(mode = "interval") {
  printer.timelapse = {id: "demo-timelapse", running: true, encoding: false, mode, frames: 0, startedAt: now(), error: null};
 }
 function timelapseState() {
  if (printer.timelapse.running) printer.timelapse.frames = Math.floor((now() - printer.timelapse.startedAt) / 10000 * speed.multiplier);
  const {startedAt, ...value} = printer.timelapse;
  return copy(value);
 }
 function telemetry() {
  return {monitoring: printer.monitoring, waiting: printer.waiting, wait_result: printer.waiting ? null : null,
   records: [{timestamp: iso(now() - 5000), event: "state_change", machine_status: printer.machine, nozzle_current: status().nozzle_current, bed_current: status().bed_current}, {timestamp: iso(now()), event: "status", machine_status: printer.machine}],
   server_time: iso(now())};
 }
 function startSlice() {
  sliceJob = {id: "demo-slice-" + now(), startedAt: now(), cancelled: false};
  return sliceJob;
 }
 function sliceProgress() {
  if (!sliceJob) return {state: "idle", stage: "", percent: null};
  if (sliceJob.cancelled) return {job_id: sliceJob.id, state: "cancelled", stage: "Cancelled", percent: null};
  const elapsed = now() - sliceJob.startedAt;
  const percent = Math.min(100, Math.floor(elapsed / 5200 * 100));
  const stages = [[18, "slice"], [42, "layerparts"], [66, "inset+skin"], [82, "support"], [99, "export"], [100, "Complete"]];
  const stage = stages.find(([limit]) => percent < limit)?.[1] || "Complete";
  return {job_id: sliceJob.id, state: percent >= 100 ? "completed" : "running", stage, percent};
 }
 function responseFor(url, method, init) {
  const path = url.pathname, body = readJsonBody(init), query = url.searchParams;
  if (path === "/api/version" && method === "GET") return json({version: "ui-demo", revision: "demo0001", mode: "simulated"});
  if (path === "/api/slice/engine" && method === "GET") return json({available: true, location: "demo", mode: "simulated", message: "Hardcoded UI simulator; no CuraEngine"});
  if (path === "/api/slice/jobs" && method === "POST") {
   const job = startSlice();
   return json({job_id: job.id}, 202, {"X-Trace-ID": "demo-trace-" + job.id});
  }
  if (path === "/api/slice/progress" && method === "GET") {
   const result = sliceProgress();
   if (query.get("job_id") && query.get("job_id") !== result.job_id) return json({error: "Simulated job not found"}, 404);
   return json(result);
  }
  if (path === "/api/slice/result" && method === "GET") {
   if (!sliceJob || query.get("job_id") !== sliceJob.id) return json({error: "Simulated job not found"}, 404);
   const progress = sliceProgress();
   if (progress.state !== "completed") return json({error: "Simulated result is still being prepared"}, 409);
   return json({engine: "demo", gcode, time_seconds: 2700, filament_mm: 1234});
  }
  if (path === "/api/slice/cancel" && method === "POST") {
   if (sliceJob) sliceJob.cancelled = true;
   return json({cancelled: Boolean(sliceJob)});
  }
  if (path === "/api/printer/status" && method === "GET") return json(status());
  if (path === "/api/printer/current-job" && method === "GET") return json(currentJob());
  if (path === "/api/printer/current-job/toolpath" && method === "GET") return json({segments: [], simulated: true});
  if (path === "/api/printer/current-job/fetch" && method === "POST") return json({available: false, simulated: true});
  if (path === "/api/printer/session" && method === "GET") return json(session());
  if (path === "/api/printer/files" && method === "GET") return json(files());
  if (path === "/api/printer/files/source" && method === "GET") return new Response(gcode, {headers: {"Content-Type": "text/plain; charset=utf-8", "X-AD4-Demo": "hardcoded-browser-simulator"}});
  if (path === "/api/printer/files/open" && method === "POST") return json({text: gcode, simulated: true});
  if (path === "/api/printer/files/delete" && method === "POST") {
   printer.files = printer.files.filter(file => file.path !== body.file);
   record("File removed", {message: String(body.file || "Simulated file")});
   return json({deleted: true, simulated: true});
  }
  if (path === "/api/printer/profiles" && method === "GET") return json([printer.selected.profile, "Secondary demo connection"]);
  if (path === "/api/printer/profiles" && method === "POST") return json({saved: true, name: String(body.name || "Demo connection")});
  if (path === "/api/printer/profiles/delete" && method === "POST") return json({deleted: true});
  if (path === "/api/printer/selection" && method === "POST") {
   if (body.host) printer.selected.host = String(body.host);
   if (body.profile) printer.selected.profile = String(body.profile);
   record("Connection selected", {message: printer.selected.profile});
   return json(session());
  }
  if (path === "/api/printer/discover" && method === "POST") return json([
   {name: "AD4 UI demo · Lab", ip: "192.168.1.50", port: 8899},
   {name: "AD4 UI demo · Backup", ip: "192.168.1.51", port: 8899}
  ]);
  if (path === "/api/printer/jobs" && method === "POST") {
   const name = query.get("name") || "3DBenchy_demo.gx";
   addFile(name);
   if (query.get("start") === "true") startPrint(name);
   if (query.get("timelapse") === "true") beginTimelapse(query.get("timelapse_mode") || "interval");
   record("Upload accepted", {message: name + " · simulated upload"});
   return json({remote_name: name, started: query.get("start") === "true", timelapse_error: null, simulated: true});
  }
  if (path === "/api/printer/upload" && method === "POST") {
   const name = query.get("name") || "uploaded_demo.gx";
   addFile(name);
   if (query.get("start") === "true") startPrint(name);
   return json({remote_name: name, simulated: true, timelapse_error: null});
  }
  if (path === "/api/printer/actions" && method === "POST") {
   if (!printer.available) return json({error: "Simulated printer is offline"}, 503);
   if (body.action === "pause" && printer.machine === "PRINTING") {
    printer.job.elapsedBefore = printElapsed(); printer.machine = "PAUSED";
   } else if (body.action === "resume" && printer.machine === "PAUSED") {
    printer.job.segmentStartedAt = now(); printer.machine = "PRINTING";
   } else if (body.action === "cancel") {
    printer.job = null; printer.machine = "READY"; printer.timelapse.running = false;
   } else if (body.action === "print") {
    startPrint(String(body.file || "3DBenchy_demo.gx").split("/").pop());
   } else if (body.action === "fan_on") printer.fan = true;
   else if (body.action === "fan_off") printer.fan = false;
   else if (body.action === "chamber_fan_on") printer.chamberFan = true;
   else if (body.action === "chamber_fan_off") printer.chamberFan = false;
   else if (body.action === "light_on") printer.light = true;
   else if (body.action === "light_off") printer.light = false;
   record("Printer action", {message: String(body.action || "Unknown action") + " · simulated"});
   emitStatus();
   return json({accepted: true, action: body.action, machine_status: printer.machine, simulated: true});
  }
  if (path === "/api/printer/camera" && method === "GET") return new Response(decodeURIComponent(cameraSvg.split(",")[1]), {headers: {"Content-Type": "image/svg+xml", "X-AD4-Demo": "hardcoded-browser-simulator"}});
  if (path === "/api/printer/camera/live" && method === "GET") return json({error: "Live camera is a local simulated SVG"}, 501);
  if (path === "/api/printer/timelapse" && method === "GET") return json(timelapseState());
  if (path === "/api/printer/timelapse" && method === "POST") {
   if (body.action === "start") beginTimelapse(body.mode || "interval");
   if (body.action === "stop") {
    if (printer.timelapse.running) printer.gallery.unshift({id: "demo-recording-" + now(), created_at: iso(printer.timelapse.startedAt), mode: printer.timelapse.mode, frames: printer.timelapse.frames, size_bytes: printer.timelapse.frames * 18500, video_ready: false, encoding: false, running: false});
    printer.timelapse = {id: null, running: false, encoding: false, mode: "interval", frames: 0, error: null};
   }
   return json(timelapseState());
  }
  if (path === "/api/printer/timelapses" && method === "GET") return json(copy(printer.gallery));
  if (path === "/api/printer/timelapses/delete" && method === "POST") {
   printer.gallery = printer.gallery.filter(item => item.id !== body.id);
   return json({deleted: true});
  }
  if (path === "/api/printer/timelapses/frame" && method === "GET") return new Response(decodeURIComponent(cameraSvg.split(",")[1]), {headers: {"Content-Type": "image/svg+xml"}});
  if (path === "/api/printer/timelapses/video" && method === "GET") return json({error: "No simulated video asset"}, 404);
  if (path === "/api/printer/timelapses/download" && method === "GET") return binary("Simulated video is unavailable.", "text/plain", "simulated.txt");
  if (path === "/api/printer/schedule" && method === "GET") return json(scheduleState());
  if (path === "/api/printer/schedule" && method === "POST") {
   if (body.action === "cancel") printer.scheduled = null;
   else if (body.action === "reschedule" && printer.scheduled) printer.scheduled.due_at = body.due_at || body.schedule_at;
   else if (body.action === "mark_read") printer.notifications.forEach(item => { item.read = true; });
   else if (body.action === "clear") printer.notifications = [];
   else if (body.schedule_at || body.due_at) printer.scheduled = {id: "demo-schedule", name: body.name || "3DBenchy_demo.gx", remote_path: body.remote_path || "/simulated/3DBenchy_demo.gx", due_at: body.schedule_at || body.due_at, created_at: iso(now()), selection: copy(printer.selected)};
   return json(scheduleState());
  }
  if (path === "/api/printer/notifications" && method === "POST") {
   printer.notifying = body.action === "start";
   return json({notifying: printer.notifying, simulated: true});
  }
  if (path === "/api/printer/diagnostics" && method === "GET") {
   const kind = query.get("kind") || "doctor";
   const output = kind === "position" ? {x: 112.4, y: 108.2, z: 8.2, simulated: true} : kind === "info" ? {model: "FlashForge Adventurer 4", firmware: "UI simulator 0.0", simulated: true} : {ok: true, checks: [{name: "UI simulator", status: "ok", detail: "No printer or network was contacted"}]};
   return json({output});
  }
  if (path === "/api/printer/tools/gx-name" && method === "POST") {
   const base = String(body.name || "3DBenchy_demo.gcode").replace(/\.[^.]+$/, "");
   return json({name: base + ".gx", remote_name: base + ".gx", simulated: true});
  }
  if (path === "/api/printer/tools/inspect" && method === "POST") return json({name: query.get("name") || "simulated.gcode", bytes: 86000, kind: "gcode", safe: true, metadata: {nozzle_diameter: 0.4, material: "PLA", nozzle_temperature: 205, bed_temperature: 55, layer_height: 0.2, estimated_seconds: 2700}, warnings: ["UI simulator response; no real file was inspected."], simulated: true});
  if (path === "/api/printer/tools/convert" && method === "POST") return binary("AD4-UI-DEMO-GX\n", "application/octet-stream", (query.get("name") || "simulated.gcode").replace(/\.[^.]+$/, ".gx"));
  if (path === "/api/printer/tools/preview" && method === "GET") return new Response(decodeURIComponent(cameraSvg.split(",")[1]), {headers: {"Content-Type": "image/svg+xml"}});
  if (path === "/api/printer/tools/log" && method === "GET") return binary("timestamp,event,source\n" + iso(now()) + ",simulated,ui-demo\n", "application/octet-stream", "ad4-ui-demo.jsonl");
  if (path === "/api/printer/tools/raw" && method === "GET") return json({output: "SIMULATED PRINTER FILES\n3DBenchy_demo.gx\nCalibration_cube.gx"});
  if (path === "/api/printer/tools/profile" && method === "GET") return json(copy(printer.profileValues));
  if (path === "/api/printer/tools/profile" && method === "POST") {
   printer.profileValues = {...printer.profileValues, ...(body.values || {})};
   return json({saved: true, name: body.name || "UI demo printer", simulated: true});
  }
  if (path === "/api/printer/tools/config" && method === "GET") return json({values: copy(printer.profileValues), simulated: true});
  if (path === "/api/printer/tools/config" && method === "POST") return json({saved: true, values: copy(printer.profileValues), simulated: true});
  if (path === "/api/printer/tools/monitor" && method === "POST") {
   printer.monitoring = body.action === "start";
   return json({monitoring: printer.monitoring, simulated: true});
  }
  if (path === "/api/printer/tools/wait" && method === "POST") {
   printer.waiting = body.action === "start";
   return json({waiting: printer.waiting, simulated: true});
  }
  if (path === "/api/printer/tools/telemetry" && method === "GET") return json(telemetry());
  if (path === "/api/printer/tools/rename" && method === "POST") {
   printer.name = String(body.name || printer.name);
   return json({renamed: true, name: printer.name, simulated: true});
  }
  if (path === "/api/observability/summary" && method === "GET") {
   const eventTotal = calls.length;
   return json({events_total: eventTotal, levels: {error: 0}, slices: {completed: sliceJob && sliceProgress().state === "completed" ? 1 : 0, failed: 0}, uploads: {confirmed: 0}, printer_command_failures: 0, http_latency_ms: {p95: 45}, uptime_seconds: Math.floor((now() - bootedAt) / 1000), server: {memory_rss_bytes: 0, disk_free_bytes: 0, load_average: [0]}, hourly: Array.from({length: 24}, (_, index) => ({hour: iso(now() - (23 - index) * 3600000), count: Math.floor(eventTotal / 24)})), window_hours: Number(url.searchParams.get("hours") || 24), observed_at: iso(now()), log_bytes: eventTotal * 96, printer: {machine_status: printer.machine}});
  }
  if (path === "/api/observability/events" && method === "GET") {
   const entries = calls.slice(-100).map(call => ({timestamp: iso(call.time), level: "info", category: "ui-demo", event: call.path.replace(/^\/api\//, ""), trace_id: null, detail: "Hardcoded browser-only response"}));
   const offset = Number(query.get("offset") || 0), limit = Number(query.get("limit") || 100);
   return json({events: entries.slice(offset, offset + limit), total: entries.length, offset, limit, event_types: [...new Set(entries.map(item => item.event))]});
  }
  unknown.push({method, path: url.pathname + url.search});
  return json({error: "No hardcoded UI simulator response for " + method + " " + url.pathname, simulated: true}, 501);
 }
 const bootedAt = now();
 async function simulatedFetch(input, init = {}) {
  const rawUrl = input instanceof Request ? input.url : input;
  const url = new URL(rawUrl, location.href);
  if (url.origin !== location.origin || !url.pathname.startsWith("/api/")) return nativeFetch(input, init);
  const method = String(init.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
  const signal = init.signal || (input instanceof Request ? input.signal : null);
  await delay(method === "GET" ? 65 : 240, signal);
  const response = responseFor(url, method, init);
  requestSummary(method, url, response.status);
  return response;
 }
 globalThis.fetch = simulatedFetch;

 document.addEventListener("click", event => {
  const link = event.target.closest?.("a[href]");
  if (!link) return;
  const url = new URL(link.href, location.href);
  if (url.origin !== location.origin || !url.pathname.startsWith("/api/")) return;
  event.preventDefault();
  if (url.pathname === "/api/printer/tools/log") {
   const blob = new Blob(["timestamp,event,source\n" + iso(now()) + ",simulated,ui-demo\n"], {type: "application/jsonl"});
   const anchor = document.createElement("a"); anchor.href = URL.createObjectURL(blob); anchor.download = "ad4-ui-demo.jsonl"; anchor.click();
   setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
  }
 });

 function addSimulatorPanel() {
  document.body.dataset.ad4Demo = "true";
  const banner = document.createElement("aside");
  banner.id = "ad4-ui-demo-banner";
  banner.setAttribute("role", "status");
  banner.innerHTML = '<strong>UI DEMO · SIMULATED AD4</strong><span>No real printer, printer LAN or backend is connected. Actions stay in this browser.</span>';
  const panel = document.createElement("details");
  panel.id = "ad4-ui-demo-panel";
  panel.innerHTML = '<summary>Simulator<span> · <span id="ad4-demo-current-state">READY</span> · <span id="ad4-demo-current-progress">—</span></span></summary>' +
   '<p>Choose a printer state or start a 45-minute sample print.</p>' +
   '<div class="ad4-demo-scenarios">' +
   '<button type="button" data-ad4-demo-state="ready">Ready</button>' +
   '<button type="button" data-ad4-demo-state="heating">Heating</button>' +
   '<button type="button" data-ad4-demo-state="printing">Printing</button>' +
   '<button type="button" data-ad4-demo-state="paused">Paused</button>' +
   '<button type="button" data-ad4-demo-state="complete">Complete</button>' +
   '<button type="button" data-ad4-demo-state="offline">Offline</button>' +
   '<button type="button" data-ad4-demo-state="error">Error</button></div>' +
   '<label class="ad4-demo-clock-label" for="ad4-demo-speed">Simulation clock · <span id="ad4-demo-clock">Clock 60×</span></label>' +
   '<input id="ad4-demo-speed" type="range" min="1" max="240" value="60" aria-label="Simulation clock multiplier">' +
   '<small>Print, heat-up and timelapse durations are simulated; no hardware command is sent.</small>';
  document.body.append(banner, panel);
  setTimeout(() => banner.remove(), 10_000);
  document.addEventListener("pointerdown", event => {
   if (panel.open && !panel.contains(event.target)) panel.open = false;
  });
  panel.addEventListener("keydown", event => {
   if (event.key === "Escape" && panel.open) {
    panel.open = false;
    panel.querySelector("summary").focus();
   }
  });
  panel.addEventListener("click", event => {
   const button = event.target.closest("button[data-ad4-demo-state]");
   if (button) setScenario(button.dataset.ad4DemoState);
  });
  document.getElementById("ad4-demo-speed").addEventListener("input", event => {
   speed.multiplier = Number(event.target.value);
   renderPanel(); emitStatus();
  });
  renderPanel();
 }
 if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", addSimulatorPanel, {once: true});
 else addSimulatorPanel();

 globalThis.AD4DemoBackend = {
  cameraImage: cameraSvg,
  get calls() { return copy(calls); },
  get unknown() { return copy(unknown); },
  get state() { return {...status(), simulated: true, speed_multiplier: speed.multiplier}; },
  setScenario,
  setSpeed(multiplier) { speed.multiplier = Math.max(1, Math.min(240, Number(multiplier) || 1)); renderPanel(); emitStatus(); },
  gcode
 };
 setInterval(() => {
  if (printer.machine === "HEATING" && now() - printer.heatStartedAt >= 7000) printer.machine = "READY";
  if (printer.machine === "PRINTING" && printProgress() >= 100) {
   printer.machine = "BUILDING_COMPLETED";
   record("Print complete", {message: "Simulated print finished"});
  }
  if (printer.timelapse.running) printer.timelapse.frames = Math.floor((now() - printer.timelapse.startedAt) / 10000 * speed.multiplier);
  emitStatus();
 }, 1000);
})();
