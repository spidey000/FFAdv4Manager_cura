/* AD4 Studio — progressive mobile UX around pinned MosaicSlicer.
 * All slicing stays on the authenticated Python server. Never emulate G-code.
 * All physical printer actions are delegated to the existing AD4 manager.
 */
(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const staticPreview = window.__AD4_STATIC_PREVIEW__ === true;
  const uiDemo = window.__AD4_UI_DEMO__ === true;
  document.body.dataset.ad4Static = String(staticPreview);
  const sidebar = byId("sidebar");
  const sidebarContainer = byId("sidebar-container");
  const viewer = byId("viewer");
  if (!sidebar || !sidebarContainer || !viewer) return;

  const node = (tag, id, className, label) => {
    const item = document.createElement(tag);
    if (id) item.id = id;
    if (className) item.className = className;
    if (label) item.textContent = label;
    return item;
  };
  const isMobile = () => matchMedia("(max-width: 767px)").matches;
  // The upstream viewer tab clips overflowing children. A fixed settings
  // sheet inside it can be visually present but untouchable behind canvas.
  // Portal the sheet to <body> on phones; restore it for desktop layout.
  const sidebarParent = sidebarContainer.parentNode;
  const sidebarNext = sidebarContainer.nextSibling;
  function placeSettingsSheet() {
    if (isMobile() && sidebarContainer.parentNode !== document.body)
      document.body.append(sidebarContainer);
    else if (!isMobile() && sidebarContainer.parentNode !== sidebarParent)
      sidebarParent.insertBefore(sidebarContainer, sidebarNext);
  }
  placeSettingsSheet();
  const scrim = node("button", "ad4-sheet-scrim");
  scrim.type = "button";
  scrim.setAttribute("aria-label", "Close print settings");
  document.body.append(scrim);

  const sheetHeader = node("div", "ad4-sheet-header");
  // Keep only the drag handle for the standalone mobile drawer.
  // Print/Filament v3 uses its top-level tab as the sole heading.
  sheetHeader.innerHTML = '<span class="ad4-handle" aria-hidden="true"></span>';
  const closeSheet = node("button", "ad4-sheet-close", "", "×");
  closeSheet.type = "button";
  closeSheet.setAttribute("aria-label", "Close print settings");
  sheetHeader.append(closeSheet);
  sidebar.prepend(sheetHeader);

  // Cura's native AD4 settings module now owns category/complexity tabs,
  // saved presets, reset controls and parameter help. Never duplicate its IDs.

  const syncLegacySheet = (open) => {
    // The full Print/Filament routes own visibility in the v3 shell.
    if (!document.body.dataset.ad4Screen)
      sidebarContainer.setAttribute("aria-hidden", String(isMobile() && !open));
  };
  const setSheet = (open) => {
    const next = Boolean(open && isMobile());
    document.body.classList.toggle("ad4-sheet-open", next);
    syncLegacySheet(next);
    settingsButton.setAttribute("aria-expanded", String(next));
    if (next) {
      closeSheet.focus({preventScroll:true});
    } else if (open && !isMobile()) {
      byId("setting-search")?.focus({preventScroll:true});
    }
  };
  scrim.addEventListener("click", () => setSheet(false));
  closeSheet.addEventListener("click", () => setSheet(false));
  window.addEventListener("keydown", event => {
    if (event.key === "Escape" && document.body.classList.contains("ad4-sheet-open")) {
      setSheet(false);
      settingsButton.focus({preventScroll:true});
    }
  });
  window.addEventListener("resize", () => {
    placeSettingsSheet();
    if (!isMobile()) document.body.classList.remove("ad4-sheet-open");
    const open = document.body.classList.contains("ad4-sheet-open");
    syncLegacySheet(open);
    settingsButton.setAttribute("aria-expanded", String(open));
  });
  syncLegacySheet(false);

  const pill = node("div", "ad4-model-pill");
  pill.innerHTML = '<span class="ad4-pill-dot"></span><strong>FlashForge Adventurer 4</strong>' +
    '<small>0.4 mm · Artillery PLA Basic</small>';
  viewer.append(pill);

  const hint = node("div", "ad4-empty-hint");
  hint.innerHTML = '<strong>Your build plate is ready</strong><span>Add an STL or 3MF model to begin. ' +
    'Adjust your slicing settings from the bottom bar.</span>';
  viewer.append(hint);

  const dock = node("nav", "ad4-bottom-dock");
  dock.setAttribute("aria-label", "Model and printer quick actions");
  dock.innerHTML = '<div id="ad4-dock-meta"><span id="ad4-dock-state" role="status">Loading model editor…</span>' +
    '<span id="ad4-dock-detail">Artillery PLA Basic · 0.4 mm</span></div>' +
    '<div id="ad4-dock-controls"></div>';
  document.body.append(dock);
  const controls = byId("ad4-dock-controls");
  const button = (id, label, classes, action) => {
    const b = node("button", id, classes, label);
    b.type = "button";
    b.addEventListener("click", action);
    controls.append(b);
    return b;
  };
  const settingsButton = button("ad4-dock-settings", "⚙ Settings", "ad4-dock-light",
    () => setSheet(!document.body.classList.contains("ad4-sheet-open") || !isMobile()));
  settingsButton.setAttribute("aria-expanded","false");
  settingsButton.setAttribute("aria-controls","sidebar-container");
  button("ad4-dock-model", "＋ Model", "ad4-dock-light",
    () => byId("stl-file")?.click());
  // Public Pages demo: a real manifold STL is opened through MosaicSlicer's
  // existing FileReader -> STLLoader -> Three.js model-viewer path.
  // This is a geometry preview only. We never synthesize print G-code.
  let demoPending = false;
  async function loadDemoModel() {
    if (demoPending) return;
    const editor = globalThis.app?.gui?.file;
    if (!editor?.load_file) return;
    demoPending = true;
    try {
      const res = await fetch("./demo-benchy.stl", {cache:"force-cache"});
      if (!res.ok) throw Error("Demo STL not available (HTTP " + res.status + ")");
      const data = await res.blob();
      const sample = new File([data], "3DBenchy.stl", {type:"model/stl"});
      editor.load_file(sample);
      // An exact, pinned third-party Benchy toolpath showcases the real G-code parser
      // and layer ruler in Pages. It is not CuraEngine output or print-safe.
      if (staticPreview) {
        // Wait for Mosaic to finish replacing the STL before exposing layer preview.
        for(let attempt=0;attempt<200;attempt++){
          if(Object.values(globalThis.app?.gui?.model_viewer?.models||{}).some(model=>model.name==="3DBenchy.stl")) break;
          await new Promise(resolve=>setTimeout(resolve,100));
        }
        if (!Object.values(globalThis.app?.gui?.model_viewer?.models||{}).some(model=>model.name==="3DBenchy.stl"))
          throw Error("3DBenchy STL did not finish loading");
        const path="./demo-benchy.gcode";
        const response=await fetch(path,{cache:"force-cache"});
        if (!response.ok) throw Error("3DBenchy G-code not available (HTTP "+response.status+")");
        const gcode=await response.text();
        const slicer=globalThis.app?.gui?.slicer;
        if (typeof slicer?.load_demo_gcode!=="function") throw Error("Demo parser bridge not available");
        slicer.load_demo_gcode(gcode);
        const exportPane=byId("slice-export-container");
        if(exportPane)exportPane.dataset.active="true";
        const estimate=byId("gcode-time-estimate");
        if(estimate)estimate.textContent="Demo preview only";
        document.dispatchEvent(new CustomEvent("ad4:demo-gcode-ready"));
      }
    } catch (error) {
      console.error("Could not load example STL", error);
      byId("ad4-dock-state").textContent = "3DBenchy demo failed to load";
      document.dispatchEvent(new CustomEvent("ad4:viewer-error",{
        detail:{code:/g.code|parser|toolpath/i.test(error.message)?"GCODE_DEMO_FAILED":"MODEL_DEMO_FAILED",message:"3DBenchy demo failed: "+error.message}
      }));
    } finally {
      demoPending = false;
    }
  }
  const demoButton = button("ad4-dock-demo", "◈ 3DBenchy", "ad4-dock-light", loadDemoModel);
  demoButton.hidden = !staticPreview && !uiDemo;
  const previewButton = button("ad4-dock-preview", "◫ Preview", "ad4-dock-light",
    () => byId("preview-tab-button")?.click());
  const sliceButton = button("ad4-dock-slice", "Slice model", "ad4-dock-primary",
    () => { if (!staticPreview && engineAvailable) byId("slice-button")?.click(); });
  const uploadButton = button("ad4-dock-upload", "Upload only", "ad4-dock-secondary",
    () => {
      if (staticPreview) return;
      byId("ad4-open-manager")?.click();
      globalThis.AD4Printer?.upload(false);
    });
  const printButton = button("ad4-dock-print", "Print", "ad4-dock-primary",
    () => {
      if (staticPreview) return;
      byId("ad4-open-manager")?.click();
      globalThis.AD4Printer?.upload(true);
    });
  const stateNode = byId("ad4-dock-state");
  const detailNode = byId("ad4-dock-detail");
  let engineAvailable = false;
  let engineNotice = staticPreview ? "Public preview · slicing and printer controls require local server" :
    uiDemo ? "Simulated slicer · no CuraEngine or backend" : "Checking server slicer…";
  let lastHasModel = false;

  const demo = node("div", "ad4-demo-band", "", uiDemo ?
    "UI DEMO · Simulated printer and slicing" : "DEMO · No server slicing");
  if (staticPreview || uiDemo) viewer.append(demo);

  // On Pages the actual bundled editor is usable for model viewing, not slicing.
  // Only the Linux origin can perform the native CuraEngine and AD4 operations.
  if (staticPreview) {
    byId("ad4-open-manager")?.setAttribute("disabled", "");
    byId("ad4-open-manager")?.setAttribute("title", "Available on the private Linux server");
    byId("preview-tab-button")?.setAttribute("title", "G-code preview requires server slicing");
    byId("slice-button")?.setAttribute("disabled", "");
  }
  let printerChecking=false,engineChecking=false,printerRetry=null;
  function showPrinter(status){
    const trigger=byId("ad4-open-manager");
    const label=status?.status_available===false?"Status unavailable":String(status?.machine_status||"Unknown");
    const online=status?.status_available!==false&&!/^(?:offline|disconnected|unknown|error)/i.test(label);
    document.body.classList.toggle("ad4-printer-online",online);
    if(trigger){trigger.textContent="AD4 · "+label.slice(0,24);trigger.title="Open printer manager · "+label}
  }
  document.addEventListener("ad4:printer-state",event=>showPrinter(event.detail));
  async function checkPrinter() {
    if(staticPreview||document.hidden||printerChecking||byId("ad4-manager")?.open||globalThis.AD4Printer?.busy||globalThis.AD4PreflightOpen)return;
    printerChecking=true;clearTimeout(printerRetry);
    try{
      const status=await globalThis.AD4Printer.api("/status");showPrinter(status);
      if(status.refreshing)printerRetry=setTimeout(checkPrinter,1500);
    }catch{showPrinter({status_available:false})}
    finally{printerChecking=false}
  }
  async function checkEngine() {
    if (staticPreview||document.hidden||engineChecking) return;
    engineChecking=true;
    try {
      const response = await fetch("./api/slice/engine", {cache:"no-store"});
      const state = await response.json();
      engineAvailable = response.ok && state.available === true &&
        (state.location === "server" || (uiDemo && state.location === "demo"));
      engineNotice = uiDemo ? "Simulated slicing · no CuraEngine" :
        engineAvailable ? "CuraEngine ready · server" : (state.error || "Server engine unavailable");
    } catch {
      engineAvailable = false;
      engineNotice = "Cannot reach server CuraEngine";
    }finally{engineChecking=false}
    if(Object.keys(globalThis.app?.gui?.model_viewer?.models||{}).length){
      document.dispatchEvent(new CustomEvent(
        engineAvailable?"ad4:viewer-recovered":"ad4:viewer-error",{
        detail:{code:"ENGINE_UNAVAILABLE",message:engineNotice}
      }));
    }
    refreshDock();
  }
  function refreshDock() {
    const app = globalThis.app;
    const gcode = app?.gui?.slicer?.exported_gcode;
    const modelName = app?.gui?.file?.stl_file_name;
    const progress = byId("slice-progress-container")?.dataset.active === "true";
    const hasGcode = typeof gcode === "string" && /^(?:G[01]\s|M10[49]\b)/m.test(gcode);
    const hasModel = Boolean(modelName) && Object.keys(app?.gui?.model_viewer?.models || {}).length > 0;
    const exported = hasModel && hasGcode && byId("slice-export-container")?.dataset.active === "true";
    document.body.classList.toggle("ad4-has-model", hasModel);
    const name = modelName ? String(modelName).split(/[\\/]/).pop() : "";
    if (progress) stateNode.textContent = uiDemo ? "Simulated slicing…" : "CuraEngine slicing on server…";
    else if (exported) stateNode.textContent = "G-code ready · " + name;
    else if (hasModel) stateNode.textContent = "Ready to slice · " + name;
    else stateNode.textContent = "No model loaded";
    const estimate = byId("gcode-time-estimate")?.textContent?.trim();
    const filament = byId("material-estimate")?.textContent?.trim();
    detailNode.textContent = exported && estimate ? [estimate,filament].filter(Boolean).join(" · ") : engineNotice;
    detailNode.title = detailNode.textContent;
    previewButton.hidden = !exported;
    sliceButton.hidden = exported;
    uploadButton.hidden = !exported;
    printButton.hidden = !exported;
    const plate=app?.gui?.model_viewer;
    const validPlate=hasModel && plate?.ad4_plate_status?.().valid===true;
    sliceButton.disabled = staticPreview || !engineAvailable || !validPlate || progress;
    sliceButton.title=!validPlate && hasModel?"Resolve the build plate error before slicing":
      (!engineAvailable?"Server CuraEngine unavailable":"");
    sliceButton.textContent = progress ? "Slicing…" : "Slice model";
    const scheduleLocked=staticPreview||!exported;
    if(globalThis.AD4Schedule){
      globalThis.AD4Schedule.lock(uploadButton, scheduleLocked, "");
      globalThis.AD4Schedule.lock(printButton, scheduleLocked, "");
    }else{
      uploadButton.disabled = scheduleLocked;
      printButton.disabled = scheduleLocked;
    }
    // The asynchronous demo STL finishes loading after users may already
    // be inspecting settings; do not automatically dismiss their drawer.
    if (hasModel !== lastHasModel) lastHasModel = hasModel;
  }

  byId("stl-file")?.addEventListener("change", () => { setSheet(false); setTimeout(refreshDock,500); });
  byId("prepare-tab-button")?.addEventListener("click", refreshDock);
  byId("preview-tab-button")?.addEventListener("click", () => setSheet(false));
  byId("ad4-open-manager")?.addEventListener("click", () => setSheet(false));
  if (staticPreview) {
    stateNode.textContent = "Model viewer · public demo";
    detailNode.textContent = engineNotice;
  }
  if (staticPreview) {
    function populateDemo() {
      if (!globalThis.app?.gui?.file?.stl_file_name) loadDemoModel();
    }
    if (document.body.dataset.ad4EditorState === "ready") populateDemo();
    else document.addEventListener("ad4:editor-ready", populateDemo, {once:true});
  }
  checkEngine();
  checkPrinter();
  refreshDock();
  document.addEventListener("ad4:schedule-state", refreshDock);
  setInterval(refreshDock, 800);
  if (!staticPreview) {
    setInterval(()=>{if(!engineAvailable)checkEngine()},60000);
    setInterval(checkPrinter,30000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) { if(!engineAvailable)checkEngine(); checkPrinter(); }
      else clearTimeout(printerRetry);
    });
  }
})();
