/* AD4 Studio v3. A full UX/navigation shell around the real Mosaic renderer.
 * No client slicing; the established server + protected printer bridge own actions.
 */
(() => {
"use strict";
const $ = id => document.getElementById(id);
const staticPreview = window.__AD4_STATIC_PREVIEW__ === true;
const root = document.body;

/* The UI version is deliberately independent of the Python backend version.
 * The build system replaces REVISION_UI with the exact frontend checkout hash.
 * Neither a GitHub Pages preview nor a failed API request may invent a backend version.
 */
const VERSION_UI = "0.5.0";
const REVISION_UI = "__AD4_FRONTEND_REV__";
const validRevision = value => /^[0-9a-f]{7,40}$/i.test(value || "");
const versionStamp = document.createElement("div");
versionStamp.id = "ad4-version-stamp";
versionStamp.setAttribute("aria-label", "Frontend and backend versions");
const uiStamp = document.createElement("span");
uiStamp.id = "ad4-version-ui";
uiStamp.textContent = "UI v" + VERSION_UI + (validRevision(REVISION_UI) ? " · " + REVISION_UI : "");
uiStamp.title = "Frontend build " + (validRevision(REVISION_UI) ? REVISION_UI : "revision unavailable");
const apiStamp = document.createElement("span");
apiStamp.id = "ad4-version-api";
apiStamp.textContent = staticPreview ? "API —" : "API …";
apiStamp.title = staticPreview ? "No backend on GitHub Pages" : "Checking backend version";
versionStamp.append(uiStamp, apiStamp);
document.getElementById("viewer")?.append(versionStamp);
let versionChecking=false,versionCheckedAt=0,syncAppSystemStatus=()=>{};
async function refreshBackendVersion() {
  if (staticPreview||document.hidden||versionChecking||Date.now()-versionCheckedAt<60000) return;
  versionChecking=true;versionCheckedAt=Date.now();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch("./api/version", {
      cache: "no-store", credentials: "same-origin", signal: controller.signal
    });
    if (!response.ok) throw new Error("Backend version unavailable");
    const info = await response.json();
    if (!info || typeof info.version !== "string" ||
        !/^[0-9A-Za-z][0-9A-Za-z.+_-]{0,31}$/.test(info.version)) {
      throw new Error("Invalid backend version response");
    }
    const rev = validRevision(info.revision) ? " · " + info.revision.slice(0, 8) : "";
    apiStamp.textContent = "API v" + info.version + rev;
    apiStamp.title = "Backend " + info.version + (rev ? " (" + info.revision + ")" : " (revision unavailable)");
  } catch (_) {
    apiStamp.textContent = "API offline";
    apiStamp.title = "Backend disconnected or version endpoint unavailable";
  } finally {
    clearTimeout(timeout);versionChecking=false;
    syncAppSystemStatus?.();
  }
}
if (!staticPreview) {
  refreshBackendVersion();
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshBackendVersion();
  });
}


/* Always-visible, accessible slicing progress, including mobile where the
 * original Mosaic sidebar/progress element is inside a collapsed panel. */
const sliceHud = document.createElement("section");
sliceHud.id = "ad4-slice-progress-hud";
sliceHud.hidden = true;
sliceHud.setAttribute("role", "status");
sliceHud.setAttribute("aria-live", "polite");
sliceHud.innerHTML = '<div class="ad4-slice-hud-title"><strong>CuraEngine · Slicing</strong><strong id="ad4-slice-hud-percent">—</strong></div>'+
  '<progress id="ad4-slice-hud-bar" max="100"></progress>'+
  '<div class="ad4-slice-hud-foot"><span id="ad4-slice-hud-stage">Preparing…</span>'+
  '<span id="ad4-slice-hud-elapsed"></span><button type="button" id="ad4-slice-hud-cancel">Cancel</button></div>';
root.append(sliceHud);
sliceHud.querySelector("#ad4-slice-hud-cancel").addEventListener("click", () => {
  const button=sliceHud.querySelector("#ad4-slice-hud-cancel");
  if(button.textContent==="Dismiss"){sliceHud.hidden=true;return}
  document.getElementById("cancel-button")?.click();
});
let hideSliceHud, sliceElapsedTimer, lastSliceStartedAt = 0;
const sliceStageNames = {
  "slice": "Generating layers", "layerparts": "Building layer contours",
  "inset+skin": "Walls and solid surfaces", "support": "Generating supports",
  "export": "Writing G-code", "Engine running": "Engine running · waiting for phase",
  "Waiting for CuraEngine": "Waiting for CuraEngine", "Uploading model": "Uploading model",
  "Downloading G-code": "Downloading G-code", "Preparing result": "Preparing result",
  "Saving browser copy": "Saving recovery copy in this browser",
  "Cancelling": "Cancellation requested", "Cancelled": "Cancelled"
};
function sliceElapsed(){
 const target=sliceHud.querySelector("#ad4-slice-hud-elapsed");
 target.textContent=lastSliceStartedAt?"Elapsed "+Math.floor((performance.now()-lastSliceStartedAt)/1000)+"s":"";
}
function setSliceHud(info){
 clearTimeout(hideSliceHud);
 if(Number.isFinite(info.startedAt))lastSliceStartedAt=info.startedAt;
 const terminal=info.state==="cancelled"||info.state==="failed"||info.state==="cancel-unconfirmed";
 sliceHud.hidden=false;
 const numeric=Number.isFinite(info.percent),bar=sliceHud.querySelector("#ad4-slice-hud-bar");
 if(numeric)bar.value=Math.max(0,Math.min(100,info.percent));else bar.removeAttribute("value");
 sliceHud.querySelector("#ad4-slice-hud-percent").textContent=numeric?Math.round(info.percent)+"%":info.state==="reconnecting"?"Reconnecting…":"Working…";
 let stage=sliceStageNames[info.stage]||info.stage||"CuraEngine processing";
 if(info.state==="reconnecting")stage="Reconnecting · "+stage;
 if(info.state==="failed")stage=info.message||"Slicing failed";
 if(info.state==="cancel-unconfirmed")stage="Cancellation could not be confirmed";
 sliceHud.querySelector("#ad4-slice-hud-stage").textContent=stage;
 const button=sliceHud.querySelector("#ad4-slice-hud-cancel");
 button.hidden=info.state==="completed"||info.state==="cancelled";
 button.textContent=terminal?"Dismiss":"Cancel";
 sliceElapsed();clearInterval(sliceElapsedTimer);
 if(!terminal&&info.state!=="completed")sliceElapsedTimer=setInterval(sliceElapsed,1000);
 if(info.state==="completed"||info.state==="cancelled")hideSliceHud=setTimeout(()=>{sliceHud.hidden=true},1600);
}
document.addEventListener("ad4:slice-progress",event=>setSliceHud(event.detail||{}));
document.addEventListener("ad4:preview-progress",event=>{
 if(event.detail?.busy)setSliceHud({state:"running",stage:"Preparing layer preview",startedAt:performance.now()});
 else if(!sliceHud.hidden&&sliceHud.querySelector("#ad4-slice-hud-stage").textContent==="Preparing layer preview"){
  clearInterval(sliceElapsedTimer);hideSliceHud=setTimeout(()=>{sliceHud.hidden=true},500);
 }
});

const make = (tag,klass,text) => {
  const el = document.createElement(tag);
  if(klass) el.className=klass;
  if(text!==undefined) el.textContent=text;
  return el;
};
// Icons come from the bundled Lucide package, not independent handcrafted SVG paths.
const svg=name=>'<span class="ad4-lucide" data-ad4-icon="'+name+'"></span>';
document.addEventListener("ad4:icons-ready",()=>globalThis.AD4Icons?.hydrate());
const navButton = (name,label,click) => {
 const b=make("button","ad4-v3-icon-button");
 b.type="button";b.dataset.tab=name;b.innerHTML=svg(name)+"<span>"+label+"</span>";
 b.addEventListener("click",click);return b;
};
const TOP=[["cube","Preview","preview"],["wrench","Print","print"],["filament","Filament","filament"],["printer","Printer","printer"],["gear","App","app"]];
let current="preview",tool="file",managerPane="camera",lastGcode=false,previousModelCount=0;
let savedPreviewOpen=false;
const modelCount=()=>Object.keys(globalThis.app?.gui?.model_viewer?.models||{}).length;
const header=make("header","ad4-v3-header");header.id="ad4-v3-header";
// Compact layout: no branded secondary header.
const top=make("nav","ad4-v3-top");top.id="ad4-v3-top";top.setAttribute("aria-label","Main sections");
root.append(header,top);
// Read-only printer telemetry. A successful request is not a confirmed print.
const printerStrip=make("section","ad4-printer-strip");printerStrip.id="ad4-printer-strip";
printerStrip.setAttribute("role","status");printerStrip.setAttribute("aria-live","polite");
printerStrip.innerHTML='<span class="ad4-printer-strip-dot" aria-hidden="true"></span>'+
 '<strong id="ad4-strip-state">Printer · checking…</strong>'+
 '<strong id="ad4-strip-percent" aria-live="off" hidden></strong>'+
 '<span id="ad4-strip-times" role="timer" aria-live="off" hidden></span>'+
 '<span id="ad4-strip-feedback" hidden></span>';
root.append(printerStrip);
let feedbackTimer;
function clearPrinterFeedback(){
 clearTimeout(feedbackTimer);
 const field=$("ad4-strip-feedback");field.hidden=true;field.textContent="";delete field.dataset.awaitingPrint;
}
function printerSeconds(measured,estimate){
 const valid=seconds=>typeof seconds==="number"&&Number.isFinite(seconds)&&seconds>=0&&seconds<=30*86400;
 if(valid(measured))return {seconds:measured,estimated:false};
 return valid(estimate)?{seconds:estimate,estimated:true}:null;
}
function compactPrintTime(seconds){
 const minutes=Math.floor(seconds/60);
 if(!minutes&&seconds>0)return "<1m";
 const hours=Math.floor(minutes/60),remainder=minutes%60;
 return hours?hours+"h"+(remainder?remainder+"m":""):minutes+"m";
}
function updatePrinterStrip(state){
 const machine=String(state?.machine_status||"");
 const available=state?.status_available!==false&&!state?.stale&&machine&&
  !/OFFLINE|DISCONNECT|UNAVAILABLE|ERROR|UNKNOWN|NOT CONNECTED/i.test(machine);
 const active=available&&/^(BUILDING|BUILDING_FROM_SD|PRINTING|PAUSED|PAUSED_FROM_SD)$/i.test(machine);
 const paused=active&&/^PAUSED/i.test(machine);
 const label=staticPreview?"Printer · public preview":
  !available?"Printer · status unavailable":paused?"Printer · paused":
  active?"Printer · printing":"Printer · "+machine.toLowerCase();
 const field=$("ad4-strip-state");if(field.textContent!==label)field.textContent=label;
 printerStrip.dataset.state=staticPreview?"offline":!available?"offline":paused?"paused":active?"printing":"idle";
 const raw=state?.progress_percent,percent=Number(raw);
 const valid=active&&raw!==null&&raw!==undefined&&raw!==""&&Number.isFinite(percent)&&percent>=0&&percent<=100;
 const value=valid?Math.round(percent)+"%":"";
 const percentField=$("ad4-strip-percent");percentField.hidden=!valid;
 if(percentField.textContent!==value)percentField.textContent=value;
 const times=$("ad4-strip-times");times.hidden=!active;
 if(active){
  const elapsed=printerSeconds(state.elapsed_seconds,state.elapsed_seconds_estimate);
  const remaining=printerSeconds(state.remaining_seconds,state.remaining_seconds_estimate);
  const elapsedText=elapsed?(elapsed.estimated?"≈":"")+compactPrintTime(elapsed.seconds):"—";
  const remainingText=remaining?(remaining.estimated?"≈":"")+compactPrintTime(remaining.seconds):"—";
  const label=elapsedText+" rem "+remainingText;
  if(times.textContent!==label)times.textContent=label;
  const explanation="Elapsed "+elapsedText+"; remaining "+remainingText+
   ". ≈ means estimated from file and reported SD progress; — means unavailable.";
  times.title=explanation;times.setAttribute("aria-label",explanation);
 }else if(times.textContent)times.textContent="";
 if(active&&$("ad4-strip-feedback").dataset.awaitingPrint==="true")clearPrinterFeedback();
}
document.addEventListener("ad4:printer-state",event=>updatePrinterStrip(event.detail));
document.addEventListener("ad4:printer-feedback",event=>{
 const {phase,message}=event.detail||{},field=$("ad4-strip-feedback");
 clearTimeout(feedbackTimer);
 field.textContent=String(message||"Printer action unavailable").slice(0,200);
 field.title=field.textContent;field.hidden=false;
 field.dataset.awaitingPrint=phase==="success"&&/Print requested/.test(message||"")?"true":"false";
 field.setAttribute("role",phase==="error"?"alert":"status");
 if(innerWidth<=600&&["printing","paused"].includes(printerStrip.dataset.state))
  notify(field.textContent,phase==="pending"?0:phase==="error"?8500:4200);
 if(phase!=="pending"&&field.dataset.awaitingPrint!=="true")feedbackTimer=setTimeout(clearPrinterFeedback,8500);
});
updatePrinterStrip(null);
function closeStatusMenu(){}
const bottom=make("nav","ad4-v3-bottom");bottom.id="ad4-v3-bottom";bottom.setAttribute("aria-label","Editor tools");
root.append(bottom);
const action=make("section","ad4-v3-action-row");action.id="ad4-v3-action-row";root.append(action);
const extra=make("section","ad4-v3-extra");extra.id="ad4-v3-extra";root.append(extra);
const note=make("div","ad4-v3-toast");note.id="ad4-v3-toast";note.setAttribute("role","status");note.hidden=true;
note.innerHTML='<span id="ad4-v3-toast-message"></span><button type="button" aria-label="Dismiss notification">×</button>';
note.querySelector("button").addEventListener("click",()=>{note.hidden=true});root.append(note);
let noteHandle;
// Both the model scene and the layer toolpath share the viewer's notice area.
const viewerNotices=make("div","ad4-viewer-notices");
$("viewer").append(viewerNotices);
// Errors are text-only to avoid interpreting filenames/server messages as HTML.
const viewerError=document.createElement("aside");
viewerError.id="ad4-viewer-error";
viewerError.hidden=true;
viewerError.setAttribute("role","alert");
viewerError.setAttribute("aria-live","assertive");
viewerError.innerHTML='<strong id="ad4-viewer-error-heading">Cannot slice</strong>'+
 '<p id="ad4-viewer-error-message"></p>'+
 '<button type="button" id="ad4-viewer-error-dismiss" aria-label="Dismiss viewer error">×</button>';
viewerNotices.append(viewerError);
const viewerErrors=new Map(),viewerErrorTimers=new Map(),dismissedViewerErrors=new Map();
const priorities={plate:100,model:80,slicer:70,transfer:65,layers:60,engine:50,operation:40};
let plateErrorSignature="",shownViewerChannel=null;
function renderViewerError(){
 const candidates=[...viewerErrors.entries()]
  .sort((a,b)=>(priorities[b[0]]||0)-(priorities[a[0]]||0));
 const first=candidates[0];
 shownViewerChannel=first?.[0]||null;
 if(!first){viewerError.hidden=true;return}
 viewerError.hidden=false;
 $("ad4-viewer-error-heading").textContent=first[1].heading;
 $("ad4-viewer-error-message").textContent=first[1].message;
 viewerError.dataset.errorCode=first[1].code;
}
function removeViewerError(channel,dismissed=false){
 const entry=viewerErrors.get(channel);
 clearTimeout(viewerErrorTimers.get(channel));viewerErrorTimers.delete(channel);
 viewerErrors.delete(channel);
 if(dismissed&&entry)dismissedViewerErrors.set(channel,entry.signature);
 else dismissedViewerErrors.delete(channel);
 renderViewerError();
}
function showViewerError(channel,code,message,heading="Editor error"){
 const text=String(message||"Unknown error").slice(0,400);
 const signature=code+"|"+heading+"|"+text;
 if(dismissedViewerErrors.get(channel)===signature||viewerErrors.get(channel)?.signature===signature)return;
 clearTimeout(viewerErrorTimers.get(channel));
 viewerErrors.set(channel,{code,heading,message:text,signature});
 viewerErrorTimers.set(channel,setTimeout(()=>removeViewerError(channel,true),8000));
 renderViewerError();
}
function clearViewerError(channel){removeViewerError(channel)}
$("ad4-viewer-error-dismiss").addEventListener("click",()=>{
 if(shownViewerChannel)removeViewerError(shownViewerChannel,true);
});
function currentPlateStatus(){
 const plate=globalThis.app?.gui?.model_viewer;
 if(!plate || modelCount()===0)return null;
 return plate.ad4_plate_status?.() || {valid:false,code:"PLATE_CHECK_UNAVAILABLE",
  reason:"Build plate validation is not ready. Slicing is blocked."};
}
function updatePlateError(){
 const status=currentPlateStatus();
 const signature=status&&!status.valid?status.code+"|"+status.reason:"";
 if(signature===plateErrorSignature)return;
 plateErrorSignature=signature;
 if(signature)showViewerError("plate",status.code,status.reason+
  " · Correct the model before slicing.","Slice blocked · Build plate");
 else clearViewerError("plate");
}
document.addEventListener("ad4:plate-rejected",event=>{
 showViewerError("operation",event.detail?.code||"ARRANGE_NO_SPACE",
  event.detail?.reason||"Auto Arrange could not fit all models. Change their size or orientation.",
  "Auto Arrange unavailable · No models moved");
});
document.addEventListener("ad4:plate-status",()=>{
 clearViewerError("operation");
 updatePlateError();
});
document.addEventListener("ad4:plate-valid",()=>{clearViewerError("operation");updatePlateError()});
document.addEventListener("ad4:viewer-error",event=>{
 const info=event.detail||{},code=String(info.code||"EDITOR_ERROR");
 const channel=/GCODE|LAYER|PREVIEW|WEBGL/.test(code)?"layers":
  /MODEL|FILE/.test(code)?"model":/PRINT_TRANSFER/.test(code)?"transfer":
  /ENGINE/.test(code)?"engine":"slicer";
 showViewerError(channel,code,info.message||"The operation could not be completed",
  channel==="layers"?"Layer preview error":
  channel==="model"?"Model loading error":
  channel==="engine"?"CuraEngine unavailable":
  channel==="transfer"?"Printer transfer error":"Slicing error");
});
document.addEventListener("ad4:slice-progress",event=>{
 const info=event.detail||{};
 if(info.state==="running"||info.state==="completed")clearViewerError("slicer");
 else if(info.state==="failed")showViewerError("slicer","SLICE_FAILED",
  info.message||"CuraEngine could not generate the G-code. Check the model and server.",
  "Slicing failed");
});
document.addEventListener("ad4:demo-gcode-ready",()=>clearViewerError("layers"));
document.addEventListener("ad4:viewer-recovered",event=>{
 const code=String(event.detail?.code||"");
 if(code.startsWith("GCODE")||code.startsWith("LAYER"))clearViewerError("layers");
 if(code.startsWith("MODEL")||code.startsWith("FILE"))clearViewerError("model");
 if(code.startsWith("ENGINE"))clearViewerError("engine");
 if(code.startsWith("PRINT_TRANSFER"))clearViewerError("transfer");
});
document.addEventListener("ad4:models-changed",()=>{clearViewerError("model");updatePlateError()});
const sceneCanvas=$("stl-viewer");
sceneCanvas?.addEventListener("webglcontextlost",event=>{
 event.preventDefault();
 showViewerError("layers","WEBGL_CONTEXT_LOST",
   "The 3D graphics context was lost. Try another browser tab or reload if it does not recover.",
   "3D renderer unavailable");
});
sceneCanvas?.addEventListener("webglcontextrestored",()=>clearViewerError("layers"));
function positionNotification(){
 const inViewer=["preview","transform","sliced"].includes(root.dataset.ad4Screen);
 const restore=viewerNotices.querySelector(".ad4-restore-dialog");
 if(restore)restore.hidden=!inViewer;
 const parent=inViewer?viewerNotices:root;
 if(note.parentElement!==parent)parent.prepend(note);
}
function notify(message,duration=4200){
 positionNotification();
 $("ad4-v3-toast-message").textContent=message;note.hidden=false;clearTimeout(noteHandle);
 if(duration>0)noteHandle=setTimeout(()=>note.hidden=true,duration);
}
document.addEventListener("ad4:plate-arranged",event=>{
 notify(event.detail?.count===1?"Model positioned safely":"Models arranged without collisions");
});
// Reject print/slice actions even if another component bypasses this UI.
document.addEventListener("click",event=>{
 if (!event.target?.closest?.("#slice-button,#ad4-v3-run-slice,#ad4-dock-slice")) return;
 const plate=globalThis.app?.gui?.model_viewer;
 const status=currentPlateStatus();
 if(status?.valid!==true){
   event.preventDefault();event.stopImmediatePropagation();
   updatePlateError();
   if(!status)showViewerError("model","NO_MODEL","Add a model before slicing","Slice blocked");
 }
},true);
function closeSheet(){
 if(root.classList.contains("ad4-sheet-open"))$("ad4-sheet-close")?.click();
}
function ensureSheet(){
 if(innerWidth<=767&&!root.classList.contains("ad4-sheet-open"))$("ad4-dock-settings")?.click();
}
function sliceReady(){return !savedPreviewOpen && $("slice-export-container")?.dataset.active==="true" && typeof globalThis.app?.gui?.slicer?.exported_gcode==="string";}
function hasModel(){return Boolean(globalThis.app?.gui?.file?.stl_file_name) && modelCount()>0;}
function refreshState(){
 updatePlateError();
 const status=currentPlateStatus(),plateValid=status?.valid===true;
 const model=hasModel(),sliced=model&&sliceReady();
 const nativeSlice=$("slice-button");
 if(nativeSlice)nativeSlice.disabled=staticPreview||!model||!plateValid;
 if(previousModelCount>0 && modelCount()===0){$("slice-export-container")?.setAttribute("data-active","false")}
 previousModelCount=modelCount();
 root.classList.toggle("ad4-has-model",model);
 root.classList.toggle("ad4-v3-sliced",sliced);
 const name=globalThis.app?.gui?.file?.stl_file_name||"";
 const label=null;
 if(label)label.textContent=model?name.split(/[\\/]/).pop():"No model loaded";
 const state=null;
 if(state)state.textContent=sliced?[$("gcode-time-estimate")?.textContent,$("material-estimate")?.textContent].filter(Boolean).join(" · "):model?"Ready for CuraEngine · server-side slicing":"STL or 3MF · FlashForge Adventurer 4";
 const slice=$("ad4-dock-slice");
 if(slice)slice.disabled=staticPreview || !model || !plateValid || $("slice-progress-container")?.dataset.active==="true";
 const newPreview=$("ad4-v3-preview-status");
 if(newPreview)newPreview.textContent=savedPreviewOpen?(globalThis.AD4StoredPreview?"Retained printer-file source · review only":"Saved G-code · preview only"):sliced?(staticPreview?"Demo G-code · preview only":"Real G-code ready"):"Slice a model to preview layers";
 const navSlice=$("ad4-v3-nav-slice");if(navSlice)navSlice.classList.toggle("ready",sliced);
 const slicingBusy=$("slice-progress-container")?.dataset.active==="true";
 const start=$("ad4-v3-run-slice");if(start){start.hidden=staticPreview||!model||sliced;start.disabled=staticPreview||slicingBusy||!plateValid}
 const preview=$("ad4-v3-show-layers");if(preview)preview.hidden=!sliced&&!savedPreviewOpen;
 updateSliceActions(sliced);
 // Native G-code layers remain authoritative; the range controls act on actual mesh groups.
 if(current==="sliced")requestAnimationFrame(initLayerRulers);
 viewerTransform.hidden=!["preview","transform"].includes(current);
 syncModelsDock();
 const progressBadge=$("ad4-v3-progress");
 if(progressBadge)progressBadge.hidden=!sliced;
}
function topActive(){
 for(const b of top.querySelectorAll("button"))b.setAttribute("aria-pressed",String(b.dataset.route===(current==="sliced"||current==="transform"||current==="slice-info"?"preview":current)));
}
function activate(name){
 // Both screens share Three.js camera and OrbitControls. Preserve world pose.
 const renderApi=globalThis.app?.gui?.renderer;
 const orbit=renderApi?.controls,cam=renderApi?.camera;
 const retainCamera=cam&&orbit&&
   ["preview","sliced","transform","slice-info"].includes(current)&&
   ["preview","sliced","transform","slice-info"].includes(name);
 const pose=retainCamera?{
   position:cam.position.clone(),quaternion:cam.quaternion.clone(),
   target:orbit.target.clone(),zoom:cam.zoom
 }:null;
 closeStatusMenu();closeSheet();closeModelsMenu();
 current=name;
 if(name!=="sliced"&&savedPreviewOpen){
  globalThis.app?.gui?.saved_preview?.set_saved_preview(null);
  savedPreviewOpen=false;
  globalThis.AD4StoredPreview=null;
 }
 root.dataset.ad4Screen=name;
 $("sidebar-container")?.setAttribute("aria-hidden",String(name!=="print"&&name!=="filament"));
 if(name==="print"||name==="filament")
  document.dispatchEvent(new CustomEvent("ad4:enter-settings",{detail:{screen:name}}));
 if(name==="preview"||name==="transform"||name==="slice-info")$("prepare-tab-button")?.click();
 if(name==="sliced"){
  if(!sliceReady()&&!savedPreviewOpen){
   showViewerError("layers","GCODE_MISSING",
    "Slice a model on the server before opening the layer preview.",
    "No layer preview available");
   notify("Slice a model on the server to view actual layers");current="preview";root.dataset.ad4Screen="preview";$("prepare-tab-button")?.click()}
  else $("preview-tab-button")?.click();
 }
 if(name==="app"||name==="printer"||name==="slice-info")closeSheet();
 // Entering Printer opens the existing controller as an inline non-modal panel.
 // Leaving closes it and stops video and printer polling.
 const embeddedManager=$("ad4-manager");
 if(name==="printer"){
  if(embeddedManager&&!embeddedManager.open)document.dispatchEvent(new Event("ad4:printer-enter"));
  document.dispatchEvent(new Event("ad4:printer-reset"));
  // On every entry, including repeated clicks on Printer, start at the overview.
  const printerScroll=$("ad4-v3-printer-page");
  if(printerScroll){
   printerScroll.scrollTop=0;
   requestAnimationFrame(()=>requestAnimationFrame(()=>{
    if(root.dataset.ad4Screen==="printer")printerScroll.scrollTop=0;
   }));
  }
 }else if(embeddedManager?.open){
  embeddedManager.close();
 }
 if(name==="transform")setTransform("rotate");
 positionNotification();
 topActive();renderTools();refreshState();
 if(name==="app"){
  loadRecoveredSlice();
  refreshGxName();
  updatePresetCounts();
  updateCostSummary();
  syncAppSystemStatus();
  refreshAppEngineStatus();
 }else gxNameRequest?.abort();
 if(pose)requestAnimationFrame(()=>{
   cam.position.copy(pose.position);
   cam.quaternion.copy(pose.quaternion);
   cam.zoom=pose.zoom;cam.updateProjectionMatrix();
   orbit.target.copy(pose.target);orbit.update();
   renderApi.invalidate();
 });
 dispatchEvent(new Event("resize"));
}
for(const [symbol,label,route] of TOP){
 const b=navButton(symbol,label,()=>activate(route));b.dataset.route=route;top.append(b);
}
const printerPage=make("section","ad4-v3-info-page");printerPage.id="ad4-v3-printer-page";
printerPage.innerHTML='<h2>Adventurer 4</h2><p id="ad4-v3-printer-page-state">Checking printer connection…</p>';
root.append(printerPage);
const sliceInfo=make("section","ad4-v3-info-page");sliceInfo.id="ad4-v3-slice-info";
sliceInfo.innerHTML='<h2>Server-side slicing</h2><div class="ad4-v3-info-card"><strong>CuraEngine is not available on GitHub Pages</strong><p>The 3D model and Cura settings work in the public preview. To generate G-code or GX, open this application on your authenticated Linux server.</p><button type="button" id="ad4-v3-return-preview">Return to model</button></div>';
root.append(sliceInfo);
if(!staticPreview){
 sliceInfo.querySelector(".ad4-v3-info-card").hidden=true;
 const panel=make("div","ad4-v3-info-card");panel.id="ad4-v3-recovered-panel";
 panel.append(make("p",null,"No model is loaded. Browse saved jobs in App, or open a model to slice."));
 const generate=make("button",null,"Slice model");generate.id="ad4-v3-slice-info-generate";
 generate.type="button";generate.hidden=true;
 generate.addEventListener("click",()=>$("ad4-dock-slice")?.click());panel.append(generate);
 const browse=make("button",null,"Open saved jobs");browse.type="button";browse.addEventListener("click",openSavedLibrary);panel.append(browse);
 sliceInfo.append(panel);
}
$("ad4-v3-return-preview").addEventListener("click",()=>activate("preview"));
// File overlay removed from viewport.
/* Decorative selection brackets track the *real* selected Three.js geometry.
 * Do not intercept canvas gestures; no fake selection state is created.
 */
const frame=make("div","ad4-v3-selection-brackets");
frame.id="ad4-v3-selection-brackets";
frame.setAttribute("aria-hidden","true");
for(const pos of ["tl","tr","bl","br"]){
 const corner=make("i","ad4-v3-selection-"+pos);frame.append(corner);
}
frame.hidden=true;$("viewer")?.append(frame);
function refreshSelectionBrackets(){
 if(!["preview","transform"].includes(current)){frame.hidden=true;return}
 const mv=globalThis.app?.gui?.model_viewer;
 const selection=mv?.focused?mv?.models?.[mv.focused]?.mesh:null;
 const camera=globalThis.app?.gui?.renderer?.camera;
 const canvas=$("stl-viewer");
 if(!selection||!selection.visible||!camera||!canvas){frame.hidden=true;return}
 selection.geometry?.computeBoundingBox?.();
 const bounding=selection.geometry?.boundingBox;
 if(!bounding){frame.hidden=true;return}
 const points=[];
 for(const x of [bounding.min.x,bounding.max.x])
 for(const y of [bounding.min.y,bounding.max.y])
 for(const z of [bounding.min.z,bounding.max.z]){
  const p=selection.position.clone().set(x,y,z);
  selection.localToWorld(p);
  p.project(camera);
  if(Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.z>=-1&&p.z<=1)
   points.push({x:(p.x+1)*canvas.clientWidth*.5,y:(1-p.y)*canvas.clientHeight*.5});
 }
 if(!points.length){frame.hidden=true;return}
 const x0=Math.min(...points.map(p=>p.x)),x1=Math.max(...points.map(p=>p.x));
 const y0=Math.min(...points.map(p=>p.y)),y1=Math.max(...points.map(p=>p.y));
 const w=canvas.clientWidth,h=canvas.clientHeight;
 const pad=9,left=Math.max(0,x0-pad),top=Math.max(0,y0-pad);
 const width=Math.min(w-left,Math.max(36,x1-x0+pad*2));
 const height=Math.min(h-top,Math.max(36,y1-y0+pad*2));
 Object.assign(frame.style,{left:left+"px",top:top+"px",width:width+"px",height:height+"px"});
 frame.hidden=false;
}
setInterval(refreshSelectionBrackets,120);


const layerUI=make("section","ad4-v3-layer-card");layerUI.id="ad4-v3-layer-card";
layerUI.innerHTML=
'<div id="ad4-v3-range-panel">'+
'<div class="ad4-v3-double-range" id="ad4-v3-double-range" aria-label="Visible layer range"><div class="ad4-v3-range-track"></div><div class="ad4-v3-range-selected" id="ad4-v3-range-selected"></div><button type="button" class="ad4-v3-range-thumb" id="ad4-v3-range-min" role="slider" aria-valuemin="1" aria-valuemax="100" aria-valuenow="1" aria-label="From layer"><span id="ad4-v3-layer-from">1</span></button><button type="button" class="ad4-v3-range-thumb" id="ad4-v3-range-max" role="slider" aria-valuemin="1" aria-valuemax="100" aria-valuenow="100" aria-label="To layer"><span id="ad4-v3-layer-to">100</span></button></div>'+
'<div class="ad4-v3-move-scrub"><label for="ad4-v3-move-position"><span id="ad4-v3-move-label">Move</span><output id="ad4-v3-move-status">—</output></label><input id="ad4-v3-move-position" type="range" min="0" max="1" value="1" aria-label="ThreeSlicer path movement position within current layer"></div>'+
'<div class="ad4-v3-estimates"><div class="ad4-v3-stat" title="Estimated print time">'+svg("clock")+'<strong id="ad4-v3-time">—</strong></div><div class="ad4-v3-stat" title="Estimated filament weight">'+svg("filament")+'<strong id="ad4-v3-material">— g</strong></div></div></div>'+
'<div id="ad4-v3-types-panel" hidden><div class="ad4-v3-mode-selector"><label for="ad4-v3-color-mode">Color by</label><select id="ad4-v3-color-mode" aria-label="ThreeSlicer coloring mode"><option value="feature">Feature type</option><option value="filament">Filament</option><option value="height">Layer height</option><option value="width">Line width</option></select></div><div id="ad4-v3-type-list" aria-live="polite"></div><div class="ad4-v3-type-pages"><button id="ad4-v3-types-prev" type="button" aria-label="Previous feature types">‹</button><span id="ad4-v3-types-pages">1 / 1</span><button id="ad4-v3-types-next" type="button" aria-label="Next feature types">›</button></div></div>';
root.append(layerUI);
root.querySelector("#ad4-v3-color-mode")?.addEventListener("change",event=>{
  globalThis.AD4GCodePreview?.setViewMode(event.target.value);
});
const movePosition=root.querySelector("#ad4-v3-move-position");
let lastMoveLayer=-1,lastMoveTotal=-1,lastMoveDetail=false;
function syncMoveScrub(force=false){
  const preview=globalThis.AD4GCodePreview;
  const total=preview?.moveCount||0;
  const activeLayer=preview?.activeLayer||0;
  const detailed=preview?.detailed===true;
  if(!force&&activeLayer===lastMoveLayer&&total===lastMoveTotal&&detailed===lastMoveDetail)return;
  lastMoveLayer=activeLayer;lastMoveTotal=total;lastMoveDetail=detailed;
  const sampled=globalThis.AD4GcodePreviewStats?.simplified===true&&!detailed;
  const label=$("ad4-v3-move-label");
  label.textContent=detailed?"Move (detailed layers)":sampled?"Move (travel sampled)":"Move";
  label.title=sampled?"All extrusion moves are shown. Some non-extruding travel moves are hidden; narrow the layer range for complete travels.":"";
  movePosition.max=String(Math.max(1,total));
  movePosition.value=String(Math.max(1,total));
  movePosition.disabled=total===0;
  root.querySelector("#ad4-v3-move-status").textContent=total+" / "+total;
  globalThis.AD4GCodePreview?.setMoveRange(total);
}
movePosition.addEventListener("input",()=>{
  const at=Number(movePosition.value);
  const total=globalThis.AD4GCodePreview?.moveCount||0;
  const result=globalThis.AD4GCodePreview?.setMoveRange(at);
  root.querySelector("#ad4-v3-move-status").textContent=
    Math.min(at,total)+" / "+total;
});


let layerFrom=1,layerTo=1,layerCount=0,showTypes=false,typesGcodeCache="";
const TYPE_PAGE_SIZE=3;
let typePage=0,typeRows=[];
root.dataset.ad4LayerPanel="range";
const typeLabels={
 "WALL-OUTER":"Outer wall","WALL-INNER":"Inner wall","SKIN":"Top / Bottom","FILL":"Infill",
 "SUPPORT":"Supports","SUPPORT-INTERFACE":"Support interface",
 "SKIRT":"Skirt","BRIM":"Brim","RAFT":"Raft","TRAVEL":"Travel","OTHER":"Other",
 "PERIMETER":"Perimeter","EXTERNAL PERIMETER":"External perimeter",
 "OVERHANG PERIMETER":"Overhang perimeter","INTERNAL INFILL":"Internal infill",
 "SOLID INFILL":"Solid infill","TOP SOLID INFILL":"Top solid infill",
 "BRIDGE INFILL":"Bridge infill","INTERNAL BRIDGE INFILL":"Internal bridge",
 "GAP FILL":"Gap fill","IRONING":"Ironing","SUPPORT MATERIAL":"Support material",
 "SUPPORT MATERIAL INTERFACE":"Support interface","SKIRT/BRIM":"Skirt / Brim",
 "WIPE TOWER":"Wipe tower","CUSTOM":"Custom"
};
// The UI reads each color directly from the same module that colors Three.js
// geometry. Different slicers use different ;TYPE: feature names.
function updateRangeVisual(){
 const max=Math.max(1,layerCount),denominator=Math.max(1,max-1);
 const left=(layerFrom-1)/denominator*100,right=(layerTo-1)/denominator*100;
 const selected=$("ad4-v3-range-selected");selected.style.left=left+"%";selected.style.width=(right-left)+"%";
 for(const [side,value,position] of [["min",layerFrom,left],["max",layerTo,right]]){
  const thumb=$("ad4-v3-range-"+side);
  thumb.style.left=position+"%";
  thumb.setAttribute("aria-valuemax",String(max));
  thumb.setAttribute("aria-valuenow",String(value));
  thumb.querySelector("span").textContent=String(value);
 }

}
function commitLayerRange(bound,raw){
 if(!layerCount)return;
 const value=Math.max(1,Math.min(layerCount,Math.round(Number(raw)||1)));
 if(bound==="lower")layerFrom=Math.min(value,layerTo);
 else layerTo=Math.max(layerFrom,value);
 globalThis.AD4GCodePreview?.setRange(layerFrom,layerTo);
 updateRangeVisual();
 syncMoveScrub(true);
}
function initLayerRulers(){
 const count=globalThis.AD4GCodePreview?.count||0;
 if(!count||current!=="sliced")return;
 if(count!==layerCount){layerCount=count;layerFrom=1;layerTo=count}
 updateRangeVisual();syncMoveScrub();refreshTypes();
}
const layerRail=$("ad4-v3-double-range");
let draggedLayerThumb=null;
function positionToLayer(clientX){
 const rect=layerRail.getBoundingClientRect();
 return 1+Math.round(Math.max(0,Math.min(1,(clientX-rect.left)/Math.max(1,rect.width)))*Math.max(0,layerCount-1));
}
layerRail.addEventListener("pointerdown",event=>{
 if(!layerCount||event.button!==0)return;
 const target=event.target.closest(".ad4-v3-range-thumb");
 const value=positionToLayer(event.clientX);
 draggedLayerThumb=target?(target.id.endsWith("min")?"lower":"upper"):(Math.abs(value-layerFrom)<=Math.abs(value-layerTo)?"lower":"upper");
 layerRail.setPointerCapture(event.pointerId);
 commitLayerRange(draggedLayerThumb,value);
 event.preventDefault();
});
layerRail.addEventListener("pointermove",event=>{
 if(!draggedLayerThumb)return;
 commitLayerRange(draggedLayerThumb,positionToLayer(event.clientX));
});
for(const eventName of ["pointerup","pointercancel","lostpointercapture"])layerRail.addEventListener(eventName,()=>draggedLayerThumb=null);
for(const [id,bound] of [["ad4-v3-range-min","lower"],["ad4-v3-range-max","upper"]]){
 $(id).addEventListener("keydown",event=>{
  if(!["ArrowLeft","ArrowRight","Home","End","PageUp","PageDown"].includes(event.key))return;
  event.preventDefault();
  const currentValue=bound==="lower"?layerFrom:layerTo;
  const next=event.key==="Home"?1:event.key==="End"?layerCount:currentValue+({"ArrowLeft":-1,"ArrowRight":1,"PageUp":10,"PageDown":-10}[event.key]||0);
  commitLayerRange(bound,next);
 });
}
function estimateTypeTimes(gcode){
 // Feedrate-based approximation only; accelerations and firmware pauses omitted.
 const totals=new Map(),lines=gcode.split(/\r?\n/);
 let xyz={X:0,Y:0,Z:0,E:0},feed=1800,absolute=true,absoluteE=true,kind="OTHER";
 for(const raw of lines){
  const comment=raw.split(";")[1]?.trim()||"";
  if(comment.startsWith("TYPE:"))kind=comment.slice(5).toUpperCase()||"OTHER";
  const cmd=raw.split(";")[0].trim(),op=cmd.split(/\s+/)[0];
  if(op==="G90"){absolute=true;continue}if(op==="G91"){absolute=false;continue}
  if(op==="M82"){absoluteE=true;continue}if(op==="M83"){absoluteE=false;continue}
  if(op==="G92"){for(const m of cmd.matchAll(/([XYZE])(-?\d+(?:\.\d+)?)/g))xyz[m[1]]=Number(m[2]);continue}
  if(op!=="G0"&&op!=="G1")continue;
  const next={...xyz};let extrude=false;
  for(const m of cmd.matchAll(/([XYZEF])(-?\d+(?:\.\d+)?)/g)){
   const key=m[1],value=Number(m[2]);
   if(key==="F")feed=value;
   else{next[key]=(key==="E"?absoluteE:absolute)?value:xyz[key]+value;if(key==="E")extrude=next.E>xyz.E}
  }
  const distance=Math.hypot(next.X-xyz.X,next.Y-xyz.Y,next.Z-xyz.Z);
  if(distance>0&&feed>0){
   const category=extrude?kind:"TRAVEL";
   totals.set(category,(totals.get(category)||0)+distance/feed*60);
  }
  xyz=next;
 }
 return totals;
}
function formatDuration(seconds){return formatPrintClock(seconds)}
function refreshTypes(){
 const api=globalThis.AD4GCodePreview,gcode=globalThis.app?.gui?.slicer?.exported_gcode;
 if(!api?.count||!gcode||!showTypes)return;
 if(typesGcodeCache===gcode)return;typesGcodeCache=gcode;
 const times=estimateTypeTimes(gcode),categories=api.types||[],list=$("ad4-v3-type-list");
 list.replaceChildren();typeRows=[];
 for(const key of [...new Set([...categories,...times.keys()])]){
  const row=make("label","ad4-v3-type-row");
  row.dataset.toolpathType=key;
  const swatch=make("i","ad4-v3-type-swatch");
  swatch.style.backgroundColor=api.colorForType?.(key)||"#98a6a1";
  const name=make("span","ad4-v3-type-name",typeLabels[key]||key);
  const duration=make("small","ad4-v3-type-time",formatDuration(times.get(key)));
  const toggle=make("input");toggle.type="checkbox";toggle.checked=!api.hiddenTypes?.has(key);
  toggle.setAttribute("role","switch");toggle.setAttribute("aria-label","Show "+(typeLabels[key]||key));
  toggle.addEventListener("change",()=>api.setTypeVisible(key,toggle.checked));
  row.append(swatch,name,duration,toggle);typeRows.push(row);
 }
 renderTypePage();
}
function renderTypePage(){
 const pages=Math.max(1,Math.ceil(typeRows.length/TYPE_PAGE_SIZE));
 typePage=Math.max(0,Math.min(typePage,pages-1));
 $("ad4-v3-type-list").replaceChildren(...typeRows.slice(typePage*TYPE_PAGE_SIZE,(typePage+1)*TYPE_PAGE_SIZE));
 $("ad4-v3-types-pages").textContent=(typePage+1)+" / "+pages;
 $("ad4-v3-types-prev").disabled=typePage===0;
 $("ad4-v3-types-next").disabled=typePage===pages-1;
}
$("ad4-v3-types-prev").addEventListener("click",()=>{typePage--;renderTypePage()});
$("ad4-v3-types-next").addEventListener("click",()=>{typePage++;renderTypePage()});
function toggleLayerTypePanel(){
 showTypes=!showTypes;
 $("ad4-v3-range-panel").hidden=showTypes;
 $("ad4-v3-types-panel").hidden=!showTypes;

 root.dataset.ad4LayerPanel=showTypes?"types":"range";
 $("ad4-v3-show-layers").setAttribute("aria-pressed",String(showTypes));
 updateLayerViewButton();
 if(showTypes){typePage=0;$("ad4-v3-color-mode").value=globalThis.AD4GCodePreview?.viewMode||"feature";typesGcodeCache="";refreshTypes()}
}

const transform=make("section","ad4-v3-transform");transform.id="ad4-v3-transform";
transform.innerHTML='<button type="button" class="ad4-v3-sheet-handle" id="ad4-v3-sheet-handle" aria-label="Drag to resize Transform panel"><span></span></button>'+
'<div class="ad4-v3-transform-top"><strong>Transform</strong><small id="ad4-v3-transform-help">Select a model on the plate to transform it</small></div>'+
'<nav class="ad4-v3-mode"><button type="button" data-mode="translate">'+svg("move")+'Move</button><button type="button" data-mode="rotate">'+svg("rotate")+'Rotate</button><button type="button" data-mode="scale">'+svg("scale")+'Scale</button></nav>'+
'<div class="ad4-v3-camera-toolbar" aria-label="3D camera views"><button id="ad4-v3-view-fit" type="button">Fit model</button><button id="ad4-v3-view-top" type="button">Top view</button><button id="ad4-v3-view-iso" type="button">Isometric</button></div>'+
'<div class="ad4-v3-snap"><label><input id="ad4-v3-snap" type="checkbox" role="switch" checked> <span id="ad4-transform-snap-label">Snap to 5°</span></label></div>'+
'<label id="ad4-v3-scale-units-row" hidden>mm <input id="ad4-v3-scale-percent" type="checkbox" role="switch" aria-label="Scale in percent"> %</label>'+
 '<div class="ad4-v3-axis-list"></div>'+
'<label class="ad4-v3-snap ad4-v3-lock-proportions" id="ad4-v3-scale-lock-row" hidden><input id="ad4-v3-scale-lock-all" type="checkbox" role="switch"><span>Lock proportions</span></label>'+
'<div class="ad4-v3-transform-actions"><button type="button" id="ad4-v3-rotate90">Rotate Z +45°</button><button type="button" id="ad4-v3-transform-reset">Reset rotation</button><button type="button" id="ad4-v3-transform-apply">View model</button></div>';
root.append(transform);
const axisList=transform.querySelector(".ad4-v3-axis-list");
let mode="rotate",scalePercent=false;
const rulers=new Map();
let synchronizing=false;
const limits={translate:[-110,110],rotate:[-180,180],scale:[0.01,250]};
const scaleBed={x:220,y:200,z:250};
// Editing may extend beyond the printable bed. Limits here only prevent
// unbounded/invalid numeric input, not intentional out-of-bed placements.
const MAX_EDIT_MM=100000;
function axisUnit(){return mode==="rotate"?"°":mode==="scale"&&scalePercent?"%":" mm"}
const axisRows={};
for(const axis of ["x","y","z"]){
 const row=make("section","ad4-v3-axis");row.dataset.axis=axis;
 row.innerHTML='<div class="ad4-v3-axis-top"><b>'+axis.toUpperCase()+'</b>'+
 '<input class="ad4-v3-axis-value" type="number" step="any" value="0" aria-label="'+axis.toUpperCase()+' exact value">'+
 '<button type="button" class="ad4-axis-lock" data-lock-axis="'+axis+'" aria-pressed="false" aria-label="Lock '+axis.toUpperCase()+' dimension">'+svg("unlock")+'</button>'+
 '<span class="ad4-v3-axis-unit">°</span>'+
 '<div class="ad4-v3-axis-step"><button type="button" data-offset="-45">−45°</button><button type="button" data-offset="45">+45°</button></div></div>'+
 '<div class="ad4-v3-axis-ruler" role="slider" tabindex="0" aria-label="'+axis.toUpperCase()+' ruler" aria-valuemin="-180" aria-valuemax="180" aria-valuenow="0">'+
 '<span class="ad4-v3-ruler-needle" aria-hidden="true"></span></div>';
 axisList.append(row);axisRows[axis]=row;
 const numeric=row.querySelector(".ad4-v3-axis-value");
 numeric.addEventListener("change",()=>setAxis(axis,Number(numeric.value),{exact:true}));
 row.querySelector("[data-lock-axis]").addEventListener("click",()=>toggleAxisLock(axis));
 numeric.addEventListener("keydown",e=>{if(e.key==="Enter")numeric.blur()});
 row.querySelectorAll("[data-offset]").forEach(b=>b.addEventListener("click",()=>{
   if(mode!=="rotate")return;
   const old=Number(sourceAxis(axis)?.value)||0;
   setAxis(axis,((old+Number(b.dataset.offset)+540)%360)-180,{exact:true});
 }));
 const holder=row.querySelector(".ad4-v3-axis-ruler");
 holder.addEventListener("keydown",e=>{
   if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
   e.preventDefault();
   if(mode==="scale" && isAxisLocked(axis))return;
   const [min,max]=axisBounds(axis),snap=$("ad4-v3-snap").checked;
   const step=snap?5:1;
   const current=mode==="scale"?displayScale(axis):(Number(sourceAxis(axis)?.value)||0);
   const val=e.key==="Home"?min:e.key==="End"?max:current+(e.key==="ArrowRight"?step:-step);
   setAxis(axis,val);
 });
}
// Mesh-local STL dimensions map to Mosaic's native X/Y/Z scale controls.
 const axisLocks=new WeakMap();
 function selectedMesh(){
  const v=globalThis.app?.gui?.model_viewer;
  return v?.models?.[v.focused]?.mesh||null;
 }
 function modelBaseSize(axis,mesh=selectedMesh()){
  if(!mesh?.geometry)return NaN;
  if(!mesh.geometry.boundingBox)mesh.geometry.computeBoundingBox();
  const b=mesh.geometry.boundingBox;
  return b?b.max[axis]-b.min[axis]:NaN;
 }
 function modelDimension(axis,mesh=selectedMesh()){
  const base=modelBaseSize(axis,mesh);
  return Number.isFinite(base)&&mesh?base*Math.abs(mesh.scale[axis]):NaN;
 }
 function displayScale(axis,mesh=selectedMesh()){
  return scalePercent?Math.abs(mesh?.scale[axis])*100:modelDimension(axis,mesh);
 }
 function snapScaleSize(dimension,base){
  const step=scalePercent?base*0.05:5;
  return step>0?Math.max(step,Math.round(dimension/step)*step):dimension;
 }
 function modelWorldFloor(mesh){
  if(!mesh?.geometry)return NaN;
  if(!mesh.geometry.boundingBox)mesh.geometry.computeBoundingBox();
  mesh.updateMatrixWorld(true);
  // Same transformed geometry box used by the plate collision validator.
  return mesh.geometry.boundingBox.clone().applyMatrix4(mesh.matrixWorld).min.y;
 }
 function syncNativeScaleInputs(mesh){
  for(const axis of ["x","y","z"]){
   const source=$("scale-"+axis+"-value");
   if(source)source.value=String(mesh.scale[axis]*100);
  }
 }
 function axisBounds(axis){
  if(mode==="scale"){
   const base=modelBaseSize(axis);
   if(scalePercent&&base>0)return [0.01/base*100,Math.ceil(Math.max(scaleBed[axis]/base*100,displayScale(axis))/5)*5];
   const dimension=modelDimension(axis);
   return [0.01,Math.max(scaleBed[axis],Number.isFinite(dimension)?Math.ceil(dimension/5)*5:0)];
  }
  if(mode==="translate"){
   const current=Number(sourceAxis(axis)?.value)||0;
   return [Math.min(-110,Math.floor(current/10)*10),
           Math.max(110,Math.ceil(current/10)*10)];
  }
  return limits[mode];
 }
 function isAxisLocked(axis,mesh=selectedMesh()){
  return Boolean(mesh && axisLocks.get(mesh)?.has(axis));
 }
 function syncAxisLocks(){
  const selected=selectedMesh();
  compactValues.dataset.mode=mode;
  for(const axis of ["x","y","z"]){
   const locked=mode==="scale"&&isAxisLocked(axis,selected);
   for(const button of document.querySelectorAll('[data-lock-axis="'+axis+'"]')){
    button.hidden=mode!=="scale";
    button.disabled=mode==="scale"&&!selected;
    button.setAttribute("aria-pressed",String(locked));
    button.setAttribute("aria-label",(locked?"Unlock ":"Lock ")+axis.toUpperCase()+" dimension");
    button.title=locked?"Fixed "+axis.toUpperCase()+" · Click to unlock":"Lock "+axis.toUpperCase()+" at this size";
    if(button.dataset.iconState!==(locked?"lock":"unlock")){
     button.dataset.iconState=locked?"lock":"unlock";
     button.innerHTML=svg(locked?"lock":"unlock");
     globalThis.AD4Icons?.hydrate(button);
    }
   }
   const sheet=axisRows[axis];
   const numeric=sheet?.querySelector(".ad4-v3-axis-value");
   if(numeric)numeric.disabled=locked;
   sheet?.classList.toggle("ad4-axis-locked",locked);
   sheet?.querySelector(".ad4-v3-axis-ruler")?.setAttribute("aria-disabled",String(locked));
   const compact=compactValues?.querySelector('[data-axis="'+axis+'"] input');
   if(compact)compact.disabled=locked;
  }
  const allLocked=mode==="scale"&&Boolean(selected)&&["x","y","z"].every(axis=>isAxisLocked(axis,selected));
  for(const id of ["ad4-v3-scale-lock-all","ad4-viewer-scale-lock-all"]){
   const checkbox=$(id);
   if(!checkbox)continue;
   checkbox.checked=Boolean(allLocked);
   checkbox.disabled=mode!=="scale"||!selected;
   checkbox.setAttribute("aria-label","Lock all X, Y and Z dimensions");
  }
 }
 function toggleAxisLock(axis){
  if(mode!=="scale")return;
  const mesh=selectedMesh();if(!mesh)return;
  let set=axisLocks.get(mesh);
  if(!set){set=new Set();axisLocks.set(mesh,set);}
  if(set.has(axis))set.delete(axis);else set.add(axis);
  captureScaleBaseline();syncAxisLocks();
 }
 // The bulk switch edits the same per-model X/Y/Z locks as the padlocks.
 function setAllAxisLocks(locked){
  if(mode!=="scale")return;
  const mesh=selectedMesh();if(!mesh)return;
  axisLocks.set(mesh,new Set(locked?["x","y","z"]:[]));
  captureScaleBaseline();syncAxisLocks();
 }
 $("ad4-v3-scale-lock-all").addEventListener("change",e=>setAllAxisLocks(e.target.checked));
 function sourceAxis(axis){
 const prefix=mode==="rotate"?"rotation":mode==="translate"?"movement":"scale";
 return $(prefix+"-"+axis+"-value");
}
function hasSelection(){return Boolean(selectedMesh())}
function normalized(mode,value,snap,exact,axis){
 if(!Number.isFinite(value))return null;
 // A model outside the bed is an editable state, never an invalid numeric
 // transform. Only reject nonfinite, nonpositive or absurdly large values.
 if(mode==="scale")return value>=0.01&&value<=MAX_EDIT_MM?value:null;
 const rounded=snap&&!exact?Math.round(value/5)*5:value;
 if(mode==="translate")return Math.abs(rounded)<=MAX_EDIT_MM?rounded:null;
 const [low,high]=axisBounds(axis);
 return rounded>=low&&rounded<=high?rounded:null;
}
function renderAxis(axis,current){
 const row=axisRows[axis],input=row.querySelector(".ad4-v3-axis-value");
 input.value=String(Number(current.toFixed(3)));
 const holder=row.querySelector(".ad4-v3-axis-ruler"),number=Number(input.value);
 const unit=axisUnit(),[min,max]=axisBounds(axis);
 row.querySelector(".ad4-v3-axis-unit").textContent=unit;
 holder.setAttribute("aria-valuenow",String(number));
 holder.setAttribute("aria-valuetext",number+unit);
 holder.setAttribute("aria-valuemin",String(min));
 holder.setAttribute("aria-valuemax",String(max));
 input.min=String(min);input.max=String(max);
 const inst=rulers.get(axis);
 if(inst&&inst.options.currentValue!==number){
   synchronizing=true;
   inst.options.currentValue=number;
   try{inst.dreawCanvas()}finally{synchronizing=false}
 }
}
function refreshAxis(){
 for(const axis of ["x","y","z"]){
   const read=mode==="scale"?displayScale(axis):Number(sourceAxis(axis)?.value);
   renderAxis(axis,Number.isFinite(read)?read:0);
 }
 syncAxisLocks();
}
function setAxis(axis,raw,{exact=false}={}){
 const mesh=selectedMesh();
 if(!mesh){notify("Tap a model to select it before transforming");return}
 if(mode==="scale"&&isAxisLocked(axis)){refreshAxis();updateCompactValues();return}
 const snap=$("ad4-v3-snap").checked;
 let value=raw;
 if(mode==="scale"){
  const base=modelBaseSize(axis,mesh);
  if(scalePercent)value=value*base/100;
  if(snap&&!exact)value=snapScaleSize(value,base);
 }
 value=normalized(mode,value,snap,exact,axis);
 if(value===null){
  showViewerError("operation","INVALID_TRANSFORM_VALUE",
   "Enter a valid "+(mode==="scale"?(scalePercent?"scale percentage":"dimension in mm"):"transform value")+" for "+axis.toUpperCase()+".",
   "Invalid transform value");
  refreshAxis();updateCompactValues();return;
 }
 const plate=globalThis.app?.gui?.model_viewer;
 if(mode==="scale"){
  const original=modelDimension(axis,mesh);
  if(!(original>1e-8)){
   showViewerError("operation","INVALID_MODEL_DIMENSION","Cannot scale an empty or zero-size axis.","Invalid model size");
   refreshAxis();updateCompactValues();return;
  }
  const ratio=value/original;
  const changed=["x","y","z"].filter(a=>!isAxisLocked(a,mesh));
  const before=mesh.scale.clone();
  const beforePosition=mesh.position.clone();
  const floorBefore=modelWorldFloor(mesh);
  const targets=[];
  for(const key of changed){
   const dimension=modelDimension(key,mesh)*ratio;
   const base=modelBaseSize(key,mesh);
   if(!(base>1e-8)||!Number.isFinite(dimension)||dimension<0.01||dimension>MAX_EDIT_MM){
    showViewerError("operation","INVALID_MODEL_DIMENSION",
     "Requested "+key.toUpperCase()+" dimension must be between 0.01 and "+MAX_EDIT_MM+" mm.",
     "Invalid model dimension");
    refreshAxis();updateCompactValues();return;
   }
   targets.push({key,dimension,percent:before[key]*ratio*100});
  }
  plate?.ad4_begin_transform?.();
  for(const {key,percent} of targets){
   const source=sourceAxis(key);
   if(source){
    source.value=String(percent);
    source.dispatchEvent(new Event("input",{bubbles:true}));
   }else{
    mesh.scale[key]=before[key]*ratio;
   }
  }
  mesh.updateMatrixWorld(true);
  // Preserve the footprint on the build plate when the height changes;
  // otherwise any Z increase would sink the STL below Y=0 and be rejected.
  const floorAfter=modelWorldFloor(mesh);
  if(Number.isFinite(floorBefore)&&Number.isFinite(floorAfter)){
   mesh.position.y+=floorBefore-floorAfter;
   mesh.updateMatrixWorld(true);
  }
  // Never accept a silently clamped native percent value in place of mm.
  const mismatch=targets.some(t=>Math.abs(modelDimension(t.key,mesh)-t.dimension)>0.011);
  if(mismatch){
   mesh.scale.copy(before);
   mesh.position.copy(beforePosition);
   mesh.updateMatrixWorld(true);
  }
  const accepted=plate?.ad4_commit_transform?.();
  if(mismatch||accepted===false)syncNativeScaleInputs(mesh);
  if(mismatch){
   showViewerError("operation","DIMENSION_APPLY_FAILED",
    "The model editor could not apply the requested size exactly.","Size rejected · No changes applied");
  }
  if(mismatch||accepted===false){refreshAxis();updateCompactValues();return}
 }else{
  plate?.ad4_begin_transform?.();
  const source=sourceAxis(axis);
  if(source){
   source.value=String(value);
   source.dispatchEvent(new Event("input",{bubbles:true}));
  }
  if(plate?.ad4_commit_transform?.()===false){refreshAxis();updateCompactValues();return}
 }
 $("slice-export-container")?.setAttribute("data-active","false");
 refreshAxis();updateCompactValues();
 if(mode==="scale")captureScaleBaseline();
}
function initRulers(){
 const Slider=globalThis.SlideRuler?.default||globalThis.SlideRuler;
 for(const axis of ["x","y","z"]){
  const row=axisRows[axis],holder=row.querySelector(".ad4-v3-axis-ruler");
  const [min,max]=axisBounds(axis),value=mode==="scale"?(displayScale(axis)||min):(Number(sourceAxis(axis)?.value)||0);
  const width=Math.max(150,holder.clientWidth),existing=rulers.get(axis);
  if(existing&&existing.options.canvasWidth===width&&existing.options.minValue===min&&existing.options.maxValue===max)continue;
  holder.querySelector("canvas")?.remove();rulers.delete(axis);
  if(typeof Slider==="function"){
   synchronizing=true;
   try{
    const createdMode=mode;
    const ruler=new Slider({el:holder,canvasWidth:width,canvasHeight:63,minValue:min,maxValue:max,
     currentValue:value,precision:$("ad4-v3-snap").checked?5:1,divide:11,
     colorDecimal:"#a0b3ab",colorDigit:"#697e78",fontColor:"#bfd3ca",
     fontSize:12,heightDecimal:24,heightDigit:12,handleValue:next=>{
      // A ruler can finish a swipe after the user switches Scale -> Rotate.
      // Never apply an old scale value to a different transform mode.
      if(synchronizing||mode!==createdMode||!holder.isConnected)return;
      setAxis(axis,next);
     }});
    rulers.set(axis,ruler);
   }finally{synchronizing=false}
  }else{
   // Explicit unavailable state, rather than a fake nonfunctional slider.
   holder.setAttribute("aria-disabled","true");
   holder.title="Ruler library unavailable; numeric editor remains functional";
  }
 }
 refreshAxis();
}
const viewerTransform=make("nav","ad4-viewer-transform");
viewerTransform.id="ad4-viewer-transform";
viewerTransform.setAttribute("aria-label","Model transforms");
for(const [type,iconName,label] of [["translate","move","Move"],["rotate","rotate","Rotate"],["scale","scale","Scale"]]){
 const btn=navButton(iconName,label,()=>{
  // Turning a tool off never requires a selected model.
  if(activeViewerMode===type){setTransform(null);return}
  if(!hasSelection()){
   if(activeViewerMode)setTransform(null);
   notify("Select a model on the plate");return;
  }
  setTransform(type);
 });
 btn.dataset.viewerMode=type;btn.setAttribute("aria-label",label+" selected model");
 viewerTransform.append(btn);
}
// Permanent plate tools beside Move / Rotate / Scale. Clone always repacks.
const arrangeButton=navButton("layout-grid","Arrange",()=>{
 const plate=globalThis.app?.gui?.model_viewer;
 if(!plate?.ad4_auto_arrange){notify("Model editor is still loading");return}
 plate.ad4_auto_arrange();
});
arrangeButton.id="ad4-v3-auto-arrange";
arrangeButton.setAttribute("aria-label","Arrange all models, rotating by 90 degrees if needed to fit");
arrangeButton.title="Arrange all models with 2 mm clearance; try quarter-turns only if needed. No partial placement.";
viewerTransform.append(arrangeButton);
const cloneButton=navButton("copy-plus","Clone",()=>{
 const plate=globalThis.app?.gui?.model_viewer;
 if(!plate?.ad4_clone_selected){notify("Model editor is still loading");return}
 plate.ad4_clone_selected();
});
cloneButton.id="ad4-v3-clone";
cloneButton.setAttribute("aria-label","Clone selected model and auto arrange when possible");
cloneButton.title="Clone selected model · keep it editable if it cannot be arranged";
viewerTransform.append(cloneButton);
function updatePlateButtons(){
 arrangeButton.disabled=modelCount()===0;
 cloneButton.disabled=!hasSelection();
}
document.addEventListener("ad4:models-changed",updatePlateButtons);
setInterval(updatePlateButtons,300);
updatePlateButtons();
let activeViewerMode=null;
const compactValues=make("div","ad4-viewer-values");compactValues.id="ad4-viewer-values";compactValues.hidden=true;
for(const axis of ["x","y","z"]){
 const row=make("div","ad4-viewer-value-row");row.dataset.axis=axis;
 row.innerHTML='<span>'+axis.toUpperCase()+'</span>'+
  '<input type="number" inputmode="decimal" step="any" aria-label="'+axis.toUpperCase()+' transform value">'+
  '<button type="button" class="ad4-axis-lock" data-lock-axis="'+axis+'" aria-pressed="false" aria-label="Lock '+axis.toUpperCase()+' dimension">'+svg("unlock")+'</button>'+
  '<span class="ad4-viewer-value-unit"></span>';
 const input=row.querySelector("input");
 input.addEventListener("change",()=>setAxis(axis,Number(input.value),{exact:true}));
 input.addEventListener("keydown",e=>{if(e.key==="Enter")input.blur()});
 row.querySelector("[data-lock-axis]").addEventListener("click",()=>toggleAxisLock(axis));
 compactValues.append(row);
}
const editorBox=make("div","ad4-viewer-editor-box");editorBox.hidden=true;
editorBox.id="ad4-viewer-editor-box";
for(const button of viewerTransform.querySelectorAll("[data-viewer-mode]"))
 button.setAttribute("aria-controls",editorBox.id);
const unitSwitch=make("label","ad4-viewer-snap");
unitSwitch.innerHTML='mm <input id="ad4-viewer-scale-percent" type="checkbox" role="switch" aria-label="Scale in percent"> %';
editorBox.append(unitSwitch,compactValues);
const percentSwitches=[$("ad4-v3-scale-percent"),unitSwitch.querySelector("input")];
for(const checkbox of percentSwitches){
 checkbox.addEventListener("change",()=>{
  scalePercent=checkbox.checked;
  for(const other of percentSwitches)other.checked=scalePercent;
  setTransform(mode);
 });
}
const proportionsLabel=make("label","ad4-viewer-snap ad4-viewer-lock-proportions");
proportionsLabel.hidden=true;
proportionsLabel.innerHTML='<input id="ad4-viewer-scale-lock-all" type="checkbox" role="switch"><span>Lock proportions</span>';
proportionsLabel.querySelector("input").addEventListener("change",e=>setAllAxisLocks(e.target.checked));
editorBox.append(proportionsLabel);
const snapLabel=make("label","ad4-viewer-snap");
snapLabel.innerHTML='<input id="ad4-viewer-snap" type="checkbox" role="switch" checked><span>Snap to 5°</span>';
editorBox.append(snapLabel);
const viewerReset=make("button","ad4-viewer-reset");
viewerReset.type="button";viewerReset.hidden=true;
viewerReset.addEventListener("click",()=>$("ad4-v3-transform-reset").click());
editorBox.append(viewerReset);
viewerTransform.append(editorBox);
$("viewer")?.append(viewerTransform);
let scaleBaseline=null,scaleDragActive=false,scaleSyncing=false;
function captureScaleBaseline(){const mesh=globalThis.app?.gui?.model_viewer?.model_controls?.object;scaleBaseline=mesh?mesh.scale.clone():null}
function ensureScaleLock(){
 const controls=globalThis.app?.gui?.model_viewer?.model_controls;
 if(!controls||controls.__ad4ScaleLockAttached)return;
 controls.__ad4ScaleLockAttached=true;
 controls.addEventListener("mouseDown",()=>{scaleDragActive=true;captureScaleBaseline()});
 controls.addEventListener("mouseUp",()=>{scaleDragActive=false;captureScaleBaseline()});
 controls.addEventListener("objectChange",()=>{
  if(scaleSyncing||!scaleDragActive||activeViewerMode!=="scale"||!scaleBaseline||!controls.object)return;
  const mesh=controls.object,old=scaleBaseline,now=mesh.scale;
  const unlocked=["x","y","z"].filter(a=>!isAxisLocked(a,mesh)&&Math.abs(old[a])>1e-8);
  const axis=unlocked.reduce((best,a)=>!best||Math.abs(now[a]/old[a]-1)>Math.abs(now[best]/old[best]-1)?a:best,null);
  const rawRatio=axis?now[axis]/old[axis]:1;
  const base=axis?modelBaseSize(axis,mesh):NaN;
  const dimension=axis?base*Math.abs(now[axis]):NaN;
  const snapped=$("ad4-v3-snap").checked&&dimension>0&&Number.isFinite(dimension)
   ?snapScaleSize(dimension,base):dimension;
  const ratio=axis&&snapped!==dimension&&base>0
   ?snapped/(base*Math.abs(old[axis])):rawRatio;
  scaleSyncing=true;
  try{
   for(const a of ["x","y","z"])now[a]=isAxisLocked(a,mesh)||!Number.isFinite(ratio)||ratio<=0?old[a]:old[a]*ratio;
   mesh.updateMatrixWorld(true);
  }finally{scaleSyncing=false}
 });
}
const scaleLockPoll=setInterval(()=>{ensureScaleLock();if(activeViewerMode==="scale"&&!scaleDragActive&&!scaleBaseline)captureScaleBaseline()},500);
function syncGizmoSnap(){
 const controls=globalThis.app?.gui?.model_viewer?.model_controls;
 if(!controls)return;
 const enabled=$("ad4-v3-snap").checked;
 controls.setTranslationSnap(enabled?5:null);
 controls.setRotationSnap(enabled?Math.PI/36:null);
 // Three.js scale snap is a unitless scale factor, not millimetres. Scale
 // dimensions are snapped in the objectChange handler using model geometry.
 controls.setScaleSnap(null);
}

snapLabel.querySelector("input").addEventListener("change",e=>{$("ad4-v3-snap").checked=e.target.checked;syncGizmoSnap();if(activeViewerMode)setTransform(mode)});
function setTransform(next){
 activeViewerMode=next;
 editorBox.hidden=next===null;
 compactValues.hidden=next===null;
 snapLabel.hidden=next===null;
 proportionsLabel.hidden=next!=="scale";
 unitSwitch.hidden=$("ad4-v3-scale-units-row").hidden=next!=="scale";
 viewerReset.hidden=next!=="scale"&&next!=="rotate";
 viewerReset.textContent=next==="scale"?"Reset size · 100%":"Reset rotation · 0°";
 $("ad4-v3-scale-lock-row").hidden=next!=="scale";
 if(next===null){
  for(const b of viewerTransform.querySelectorAll("[data-viewer-mode]"))b.setAttribute("aria-pressed","false");
  for(const b of transform.querySelectorAll("[data-mode]"))b.setAttribute("aria-pressed","false");
  const controls=globalThis.app?.gui?.model_viewer?.model_controls;
  controls?.detach?.();
  const helper=controls?.getHelper?.();
  helper?.parent?.remove(helper);
  if(controls)controls.enabled=false;
  scaleBaseline=null;scaleDragActive=false;
  globalThis.app?.gui?.renderer?.invalidate?.();
  return;
 }
 mode=next;
 const snapText="Snap to 5"+axisUnit();
 $("ad4-transform-snap-label").textContent=snapLabel.lastElementChild.textContent=snapText;
 syncGizmoSnap();
 if(next==="scale"){ensureScaleLock();captureScaleBaseline();}
 for(const b of viewerTransform.querySelectorAll("[data-viewer-mode]"))b.setAttribute("aria-pressed",String(b.dataset.viewerMode===next));
 for(const b of transform.querySelectorAll("[data-mode]"))b.setAttribute("aria-pressed",String(b.dataset.mode===next));
 const viewer=globalThis.app?.gui?.model_viewer;
 const focused=viewer?.focused,controls=viewer?.model_controls;
 const mesh=focused?viewer?.models?.[focused]?.mesh:null;
 // TransformControls can start in translate while detached or disabled.
 // The first Move click must attach its native arrows to the selected mesh.
 if(mesh&&(controls?.mode!==next||controls?.object!==mesh||
           controls?.enabled!==true||!controls?.getHelper?.()?.parent)){
  const btn=$(next==="translate"?"movement-button":next==="rotate"?"rotate-button":"scale-button");
  btn?.firstElementChild?.click();
 }
 $("ad4-v3-rotate90").hidden=next!=="rotate";
 $("ad4-v3-transform-reset").textContent=next==="scale"?"Reset size · 100%":next==="rotate"?"Reset rotation":"Reset position";
 for(const axis of ["x","y","z"]){
  axisRows[axis].querySelector(".ad4-v3-axis-step").hidden=next!=="rotate";
 }
 rulers.clear();
 for(const row of Object.values(axisRows))row.querySelector("canvas")?.remove();
 $("ad4-v3-transform-help").textContent=focused?"Swipe the ruler or edit a value":"Tap the model on the bed to select it";
 // Refresh both editors from the model in the selected display unit.
 refreshAxis();
 updateCompactValues();
 requestAnimationFrame(initRulers);
}
// Clear an active mode after deletion, irrespective of the deletion entrypoint.
// Periodic selection reconciliation below covers native-only changes as well.
function reconcileTransformSelection(){
 if(activeViewerMode&&!selectedMesh())setTransform(null);
}
document.addEventListener("ad4:models-changed",reconcileTransformSelection);
// Native focus detaches TransformControls. A clone is focused after it is
// registered, so restore the current gizmo on the new mesh immediately.
document.addEventListener("ad4:model-cloned",()=>setTransform(activeViewerMode||"translate"));
// Read the live Three.js mesh rather than the native text inputs: upstream
// updates those inputs only after dragging ends, so they lag the gizmo.
function liveTransformValue(mesh,axis){
 if(mode==="scale")return displayScale(axis,mesh);
 if(mode==="rotate")return mesh.rotation[axis]*180/Math.PI+(axis==="x"?90:0);
 if(axis==="x")return mesh.position.x;
 if(axis==="y")return mesh.position.z;
 mesh.geometry?.computeBoundingBox?.();
 const half=(mesh.geometry?.boundingBox?.max?.z-mesh.geometry?.boundingBox?.min?.z)/2||0;
 return mesh.position.y-half;
}
let previousLockSelection=null;
function updateCompactValues(){
 if(!activeViewerMode)return;
 if(!selectedMesh()){setTransform(null);return}
 const mv=globalThis.app?.gui?.model_viewer;
 if(mv?.focused!==previousLockSelection){
  previousLockSelection=mv?.focused;
  if(mode==="scale")captureScaleBaseline();
  refreshAxis(); // Also synchronizes each model's independent lock state.
 }
 const mesh=mv?.models?.[mv.focused]?.mesh;
 const rows=compactValues.querySelectorAll(".ad4-viewer-value-row");
 for(const [i,axis] of ["x","y","z"].entries()){
  const row=rows[i],field=row.querySelector("input");
  if(document.activeElement!==field){
   const value=mesh?liveTransformValue(mesh,axis):(mode==="scale"?NaN:Number(sourceAxis(axis)?.value));
   const next=Number.isFinite(value)?String(Number(value.toFixed(3))):"";
   if(field.value!==next)field.value=next;
  }
  row.querySelector(".ad4-viewer-value-unit").textContent=axisUnit();
 }
}
// TransformControls emits objectChange on every drag update, not only mouseUp.
let liveValueFrame=0;
function scheduleLiveTransformValues(){
 if(liveValueFrame)return;
 liveValueFrame=requestAnimationFrame(()=>{liveValueFrame=0;updateCompactValues()});
}
function bindLiveTransformValues(){
 const controls=globalThis.app?.gui?.model_viewer?.model_controls;
 if(!controls||controls.__ad4LiveValuesBound)return;
 controls.__ad4LiveValuesBound=true;
 controls.addEventListener("objectChange",scheduleLiveTransformValues);
 controls.addEventListener("mouseDown",scheduleLiveTransformValues);
 controls.addEventListener("mouseUp",scheduleLiveTransformValues);
}
bindLiveTransformValues();
// Also pick up model selection / programmatic transforms without dragging.
setInterval(()=>{bindLiveTransformValues();updateCompactValues()},250);
/* Actual three.js camera, no fake screenshots or alternative model renderer. */
function cameraView(preset){
 const renderer=globalThis.app?.gui?.renderer;
 const camera=renderer?.camera,orbit=renderer?.controls;
 if(!camera||!orbit){notify("3D camera is not ready");return}
 const objects=Object.values(globalThis.app?.gui?.model_viewer?.models||{});
 const selected=globalThis.app?.gui?.model_viewer?.focused;
 const target=selected&&objects.find(o=>o?.mesh?.uuid===selected);
 const objs=target?[target]:objects;
 if(!objs.length){notify("Load a model first");return}
 const centers=[],radii=[];
 for(const obj of objs){
  const mesh=obj.mesh;if(!mesh)continue;
  mesh.geometry?.computeBoundingBox?.();
  const bounds=mesh.geometry?.boundingBox;
  const scale=mesh.scale||{x:1,y:1,z:1};
  const half=bounds?Math.max(
    (bounds.max.x-bounds.min.x)*Math.abs(scale.x),
    (bounds.max.y-bounds.min.y)*Math.abs(scale.y),
    (bounds.max.z-bounds.min.z)*Math.abs(scale.z))/2:15;
  centers.push({x:mesh.position.x,y:mesh.position.y,z:mesh.position.z});
  radii.push(half);
 }
 if(!centers.length)return;
 const center={x:centers.reduce((n,c)=>n+c.x,0)/centers.length,
 y:centers.reduce((n,c)=>n+c.y,0)/centers.length,
 z:centers.reduce((n,c)=>n+c.z,0)/centers.length};
 const radius=Math.max(22,...radii);
 const distance=preset==="fit"?Math.max(95,radius*4.2):Math.max(125,radius*4);
 orbit.target.set(center.x,center.y,center.z);
 if(preset==="top")camera.position.set(center.x,center.y+distance,center.z+.01);
 else camera.position.set(center.x+distance*.65,center.y+distance*.72,center.z+distance*.65);
 camera.lookAt(center.x,center.y,center.z);orbit.update();
 notify(preset==="top"?"Top view":preset==="fit"?"Model fitted":"Isometric view");
}
for(const [preset,id] of [["fit","ad4-v3-view-fit"],["top","ad4-v3-view-top"],["iso","ad4-v3-view-iso"]]){
 $(id)?.addEventListener("click",()=>cameraView(preset));
}
/* Swipe the segmented mode control, never the ruler or the STL canvas. */
const transformModes=["translate","rotate","scale"];
const modeBar=transform.querySelector(".ad4-v3-mode");
let swipeStart=null;
modeBar?.addEventListener("pointerdown",event=>{swipeStart={x:event.clientX,y:event.clientY};});
modeBar?.addEventListener("pointerup",event=>{
 if(!swipeStart)return;
 const dx=event.clientX-swipeStart.x,dy=event.clientY-swipeStart.y;
 swipeStart=null;
 if(Math.abs(dx)<55||Math.abs(dx)<Math.abs(dy)*1.3)return;
 const idx=transformModes.indexOf(mode),next=Math.max(0,Math.min(2,idx+(dx<0?1:-1)));
 if(next!==idx)setTransform(transformModes[next]);
});



for(const b of transform.querySelectorAll("[data-mode]"))b.addEventListener("click",()=>setTransform(b.dataset.mode));
$("ad4-v3-snap").addEventListener("change",()=>{$("ad4-viewer-snap").checked=$("ad4-v3-snap").checked;syncGizmoSnap();if(activeViewerMode)setTransform(mode)});
$("ad4-v3-rotate90").addEventListener("click",()=>{
 if(mode!=="rotate")return;
 const value=Number(sourceAxis("z")?.value)||0;
 setAxis("z",((value+225)%360)-180,{exact:true});
});
$("ad4-v3-transform-reset").addEventListener("click",()=>{
 if(!hasSelection())return;
 if(mode==="scale"){
  const mesh=selectedMesh(),plate=globalThis.app?.gui?.model_viewer;
  const keys=["x","y","z"].filter(axis=>!isAxisLocked(axis,mesh));
  const oldFloor=modelWorldFloor(mesh);
  plate?.ad4_begin_transform?.();
  for(const axis of keys){
   const source=sourceAxis(axis);
   if(source){source.value="100";source.dispatchEvent(new Event("input",{bubbles:true}));}
   else mesh.scale[axis]=1;
  }
  const nextFloor=modelWorldFloor(mesh);
  if(Number.isFinite(oldFloor)&&Number.isFinite(nextFloor)){
   mesh.position.y+=oldFloor-nextFloor;
   mesh.updateMatrixWorld(true);
  }
  if(plate?.ad4_commit_transform?.()===false)syncNativeScaleInputs(mesh);
  refreshAxis();updateCompactValues();captureScaleBaseline();
 }else{
  for(const axis of ["x","y","z"])setAxis(axis,0,{exact:true});
 }
});
$("ad4-v3-transform-apply").addEventListener("click",()=>activate("preview"));
const handle=$("ad4-v3-sheet-handle");
let dragAt=null;
handle?.addEventListener("pointerdown",e=>{
 dragAt={y:e.clientY,height:transform.getBoundingClientRect().height};
 handle.setPointerCapture(e.pointerId);
});
handle?.addEventListener("pointermove",e=>{
 if(!dragAt)return;
 const height=Math.max(220,Math.min(innerHeight*.67,dragAt.height+dragAt.y-e.clientY));
 root.style.setProperty("--ad4-transform-height",height+"px");
});
handle?.addEventListener("pointerup",e=>{
 if(!dragAt)return;
 dragAt=null;
 const height=transform.getBoundingClientRect().height;
 const target=height<270?225:height<440?350:Math.round(innerHeight*.65);
 root.style.setProperty("--ad4-transform-height",target+"px");
 dispatchEvent(new Event("resize"));requestAnimationFrame(initRulers);
});
const AD4_RATED_WATTS=320,PRINT_COST_KEY="ad4-print-costs";
const appIcon=name=>'<span class="ad4-app-icon" aria-hidden="true">'+svg(name)+'</span>';
const app=make("section","ad4-v3-app");app.id="ad4-v3-app";
app.innerHTML=
'<div class="ad4-app-shell">'+
 '<header class="ad4-app-header">'+
  '<div class="ad4-app-ident">'+
   '<span class="ad4-app-logo" aria-hidden="true">'+svg("gear")+'</span>'+
   '<div class="ad4-app-heading"><h2>App settings</h2><p>AD4 Studio · FlashForge Adventurer 4</p></div>'+
  '</div>'+
  '<div class="ad4-app-badges" aria-label="Application status">'+
   '<span class="ad4-app-badge" id="ad4-app-ui-badge">UI v'+VERSION_UI+'</span>'+
   '<span class="ad4-app-badge" id="ad4-app-mode-chip">'+(staticPreview?"Public demo":"Checking server…")+'</span>'+
  '</div>'+
 '</header>'+

 '<section class="ad4-app-group" aria-labelledby="ad4-app-group-workspace-title">'+
  '<h3 class="ad4-app-group-title" id="ad4-app-group-workspace-title">Workspace &amp; files</h3>'+
  '<div class="ad4-app-grid">'+

   '<details class="ad4-v3-app-card ad4-app-disclosure ad4-app-span-2" id="ad4-saved-library">'+
    '<summary><span class="ad4-app-summary-lead">'+appIcon("save")+
     '<span class="ad4-app-summary-copy"><strong>Saved jobs</strong><small>Stored on this device · up to 7 days · 20 jobs / 250 MB</small></span></span>'+
     '<span id="ad4-saved-count" class="ad4-app-pill" role="status">—</span></summary>'+
    '<div class="ad4-saved-content">'+
     '<label class="ad4-saved-search" for="ad4-saved-search"><span>Find a job</span>'+
      '<input id="ad4-saved-search" type="search" placeholder="Search model or G-code name…" autocomplete="off"></label>'+
     '<div id="ad4-saved-list" class="ad4-saved-list" aria-live="polite"></div>'+
    '</div>'+
   '</details>'+

   '<section class="ad4-v3-app-card ad4-app-presets-card" id="ad4-app-presets" aria-labelledby="ad4-app-presets-title">'+
    '<div class="ad4-app-card-head">'+appIcon("sliders")+
     '<div class="ad4-app-card-copy"><strong id="ad4-app-presets-title">Custom presets</strong>'+
      '<small id="ad4-app-preset-counts">Local process and material profiles</small></div></div>'+
    '<div class="ad4-v3-app-actions">'+
     '<button type="button" id="ad4-v3-export-profiles">'+svg("download")+'<span>Export presets</span></button>'+
     '<button type="button" id="ad4-v3-import-profiles">'+svg("upload")+'<span>Import presets</span></button>'+
    '</div>'+
    '<small class="ad4-app-hint">Importing a JSON backup replaces your browser-local presets after confirmation.</small>'+
    '<input id="ad4-v3-profile-file" type="file" accept=".json,application/json" hidden>'+
   '</section>'+

   '<section class="ad4-v3-app-card ad4-app-files-card ad4-app-span-2" id="ad4-job-files" aria-labelledby="ad4-job-files-title">'+
    '<div class="ad4-app-card-head">'+appIcon("file")+
     '<div class="ad4-app-card-copy"><strong id="ad4-job-files-title">GX job files</strong>'+
      '<small>Filename pattern for downloads and uploads, plus installed nozzle check</small></div></div>'+

    '<div class="ad4-app-subblock ad4-nozzle-row">'+
     '<div class="ad4-nozzle-copy"><label for="ad4-installed-nozzle">Installed nozzle</label>'+
      '<small>Manual comparison for uploads; does not change the 0.4 mm slicer profile.</small></div>'+
     '<div class="ad4-nozzle-control"><span class="ad4-app-pill" id="ad4-nozzle-badge">Not set</span>'+
      '<select id="ad4-installed-nozzle"><option value="">Not set</option><option value="0.3">0.3 mm</option><option value="0.4">0.4 mm</option><option value="0.6">0.6 mm</option></select></div>'+
    '</div>'+

    '<div class="ad4-app-subblock">'+
     '<div class="ad4-app-subhead"><span>Filename tags</span>'+
      '<button id="ad4-gx-tag-reset" class="ad4-app-ghost-btn" type="button">'+svg("back")+'<span>Reset order</span></button></div>'+
     '<p class="ad4-app-hint">Drag to reorder or use the arrows to arrange the tags used in exported GX filenames.</p>'+
     '<ol id="ad4-gx-tags" aria-label="GX filename tag order"></ol>'+
     '<div class="ad4-gx-tag-tools">'+
      '<label for="ad4-gx-tag-choice"><span>Add tag</span><select id="ad4-gx-tag-choice"></select></label>'+
      '<button id="ad4-gx-tag-add" class="ad4-app-secondary-btn" type="button">'+svg("plus")+'<span>Add</span></button>'+
     '</div>'+
     '<div class="ad4-gx-preview">'+
      '<div class="ad4-gx-preview-head"><small id="ad4-gx-preview-source">Filename preview</small>'+
       '<button id="ad4-gx-copy" class="ad4-app-ghost-btn" type="button" aria-label="Copy filename preview"><span>Copy</span></button></div>'+
      '<output id="ad4-gx-preview" aria-labelledby="ad4-gx-preview-source"></output>'+
     '</div>'+
    '</div>'+
   '</section>'+
  '</div>'+
 '</section>'+

 '<section class="ad4-app-group" id="ad4-app-group-estimates" aria-labelledby="ad4-app-group-estimates-title">'+
  '<h3 class="ad4-app-group-title" id="ad4-app-group-estimates-title">Estimates</h3>'+
  '<details class="ad4-v3-app-card ad4-app-disclosure" id="ad4-print-costs">'+
   '<summary><span class="ad4-app-summary-lead">'+appIcon("filament")+
    '<span class="ad4-app-summary-copy"><strong>Print costs</strong><small>Estimate filament and electricity cost in Print info</small></span></span>'+
    '<span id="ad4-cost-summary" class="ad4-app-pill">Not set</span></summary>'+
   '<form id="ad4-print-cost-form" class="ad4-cost-form">'+
    '<p class="ad4-app-hint">Set prices in the same currency. Leave a price blank if you don’t know it yet.</p>'+
    '<div class="ad4-cost-live-rates" aria-live="polite">'+
     '<div><span>Filament rate</span><strong id="ad4-cost-rate-gram">—</strong></div>'+
     '<div><span>Power rate</span><strong id="ad4-cost-rate-hour">—</strong></div>'+
    '</div>'+
    '<fieldset class="ad4-cost-fieldset"><legend>Filament</legend>'+
     '<div class="ad4-cost-fields ad4-cost-fields-3">'+
      '<label><span>Currency code</span><input name="currency" value="EUR" maxlength="3" pattern="[A-Za-z]{3}" required></label>'+
      '<label><span>Spool price</span><input name="spoolPrice" type="number" min="0" step="any" inputmode="decimal" placeholder="0.00"></label>'+
      '<label><span>Net spool weight (g)</span><input name="spoolGrams" type="number" min="1" step="any" inputmode="decimal" value="1000" required></label>'+
     '</div>'+
    '</fieldset>'+
    '<fieldset class="ad4-cost-fieldset"><legend>Electricity</legend>'+
     '<div class="ad4-cost-fields">'+
      '<label><span>Electricity price per kWh</span><input name="energyRate" type="number" min="0" step="any" inputmode="decimal" placeholder="0.00"></label>'+
      '<label><span>Power used for estimate (W)</span><input name="watts" type="number" min="1" step="any" inputmode="decimal" value="'+AD4_RATED_WATTS+'" required></label>'+
     '</div>'+
     '<small class="ad4-app-hint">The <a href="https://en.fss.flashforge.com/10000/software/635e457a8071d9ccc1c37d1371145d02.pdf#page=6" target="_blank" rel="noopener noreferrer">Flashforge manual</a> lists a '+AD4_RATED_WATTS+' W power supply, not measured print consumption. Enter a measured average from a power meter if available.</small>'+
    '</fieldset>'+
    '<div class="ad4-cost-actions">'+
     '<button type="submit" class="ad4-app-primary-btn">Save print costs</button>'+
     '<button type="button" id="ad4-cost-reset" class="ad4-app-ghost-btn">Reset defaults</button>'+
     '<span id="ad4-cost-status" role="status"></span>'+
    '</div>'+
   '</form>'+
  '</details>'+
 '</section>'+

 '<section class="ad4-app-group" aria-labelledby="ad4-app-group-system-title">'+
  '<h3 class="ad4-app-group-title" id="ad4-app-group-system-title">Diagnostics &amp; system</h3>'+

  '<details class="ad4-v3-app-card ad4-app-disclosure" id="ad4-observability">'+
   '<summary><span class="ad4-app-summary-lead">'+appIcon("layers")+
    '<span class="ad4-app-summary-copy"><strong>Server activity</strong><small>Logs, errors and printer transactions</small></span></span></summary>'+
   '<div class="ad4-obs-content">'+
    '<div class="ad4-obs-toolbar">'+
     '<label><span>Period</span><select id="ad4-obs-hours"><option value="1">1 hour</option><option value="24" selected>24 hours</option><option value="168">7 days</option><option value="720">30 days</option></select></label>'+
     '<button type="button" id="ad4-obs-refresh" class="ad4-app-secondary-btn">'+svg("refresh")+'<span>Refresh</span></button>'+
    '</div>'+
    '<div class="ad4-obs-feedback"><p id="ad4-obs-status" role="status"></p><button type="button" id="ad4-obs-sign-in" class="ad4-app-primary-btn" hidden>Reload to sign in</button></div>'+
    '<div class="ad4-obs-content" id="ad4-obs-data" hidden>'+
     '<section class="ad4-obs-section" aria-labelledby="ad4-obs-overview-title">'+
      '<h3 id="ad4-obs-overview-title">Server overview</h3>'+
      '<div id="ad4-obs-metrics" class="ad4-obs-metrics"></div>'+
      '<figure class="ad4-obs-trend"><figcaption>Events over time <small>Log entries per interval</small></figcaption>'+
       '<div id="ad4-obs-chart" class="ad4-obs-chart" role="img"></div></figure>'+
     '</section>'+
     '<section class="ad4-obs-section" aria-labelledby="ad4-obs-events-title">'+
      '<div class="ad4-obs-list-head"><h3 id="ad4-obs-events-title">Event log</h3>'+
       '<div class="ad4-obs-list-actions">'+
        '<button type="button" id="ad4-obs-clear" class="ad4-app-ghost-btn" hidden>Clear filters</button>'+
        '<button type="button" id="ad4-obs-export" class="ad4-app-secondary-btn">'+svg("download")+'<span>Export page</span></button>'+
       '</div>'+
      '</div>'+
      '<p class="ad4-app-hint">Each row is one server log entry. Open a row for details. Related requests share a trace ID.</p>'+
      '<div class="ad4-obs-filters">'+
       '<label><span>Severity</span><select id="ad4-obs-level"><option value="">All</option><option value="error">Errors</option><option value="warning">Warnings</option><option value="info">Info</option></select></label>'+
       '<label><span>Event</span><input id="ad4-obs-event" placeholder="slice, upload, command…" maxlength="120"></label>'+
       '<label><span>Trace ID</span><input id="ad4-obs-trace" placeholder="Filter one operation" maxlength="120"></label>'+
       '<label><span>Search</span><input id="ad4-obs-query" type="search" placeholder="Filename, response, error…" maxlength="120"></label>'+
      '</div>'+
      '<p id="ad4-obs-count"></p><div id="ad4-obs-events" class="ad4-obs-events"></div>'+
      '<div class="ad4-obs-pages"><button type="button" id="ad4-obs-prev" class="ad4-app-secondary-btn">Previous</button><span id="ad4-obs-page"></span><button type="button" id="ad4-obs-next" class="ad4-app-secondary-btn">Next</button></div>'+
     '</section>'+
    '</div>'+
   '</div>'+
  '</details>'+

  '<div class="ad4-app-info-grid">'+
   '<section class="ad4-v3-app-card ad4-app-info-card" aria-labelledby="ad4-app-engine-title">'+
    '<div class="ad4-app-card-head">'+appIcon("wrench")+
     '<div class="ad4-app-card-copy"><strong id="ad4-app-engine-title">Slicing engine</strong>'+
      '<span id="ad4-app-engine-state">'+(staticPreview?"Public demo · no server slicing":"CuraEngine · checking…")+'</span></div></div>'+
    '<small class="ad4-app-hint">Slicing runs on the authenticated Linux server. The public demo cannot slice or control a printer.</small>'+
   '</section>'+
   '<section class="ad4-v3-app-card ad4-app-info-card" aria-labelledby="ad4-app-about-title">'+
    '<div class="ad4-app-card-head">'+appIcon("info")+
     '<div class="ad4-app-card-copy"><strong id="ad4-app-about-title">About AD4 Studio</strong>'+
      '<span id="ad4-app-version-summary">UI v'+VERSION_UI+'</span></div></div>'+
    '<a class="ad4-app-repo-link" href="https://github.com/spidey000/FFAdv4Manager_cura" target="_blank" rel="noopener noreferrer">FFAdv4Manager_cura on GitHub'+svg("chevron-right")+'</a>'+
   '</section>'+
  '</div>'+
 '</section>'+
'</div>';
root.append(app);

const jobFiles=$("ad4-job-files"),tagList=$("ad4-gx-tags"),tagChoice=$("ad4-gx-tag-choice");
const addTag=$("ad4-gx-tag-add"),resetTags=$("ad4-gx-tag-reset"),installedNozzle=$("ad4-installed-nozzle");
const nozzleBadge=$("ad4-nozzle-badge"),copyGxName=$("ad4-gx-copy");
const tagLabels={time:"Print time",filament:"Filament length",model:"Model name",material:"Material",
 layer:"Layer height",nozzle:"Nozzle diameter",speed:"Print speed",walls:"Wall count",infill:"Infill",
 supports:"Supports",preset:"Process preset"};
const defaultTags=["time","filament","model"],tagPref="ad4-gx-filename-tags";
let filenameTags=defaultTags,gxNameRequest,draggedTagIndex=null,copyGxTimer;
jobFiles.hidden=staticPreview;
$("ad4-app-group-estimates").hidden=staticPreview;
function saveJobPref(key,value){
 try{localStorage.setItem(key,value)}catch{notify("Saved only for this session: browser storage is unavailable")}
}
function syncNozzleBadge(){
 if(!nozzleBadge)return;
 const val=installedNozzle.value;
 nozzleBadge.textContent=val?val+" mm":"Not set";
 nozzleBadge.dataset.state=val?"set":"unset";
}
try{
 const saved=JSON.parse(localStorage.getItem(tagPref));
 if(Array.isArray(saved)&&saved.length&&new Set(saved).size===saved.length&&saved.every(tag=>Object.hasOwn(tagLabels,tag)))filenameTags=saved;
 installedNozzle.value=localStorage.getItem(installedNozzle.id)||"";
 if(installedNozzle.selectedIndex<0)installedNozzle.value="";
}catch{}
syncNozzleBadge();
installedNozzle.addEventListener("change",()=>{saveJobPref(installedNozzle.id,installedNozzle.value);syncNozzleBadge()});
function renderGxTags(){
 jobFiles.dataset.tags=filenameTags.join(",");
 tagList.replaceChildren();
 for(const [index,tag] of filenameTags.entries()){
  const row=make("li"),content=make("div","ad4-gx-tag");
  row.draggable=filenameTags.length>1;
  row.dataset.index=String(index);
  row.addEventListener("dragstart",e=>{
   draggedTagIndex=index;
   row.classList.add("is-dragging");
   if(e.dataTransfer){e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",String(index))}
  });
  row.addEventListener("dragover",e=>{
   if(draggedTagIndex===null||draggedTagIndex===index)return;
   e.preventDefault();
   if(e.dataTransfer)e.dataTransfer.dropEffect="move";
   row.classList.add("is-drop-target");
  });
  row.addEventListener("dragleave",()=>row.classList.remove("is-drop-target"));
  row.addEventListener("drop",e=>{
   e.preventDefault();
   row.classList.remove("is-drop-target");
   if(draggedTagIndex===null||draggedTagIndex===index)return;
   const next=filenameTags.slice();
   const [moved]=next.splice(draggedTagIndex,1);
   next.splice(index,0,moved);
   draggedTagIndex=null;
   changeGxTags(next);
  });
  row.addEventListener("dragend",()=>{
   draggedTagIndex=null;
   for(const item of tagList.querySelectorAll(".is-dragging,.is-drop-target"))
    item.classList.remove("is-dragging","is-drop-target");
  });
  const labelWrap=make("span","ad4-gx-tag-name");
  const idx=make("span","ad4-gx-tag-index",String(index+1));
  idx.setAttribute("aria-hidden","true");
  labelWrap.append(idx,make("span",null,tagLabels[tag]));
  const controls=make("span","ad4-gx-tag-actions");
  for(const [offset,label,icon] of [[-1,"Move earlier","chevron"],[1,"Move later","chevron"],[0,"Remove","x"]]){
   const button=make("button",offset===-1?"ad4-gx-tag-up":offset===0?"ad4-gx-tag-remove":"");
   button.type="button";button.innerHTML=svg(icon);
   button.setAttribute("aria-label",label+" "+tagLabels[tag]);
   button.disabled=offset===0?filenameTags.length===1:index+offset<0||index+offset>=filenameTags.length;
   button.addEventListener("click",()=>{
    const next=filenameTags.slice();
    next.splice(index,1);
    if(offset)next.splice(index+offset,0,tag);
    changeGxTags(next);
    const moved=tagList.children[index+offset]?.querySelector(`button[aria-label="${label} ${tagLabels[tag]}"]`);
    if(offset&&moved&&!moved.disabled)moved.focus();else if(offset)
     tagList.children[index+offset]?.querySelector("button:not(:disabled)")?.focus();
    else tagChoice.focus();
   });
   controls.append(button);
  }
  content.append(labelWrap,controls);row.append(content);tagList.append(row);
 }
 const available=Object.keys(tagLabels).filter(tag=>!filenameTags.includes(tag));
 tagChoice.replaceChildren(...available.map(tag=>new Option(tagLabels[tag],tag)));
 addTag.disabled=tagChoice.disabled=!available.length;
 globalThis.AD4Icons?.hydrate(tagList);
}
function changeGxTags(tags){
 filenameTags=tags;
 saveJobPref(tagPref,JSON.stringify(tags));
 renderGxTags();refreshGxName();
}
async function refreshGxName(){
 if(staticPreview||current!=="app")return;
 gxNameRequest?.abort();
 const request=new AbortController();gxNameRequest=request;
 const hasSlice=hasModel()&&sliceReady(),output=$("ad4-gx-preview");
 $("ad4-gx-preview-source").textContent=hasSlice?"Filename preview · current slice":"Filename preview · example: 20 mm cube";
 output.textContent="Calculating…";
 copyGxName.disabled=true;
 try{
  const result=await globalThis.AD4Printer.previewGxName(hasSlice,request.signal);
  if(!request.signal.aborted){output.textContent=result.name;copyGxName.disabled=!result.name}
 }catch(error){
  if(!request.signal.aborted){output.textContent="Preview unavailable: "+error.message;copyGxName.disabled=true}
 }
}
copyGxName.addEventListener("click",async()=>{
 const value=$("ad4-gx-preview").textContent.trim();
 if(!value||/^(Calculating|Preview unavailable)/.test(value))return;
 try{
  await navigator.clipboard.writeText(value);
  clearTimeout(copyGxTimer);
  copyGxName.innerHTML=svg("check")+"<span>Copied</span>";
  globalThis.AD4Icons?.hydrate(copyGxName);
  copyGxTimer=setTimeout(()=>{copyGxName.innerHTML="<span>Copy</span>"},1600);
 }catch{notify("Could not copy filename to clipboard")}
});
addTag.addEventListener("click",()=>{
 if(!tagChoice.value)return;
 changeGxTags([...filenameTags,tagChoice.value]);
 if(!tagChoice.disabled)tagChoice.focus();else tagList.lastElementChild?.querySelector("button:not(:disabled)")?.focus();
});
resetTags.addEventListener("click",()=>changeGxTags(defaultTags));
const exportState=$("slice-export-container");
if(exportState)new MutationObserver(refreshGxName).observe(exportState,{
 attributes:true,attributeFilter:["data-active"]
});
renderGxTags();
if(staticPreview){
 $("ad4-saved-search").disabled=true;
 $("ad4-saved-count").textContent="—";
 $("ad4-saved-list").textContent="Saved jobs are available only in the authenticated AD4 Studio on the same browser and site.";
 $("ad4-print-costs").hidden=true;
}
const costForm=$("ad4-print-cost-form");
const costFields=costForm.elements;
function readPrintCostForm(){
 const optional=field=>field.value===""?null:field.valueAsNumber;
 return {
  currency:costFields.currency.value.toUpperCase(),spoolPrice:optional(costFields.spoolPrice),
  spoolGrams:costFields.spoolGrams.valueAsNumber,energyRate:optional(costFields.energyRate),
  watts:costFields.watts.valueAsNumber
 };
}
function formatCostRate(amount,currency,unit){
 if(!Number.isFinite(amount)||amount<0)return "—";
 const code=/^[A-Z]{3}$/.test(currency)?currency:"EUR";
 try{
  const fmt=new Intl.NumberFormat(undefined,{style:"currency",currency:code,minimumFractionDigits:2,maximumFractionDigits:4});
  return fmt.format(amount)+" / "+unit;
 }catch{
  return amount.toFixed(3)+" "+code+" / "+unit;
 }
}
function updateCostLiveRates(){
 const prefs=readPrintCostForm();
 const perGram=prefs.spoolPrice!==null&&Number.isFinite(prefs.spoolPrice)&&Number.isFinite(prefs.spoolGrams)&&prefs.spoolGrams>0
  ?prefs.spoolPrice/prefs.spoolGrams:NaN;
 const perHour=prefs.energyRate!==null&&Number.isFinite(prefs.energyRate)&&Number.isFinite(prefs.watts)&&prefs.watts>0
  ?prefs.energyRate*prefs.watts/1000:NaN;
 const gramEl=$("ad4-cost-rate-gram"),hourEl=$("ad4-cost-rate-hour");
 if(gramEl)gramEl.textContent=formatCostRate(perGram,prefs.currency,"g");
 if(hourEl)hourEl.textContent=formatCostRate(perHour,prefs.currency,"h");
}
function updateCostSummary(){
 const pill=$("ad4-cost-summary");if(!pill)return;
 const parts=[];
 if(printCosts.spoolPrice!==null&&Number.isFinite(printCosts.spoolPrice))
  parts.push(printCosts.spoolPrice+" / "+printCosts.spoolGrams+"g");
 if(printCosts.energyRate!==null&&Number.isFinite(printCosts.energyRate))
  parts.push(printCosts.energyRate+"/kWh");
 if(parts.length){
  pill.textContent=printCosts.currency+" · "+parts.join(" · ");
  pill.dataset.state="set";
 }else{
  pill.textContent="Not set";
  pill.dataset.state="unset";
 }
}
try{
 const stored=JSON.parse(localStorage.getItem(PRINT_COST_KEY));
 if(stored)for(const field of costForm.querySelectorAll("input[name]")){
  if(Object.hasOwn(stored,field.name))field.value=stored[field.name]??"";
 }
 if(!costForm.checkValidity())costForm.reset();
}catch{costForm.reset()}
let printCosts=readPrintCostForm();
updateCostLiveRates();updateCostSummary();
costForm.addEventListener("input",()=>{
 $("ad4-cost-status").textContent="";
 $("ad4-cost-status").removeAttribute("data-error");
 updateCostLiveRates();
});
costForm.addEventListener("submit",event=>{
 event.preventDefault();
 const prefs=readPrintCostForm();
 try{
  localStorage.setItem(PRINT_COST_KEY,JSON.stringify(prefs));printCosts=prefs;
  updateCostLiveRates();updateCostSummary();
  $("ad4-cost-status").textContent="Print costs saved in this browser.";
  $("ad4-cost-status").removeAttribute("data-error");
 }catch{
  $("ad4-cost-status").textContent="Could not save print costs. Check browser storage and try again.";
  $("ad4-cost-status").dataset.error="true";
 }
});
$("ad4-cost-reset").addEventListener("click",()=>{
 costForm.reset();
 try{localStorage.removeItem(PRINT_COST_KEY)}catch{}
 printCosts=readPrintCostForm();
 updateCostLiveRates();updateCostSummary();
 $("ad4-cost-status").textContent="Reset to default values.";
 $("ad4-cost-status").removeAttribute("data-error");
});

let appEngineChecking=false,appEngineCheckedAt=0;
syncAppSystemStatus=()=>{
 const modeChip=$("ad4-app-mode-chip"),versionSummary=$("ad4-app-version-summary");
 if(versionSummary)versionSummary.textContent=uiStamp.textContent+" · "+apiStamp.textContent;
 if(!modeChip)return;
 if(staticPreview){modeChip.textContent="Public demo";modeChip.dataset.state="demo";return}
 const apiText=apiStamp.textContent||"";
 if(/offline/i.test(apiText)){modeChip.textContent="API offline";modeChip.dataset.state="error"}
 else if(/API v/.test(apiText)){modeChip.textContent="Server ready";modeChip.dataset.state="ready"}
 else{modeChip.textContent="Checking server…";modeChip.dataset.state="checking"}
};
async function refreshAppEngineStatus(){
 const target=$("ad4-app-engine-state");if(!target)return;
 if(staticPreview){target.textContent="Public demo · no server slicing";return}
 if(appEngineChecking||Date.now()-appEngineCheckedAt<15000)return;
 appEngineChecking=true;appEngineCheckedAt=Date.now();
 try{
  const res=await fetch("./api/slice/engine",{cache:"no-store",signal:AbortSignal.timeout(5000)});
  const data=await res.json();
  if(res.ok&&data.available===true&&data.location==="server"){
   target.textContent="CuraEngine ready · server";target.dataset.state="ready";
  }else{
   target.textContent=data.error||"Server engine unavailable";target.dataset.state="error";
  }
 }catch{
  target.textContent="Cannot reach server CuraEngine";target.dataset.state="error";
 }finally{appEngineChecking=false}
}
syncAppSystemStatus();

let obsOffset=0,obsTotal=0,obsPage=[],obsRequest=0,obsTimer;
const obs=id=>$("ad4-obs-"+id);
function syncObsClearButton(){
 const active=Boolean(obs("level").value||obs("event").value.trim()||obs("trace").value.trim()||obs("query").value.trim());
 obs("clear").hidden=!active;
}
function obsMetric(label,value,alert=false){
 const box=make("div","ad4-obs-metric");
 if(alert)box.dataset.alert="true";
 const title=make("small"),number=make("b");title.textContent=label;number.textContent=value;box.append(title,number);return box;
}
function renderObservability(summary,result){
 const errors=summary.levels.error||0,sliceFailed=summary.slices.failed||0,cmdFailures=summary.printer_command_failures||0;
 obs("metrics").replaceChildren(
  obsMetric("Events",summary.events_total),
  obsMetric("Errors",errors,errors>0),
  obsMetric("Slices",summary.slices.completed+" / "+sliceFailed+" failed",sliceFailed>0),
  obsMetric("Uploads",summary.uploads.confirmed),
  obsMetric("Printer command failures",cmdFailures,cmdFailures>0),
  obsMetric("API latency (p95)",summary.http_latency_ms.p95==null?"—":summary.http_latency_ms.p95+" ms"),
  obsMetric("Server uptime",Math.floor(summary.uptime_seconds/3600)+"h "+Math.floor(summary.uptime_seconds%3600/60)+"m"),
  obsMetric("Server memory",summary.server.memory_rss_bytes==null?"—":Math.round(summary.server.memory_rss_bytes/1048576)+" MiB"),
  obsMetric("Disk free",summary.server.disk_free_bytes==null?"—":(summary.server.disk_free_bytes/1073741824).toFixed(1)+" GiB"),
  obsMetric("System load",summary.server.load_average?.[0]??"—"));
 const chart=obs("chart"),buckets=summary.hourly,maximum=Math.max(1,...buckets.map(item=>item.count));chart.replaceChildren();
 chart.setAttribute("aria-label",`Events over time: ${summary.events_total} in the last ${summary.window_hours} hours`);
 for(const item of buckets){
  const bar=make("span","ad4-obs-bar");
  bar.style.height=(item.count>0?Math.max(6,item.count/maximum*100):0)+"%";
  bar.title=new Date(item.hour).toLocaleString()+" · "+item.count+" events";chart.append(bar);
 }
 obsPage=result.events;obsTotal=result.total;
 obs("count").textContent=result.total+" matching events · "+Math.round(summary.log_bytes/1024)+" KiB stored";
 obs("page").textContent=result.total?`${result.offset+1}–${Math.min(result.offset+result.limit,result.total)} of ${result.total}`:"0 results";
 obs("prev").disabled=obsOffset===0;obs("next").disabled=obsOffset+result.limit>=result.total;
 const list=obs("events");list.replaceChildren();
 if(!obsPage.length)list.append(make("p","ad4-obs-empty","No events match these filters."));
 for(const entry of obsPage){
  const row=make("details","ad4-obs-event");row.dataset.level=entry.level;
  const head=make("summary"),meta=make("span","ad4-obs-event-meta");
  const when=make("time",null,new Date(entry.timestamp).toLocaleString());when.dateTime=entry.timestamp;
  meta.append(make("span","ad4-obs-severity",entry.level),when);
  if(entry.trace_id)meta.append(make("span","ad4-obs-trace","Trace "+entry.trace_id.slice(0,12)));
  const label=make("span","ad4-obs-event-label");label.append(make("strong",null,entry.event),meta);
  const pre=make("pre",null,JSON.stringify(entry,null,2));
  head.append(label);row.append(head,pre);list.append(row);
 }
 obs("data").hidden=false;
 obs("status").textContent="Updated "+new Date(summary.observed_at).toLocaleTimeString()+
  (summary.printer?.machine_status?" · Printer: "+summary.printer.machine_status:" · No recent printer status");
}
async function fetchActivity(path,signal){
 // Access can return a 401 for AJAX. Older redirect responses must not
 // navigate this fetch to a different origin and hide the cause behind CORS.
 const response=await fetch("./api/observability/"+path,{
  cache:"no-store",redirect:"manual",headers:{"X-Requested-With":"XMLHttpRequest"},signal});
 if(response.type==="opaqueredirect"||response.status===401)
  throw Object.assign(Error("Cloudflare Access sign-in required. Reload to sign in again."),{signIn:true});
 if(response.status===403)
  throw Object.assign(Error("Access denied (HTTP 403). Sign in with an authorized account or contact the administrator."),{signIn:true});
 const isJson=response.headers.get("content-type")?.includes("application/json");
 if(!response.ok){
  const payload=isJson?await response.json().catch(()=>null):null;
  throw Error(`Server activity failed (HTTP ${response.status}). ${payload?.error||"Check the server or tunnel, then retry."}`);
 }
 if(!isJson)throw Error("Unexpected response from AD4 Studio. Check the application URL and reload.");
 return response.json();
}
async function loadObservability(){
 if(staticPreview){obs("status").textContent="Server logs are available in the installed application.";return}
 const sequence=++obsRequest,signal=AbortSignal.timeout(15000);
 obs("status").textContent="Loading server activity…";
 obs("status").removeAttribute("data-error");
 obs("sign-in").hidden=true;
 const hours=obs("hours").value;
 const params=new URLSearchParams({hours,limit:"100",offset:String(obsOffset),
  level:obs("level").value,event:obs("event").value.trim(),trace_id:obs("trace").value.trim(),q:obs("query").value.trim()});
 try{
  const [summary,result]=await Promise.all([fetchActivity("summary?hours="+hours,signal),fetchActivity("events?"+params,signal)]);
  if(sequence===obsRequest)renderObservability(summary,result);
 }catch(error){
  if(sequence!==obsRequest)return;
  let message=error.message;
  if(signal.aborted)message="Server activity timed out. Check the server or tunnel, then retry.";
  else if(error instanceof TypeError)message="Could not reach AD4 Studio. Check your connection or tunnel, then retry.";
  else if(error instanceof SyntaxError)message="Invalid server activity response. Check the server and retry.";
  if(error.signIn)obs("data").hidden=true;
  else if(!obs("data").hidden)message+=" Showing previous results.";
  obs("status").textContent=message;
  obs("status").dataset.error="true";
  obs("sign-in").hidden=!error.signIn;
 }
}
$("ad4-observability")?.addEventListener("toggle",()=>{if($("ad4-observability").open)loadObservability()});
obs("refresh").addEventListener("click",loadObservability);
obs("sign-in").addEventListener("click",()=>location.reload());
for(const key of ["hours","level"]){obs(key).addEventListener("change",()=>{syncObsClearButton();obsOffset=0;loadObservability()})}
for(const key of ["event","trace","query"]){obs(key).addEventListener("input",()=>{syncObsClearButton();clearTimeout(obsTimer);obsTimer=setTimeout(()=>{obsOffset=0;loadObservability()},350)})}
obs("clear").addEventListener("click",()=>{
 obs("level").value="";obs("event").value="";obs("trace").value="";obs("query").value="";
 syncObsClearButton();obsOffset=0;loadObservability();
});
obs("prev").addEventListener("click",()=>{obsOffset=Math.max(0,obsOffset-100);loadObservability()});
obs("next").addEventListener("click",()=>{if(obsOffset+100<obsTotal){obsOffset+=100;loadObservability()}});
obs("export").addEventListener("click",()=>{
 const url=URL.createObjectURL(new Blob([JSON.stringify(obsPage,null,2)],{type:"application/json"}));
 const link=make("a");link.href=url;link.download="ad4-server-events.json";link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
const PRESET_KEY="ffadv4-mosaic-custom-presets-v1";
function updatePresetCounts(){
 const el=$("ad4-app-preset-counts");if(!el)return;
 try{
  const parsed=JSON.parse(localStorage.getItem(PRESET_KEY)||"null");
  const proc=Array.isArray(parsed?.process)?parsed.process.length:0;
  const mat=Array.isArray(parsed?.material)?parsed.material.length:0;
  el.textContent=proc+mat>0?`${proc} process · ${mat} material saved locally`:"No custom presets saved on this browser yet";
 }catch{
  el.textContent="Local process and material profiles";
 }
}
updatePresetCounts();
$("ad4-v3-export-profiles").addEventListener("click",()=>{
 const json=localStorage.getItem(PRESET_KEY)||'{"process":[],"material":[]}';
 const url=URL.createObjectURL(new Blob([json],{type:"application/json"}));
 const a=make("a");a.href=url;a.download="AD4_Studio_profiles.json";a.click();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
});
$("ad4-v3-import-profiles").addEventListener("click",()=>$("ad4-v3-profile-file").click());
$("ad4-v3-profile-file").addEventListener("change",async e=>{
 const file=e.target.files?.[0];if(!file)return;
 try{
  if(file.size>1048576)throw Error("The preset file is too large");
  const json=JSON.parse(await file.text());
  const clean={process:[],material:[]};
  for(const type of ["process","material"]){
   if(!Array.isArray(json[type]))throw Error("Missing "+type+" preset list");
   for(const item of json[type].slice(0,40)){
    if(!item||typeof item.name!=="string"||!item.values||typeof item.values!=="object")continue;
    const safe={};
    for(const [key,value] of Object.entries(item.values)){
     if(typeof value==="boolean"||(typeof value==="number"&&Number.isFinite(value)))safe[key]=value;
    }
    clean[type].push({name:item.name.slice(0,49),values:safe});
   }
  }
  if(!confirm("Import browser-local presets? Existing custom presets will be replaced after refreshing the page."))return;
  localStorage.setItem(PRESET_KEY,JSON.stringify(clean));
  updatePresetCounts();
  notify("Profiles imported. Reload the app to use them.");
 }catch(error){notify("Profile import failed: "+error.message)}finally{e.target.value=""}
});
/* Reuse the live printer controller directly in the Printer workspace.
 * No duplicate controls or modal: every card targets its real backend API.
 */
const manager=$("ad4-manager");
if(manager){
 const names={
  "Monitoring":"live","Print controls":"controls","Printer files":"files","Camera":"camera",
  "Timelapses":"timelapse","Printer connections and diagnostics":"connection",
  "Files and diagnostics":"tools"
 };
 for(const section of manager.querySelectorAll(":scope > .ad4-section")){
  const title=section.querySelector("h3,summary")?.textContent?.trim();
  if(names[title])section.dataset.printerFeature=names[title];
 }
 manager.querySelector("details.ad4-section")?.setAttribute("open","");
}
function openPrinter(pane="controls"){
 if(current!=="printer")activate("printer");
 const view={live:"overview",control:"overview",files:"files",camera:"overview",
  timelapse:"media",connection:"diagnostics",diagnostics:"diagnostics",tools:"files"}[pane]||"overview";
 const target={live:"ad4-live-job",control:"ad4-pause",files:"ad4-file-list",
  camera:"ad4-live-camera-expand",timelapse:"ad4-gallery",
  connection:"ad4-connection-profiles",diagnostics:"ad4-diagnostic-doctor",tools:"ad4-local-job"}[pane];
 requestAnimationFrame(()=>document.dispatchEvent(new CustomEvent("ad4:printer-navigate",{
  detail:{view,target}
 })));
}

function toolBtn(symbol,label,fn,id){
 const b=navButton(symbol,label,fn);if(id)b.id=id;return b;
}
const editorButtons={
 file:()=>activate("preview"),
 camera:()=>{activate("printer");if(!staticPreview)openPrinter("camera")},
 orient:()=>{activate("transform");setTransform("rotate")},
 move:()=>{activate("transform");setTransform("translate")},
 slice:()=>{if(sliceReady())activate("sliced");else activate("slice-info")}
};
// File and Slice are separate workflows. Model selection gets its own dock item.
const modelsDock=toolBtn("boxes","Models",toggleModelsMenu,"ad4-v3-nav-models");
modelsDock.disabled=true;
modelsDock.setAttribute("aria-expanded","false");
modelsDock.setAttribute("aria-controls","ad4-v3-models-menu");
bottom.append(
 toolBtn("file","File",editorButtons.file,"ad4-v3-nav-file"),
 modelsDock,
 toolBtn("layers","Layers",editorButtons.slice,"ad4-v3-nav-slice")
);

const modelsMenu=make("section","ad4-v3-models-menu");
modelsMenu.id="ad4-v3-models-menu";
modelsMenu.hidden=true;
modelsMenu.setAttribute("aria-label","Loaded models");
modelsMenu.innerHTML='<div class="ad4-v3-models-head"><strong>'+svg("boxes")+' Models</strong><span id="ad4-v3-models-count">0 models</span></div><div id="ad4-v3-models-list" class="ad4-v3-models-list" role="list"></div>';
root.append(modelsMenu);
let modelsMenuOpen=false;
function modelViewerAPI(){return globalThis.app?.gui?.model_viewer}
function syncModelsDock(){
 if(!modelsDock)return;
 const available=modelCount()>0;
 modelsDock.disabled=!available;
 modelsDock.setAttribute("aria-disabled",String(!available));
 if(!available&&modelsMenuOpen)closeModelsMenu();
 modelsDock.setAttribute("aria-expanded",String(modelsMenuOpen));
 modelsDock.setAttribute("aria-pressed",String(modelsMenuOpen));
 const fileDock=$("ad4-v3-nav-file");
 if(fileDock&&modelsMenuOpen)fileDock.setAttribute("aria-pressed","false");
}
function closeModelsMenu(){
 if(!modelsMenuOpen)return;
 modelsMenuOpen=false;
 modelsMenu.hidden=true;
 root.classList.remove("ad4-models-open");
 syncModelsDock();
}
function toggleModelsMenu(){
 if(!modelCount())return;
 if(modelsMenuOpen){closeModelsMenu();return}
 if(current!=="preview")activate("preview");
 modelsMenuOpen=true;
 modelsMenu.hidden=false;
 root.classList.add("ad4-models-open");
 renderModelsMenu();
 syncModelsDock();
}
function renderModelsMenu(){
 if(!modelsMenuOpen)return;
 const mv=modelViewerAPI(),models=mv?.models||{};
 const entries=Object.entries(models),list=$("ad4-v3-models-list");
 list.replaceChildren();
 $("ad4-v3-models-count").textContent=entries.length+" "+(entries.length===1?"model":"models");
 for(const [uuid,model] of entries){
  const name=model.name||model.mesh?.name||"Model "+(entries.findIndex(item=>item[0]===uuid)+1);
  const row=make("div","ad4-v3-models-row");
  row.setAttribute("role","listitem");
  row.dataset.modelUuid=uuid;
  if(mv.focused===uuid)row.classList.add("selected");
  const select=make("button","ad4-v3-model-select");
  select.type="button";select.title="Select "+name;select.setAttribute("aria-label","Select "+name);
  select.innerHTML=svg("box")+'<span class="ad4-v3-model-name"></span>';
  select.querySelector(".ad4-v3-model-name").textContent=name;
  select.addEventListener("click",()=>{
   if(mv.ad4_select_model?.(uuid)){renderModelsMenu()}
   else notify("Model selection is unavailable; rebuild the UI from the current source");
  });
  const visible=make("label","ad4-v3-model-visible");
  visible.title="Show or hide "+name+" in preview (does not affect slicing)";
  const toggle=make("input");toggle.type="checkbox";toggle.checked=model.mesh?.visible!==false;
  toggle.setAttribute("role","switch");toggle.setAttribute("aria-label","Show "+name+" in preview");
  visible.append(toggle);
  toggle.addEventListener("change",()=>{
   if(!mv.ad4_set_model_visible?.(uuid,toggle.checked)){
    toggle.checked=!toggle.checked;notify("Model visibility is unavailable");return;
   }
   // Preview visibility must not invalidate slicing or change STL export.
   if(!toggle.checked && mv.focused===uuid && activeViewerMode)setTransform(null);
   renderModelsMenu();
  });
  const remove=make("button","ad4-v3-model-remove");
  remove.type="button";remove.title="Remove "+name;
  remove.setAttribute("aria-label","Delete "+name);
  remove.innerHTML=svg("x");
  remove.addEventListener("click",()=>{
   if(!confirm("Delete model “"+name+"” from the build plate?"))return;
   if(!mv.ad4_delete_model?.(uuid)){notify("Model deletion is unavailable");return}
   renderModelsMenu();refreshState();renderTools();
  });
  row.append(select,visible,remove);list.append(row);
 }
 globalThis.AD4Icons?.hydrate(modelsMenu);
}
document.addEventListener("ad4:models-changed",()=>{
 syncModelsDock();
 if(modelsMenuOpen)renderModelsMenu();
});
document.addEventListener("pointerdown",event=>{
 if(!modelsMenuOpen)return;
 if(modelsMenu.contains(event.target)||modelsDock.contains(event.target))return;
 closeModelsMenu();
},true);
document.addEventListener("focusin",event=>{
 if(!modelsMenuOpen)return;
 if(modelsMenu.contains(event.target)||modelsDock.contains(event.target))return;
 closeModelsMenu();
});

function actionButton(id,label,click,primary=false){
 const b=make("button","ad4-v3-action"+(primary?" primary":""),label);b.id=id;b.type="button";b.addEventListener("click",click);return b;
}
const openModel=actionButton("ad4-v3-open-model","Open model",()=>$("ad4-dock-model")?.click());
const removeModel=actionButton("ad4-v3-remove-model","Remove model",()=>{
 const focused=globalThis.app?.gui?.model_viewer?.focused;
 if(!focused){notify("Select a model on the plate to remove it");return}
 if(!confirm("Remove the selected model?"))return;
 $("context-delete")?.click();
  setTimeout(()=>{refreshState();renderTools()},150);
});
const demoModel=actionButton("ad4-v3-demo","3DBenchy",()=>$("ad4-dock-demo")?.click());
const previewLayers=actionButton("ad4-v3-show-layers","Layer types",toggleLayerTypePanel);
function updateLayerViewButton(){
 const label=showTypes?"Layer range":"Layer types";
 const iconName=showTypes?"sliders-horizontal":"layers";
 previewLayers.innerHTML='<span class="ad4-action-icon" aria-hidden="true">'+svg(iconName)+'</span><span class="ad4-action-text">'+label+'</span>';
 previewLayers.setAttribute("aria-label",showTypes?"Show layer range controls":"Show layer types and visibility");
 globalThis.AD4Icons?.hydrate(previewLayers);
}
updateLayerViewButton();
const exportSplit=make("div","ad4-export-split");
exportSplit.setAttribute("role","group");
exportSplit.setAttribute("aria-label","Download sliced file");
let downloadingGx=false;
const exportGx=actionButton("ad4-v3-export","Download GX",async()=>{
 if(!sliceReady()||downloadingGx)return;
 setExportOptions(false);
 downloadingGx=true;exportGx.disabled=true;exportGx.setAttribute("aria-busy","true");
 try{await globalThis.AD4Printer.downloadSliceGx()}
 catch(error){notify("Could not download GX: "+error.message)}
 finally{downloadingGx=false;exportGx.removeAttribute("aria-busy");updateSliceActions(hasModel()&&sliceReady())}
});
const exportToggle=actionButton("ad4-v3-export-options","",()=>setExportOptions(exportOptions.hidden));
exportToggle.setAttribute("aria-label","More download options");
exportToggle.setAttribute("aria-controls","ad4-v3-export-menu");
exportToggle.innerHTML=svg("chevron");
const exportOptions=make("div","ad4-export-options");
exportOptions.id="ad4-v3-export-menu";
const exportGcode=actionButton("ad4-v3-export-gcode","Download G-code",()=>{
 setExportOptions(false,true);
 if(sliceReady())$("export-gcode-button")?.click();
});
function setExportOptions(open,restoreFocus=false){
 exportOptions.hidden=!open;
 exportToggle.setAttribute("aria-expanded",String(open));
 if(restoreFocus)exportToggle.focus();
}
exportOptions.append(exportGcode);
exportSplit.append(exportGx,exportToggle,exportOptions);
setExportOptions(false);
exportSplit.addEventListener("keydown",event=>{
 if(event.key==="Escape"&&!exportOptions.hidden){
  event.preventDefault();event.stopPropagation();setExportOptions(false,true);
 }
});
exportSplit.addEventListener("focusout",event=>{
 if(!exportSplit.contains(event.relatedTarget))setExportOptions(false);
});
document.addEventListener("pointerdown",event=>{
 if(!exportOptions.hidden&&!exportSplit.contains(event.target))setExportOptions(false);
});
function updateSliceActions(sliced){
 exportGx.disabled=staticPreview||downloadingGx||!sliced;
 exportToggle.disabled=exportGcode.disabled=!sliced;
 if(!sliced&&!exportOptions.hidden)setExportOptions(false);
 upload.disabled=print.disabled=staticPreview||!sliced;
}
function printInfoList(rows){
 const list=make("dl");
 for(const [label,text] of rows)list.append(make("dt",null,label),make("dd",null,String(text)));
 return list;
}
function calculatePrintCosts(header,prefs,density){
 const seconds=Number(header.match(/^;TIME:\s*(\d+)/m)?.[1]);
 const mm=Number(header.match(/^;Filament used:\s*([\d.]+)\s*m\b/im)?.[1])*1000;
 const grams=Number.isFinite(mm)?gramsFromFilamentMm(mm,density):null;
 const kWh=Number.isFinite(seconds)?seconds*prefs.watts/3600000:null;
 return {grams,kWh,
  filament:grams!==null&&prefs.spoolPrice!==null?grams/prefs.spoolGrams*prefs.spoolPrice:null,
  electricity:kWh!==null&&prefs.energyRate!==null?kWh*prefs.energyRate:null};
}
function renderPrintCost(header,density){
 const estimate=calculatePrintCosts(header,printCosts,density);
 const number=new Intl.NumberFormat(undefined,{style:"currency",currency:printCosts.currency});
 const energy=new Intl.NumberFormat(undefined,{maximumFractionDigits:3});
 const precise=new Intl.NumberFormat(undefined,{style:"currency",currency:printCosts.currency,maximumFractionDigits:4});
 const money=(amount,missing)=>amount===null?missing:(amount>0&&amount<0.01?precise:number).format(amount);
 const rows=[
  ["Filament cost",money(estimate.filament,estimate.grams===null?"Filament not reported":"Set spool price in App")],
  ["Electricity cost",money(estimate.electricity,estimate.kWh===null?"Time not reported":"Set electricity price in App")],
  ["Energy · estimated",estimate.kWh===null?"Time not reported":energy.format(estimate.kWh)+" kWh"]
 ];
 const section=make("section","ad4-print-cost-estimate");
 section.setAttribute("aria-label","Estimated print cost");
 section.append(make("h3",null,"Estimated print cost"),printInfoList(rows),
  make("p",null,`${density} g/cm³ filament · ${printCosts.watts} W ${printCosts.watts===AD4_RATED_WATTS?"PSU rating, not measured":"assumed print power"} · ${printCosts.currency}`));
 return section;
}
const sliceDetails=actionButton("ad4-v3-slice-details","Print info",()=>{
 if(!sliceReady())return notify("Slice the model to view its print information");
 const header=globalThis.app.gui.slicer.exported_gcode.slice(0,65536);
 const settings=globalThis.app?.settings?.active_containers?.export_settings?.()||{};
 const setting=key=>[settings.global||{},settings["extruder.0"]||{}]
  .map(values=>values[key]).find(value=>value!==undefined);
 const value=(key,unit="")=>{
  const item=setting(key);
  return item===undefined||item===null||item===""?"Not reported":
   item===true||item==="true"?"Enabled":item===false||item==="false"?"Disabled":String(item)+unit;
 };
 const details=[
  ["Model",globalThis.app?.gui?.file?.stl_file_name||"Not reported"],
  ["Layer height",value("layer_height"," mm")],
  ["Initial layer",value("layer_height_0"," mm")],
  ["Line width",value("line_width"," mm")],
  ["Walls",value("wall_line_count")],
  ["Infill",value("infill_sparse_density"," %")],
  ["Material / nozzle",value("material_print_temperature"," °C")],
  ["Bed",value("material_bed_temperature"," °C")],
  ["Print speed",value("speed_print"," mm/s")],
  ["Supports",value("support_enable")],
  ["Build plate adhesion",value("adhesion_type")],
  ["Retraction",value("retraction_enable")],
  ["Time · estimated",$("gcode-time-estimate")?.textContent?.trim()||"Not reported"],
  ["Filament · estimated",$("material-estimate")?.textContent?.trim()||"Not reported"]
 ];
 const layerCount=header.match(/(?:^|\n);\s*LAYER_COUNT\s*:\s*(\d+)/)?.[1]||
  globalThis.AD4GCodePreview?.count;
 if(Number(layerCount)>0)details.splice(4,0,["Layers",String(layerCount)]);
 const panel=document.createElement("dialog");panel.className="ad4-slice-details";
 panel.setAttribute("aria-label","Print information from the current slice");
 const heading=make("h2",null,"Print information");
 const note=make("p",null,staticPreview?"Public demo · not printable":
  "Current completed slice · estimates are not live printer measurements");
 panel.append(heading,note,printInfoList(details));
 if(!staticPreview){
  const density=Number(setting("material_density"));
  panel.append(renderPrintCost(header,Number.isFinite(density)&&density>0?density:PLA_DENSITY_G_CM3));
 }
 const close=make("button",null,"Close");close.type="button";
 close.addEventListener("click",()=>panel.close());
 panel.append(close);document.body.append(panel);
 const stale=()=>panel.close();document.addEventListener("ad4:gcode-stale",stale);
 panel.addEventListener("close",()=>{document.removeEventListener("ad4:gcode-stale",stale);panel.remove()},{once:true});
 panel.showModal();
});
sliceDetails.innerHTML='<span class="ad4-action-icon" aria-hidden="true">'+svg("info")+'</span><span class="ad4-action-text">Print info</span>';
function openSavedLibrary(){
 activate("app");
 const library=$("ad4-saved-library");
 library.open=true;
 library.querySelector("summary").focus();
}
const openLibrary=actionButton("ad4-v3-open-library","Saved jobs",openSavedLibrary);
const SAVED_SELECTION="ad4-active-saved-slice";
let recoveredSlice=null,savedEntries=[],startupRecoveryChecked=false;
function selectedSavedId(){try{return localStorage.getItem(SAVED_SELECTION)}catch{return null}}
function setSavedId(id){try{if(id)localStorage.setItem(SAVED_SELECTION,id);else localStorage.removeItem(SAVED_SELECTION)}catch{}}
function savedButton(label,action){
 const button=make("button",null,label);button.type="button";button.addEventListener("click",action);return button;
}
function renderSavedLibrary(){
 const list=$("ad4-saved-list"),count=$("ad4-saved-count");if(!list)return;
 list.replaceChildren();count.textContent=String(savedEntries.length);
 const query=$("ad4-saved-search").value.trim().toLocaleLowerCase();
 const visible=savedEntries.filter(entry=>entry.name.toLocaleLowerCase().includes(query));
 if(!visible.length){list.append(make("p","ad4-saved-empty",savedEntries.length?"No saved jobs match.":"No saved jobs on this device yet. Completed slices appear here."));return}
 for(const entry of visible){
  const card=make("article","ad4-saved-job"),title=make("strong",null,entry.name);
  const meta=make("small",null,new Date(entry.createdAt).toLocaleString()+" · "+
   (Number.isFinite(entry.bytes)?(entry.bytes/1048576).toFixed(1)+" MB · ":"")+
   (entry.hasModel?"Model + G-code":"G-code only"));
  const buttons=make("div","ad4-saved-actions");
  const restore=savedButton("Restore",()=>restoreSaved(entry.id));
  restore.disabled=!entry.hasModel;
  if(!entry.hasModel)restore.title="Only the G-code was saved; model and settings unavailable";
  buttons.append(restore,
   savedButton("View layers",()=>showRecovered(entry.id)),
   savedButton("Download G-code",()=>downloadRecovered(entry.id)),
   savedButton("Delete",()=>forgetRecoveredSlice(entry.id)));
  card.append(title,meta,buttons);list.append(card);
 }
}
$("ad4-saved-search")?.addEventListener("input",renderSavedLibrary);
function offerSavedModel(entry){
 const panel=make("dialog","ad4-slice-details ad4-restore-dialog");
 panel.setAttribute("aria-labelledby","ad4-restore-title");
 panel.setAttribute("aria-describedby","ad4-restore-name ad4-restore-note");
 const title=make("h2",null,"Restore previous model?");title.id="ad4-restore-title";
 const name=make("p",null,entry.name);name.id="ad4-restore-name";
 const note=make("p",null,"This prompt closes in 10 seconds. Your saved job stays on this device.");
 note.id="ad4-restore-note";
 const actions=make("div","ad4-restore-actions");
 const discard=savedButton("Discard",()=>panel.close());
 actions.append(discard,savedButton("Accept",()=>{
  panel.close();
  restoreSaved(entry.id);
 }));
 panel.append(title,name,note,actions);viewerNotices.insertBefore(panel,viewerError);
 positionNotification();
 const timeout=setTimeout(()=>panel.close(),10000);
 panel.addEventListener("close",()=>{clearTimeout(timeout);panel.remove()},{once:true});
 panel.show();
}
async function loadRecoveredSlice(){
 if(staticPreview||root.dataset.ad4EditorState!=="ready")return;
 const gui=globalThis.app.gui;
 try{
  savedEntries=await gui.last_slice.listSavedSlices();
  const selectedId=selectedSavedId();
  const selected=savedEntries.find(entry=>entry.id===selectedId);
  recoveredSlice=selected||savedEntries[0]||null;
  renderSavedLibrary();
  if(!startupRecoveryChecked){
   startupRecoveryChecked=true;
   if(modelCount()===0&&!gui.slicer.exported_gcode&&!savedPreviewOpen){
    const entry=selected?.hasModel?selected:savedEntries.find(item=>item.hasModel);
    if(entry)offerSavedModel(entry);
   }
  }
  renderTools();
 }catch(error){console.warn("Last slice recovery unavailable",error)}
}
async function downloadRecovered(id){
 const recovered=await globalThis.app.gui.last_slice.readLastSlice(id);
 if(!recovered)return notify("Saved slice is no longer available");
 const url=URL.createObjectURL(recovered.data),a=document.createElement("a");a.href=url;a.download=recovered.info.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function showRecovered(id){
 const recovered=await globalThis.app.gui.last_slice.readLastSlice(id);
 if(!recovered)return notify("Saved slice is no longer available");
 const text=await recovered.data.text();
 if(!savedEntries.some(entry=>entry.id===id))return;
 recoveredSlice=recovered.info;
 globalThis.AD4StoredPreview=null;
 globalThis.app.gui.saved_preview.set_saved_preview({...recovered.info,text});
 savedPreviewOpen=true;
 activate("sliced");
 notify("Saved layers · preview only. Printing disabled.");
}
async function restoreSaved(id){
 const entry=savedEntries.find(item=>item.id===id);if(!entry)return;
 const gui=globalThis.app.gui;
 if(gui.slicer.cura_engine.active)return notify("Wait for the current slice to finish first.");
 if(!entry.hasModel)return notify("This older job has G-code only. Use View layers or Download G-code.");
 const replace=modelCount()>0||Boolean(gui.slicer.exported_gcode);
 if(replace&&!confirm("Replace the current workspace with this saved model, settings and G-code? Unsaved edits will be lost."))return;
 if(!await gui.last_slice.restoreLastSlice(globalThis.app,id,{replace})){
  notify("Model or Cura settings could not be verified. This job remains view-only.");
  await loadRecoveredSlice();return;
 }
 setSavedId(id);recoveredSlice=entry;
 gui.saved_preview.set_saved_preview(null);savedPreviewOpen=false;globalThis.AD4StoredPreview=null;
 refreshState();activate("sliced");
 notify("Saved job restored. Model and Cura settings verified.");
}
async function forgetRecoveredSlice(id){
 if(!savedEntries.some(entry=>entry.id===id))return;
 if(!confirm("Delete this saved job from this device? This cannot be undone."))return;
 if(savedPreviewOpen&&recoveredSlice?.id===id){
  globalThis.app.gui.saved_preview.set_saved_preview(null);activate("app");
 }
 await globalThis.app.gui.last_slice.forgetLastSlice(id);
 if(selectedSavedId()===id)setSavedId(null);
 await loadRecoveredSlice();notify("Saved job deleted");
}
document.addEventListener("ad4:last-slice-changed",async()=>{
 await loadRecoveredSlice();if(savedEntries[0])setSavedId(savedEntries[0].id);
});
document.addEventListener("ad4:stored-file-preview",event=>{
 const {file,text,selection}=event.detail||{};
 const gui=globalThis.app?.gui;
 if(!file?.path||!text||!gui?.saved_preview||gui.slicer.cura_engine.active)return notify("Stored source is unavailable or slicing is in progress");
 if((modelCount()>0||savedPreviewOpen||sliceReady())&&
    !confirm("Open the retained printer-file source for review? This replaces the current viewer preview, not your model or saved jobs."))return;
 globalThis.AD4StoredPreview={file,selection,slicedNozzle:globalThis.AD4Printer.nozzleFromGcode(text)};
 gui.saved_preview.set_saved_preview({name:file.name,text});
 savedPreviewOpen=true;
 activate("sliced");refreshState();renderTools();
 notify(file.source_downloaded?"Previously downloaded source · current GX may differ":"Retained upload copy · printer GX contents unverified");
});
const storedDetails=actionButton("ad4-v3-stored-info","File info",()=>{
 const file=globalThis.AD4StoredPreview?.file;if(!file)return;
 const panel=document.createElement("dialog");panel.className="ad4-slice-details";
 panel.setAttribute("aria-label","Stored file information");
 const heading=make("h2",null,"Stored file · review only");
 const note=make("p",null,file.source_downloaded?"Previously downloaded source · current GX may differ":"Retained server upload · printer GX contents unverified");
 const list=document.createElement("dl");
 for(const [label,value] of [["File",file.name],["Upload date",file.uploaded_at?new Date(file.uploaded_at).toLocaleString():"Not reported"],
  ["Print time · estimate",file.estimated_seconds!=null?"≈"+Math.round(file.estimated_seconds/60)+" min":"Not reported"],
  ["Nozzle",file.hotend!=null?file.hotend+" °C":"Not reported"],["Bed",file.bed!=null?file.bed+" °C":"Not reported"]])list.append(make("dt",null,label),make("dd",null,String(value)));
 const close=make("button",null,"Close");close.type="button";close.onclick=()=>panel.close();
 panel.append(heading,note,list,close);document.body.append(panel);
 panel.addEventListener("close",()=>panel.remove(),{once:true});panel.showModal();
});
const storedPrint=actionButton("ad4-v3-stored-print","Print stored file",()=>{
 const record=globalThis.AD4StoredPreview;
 if(record)globalThis.AD4Printer?.printStored(record.file,record.selection,record.slicedNozzle);
},true);
storedPrint.title="Review status and start the listed printer file; a retained upload copy does not verify its GX contents";
const upload=actionButton("ad4-v3-send","Send only",()=>{if(!staticPreview)globalThis.AD4Printer?.upload(false)});
upload.setAttribute("aria-label","Send to printer without printing");
const print=actionButton("ad4-v3-print","Send + print",()=>{if(!staticPreview)globalThis.AD4Printer?.upload(true)},true);
print.setAttribute("aria-label","Send to printer and start printing");
const runSlice=actionButton("ad4-v3-run-slice","Slice model",()=>{if(!staticPreview)$("ad4-dock-slice")?.click();else notify("Slicing requires the private CuraEngine server")},true);
function renderTools(){
 let tools=[];
 // Saved jobs are listed only in App, not duplicated in the Slice menu.
 if(current==="preview"){
  tools=[openModel,removeModel,staticPreview?demoModel:runSlice];
 }else if(current==="sliced"){
  if(globalThis.AD4StoredPreview)tools=[previewLayers,storedDetails,storedPrint];
  else if(savedPreviewOpen)tools=[previewLayers,openLibrary];
  else tools=[previewLayers,sliceDetails,exportSplit,upload,print];
 }
 if(tools.length!==action.childElementCount||tools.some((tool,index)=>tool!==action.children[index])){
  setExportOptions(false);action.replaceChildren(...tools);
 }
 // Profile save/update actions live inside "Profiles & filters". Do not duplicate
 // them as a large green action that only toggles the panel (and can close it).

 globalThis.AD4Icons?.hydrate(action);
 for(const b of bottom.querySelectorAll("button")){
  b.setAttribute("aria-pressed",String(
   current==="transform"?b.id==="ad4-v3-nav-move":
   current==="sliced"||current==="slice-info"?b.id==="ad4-v3-nav-slice":
   current==="preview"?b.id==="ad4-v3-nav-file":false
  ));
 }
 syncModelsDock();
 runSlice.hidden=staticPreview||!hasModel()||sliceReady();
 runSlice.disabled=staticPreview||currentPlateStatus()?.valid!==true;
 const infoGenerate=$("ad4-v3-slice-info-generate");
 if(infoGenerate){
  infoGenerate.hidden=!hasModel();infoGenerate.disabled=runSlice.disabled;
  $("ad4-v3-recovered-panel").querySelector("p").textContent=hasModel()
   ?"No layers yet. Select Slice model to generate a toolpath with CuraEngine."
   :"No model is loaded. Browse saved jobs in App, or open a model to slice.";
 }
  removeModel.hidden=!hasModel();
 previewLayers.hidden=!sliceReady()&&!savedPreviewOpen;
 updateSliceActions(hasModel()&&sliceReady());
}
function checkStatus(){}
$("ad4-v3-file-label")?.addEventListener("click",()=>$("ad4-dock-model")?.click());
$("stl-file")?.addEventListener("change",()=>{activate("preview");setTimeout(refreshState,500)});


const PLA_DIAMETER_MM=1.75,PLA_DENSITY_G_CM3=1.24;
function gramsFromFilamentMm(mm,density=PLA_DENSITY_G_CM3){
 return mm*Math.PI*Math.pow(PLA_DIAMETER_MM/2,2)*density/1000;
}
function formatWeightGrams(grams){
 return Number.isFinite(grams)&&grams>=0?(grams>=10?String(Math.round(grams)):String(Number(grams.toFixed(1))))+" g":"— g";
}
function formatPrintClock(seconds){
 if(!Number.isFinite(seconds)||seconds<0)return "—";
 // Round upwards once; omit all zero units.
 const totalMinutes=Math.ceil(seconds/60);
 const days=Math.floor(totalMinutes/1440);
 const hours=Math.floor((totalMinutes%1440)/60);
 const minutes=totalMinutes%60;
 // Examples: 1h45m, 2d 44m, 2d 3h5m, 44m, 2d, 0m.
 const clock=(hours?hours+"h":"")+(minutes?minutes+"m":"");
 return (days?days+"d"+(clock?" ":""):"")+(clock||(!days?"0m":""));
}
function parsePrintTime(raw){
 const value=String(raw||"").trim().toLowerCase().replace(/,/g,".");
 if(!value||/not reported|unknown|demo|unavailable/.test(value))return NaN;
 const dayClock=value.match(/^(\d+)\s+(\d{1,2}):(\d{2})$/);
 if(dayClock)return (+dayClock[1]*86400)+(+dayClock[2]*3600)+(+dayClock[3]*60);
 const clock=value.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
 if(clock)return +clock[1]*3600+(+clock[2])*60+(+clock[3]||0);
 let seconds=0,found=false;
 for(const m of value.matchAll(/(\d+(?:\.\d+)?)\s*(days?|d|hours?|hrs?|hr|h|minutes?|mins?|min|m|seconds?|secs?|sec|s)(?=\s*(?:\d|$))/g)){
  const n=Number(m[1]),unit=m[2];
  seconds+=n*(/^d/.test(unit)?86400:/^h/.test(unit)?3600:/^m/.test(unit)?60:1);
  found=true;
 }
 return found?seconds:NaN;
}
function parseFilamentGrams(raw){
 const m=String(raw||"").trim().toLowerCase().replace(/,/g,".").match(/^(\d+(?:\.\d+)?)\s*(mm|m|g|grams?)$/);
 if(!m)return NaN;
 const n=Number(m[1]);
 return m[2]==="mm"?gramsFromFilamentMm(n):m[2]==="m"?gramsFromFilamentMm(n*1000):n;
}
let demoStatsSource=null,demoStats={clock:"—",weight:"— g"};
function getDemoStats(){
 const gcode=globalThis.app?.gui?.slicer?.exported_gcode;
 if(typeof gcode!=="string"||!gcode)return {clock:"—",weight:"— g"};
 if(gcode===demoStatsSource)return demoStats;
 demoStatsSource=gcode;
 // Pages showcases a non-printable fixture. Its figures are approximate,
 // derived from feedrates and extruded E in the demonstration toolpath.
 const times=estimateTypeTimes(gcode);
 const seconds=[...times.values()].reduce((sum,n)=>sum+n,0);
 let maxExtrusion=0;
 for(const match of gcode.matchAll(/(?:^|\n)G1[^\n]*\sE(\d+(?:\.\d+)?)/g)){
  maxExtrusion=Math.max(maxExtrusion,Number(match[1]));
 }
 demoStats={clock:formatPrintClock(seconds),weight:formatWeightGrams(gramsFromFilamentMm(maxExtrusion))};
 return demoStats;
}
function updatePrintStats(){
 const time=$("ad4-v3-time"),weight=$("ad4-v3-material");
 if(!time||!weight)return;
 if(staticPreview){
  const stats=getDemoStats();
  time.textContent=stats.clock;
  weight.textContent=stats.weight;
  time.parentElement.title="Illustrative time from demo G-code feedrates; not a CuraEngine estimate";
  weight.parentElement.title="Illustrative PLA mass from demo G-code extrusion; not a CuraEngine estimate";
 }else{
  time.textContent=formatPrintClock(parsePrintTime($("gcode-time-estimate")?.textContent));
  weight.textContent=formatWeightGrams(parseFilamentGrams($("material-estimate")?.textContent));
  time.parentElement.title="CuraEngine estimated print time (compact days, hours and minutes)";
  weight.parentElement.title="Approximate PLA mass (1.75 mm filament, 1.24 g/cm³)";
 }
 time.parentElement.setAttribute("aria-label","Print time "+time.textContent);
 weight.parentElement.setAttribute("aria-label","Filament "+weight.textContent);
}
let tick=0;
setInterval(()=>{
 refreshState();checkStatus();
  if(current==="preview"){removeModel.hidden=!hasModel()}
 if(++tick%3===0){
  if(current==="sliced")updatePrintStats();
  if(current==="transform"){
   const focused=globalThis.app?.gui?.model_viewer?.focused;
   $("ad4-v3-transform-help").textContent=focused?"Drag the axes or adjust values":"Tap the model on the bed to select it";
  }
 }
},1000);
addEventListener("keydown",e=>{
 if(e.key!=="Escape")return;
 if(modelsMenuOpen){closeModelsMenu();return}
 if(current!=="preview" && !manager?.open)activate("preview");
});
activate("preview");
if(root.dataset.ad4EditorState==="ready")loadRecoveredSlice();
else{
 const editorControls=[openModel,demoModel,$("ad4-v3-nav-slice"),...top.querySelectorAll('[data-route="print"],[data-route="filament"]')];
 for(const button of editorControls)button.disabled=true;
 document.addEventListener("ad4:editor-ready",()=>{
  for(const button of editorControls)button.disabled=false;
  loadRecoveredSlice();
 },{once:true});
}
queueMicrotask(()=>globalThis.AD4Icons?.hydrate());
root.setAttribute("data-ad4-shell-ready","");
})();
