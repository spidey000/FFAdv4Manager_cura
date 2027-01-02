/* Native MosaicSlicer printer dashboard. No browser slicing or direct LAN access. */
const root="./api/printer";
const el=id=>document.getElementById(id);
const dialog=el("ad4-manager"), status=el("ad4-manager-status");
if(globalThis.__AD4_UI_DEMO__===true){
 const label=dialog.querySelector(".ad4-head small");
 if(label)label.textContent="Simulated printer · no hardware or backend";
}
let files=[], page=0, poll=null, isLive=false, gallery=[], playing=null, busy=false;
let lastSessionKey=null;
let lastPrinterReceivedAt=0;
let lastPrinterState=null, hardwareConnected=false, printerReady=false, activeJob=false, recordingState=null, refreshPromise=null;
const encode=encodeURIComponent;
const scheduleLocked=()=>Boolean(globalThis.AD4Schedule?.isLocked?.());
function scheduleLock(button,baseDisabled=false,baseTitle=""){
 if(!button)return;
 if(globalThis.AD4Schedule)globalThis.AD4Schedule.lock(button,baseDisabled,baseTitle);
 else button.disabled=Boolean(baseDisabled);
}
function scheduleBlockedMessage(){
 return "A scheduled print is pending. Cancel it in Printer before sending or printing another job.";
}
async function freshStatusForSchedule(){
 let status=await api("/status",{force:true});
 for(let attempt=0;attempt<12&&status?.refreshing;attempt++){
  await new Promise(resolve=>setTimeout(resolve,300));
  status=await api("/status");
 }
 return status;
}
const gxTags=()=>el("ad4-job-files")?.dataset.tags||"time,filament,model";
const nozzleFromGcode=gcode=>gcode.slice(0,65536).match(/^;\s*nozzle_diameter\s*=\s*(\d+(?:\.\d+)?)\s*$/im)?.[1]??null;
function slicedFile(){
 const gcode=globalThis.app?.gui?.slicer?.exported_gcode;
 if(!gcode)throw Error("Slice a model on the server first");
 if(el("slice-export-container")?.dataset.active!=="true")
  throw Error("G-code is stale: re-slice with current settings first");
 const model=globalThis.app?.gui?.file?.stl_file_name||"model.stl";
 const stem=model.split(/[\\/]/).pop().replace(/\.[^.]+$/,"")
  .normalize("NFKD").replace(/\p{M}/gu,"").replace(/[^A-Za-z0-9_. -]/g,"_")
  .replace(/^[^A-Za-z0-9]+/,"").slice(0,85);
 return {gcode,name:(stem||"model")+".gcode"};
}
async function downloadSliceGx(){
 const {gcode,name}=slicedFile();
 return downloadGx(new Blob([gcode]),name);
}
async function downloadGx(source,name=source.name){
 const query=new URLSearchParams({name,gx_tags:gxTags()});
 const file=await globalThis.AD4Requests.request(root+"/tools/convert?"+query,{
  method:"POST",attachment:true,redirect:"manual",signal:AbortSignal.timeout(120000),
  headers:{"Content-Type":"application/octet-stream","X-Requested-With":"XMLHttpRequest"},
  body:source
 });
 const url=URL.createObjectURL(file),link=document.createElement("a");
 link.href=url;link.download=file.name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function previewGxName(hasSlice,signal){
 const body={tags:gxTags()};
 if(hasSlice){
  const {name,gcode}=slicedFile();
  Object.assign(body,{name,header:gcode.slice(0,8192)});
 }
 return api("/tools/gx-name",{
  method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal
 });
}
function say(msg,isError=false){
 status.textContent=msg;status.hidden=!msg;status.dataset.error=String(isError);
 if(isError)emit("ad4:printer-feedback",{phase:"error",message:String(msg)});
 // Upload/print actions originate in the layer viewport as well as the
 // manager. Surface their failure where the user initiated the action.
 if(document.body?.dataset?.ad4Screen==="sliced"){
  document.dispatchEvent(new CustomEvent(isError?"ad4:viewer-error":"ad4:viewer-recovered",{
   detail:{code:"PRINT_TRANSFER_FAILED",message:String(msg)}
  }));
 }
}
function fmt(v,suffix=""){return v==null||v===""?"—":String(v)+suffix}
function bytes(n){return Number.isFinite(n)?(n/1024/1024).toFixed(1)+" MB":"—"}
function duration(seconds){if(!Number.isFinite(seconds))return "—";const v=Math.round(seconds);return Math.floor(v/3600)+"h "+Math.floor(v%3600/60)+"m"}
function date(iso){if(!iso)return "—";const value=new Date(iso);return Number.isNaN(value.getTime())?"—":value.toLocaleString()}
const emit=(name,detail)=>{if(typeof CustomEvent==="function")document.dispatchEvent?.(new CustomEvent(name,{detail}))};
function publishSession(session){
 const key=JSON.stringify([session.host||null,session.profile||null]);
 if(lastSessionKey!==null&&key!==lastSessionKey){
  globalThis.AD4Requests?.invalidate();files=[];gallery=[];
  emit("ad4:printer-selection",session);
 }
 lastSessionKey=key;emit("ad4:printer-session",session);
}
function publishResponse(path,result,options){
 const method=(options.method||"GET").toUpperCase();
 if(method==="GET"){
  if(path==="/status"||path==="/current-job"){
   const state=path==="/status"?result:result?.status;
   if(state){
    if(state.selection)publishSession(state.selection);
    if(state!==lastPrinterState)emit("ad4:printer-state",state);
   }
  }
  if(path==="/session")publishSession(result);
 }else if(/^\/(?:jobs|upload|selection|timelapse|timelapses\/delete|tools\/config)(?:[?\/]|$)/.test(path)){
  if(path==="/selection")publishSession(result);
  recordingState=null;
  emit("ad4:printer-mutated",{path});
 }
 return result;
}
function expirePrinterState(message){
 const state={machine_status:null,status_available:false,ready_to_print:false,
  connection_status:"unavailable",stale:true,status_errors:{query:message}};
 applyPrinterState(state);lastPrinterReceivedAt=0;emit("ad4:printer-state",state);
}
async function api(path, options={}){
 if(globalThis.__AD4_STATIC_PREVIEW__===true)throw Error("Printer service requires the authenticated server");
 try{
  if(globalThis.AD4Requests)return publishResponse(path,await globalThis.AD4Requests.request(root+path,options),options);
  const response=await fetch(root+path,{cache:"no-store",...options});
  const contentType=response.headers.get("Content-Type")||"";
  const payload=contentType.includes("json")?await response.json():await response.blob();
  if(!response.ok)throw Error(payload?.error||"Printer service returned HTTP "+response.status);
  return publishResponse(path,payload,options);
 }catch(error){
  if((options.method||"GET").toUpperCase()==="GET"&&["/status","/current-job"].includes(path)&&error.name!=="AbortError")expirePrinterState(error.message);
  throw error;
 }
}
async function post(path,data){return api(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)})}
async function task(label,fn){
 if(busy)return;
 busy=true;setHardwareAvailability(hardwareConnected);say(label+"…");
 emit("ad4:printer-feedback",{phase:"pending",message:label+"…"});
 try{
  const result=await fn();
  const printRequested=label==="Sending and printing"||label==="Starting stored print";
  const message=result?.timelapse_error?
   "Request accepted · recording failed: "+result.timelapse_error:
   printRequested?"Print requested · awaiting printer status":label+" completed";
  say(message,!!result?.timelapse_error);
  if(!result?.timelapse_error)emit("ad4:printer-feedback",{phase:"success",message});
  if(!document.hidden)await refresh().catch(()=>{});
  return result;
 }catch(e){say(e.message,true)}
 finally{busy=false;setHardwareAvailability(hardwareConnected);renderFiles()}
}
const isPrinting=s=>/^(BUILDING|BUILDING_FROM_SD|PRINTING|PAUSED|PAUSED_FROM_SD)$/i.test(s||"");
const printerIsAvailable=s=>Boolean(s?.status_available!==false&&s?.machine_status&&!/OFFLINE|DISCONNECT|UNAVAILABLE|ERROR|UNKNOWN|NOT CONNECTED/i.test(String(s.machine_status)));
const printerCanStart=s=>printerIsAvailable(s)&&s?.ready_to_print!==false&&/^(READY|IDLE)$/i.test(String(s.machine_status));
const printerStateLabel=s=>s?.connection_status==="partial"?"Partial response · status unavailable":
 s?.status_available===false||!s?.machine_status?"Printer status unavailable":String(s.machine_status);
function setHardwareAvailability(available){
 hardwareConnected=available;
 for(const id of ["ad4-fan_on","ad4-fan_off","ad4-chamber_fan_on","ad4-chamber_fan_off","ad4-light_on","ad4-light_off","ad4-snapshot","ad4-live-toggle"]){
  const button=el(id);if(button)button.disabled=!available;
 }
 for(const id of ["ad4-upload","ad4-send-print"]){
  const base=!available||!printerReady||activeJob||busy;
  const reason=busy?"Another printer action is running":!available?"Printer disconnected":
   !printerReady?"Printer not ready":activeJob?"A print is already running":"";
  scheduleLock(el(id),base,reason);
 }
 el("ad4-timelapse-start").disabled=!available||!recordingState||recordingState.running||recordingState.encoding;
 el("ad4-timelapse-stop").disabled=!recordingState?.running||recordingState?.encoding;
 if(!available){
  for(const id of ["ad4-machine","ad4-nozzle","ad4-bed","ad4-progress","ad4-layer","ad4-file"]){
   const field=el(id);if(field)field.textContent=id==="ad4-machine"?printerStateLabel(lastPrinterState):"—";
  }
  for(const id of ["ad4-pause","ad4-resume","ad4-cancel"]){const button=el(id);if(button)button.disabled=true}
  closeVideo();
 }
}
function updateState(s){
 el("ad4-machine").textContent=fmt(s.machine_status);
 el("ad4-nozzle").textContent=fmt(s.nozzle_current,"°C")+" / "+fmt(s.nozzle_target,"°C");
 el("ad4-bed").textContent=fmt(s.bed_current,"°C")+" / "+fmt(s.bed_target,"°C");
 el("ad4-progress").textContent=fmt(s.progress_percent,"%");
 el("ad4-layer").textContent=fmt(s.layer_current)+(s.layer_total!=null?" / "+s.layer_total:" (not reported)");
 const estimate=globalThis.AD4LayerEstimate;
 if(s.layer_current==null&&estimate&&isPrinting(s.machine_status)&&estimate.file===s.current_file&&Date.now()-estimate.stamp<10000)
  el("ad4-layer").textContent=estimate.layer+" / "+estimate.total+" (estimated)";
 el("ad4-file").textContent=fmt(s.current_file);
 const state=String(s.machine_status||"");
 el("ad4-pause").disabled=!isPrinting(state)||/PAUSED/i.test(state);
 el("ad4-resume").disabled=!/PAUSED/i.test(state);
 el("ad4-cancel").disabled=!isPrinting(state);
}
function sortedFiles(){
 const sort=el("ad4-file-sort").value;
 const search=(document.getElementById("ad4-file-search")?.value||"").trim().toLocaleLowerCase();
 return files.filter(file=>!search||String(file.name).toLocaleLowerCase().includes(search)).sort((a,b)=>{
  if(sort==="duration")return (a.estimated_seconds??Infinity)-(b.estimated_seconds??Infinity)||a.name.localeCompare(b.name);
  if(sort==="date"){
   const time=value=>{const parsed=Date.parse(value||"");return Number.isFinite(parsed)?parsed:-Infinity};
   return time(b.uploaded_at)-time(a.uploaded_at)||a.name.localeCompare(b.name);
  }
  return a.name.localeCompare(b.name);
 });
}
function renderFiles(){
 const list=sortedFiles(),size=Number(el("ad4-page-size").value)||10;
 const pages=Math.max(1,Math.ceil(list.length/size));page=Math.max(0,Math.min(page,pages-1));
 const holder=el("ad4-file-list");holder.replaceChildren();
 for(const file of list.slice(page*size,(page+1)*size)){
  const line=document.createElement("div");line.className="ad4-file-row";
  line.dataset.remotePath=file.path;line.setAttribute("role","group");
  const meta=document.createElement("div");meta.className="ad4-file-meta";
  const title=document.createElement("strong");title.textContent=file.name;title.title=file.name;
  const small=document.createElement("small");
  small.textContent=[file.estimated_seconds!=null?"≈"+duration(file.estimated_seconds):"",file.hotend!=null?file.hotend+"°C / "+fmt(file.bed,"°C"):"",date(file.uploaded_at)].filter(x=>x&&x!=="—").join(" · ")||"Stored on printer";
  meta.append(title,small);
  const view=document.createElement("button");view.type="button";view.textContent="View";
  const viewDisabled=!file.viewable||!hardwareConnected||busy;
  const viewReason=!file.viewable?file.view_reason||"File cannot be viewed":
   !hardwareConnected?"Printer disconnected":busy?"Another printer action is running":
   "Download this GX from the printer and open its layers for review";
  view.disabled=viewDisabled;view.title=viewReason;
  view.setAttribute("aria-label","View "+file.name+" — "+viewReason);
  view.addEventListener("click",()=>openStoredFile(file));
  const start=document.createElement("button");start.textContent="Print";
  const reason=busy?"Another printer action is running":!hardwareConnected?"Printer disconnected":activeJob?"A print is already running":"Review and start this stored file";
  start.title=reason;start.setAttribute("aria-label","Print "+file.name+" — "+reason);
  scheduleLock(start,busy||!hardwareConnected||!printerReady||activeJob,reason);
  start.addEventListener("click",()=>printStored(file));
  const remove=document.createElement("button");remove.type="button";remove.className="ad4-file-delete ad4-destructive";remove.textContent="×";
  const deleteDisabled=busy||!hardwareConnected||!printerReady||activeJob;
  const deleteReason=busy?"Another printer action is running":!hardwareConnected?"Printer disconnected":
   activeJob?"A print is already running":!printerReady?"Printer must be READY or IDLE":"Delete this file from printer memory";
  remove.disabled=deleteDisabled;remove.title=deleteReason;
  remove.setAttribute("aria-label","Delete "+file.name+" from printer memory");
  remove.addEventListener("click",()=>deleteStored(file));
  line.append(meta,view,start,remove);holder.append(line);
 }
 if(!list.length){const p=document.createElement("p");p.className="ad4-help";
  p.textContent=!hardwareConnected?"Files unavailable · Printer disconnected":files.length?"No files match your search":"No files stored on the printer";
  holder.append(p)}
 el("ad4-files-page").textContent="Page "+(page+1)+" / "+pages;
 el("ad4-files-prev").disabled=page===0;
 el("ad4-files-next").disabled=page>=pages-1;
}
async function openStoredFile(file){
 if(busy)return;
 busy=true;setHardwareAvailability(hardwareConnected);say("Downloading GX from printer…");
 try{
  const selection=JSON.stringify(await api("/session"));
  const result=await post("/files/open",{file:file.path});
  if(selection!==JSON.stringify(await api("/session")))throw Error("Printer selection changed while opening the file");
  Object.assign(file,{source_downloaded:true,viewable:true});
  document.dispatchEvent(new CustomEvent("ad4:stored-file-preview",{detail:{file,text:result.text,selection,downloaded:true}}));
  say("Downloaded "+file.name+" · opening layers");
 }catch(error){say("Cannot view stored file: "+error.message,true)}
 finally{busy=false;setHardwareAvailability(hardwareConnected);renderFiles();if(!document.hidden)await refresh().catch(()=>{})}
}
async function deleteStored(file){
 if(busy)return;
 if(!file?.path||!files.some(item=>item.path===file.path))return say("Refresh the printer file list before deleting",true);
 if(!confirm("Permanently delete "+file.name+" from the printer's memory? This cannot be undone."))return;
 await task("Deleting file",async()=>{
  const result=await post("/files/delete",{file:file.path,confirm:true});
  files=files.filter(item=>item.path!==file.path);
  await loadFiles(true);
  return result;
 });
}
async function printStored(file,expectedSession=null,slicedNozzle=null){
 try{
  if(scheduleLocked())return say(scheduleBlockedMessage(),true);
  if(!file?.path||!files.some(item=>item.path===file.path))return say("Refresh the printer file list before printing",true);
  if(expectedSession&&JSON.stringify(await api("/session"))!==expectedSession)
   return say("Printer selection changed; reopen the stored file",true);
  const selection=await confirmPrint({filename:file.name,time:file.estimated_seconds!=null?"≈"+duration(file.estimated_seconds):null,
   nozzle:file.hotend,bed:file.bed,remoteFile:file.path,start:true,
   slicedNozzle:slicedNozzle??file.nozzle_diameter,material:null,
   remoteWarning:true});
  if(selection&&expectedSession&&JSON.stringify(await api("/session"))!==expectedSession)
   return say("Printer selection changed during confirmation; nothing was sent",true);
  if(selection)await task("Starting stored print",()=>post("/actions",{
   action:"print",file:file.path,timelapse:selection.timelapse,timelapse_mode:selection.mode,
   timelapse_interval:selection.interval,timelapse_fps:selection.fps
  }));
 }catch(error){say(error.message,true)}
}
function renderGallery(){
 const holder=el("ad4-gallery");holder.replaceChildren();
 for(const item of gallery){
  const line=document.createElement("div");line.className="ad4-file-row ad4-timelapse-row";
  const art=document.createElement("span");art.className="ad4-timelapse-placeholder";
  art.innerHTML='<span data-ad4-icon="play" aria-hidden="true"></span>';
  art.title="No recording thumbnail available";
  // Saved recording frames are real JPEGs served through the protected bridge.
  // Failed/missing frames keep the neutral placeholder, never a fabricated shot.
   if(Number(item.frames)>0){
    const frame=document.createElement("img");frame.loading="lazy";
    frame.alt="First frame of recording "+date(item.created_at);
    frame.src=globalThis.__AD4_UI_DEMO__===true?globalThis.AD4DemoBackend.cameraImage:
     root+"/timelapses/frame?id="+encode(item.id)+"&index=0";
   frame.addEventListener("error",()=>frame.remove());
   art.append(frame);
  }
  const meta=document.createElement("div");meta.className="ad4-file-meta";
  const title=document.createElement("strong");title.textContent=date(item.created_at);
  const small=document.createElement("small");
  small.textContent=[item.mode==="layer"?"Z-layer · experimental":"Time interval",
   item.frames+" frames",bytes(item.size_bytes),
   item.video_ready?"MP4":item.encoding?"Encoding":item.error||"Not ready"].join(" · ");
  meta.append(title,small);
  const menu=document.createElement("details");menu.className="ad4-timelapse-menu";
  const summary=document.createElement("summary");summary.textContent="···";
  summary.title="Timelapse actions";summary.setAttribute("aria-label","Actions for recording "+date(item.created_at));
  const actions=document.createElement("div");actions.className="ad4-timelapse-actions";
  if(item.video_ready){
   const play=document.createElement("button");play.textContent=playing===item.id?"Close":"Play";
   play.addEventListener("click",()=>{
    const video=el("ad4-timelapse-preview");menu.open=false;
    if(playing===item.id){video.pause();video.removeAttribute("src");video.load();video.hidden=true;playing=null}
    else{video.pause();video.src=root+"/timelapses/video?id="+encode(item.id);video.hidden=false;video.load();playing=item.id}
    renderGallery();
   });
   const a=document.createElement("a");a.textContent="Download MP4";a.download="timelapse-"+item.id+".mp4";
   a.href=root+"/timelapses/download?id="+encode(item.id);a.className="ad4-download";
   actions.append(play,a);
  }
  const remove=document.createElement("button");remove.textContent="Delete";remove.className="ad4-destructive";
  remove.disabled=item.running||item.encoding;
  remove.title=remove.disabled?"Cannot delete an active or encoding recording":"Delete recording permanently";
  remove.addEventListener("click",async()=>{
   if(!confirm("Permanently delete timelapse from "+date(item.created_at)+"?"))return;
   menu.open=false;
   await task("Deleting timelapse",()=>post("/timelapses/delete",{id:item.id}));
   if(playing===item.id){el("ad4-timelapse-preview").hidden=true;el("ad4-timelapse-preview").removeAttribute("src");playing=null}
   await loadGallery();
  });
  actions.append(remove);menu.append(summary,actions);
  line.append(art,meta,menu);holder.append(line);
 }
 if(!gallery.length)holder.textContent=hardwareConnected?"No timelapses recorded":"Gallery unavailable · Printer status unavailable";
 globalThis.AD4Icons?.hydrate?.(holder);
}
const currentView=()=>el("ad4-v3-printer-page")?.dataset.printerView||"all";
async function loadGallery(force=false){gallery=await api("/timelapses",{force});renderGallery();emit("ad4:printer-gallery",gallery)}
async function loadFiles(force=false){
 const result=await api("/files?details=1",{force});files=Array.isArray(result)?result:[];
 renderFiles();emit("ad4:printer-files",files);
}
async function loadVisibleData(force=false){
 if(globalThis.__AD4_STATIC_PREVIEW__===true)return;
 const view=currentView(),work=[];
 if(view==="files"||view==="all")work.push(loadFiles(force));
 if(view==="media"||view==="all")work.push(loadGallery(force));
 if(view==="diagnostics"||view==="all")work.push(loadProfiles(force));
 await Promise.allSettled(work);
}
function applyPrinterState(state){
 if(state!==lastPrinterState)lastPrinterReceivedAt=Date.now();
 lastPrinterState=state;
 const available=printerIsAvailable(state);
 activeJob=available&&isPrinting(state.machine_status);printerReady=printerCanStart(state);
 if(available)updateState(state);
 setHardwareAvailability(available);
 if(!available)el("ad4-machine").textContent=printerStateLabel(state);
 renderFiles();
}
document.addEventListener("ad4:printer-state",event=>applyPrinterState(event.detail));
async function refresh(force=false){
 if(refreshPromise)return refreshPromise;
 refreshPromise=refreshNow(force);
 try{return await refreshPromise}finally{refreshPromise=null}
}
async function refreshNow(force=false){
 // Live tracking already includes status; no second hardware status reader.
 const tracking=dialog.dataset.liveViewing==="true";
 if(tracking&&lastPrinterState&&Date.now()-lastPrinterReceivedAt>=10000)expirePrinterState("Live status sample expired");
 const live=tracking&&lastPrinterState&&Date.now()-lastPrinterReceivedAt<10000;
 const needRecording=!recordingState||recordingState.running||recordingState.encoding||currentView()==="media";
 const responses=await Promise.allSettled([
  live&&!force?Promise.resolve(lastPrinterState):api("/status",{force}),
  needRecording?api("/timelapse"):Promise.resolve(recordingState)]);
 const [state,recording]=responses;
 if(state.status==="fulfilled"){if(lastPrinterState!==state.value||hardwareConnected!==printerIsAvailable(state.value))applyPrinterState(state.value);if(state.value.refreshing&&dialog.open)schedulePoll(1500)}
 else{hardwareConnected=false;printerReady=false;setHardwareAvailability(false)}
 if(recording.status==="fulfilled"){
  const r=recording.value,wasActive=recordingState?.running||recordingState?.encoding;
  recordingState=r;
  el("ad4-timelapse-status").textContent=r.encoding?"Encoding MP4…":r.running?
   "● Recording "+r.frames+" frames · "+(r.mode==="layer"?"Z layers (experimental)":"10-second interval"):
   r.error?"Recording error: "+r.error:"No active recording";
  emit("ad4:printer-recording",r);
  if(wasActive&&!r.running&&!r.encoding&&(currentView()==="media"||currentView()==="all"))loadGallery(true).catch(()=>{});
 }else recordingState=null;
 setHardwareAvailability(hardwareConnected);
 if(responses.every(x=>x.status==="rejected"))throw state.reason;
}
function schedulePoll(delay=10000){
 clearTimeout(poll);
 if(!dialog.open||document.hidden)return;
 poll=setTimeout(async()=>{
  if(!dialog.open||document.hidden)return;
  if(!busy&&!globalThis.AD4PreflightOpen)await refresh().catch(e=>say(e.message,true));
  schedulePoll(lastPrinterState?.refreshing?1500:hardwareConnected?10000:30000);
 },delay);
}
function closeVideo(){
 isLive=false;el("ad4-live-toggle").textContent="Start live video";
 el("ad4-live-toggle").setAttribute("aria-pressed","false");
 const img=el("ad4-camera");img.removeAttribute("src");img.hidden=true;
 if(img.dataset.blob){URL.revokeObjectURL(img.dataset.blob);delete img.dataset.blob}
}
function openManagerPanel(){
 if(!dialog.open)dialog.show();setHardwareAvailability(false);
 if(globalThis.__AD4_STATIC_PREVIEW__===true){
  // Pages has no server. Keep every control visible but prevent mutations
  // and network attempts from the sample interface.
  // Filtering and sorting cached files are local-only; keep them editable in Pages.
  const previewOnly=new Set(["ad4-file-search","ad4-file-sort","ad4-page-size",
   "ad4-live-toolpath-expand","ad4-live-camera-expand"]);
  for(const control of dialog.querySelectorAll("button,input,select"))
   if(!previewOnly.has(control.id)&&!control.classList.contains("ad4-diagnostic-explain"))control.disabled=true;
  say("Public preview · Open the authenticated server to use printer controls");
  return;
 }
 say("");
 refresh().then(()=>schedulePoll(lastPrinterState?.refreshing?1500:10000)).catch(e=>{say(e.message,true);schedulePoll(30000)});
 loadVisibleData();api("/session").catch(()=>{});
}
el("ad4-open-manager").addEventListener("click",openManagerPanel);
document.addEventListener("ad4:printer-enter",openManagerPanel);
const close=()=>{clearTimeout(poll);closeVideo();el("ad4-timelapse-preview").pause();dialog.close()};
el("ad4-close-manager").addEventListener("click",close);
dialog.addEventListener("close",()=>{clearTimeout(poll);closeVideo();el("ad4-timelapse-preview").pause()});
el("ad4-refresh").addEventListener("click",()=>Promise.all([refresh(true),loadVisibleData(true)]).then(()=>say("Updated")).catch(e=>say(e.message,true)));
el("ad4-refresh-files").addEventListener("click",()=>loadFiles(true).catch(e=>say(e.message,true)));
for(const id of ["ad4-file-sort","ad4-page-size"])el(id).addEventListener("change",()=>{page=0;renderFiles()});
el("ad4-files-prev").addEventListener("click",()=>{page--;renderFiles()});
el("ad4-files-next").addEventListener("click",()=>{page++;renderFiles()});
for(const action of ["pause","resume","cancel","fan_on","fan_off","chamber_fan_on","chamber_fan_off","light_on","light_off"]){
 el("ad4-"+action).addEventListener("click",()=>{
  if(action==="pause"&&!confirm("Pause the current print?"))return;
  if(action==="cancel"&&!confirm("Cancel the current physical print?"))return;
  task("Printer "+action,()=>post("/actions",{action}));
 });
}
el("ad4-snapshot").addEventListener("click",async event=>{
 if(event.currentTarget.closest("#ad4-live-job"))return;
 closeVideo();
 try{const blob=await api("/camera"),url=URL.createObjectURL(blob),img=el("ad4-camera");
  img.src=url;img.dataset.blob=url;img.hidden=false;say("Camera snapshot updated")}
 catch(e){say(e.message,true)}
});
el("ad4-live-toggle").addEventListener("click",()=>{
 if(isLive){closeVideo();return}
 const img=el("ad4-camera");if(img.dataset.blob){URL.revokeObjectURL(img.dataset.blob);delete img.dataset.blob}
 img.src=globalThis.__AD4_UI_DEMO__===true?globalThis.AD4DemoBackend.cameraImage:root+"/camera/live";img.hidden=false;isLive=true;
 el("ad4-live-toggle").textContent="Stop live video";el("ad4-live-toggle").setAttribute("aria-pressed","true");
 say(globalThis.__AD4_UI_DEMO__===true?"Simulated camera preview":"Live camera streaming via protected server");
});
el("ad4-camera").addEventListener("error",()=>{if(isLive){closeVideo();say("Live camera unavailable",true)}});
el("ad4-gallery-refresh").addEventListener("click",()=>loadGallery(true).catch(e=>say(e.message,true)));
el("ad4-timelapse-start").addEventListener("click",()=>task("Starting timelapse",()=>post("/timelapse",{action:"start",mode:el("ad4-capture-mode").value})));
el("ad4-timelapse-stop").addEventListener("click",()=>task("Finalizing MP4",async()=>{const result=await post("/timelapse",{action:"stop"});await loadGallery();return result}));
// Preview only. Exact frame counts depend on actual print duration, camera availability,
// firmware Z reports and possible missed/duplicate layer transitions.
const capturePrefs={fps:10,interval:10};
function estimateSeconds(raw){
 const text=String(raw??"").trim().toLowerCase().replace(/,/g,".");
 if(!text||/unknown|not reported|unavailable|—/.test(text))return NaN;
 const dayClock=text.match(/^(\d+)\s+(\d{1,2}):(\d{2})$/);
 if(dayClock)return +dayClock[1]*86400 + +dayClock[2]*3600 + +dayClock[3]*60;
 const clock=text.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
 if(clock)return +clock[1]*3600 + +clock[2]*60 + (+clock[3]||0);
 let total=0,found=false;
 for(const match of text.matchAll(/(\d+(?:\.\d+)?)\s*(days?|d\b|hours?|hrs?|hr\b|h\b|minutes?|mins?|min\b|m\b|seconds?|secs?|sec\b|s\b)/g)){
  total+=+match[1]*(/^d/.test(match[2])?86400:/^h/.test(match[2])?3600:/^m/.test(match[2])?60:1);
  found=true;
 }
 return found?total:NaN;
}
function countSlicedLayers(gcode){
 if(typeof gcode!=="string"||!gcode)return null;
 const found=new Set();
 for(const match of gcode.matchAll(/(?:^|\n);\s*LAYER\s*:\s*(\d+)\s*(?:\r?\n|$)/g))found.add(+match[1]);
 if(found.size)return found.size;
 const declared=gcode.match(/(?:^|\n);\s*LAYER_COUNT\s*:\s*(\d+)/);
 if(declared&&Number(declared[1])>0)return Number(declared[1]);
 const parsed=Number(globalThis.AD4GCodePreview?.count);
 return Number.isSafeInteger(parsed)&&parsed>0?parsed:null;
}
function videoLength(seconds){
 if(!Number.isFinite(seconds)||seconds<0)return "Unknown";
 const total=Math.round(seconds),mins=Math.floor(total/60),secs=total%60;
 return (mins>=60?Math.floor(mins/60)+"h "+String(mins%60).padStart(2,"0")+"m ":"")+ (mins<60?mins+"m ":"")+String(secs).padStart(2,"0")+"s";
}
async function confirmPrint({
 filename,material="Artillery PLA Basic",nozzle=null,bed=null,time=null,
 filament=null,layers=null,layerHeight=null,speed=null,support=null,adhesion=null,slicedNozzle=null,
 bytes=null,remoteFile=null,remoteWarning=false,gcode=null,start=true
}){
 const dlg=document.createElement("dialog");dlg.className="ad4-print-confirm";
 dlg.setAttribute("aria-label",start?"Review print job":"Review printer upload");
 const heading=document.createElement("h3");heading.textContent=start?"Review before printing":"Review before upload";
 const subtitle=document.createElement("p");subtitle.className="ad4-preflight-subtitle";
 subtitle.textContent=remoteWarning?
  "Retained G-code is a local copy; the printer's stored GX contents cannot be verified. Confirm the printer file before starting.":
  start?"Confirm the actual sliced job, printer and recording settings.":"The file will be uploaded but not started.";
 const details=document.createElement("dl");details.className="ad4-preflight-details";
 const value=v=>v===null||v===undefined||v===""||v==="—"?"Not reported":String(v);
 function detail(label,text,optionalClass){
  const dt=document.createElement("dt");dt.textContent=label;
  const dd=document.createElement("dd");dd.textContent=value(text);
  if(optionalClass)dd.className=optionalClass;
  details.append(dt,dd);return dd;
 }
 detail("File",filename);
 detail("Printer","Flashforge Adventurer 4");
 detail("Material",material);
 detail("Nozzle temperature",nozzle==null?null:nozzle+" °C");
 const installedNozzle=Number(el("ad4-installed-nozzle")?.value);
 const diameter=Number(slicedNozzle);
 const knownDiameter=Number.isFinite(diameter)&&diameter>0;
 detail("Nozzle diameter · sliced",knownDiameter?diameter+" mm":null);
 detail("Nozzle diameter · declared",installedNozzle>0?installedNozzle+" mm":null);
 const nozzleNote=document.createElement("p");nozzleNote.className="ad4-preflight-warning";
 if(knownDiameter&&installedNozzle>0&&diameter!==installedNozzle)
  nozzleNote.textContent=`Nozzle mismatch: sliced for ${diameter} mm; App says the installed nozzle is ${installedNozzle} mm. Verify the physical nozzle before printing.`;
 else if(knownDiameter&&!(installedNozzle>0))
  nozzleNote.textContent="Installed nozzle not reported. Check it on the printer or record it in App → Job files.";
 nozzleNote.hidden=!nozzleNote.textContent;
 detail("Bed temperature",bed==null?null:bed+" °C");
 detail("Layer height",layerHeight==null?null:layerHeight+" mm");
 detail("Print speed",speed==null?null:speed+" mm/s");
 detail("Support",support==null?null:(support===true||support==="true"?"Enabled":"Disabled"));
 detail("Adhesion",adhesion);
 detail("Print time · estimate",time);
 detail("Filament · estimate",filament);
 detail("Layers · sliced G-code",layers);
 detail("G-code size",Number.isFinite(bytes)?(bytes/1024/1024).toFixed(2)+" MB":null);
 const live=detail("Live printer status","Checking…","ad4-preflight-live");
 const actualNozzle=detail("Nozzle · current / target","Checking…","ad4-preflight-live");
 const actualBed=detail("Bed · current / target","Checking…","ad4-preflight-live");
 const recording=detail("Existing timelapse","Checking…","ad4-preflight-live");
 const timelapse=document.createElement("fieldset");timelapse.className="ad4-preflight-timelapse";
 const legend=document.createElement("legend");legend.textContent="Timelapse";
 const intro=document.createElement("label");intro.className="ad4-preflight-switch";
 const enabled=document.createElement("input");enabled.type="checkbox";enabled.setAttribute("role","switch");enabled.setAttribute("aria-label","Automatically record timelapse");
 enabled.checked=start&&Boolean(el("ad4-auto-timelapse")?.checked);
 enabled.disabled=!start;
 const copy=document.createElement("span");copy.textContent="Automatically capture when the print starts";
 intro.append(enabled,copy);
 const grid=document.createElement("div");grid.className="ad4-preflight-controls";
 function select(label,values,selected){
  const wrap=document.createElement("label");wrap.textContent=label;
  const field=document.createElement("select");
  for(const [key,name] of values){
   const option=document.createElement("option");option.value=String(key);option.textContent=name;
   field.append(option);
  }
  field.value=String(selected);wrap.append(field);grid.append(wrap);return field;
 }
 const mode=select("Capture trigger",[["layer","On layer change (M114 Z estimate)"],["interval","Every N seconds"]],el("ad4-capture-mode")?.value==="layer"?"layer":"interval");
 const interval=select("Photo interval",[[5,"5 s"],[10,"10 s"],[15,"15 s"],[30,"30 s"],[60,"60 s"]],capturePrefs.interval);
 const fps=select("Video frame rate",[[5,"5 FPS"],[10,"10 FPS"],[15,"15 FPS"],[20,"20 FPS"],[24,"24 FPS"],[30,"30 FPS"]],capturePrefs.fps);
 const prediction=document.createElement("output");prediction.className="ad4-preflight-prediction";
 prediction.setAttribute("aria-live","polite");
 const explanation=document.createElement("small");explanation.className="ad4-preflight-note";
 const issue=document.createElement("p");issue.className="ad4-preflight-warning";issue.setAttribute("role","status");
 const actions=document.createElement("div");actions.className="ad4-confirm-actions";
 const cancel=document.createElement("button");cancel.textContent="Cancel";cancel.type="button";
 const accept=document.createElement("button");accept.textContent=start?"Send & print":"Send only";accept.type="button";accept.className="ad4-primary";
 accept.disabled=true;
 actions.append(cancel,accept);
 timelapse.append(legend,intro,grid,prediction,explanation);
 dlg.append(heading,subtitle,details,nozzleNote,timelapse,issue,actions);document.body.append(dlg);
 let thumbnailURL=null,done=false,checking=false,printerOk=false,recordingOk=false;
 if(remoteFile){
  api("/tools/preview?file="+encode(remoteFile)).then(blob=>{
   if(!dlg.isConnected)return;
   const img=document.createElement("img");thumbnailURL=URL.createObjectURL(blob);
   img.src=thumbnailURL;img.alt="Actual stored file thumbnail";img.width=160;img.height=120;
   dlg.insertBefore(img,timelapse);
  }).catch(()=>{});
 }
 function refreshPrediction(){
  const active=enabled.checked&&start;
  mode.disabled=!active;fps.disabled=!active;interval.disabled=!active||mode.value!=="interval";
  grid.classList.toggle("ad4-preflight-inactive",!active);
  if(!start){
   prediction.textContent="Upload only · recording can be enabled when starting the stored file";
   explanation.textContent="No capture starts during file transfer.";
  }else if(!active){
   prediction.textContent="Timelapse disabled";
   explanation.textContent="The print starts without automatic camera recording.";
  }else{
   const seconds=estimateSeconds(time);
   const count=mode.value==="layer"?Number(layers):Math.ceil(seconds/Number(interval.value));
   const valid=Number.isFinite(count)&&count>0&&count<=1000000;
   prediction.textContent=valid?"≈ "+Math.ceil(count)+" photos · video ≈ "+videoLength(count/Number(fps.value)):"Video duration unavailable · missing "+(mode.value==="layer"?"layer count":"print time")+" estimate";
   explanation.textContent=mode.value==="layer"?"One photo per detected Z-layer change; firmware polling may miss transitions. This is an estimate, not a guarantee.":"Assumes the predicted print time, continuous capture and no missed camera frames.";
  }
 }
 function stillSliced(){
  return !gcode||(globalThis.app?.gui?.slicer?.exported_gcode===gcode&&
    el("slice-export-container")?.dataset.active==="true");
 }
 function ready(){
  const activeRecording=enabled.checked&&start;
  if(scheduleLocked())issue.textContent=scheduleBlockedMessage();
  else if(!stillSliced())issue.textContent="G-code changed or settings invalidated the slice. Re-slice before sending.";
  else if(!printerOk)issue.textContent="Printer not ready or status cannot be verified. Sending is blocked.";
  else if(activeRecording&&!recordingOk)issue.textContent="A timelapse is already recording or encoding, or recording status is unavailable.";
  else issue.textContent="";
  accept.disabled=checking||Boolean(issue.textContent);
 }
 async function checkHardware(){
  if(checking||done||document.hidden)return false;
  checking=true;ready();
  const needRecording=start&&enabled.checked;
  const [printer,session]=await Promise.allSettled([api("/status"),needRecording?api("/timelapse"):Promise.resolve({})]);
  if(done)return false;
  printerOk=printer.status==="fulfilled"&&printerCanStart(printer.value);
  recordingOk=session.status==="fulfilled"&&!session.value.running&&!session.value.encoding&&!session.value.id;
  live.textContent=printer.status==="fulfilled"?printerStateLabel(printer.value)+(printerOk?" · ready":" · not available"):"Unavailable · server unreachable";
  const temp=(state,current,target)=>state.status==="fulfilled"?value(state.value[current])+" °C / "+value(state.value[target])+" °C":"Unavailable";
  actualNozzle.textContent=temp(printer,"nozzle_current","nozzle_target");
  actualBed.textContent=temp(printer,"bed_current","bed_target");
  recording.textContent=!needRecording?"Not checked · timelapse disabled":session.status==="fulfilled"?(recordingOk?"None active":session.value.encoding?"Encoding MP4":session.value.running?"Recording":"Session occupied"):"Unavailable";
  live.title="Last checked "+new Date().toLocaleTimeString();
  checking=false;ready();return !accept.disabled;
 }
 enabled.addEventListener("change",()=>{refreshPrediction();ready();checkHardware()});
 mode.addEventListener("change",refreshPrediction);
 interval.addEventListener("change",refreshPrediction);
 fps.addEventListener("change",refreshPrediction);
  const stale=()=>{ready()};
  document.addEventListener("ad4:gcode-stale",stale);
  document.addEventListener("ad4:schedule-state",stale);
 refreshPrediction();ready();
 let poll=null;
 return new Promise(resolve=>{
  const finish=selection=>{
   if(done)return;
   done=true;globalThis.AD4PreflightOpen=false;clearInterval(poll);document.removeEventListener("ad4:gcode-stale",stale);document.removeEventListener("ad4:schedule-state",stale);
   if(thumbnailURL)URL.revokeObjectURL(thumbnailURL);
   dlg.close();dlg.remove();resolve(selection);
  };
  cancel.onclick=()=>finish(null);
  accept.onclick=async()=>{
   if(!await checkHardware())return;
   const selection={timelapse:Boolean(start&&enabled.checked),mode:mode.value,
    interval:Number(interval.value),fps:Number(fps.value)};
   capturePrefs.interval=selection.interval;capturePrefs.fps=selection.fps;
   if(el("ad4-auto-timelapse"))el("ad4-auto-timelapse").checked=selection.timelapse;
   if(el("ad4-capture-mode"))el("ad4-capture-mode").value=selection.mode;
   finish(selection);
  };
  dlg.addEventListener("cancel",e=>{e.preventDefault();finish(null)});
  globalThis.AD4PreflightOpen=true;dlg.showModal();
  checkHardware();
  poll=setInterval(()=>{if(dlg.open)checkHardware()},5000);
 });
}
 async function upload(start){
  try{await refresh()}catch(e){return say(e.message,true)}
  if(scheduleLocked())return say(scheduleBlockedMessage(),true);
  if(!hardwareConnected||!printerReady||activeJob)return say(activeJob?"A print is already active (including paused jobs)":"Printer status unavailable or not ready",true);
 let file;
 try{file=slicedFile()}catch(error){return say(error.message,true)}
 const {gcode,name}=file,tags=gxTags();
 const settings=globalThis.app?.settings?.active_containers?.export_settings?.();
 const candidates=[settings?.global||{},settings?.["extruder.0"]||{}];
 const setting=key=>candidates.map(x=>x[key]).find(x=>x!==undefined);
 const allowed=await confirmPrint({filename:name,material:"Artillery PLA Basic",
  nozzle:setting("material_print_temperature")??null,
  slicedNozzle:nozzleFromGcode(gcode),
  bed:setting("material_bed_temperature")??null,
  time:el("gcode-time-estimate")?.textContent?.trim()||null,
  filament:el("material-estimate")?.textContent?.trim()||null,
  layers:countSlicedLayers(gcode),layerHeight:setting("layer_height")??null,
  speed:setting("speed_print")??null,support:setting("support_enable")??null,
  adhesion:setting("adhesion_type")??null,bytes:new Blob([gcode]).size,gcode,start});
 if(!allowed)return;
 if(globalThis.app?.gui?.slicer?.exported_gcode!==gcode||el("slice-export-container")?.dataset.active!=="true")
  return say("G-code changed during confirmation; re-slice before sending",true);
 const params=new URLSearchParams({start:String(start),name,gx_tags:tags,
  timelapse:String(allowed.timelapse),timelapse_mode:allowed.mode,
  timelapse_interval:String(allowed.interval),timelapse_fps:String(allowed.fps)});
 await task(start?"Sending and printing":"Uploading GX",async()=>{
  const traceHeaders={"Content-Type":"text/plain; charset=utf-8"};
  if(globalThis.AD4SliceTraceID)traceHeaders["X-Trace-ID"]=globalThis.AD4SliceTraceID;
  const res=await api("/jobs?"+params,{method:"POST",headers:traceHeaders,body:gcode});
  globalThis.AD4SliceTraceID=null;
  say("Uploaded as "+res.remote_name+(res.timelapse_error?" · Recording failed: "+res.timelapse_error:""),!!res.timelapse_error);
  return res;
 });
}
el("ad4-upload").addEventListener("click",()=>upload(false));
el("ad4-send-print").addEventListener("click",()=>upload(true));
function openScheduleDialog(){
 if(globalThis.__AD4_STATIC_PREVIEW__===true)return say("Schedule requires the authenticated server",true);
 if(scheduleLocked())return say(scheduleBlockedMessage(),true);
 let file;
 try{file=slicedFile()}catch(error){return say(error.message,true)}
 const {gcode,name}=file,tags=gxTags();
 const dlg=document.createElement("dialog");dlg.className="ad4-schedule-dialog";
 dlg.setAttribute("aria-label","Send and schedule");
 const heading=document.createElement("h3");heading.textContent="Send and schedule";
 const intro=document.createElement("p");intro.className="ad4-schedule-intro";
 intro.textContent="The sliced GX is uploaded now. The printer will start it automatically at the selected local date and time.";
 const summary=document.createElement("dl");summary.className="ad4-schedule-summary";
 const row=(label,text)=>{const dt=document.createElement("dt"),dd=document.createElement("dd");dt.textContent=label;dd.textContent=text;summary.append(dt,dd)};
 row("File",name);
 row("Printer","Flashforge Adventurer 4 · selected connection");
 const estimate=el("gcode-time-estimate")?.textContent?.trim();
 row("Print time · estimate",estimate||"Not reported");
 row("Time zone",Intl.DateTimeFormat().resolvedOptions().timeZone||"Local browser time");
 const fields=document.createElement("div");fields.className="ad4-schedule-fields";
 const dateLabel=document.createElement("label");dateLabel.textContent="Start date (DD/MM/YYYY)";
 const dateInput=document.createElement("input");dateInput.id="ad4-schedule-date";
 dateInput.inputMode="numeric";dateInput.placeholder="DD/MM/YYYY";dateInput.maxLength=10;dateInput.required=true;
 dateLabel.append(dateInput);
 const timeLabel=document.createElement("label");timeLabel.textContent="Start time";
 const timeInput=document.createElement("input");timeInput.type="time";timeInput.id="ad4-schedule-time";timeInput.required=true;
 timeLabel.append(timeInput);
 fields.append(dateLabel,timeLabel);
 const defaultDue=new Date(Date.now()+60*60*1000);
 defaultDue.setMinutes(Math.ceil(defaultDue.getMinutes()/5)*5,0,0);
 const {localDateValue,localTimeValue,parseLocalDue}=globalThis.AD4Schedule;
 dateInput.value=localDateValue(defaultDue);timeInput.value=localTimeValue(defaultDue);
 const warning=document.createElement("p");warning.className="ad4-schedule-warning";
 warning.textContent="While this scheduled print exists, sending another file or starting another print is blocked. Manage or cancel it in Printer → Overview.";
 const issue=document.createElement("p");issue.className="ad4-schedule-issue";issue.setAttribute("role","status");
 const actions=document.createElement("div");actions.className="ad4-schedule-actions";
 const cancel=document.createElement("button");cancel.type="button";cancel.textContent="Cancel";
 const accept=document.createElement("button");accept.type="button";accept.className="ad4-primary";accept.textContent="Send and schedule";
 actions.append(cancel,accept);
 dlg.append(heading,intro,summary,fields,warning,issue,actions);document.body.append(dlg);
 let done=false;
 const finish=()=>{if(done)return;done=true;dlg.close();dlg.remove()};
 cancel.addEventListener("click",finish);
 dlg.addEventListener("cancel",event=>{event.preventDefault();finish()});
 accept.addEventListener("click",async()=>{
  if(done||busy)return;
  const due=parseLocalDue(dateInput.value,timeInput.value);
  if(!due){issue.textContent="Enter a valid date (DD/MM/YYYY) and time.";return}
  if(due.getTime()<=Date.now()+1000){issue.textContent="The start date and time must be in the future.";return}
  if(globalThis.app?.gui?.slicer?.exported_gcode!==gcode||el("slice-export-container")?.dataset.active!=="true"){
   issue.textContent="The G-code changed. Re-slice before scheduling.";return;
  }
  accept.disabled=true;cancel.disabled=true;issue.textContent="Checking printer status…";
  try{
   const [status,scheduleState]=await Promise.all([freshStatusForSchedule(),globalThis.AD4Schedule?.refresh?.()]);
   if(scheduleState?.scheduled){issue.textContent=scheduleBlockedMessage();return}
   if(!printerCanStart(status)){issue.textContent="Printer not ready or status cannot be verified. Scheduling is blocked.";return}
   if(globalThis.app?.gui?.slicer?.exported_gcode!==gcode||el("slice-export-container")?.dataset.active!=="true"){
    issue.textContent="The G-code changed. Re-slice before scheduling.";return;
   }
   issue.textContent="Uploading and saving schedule…";
   finish();
   const result=await task("Scheduling print",async()=>{
    const params=new URLSearchParams({start:"false",name,gx_tags:tags,schedule_at:due.toISOString()});
    const traceHeaders={"Content-Type":"text/plain; charset=utf-8"};
    if(globalThis.AD4SliceTraceID)traceHeaders["X-Trace-ID"]=globalThis.AD4SliceTraceID;
    const response=await api("/jobs?"+params,{method:"POST",headers:traceHeaders,body:gcode});
    globalThis.AD4SliceTraceID=null;
    await globalThis.AD4Schedule?.refresh?.();
    return response;
   });
   if(result?.scheduled){
    const message="Scheduled "+result.scheduled.name+" · "+globalThis.AD4Schedule.formatDue(result.scheduled.due_at);
    say(message);
    emit("ad4:printer-feedback",{phase:"success",message});
   }
  }catch(error){
   issue.textContent=error.message;
  }finally{
   if(dlg.isConnected){accept.disabled=false;cancel.disabled=false}
  }
 });
 dlg.addEventListener("close",()=>{if(dlg.isConnected)dlg.remove()},{once:true});
 dlg.showModal();dateInput.focus();
}
globalThis.AD4Printer={upload,schedule:openScheduleDialog,refresh,loadVisibleData,api,post,task,confirmPrint,printStored,say,closeVideo,
 downloadSliceGx,downloadGx,previewGxName,gxTags,nozzleFromGcode,
 get busy(){return busy},get status(){return lastPrinterState},
 setFileSearch:()=>{page=0;renderFiles()}};
document.addEventListener("ad4:schedule-state",()=>{
 setHardwareAvailability(hardwareConnected);
 renderFiles();
});
// Reuse the live status + Z reader for an active archived job. No second
// poller, camera, toolpath transfer or automatic file download in the header.
function bannerNeedsLayer(state){
 return printerIsAvailable(state)&&!state.stale&&state.has_print_source&&
  isPrinting(state.machine_status)&&!/^PAUSED/i.test(state.machine_status);
}
let bannerPoll=null;
function scheduleBannerPoll(delay){
 clearTimeout(bannerPoll);
 if(document.hidden||globalThis.__AD4_STATIC_PREVIEW__===true)return;
 bannerPoll=setTimeout(async()=>{
  const track=bannerNeedsLayer(lastPrinterState);
  let stabilizing=false;
  if(!dialog.open&&!busy&&!refreshPromise&&!globalThis.AD4PreflightOpen){
   const result=await api(track?"/current-job":"/status").catch(()=>null);
   stabilizing=track&&result?.layer_total>0&&result.layer_current==null;
  }
  const state=lastPrinterState;
  if(dialog.open)scheduleBannerPoll(20000);
  else if(state?.refreshing)scheduleBannerPoll(1600);
  else if(bannerNeedsLayer(state)&&(!track||stabilizing))scheduleBannerPoll(3000);
  else if(printerIsAvailable(state))scheduleBannerPoll(isPrinting(state.machine_status)?12000:45000);
  else scheduleBannerPoll(60000);
 },delay);
}
scheduleBannerPoll(1500);
document.addEventListener("visibilitychange",()=>{
 if(document.hidden)clearTimeout(bannerPoll);
 else scheduleBannerPoll(0);
});
async function loadProfiles(force=false){
 const [profiles,session]=await Promise.all([api("/profiles",{force}),api("/session",{force})]);
 const select=el("ad4-connection-profiles");select.replaceChildren();
 for(const name of profiles){const op=document.createElement("option");op.value=name;op.textContent=name+(session.profile===name?" · active":"");select.append(op)}
 if(session.profile)select.value=session.profile;
 const active=document.getElementById("ad4-active-connection");
 if(active)active.textContent="Selected for requests: "+(session.profile||session.host||"none")+
  " · selection does not verify connectivity";
}
el("ad4-discover").addEventListener("click",()=>globalThis.AD4Tools?.discover());
el("ad4-profile-use").addEventListener("click",()=>task("Selecting connection",()=>post("/selection",{profile:el("ad4-connection-profiles").value})));
el("ad4-profile-delete").addEventListener("click",async()=>{
 const name=el("ad4-connection-profiles").value;
 if(name&&confirm("Delete connection profile "+name+"?")){await task("Deleting connection",()=>post("/profiles/delete",{name}));await loadProfiles()}
});
el("ad4-profile-add").addEventListener("click",async()=>{
 if(globalThis.AD4Tools)return globalThis.AD4Tools.saveProfile("add");
 await task("Adding connection",()=>post("/profiles",{name:el("ad4-profile-name").value.trim(),host:el("ad4-profile-host").value.trim()}));
 await loadProfiles().catch(()=>{});
});
for(const kind of ["doctor","info","position"])el("ad4-diagnostic-"+kind).addEventListener("click",async()=>{
 try{const result=await api("/diagnostics?kind="+encode(kind));
 el("ad4-diagnostic-result").textContent=typeof result.output==="string"?result.output:JSON.stringify(result.output,null,2)}
 catch(e){say(e.message,true)}
});
document.addEventListener("ad4:printer-view",()=>{if(dialog.open&&!document.hidden)loadVisibleData()});
document.addEventListener("ad4:printer-mutated",event=>{
 if(!dialog.open||document.hidden)return;
 const view=currentView(),path=event.detail.path;
 if(/^\/(jobs|upload)/.test(path)){if(view==="files"||view==="all")loadFiles(true).catch(()=>{})}
 else if(/^\/timelapse/.test(path)){if(view==="media"||view==="all")loadGallery(true).catch(()=>{})}
 else loadVisibleData(true);
});
document.addEventListener("ad4:printer-selection",()=>{if(dialog.open&&!document.hidden)loadVisibleData(true)});
document.addEventListener("ad4:profiles-changed",()=>{
 files=[];renderFiles();
 if(dialog.open){loadProfiles(true).catch(()=>{});if(currentView()==="files"||currentView()==="all")loadFiles(true).catch(()=>{})}
});
document.addEventListener("visibilitychange",()=>{
 if(document.hidden){clearTimeout(poll);closeVideo()}
 else if(dialog.open)schedulePoll(0);
});
