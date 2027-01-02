/* Read-only monitoring runs on the Printer overview; diagnostics appear only when needed. */
(() => {
 "use strict";
 const $=id=>document.getElementById(id),manager=$("ad4-manager"),P=globalThis.AD4Printer;
 if(!manager||!P)return;
 const demo=globalThis.__AD4_STATIC_PREVIEW__===true;
 const section=document.createElement("section");section.className="ad4-section ad4-live-job";section.id="ad4-live-job";
 section.dataset.printerFeature="live";
 section.innerHTML=`<p id="ad4-live-status" role="status" hidden></p>
 <div class="ad4-live-pair">
  <div class="ad4-live-visual"><div class="ad4-live-visual-head"><button id="ad4-live-toolpath-expand" type="button" class="ad4-live-caption ad4-live-expand" aria-haspopup="dialog" aria-label="Expand Toolpath visualization"><span data-ad4-icon="box" aria-hidden="true"></span><span>Toolpath</span><span data-ad4-icon="chevron-right" aria-hidden="true"></span></button><label class="ad4-live-visual-camera-switch" title="Enable toolpath"><input id="ad4-live-toolpath-toggle" type="checkbox" role="switch" aria-label="Enable toolpath"></label></div><div id="ad4-live-canvas" class="ad4-live-canvas"></div></div>
  <div class="ad4-live-visual"><div class="ad4-live-visual-head"><button id="ad4-live-camera-expand" type="button" class="ad4-live-caption ad4-live-expand" aria-haspopup="dialog" aria-label="Expand Live preview visualization"><span data-ad4-icon="camera" aria-hidden="true"></span><span>Camera</span><span data-ad4-icon="chevron-right" aria-hidden="true"></span></button><label class="ad4-live-visual-camera-switch" title="Enable live camera"><input id="ad4-live-camera-toggle" type="checkbox" role="switch" aria-label="Enable live camera"></label></div><div class="ad4-live-camera-wrap"><img id="ad4-live-camera" alt="Physical print from the Adventurer 4 camera" hidden><span id="ad4-live-camera-state">Camera stopped</span></div></div>
 </div>
 <div class="ad4-monitor-metrics" aria-label="Nozzle position and estimated print layer">
  <div><span>X</span><strong id="ad4-live-x">—</strong></div>
  <div><span>Y</span><strong id="ad4-live-y">—</strong></div>
  <div><span>Z</span><strong id="ad4-live-z">—</strong></div>
  <div><span title="Estimated layer">Est. layer</span><strong id="ad4-live-layer">—</strong></div>
 </div>
 <p id="ad4-live-position" role="status" class="ad4-live-position-text">XYZ — · Estimated layer —</p>
 <div class="ad4-tools ad4-monitor-controls">
  <button id="ad4-live-right" type="button" aria-label="Right wall view"><span data-ad4-icon="orient" aria-hidden="true"></span>Right wall view</button>
  <button id="ad4-live-fetch" type="button" disabled aria-label="Fetch printer file"><span data-ad4-icon="download" aria-hidden="true"></span>Fetch printer file</button>
 </div>`;
 manager.querySelector(".ad4-grid").after(section);
 let nextReadAt=0;
 let viewing=false,inFlight=false,timer=null,renderer=null,token=null,snapshot=null,controller=null;
 let fetchingSource=false,autoFetchFile=null,autoFetchAt=0,autoDownloadError=null;
 function text(id,value){$(id).textContent=value}
 const cameraImage=$("ad4-live-camera"),cameraToggle=$("ad4-live-camera-toggle");
 const canShowCamera=()=>manager.open&&!document.hidden&&$("ad4-v3-printer-page")?.dataset.printerView==="overview";
 let stillUrl=null,capture=null;
 function releaseStill(){
  if(stillUrl){URL.revokeObjectURL(stillUrl);stillUrl=null}
 }
 function camera(){
  if(canShowCamera()&&cameraToggle.checked){
   const source=stillUrl||"./api/printer/camera/live";
   if(cameraImage.getAttribute("src")!==source)cameraImage.src=source;
   cameraImage.hidden=false;text("ad4-live-camera-state",stillUrl?"Snapshot":"");
  }else{
   capture?.abort();releaseStill();
   cameraImage.removeAttribute("src");cameraImage.hidden=true;text("ad4-live-camera-state","Camera stopped");
  }
 }
 async function takeSnapshot(){
  if(capture||!canShowCamera())return;
  const request=new AbortController();
  capture=request;
  try{
   const blob=await P.api("/camera",{signal:request.signal});
   if(request.signal.aborted||!canShowCamera())return;
   releaseStill();stillUrl=URL.createObjectURL(blob);
   cameraToggle.checked=true;camera();
   P.say("Camera snapshot updated");
  }catch(error){if(!request.signal.aborted)P.say(error.message,true)}
  finally{capture=null}
 }
 cameraImage.onerror=()=>{
  if(cameraImage.getAttribute("src")){text("ad4-live-camera-state","Camera unavailable");cameraImage.hidden=true}
 };
 cameraToggle.onchange=()=>{if(cameraToggle.checked)P.closeVideo();camera()};
 section.addEventListener("click",event=>{if(event.target.closest("#ad4-snapshot"))takeSnapshot()});
 function ensureRenderer(){
  if(!renderer){
   if(!globalThis.AD4LiveRenderer)throw Error("3D renderer is still loading; retry in a moment");
   renderer=globalThis.AD4LiveRenderer.create($("ad4-live-canvas"));
  }
 }
 async function fetchSource(){
  const file=snapshot?.status.current_file;
  if(!file||fetchingSource)return false;
  fetchingSource=true;
  try{
   await P.post("/current-job/fetch",{current_file:file});token=null;
   return true;
  }finally{fetchingSource=false}
 }
 async function refresh(){
  if(!viewing||inFlight||!manager.open||document.hidden||P.busy||globalThis.AD4PreflightOpen||Date.now()<nextReadAt)return;
   inFlight=true;const activeController=controller;
   try{
    let state=await P.api("/current-job",{signal:activeController.signal});
    if(!viewing||activeController!==controller)return;
    snapshot=state;nextReadAt=state.active?0:Date.now()+15000;
    const missingSource=state.active&&!state.geometry_available&&!state.source&&state.download_supported;
    if(missingSource&&!P.busy&&!fetchingSource&&
       (autoFetchFile!==state.status.current_file||Date.now()-autoFetchAt>60000)){
     autoFetchFile=state.status.current_file;autoFetchAt=Date.now();
     try{
      await fetchSource();
      if(!viewing||activeController!==controller)return;
      state=await P.api("/current-job",{signal:activeController.signal,force:true});
      if(!viewing||activeController!==controller)return;
      snapshot=state;nextReadAt=state.active?0:Date.now()+15000;
      autoDownloadError=null;
     }catch(error){
      if(error.name==="AbortError")throw error;
      autoDownloadError=error.message;
     }
    }
   if(state.layer_current!=null){
    globalThis.AD4LayerEstimate={file:state.status.current_file,layer:state.layer_current,total:state.layer_total,stamp:Date.now()};
    $("ad4-layer").textContent=state.layer_current+" / "+state.layer_total+" (estimated)";
   }
    if(autoDownloadError){text("ad4-live-status","Automatic G-code download failed: "+autoDownloadError);$("ad4-live-status").hidden=false}
    else $("ad4-live-status").hidden=true;
    $("ad4-live-fetch").disabled=!state.active||!state.download_supported||fetchingSource;
    $("ad4-live-fetch").title=state.download_supported?"Download the current file from the printer":"Printer file download is unavailable for this connection";
   const position=Object.fromEntries(Object.entries(state.position||{}).map(([axis,value])=>[axis.toUpperCase(),value]));
   const p=Object.entries(position).filter(([,value])=>Number.isFinite(value)).map(([axis,value])=>axis+" "+value.toFixed(2)).join(" · ");
   for(const axis of ["X","Y","Z"])text("ad4-live-"+axis.toLowerCase(),Number.isFinite(position[axis])?Number(position[axis]).toFixed(2)+" mm":"—");
   const layerLabel=!state.active?"not printing":!state.geometry_available?"unavailable (G-code required)":state.layer_current??"stabilizing";
   text("ad4-live-position",(p||"Position unavailable")+" · Estimated layer "+layerLabel+(state.layer_total?" / "+state.layer_total:""));
   text("ad4-live-layer",state.active&&state.layer_current!=null?state.layer_current+(state.layer_total!=null?" / "+state.layer_total:""):"—");
   if(!state.geometry_available){
    if(renderer){renderer.dispose();renderer=null}token=null;
    text("ad4-live-canvas",state.source_error||"No matching G-code source available");
   }else{
    if(state.job_token!==token){
     if(renderer){renderer.dispose();renderer=null}
     $("ad4-live-canvas").replaceChildren();ensureRenderer();
     const geometry=await P.api("/current-job/toolpath?token="+encodeURIComponent(state.job_token),{signal:activeController.signal});
     if(!viewing||activeController!==controller)return;
     renderer.load(geometry);token=state.job_token;

    }
    renderer.update(state);
   }
  }catch(error){if(error.name!=="AbortError"){
   nextReadAt=Date.now()+15000;
   text("ad4-live-status","Tracking unavailable: "+error.message);
   $("ad4-live-status").hidden=false;
  }}
  finally{if(activeController===controller)inFlight=false}
 }
 function start(){
  if(demo||viewing||!manager.open||$("ad4-v3-printer-page")?.dataset.printerView!=="overview")return;
  P.closeVideo();viewing=true;manager.dataset.liveViewing="true";nextReadAt=0;
  controller=new AbortController();timer=setInterval(refresh,3000);refresh();
 }
 function stop(){
   viewing=false;manager.dataset.liveViewing="false";clearInterval(timer);timer=null;
   controller?.abort();controller=null;
   if(renderer){renderer.dispose();renderer=null}token=null;inFlight=false;autoDownloadError=null;
   $("ad4-live-status").hidden=true;
 }
 $("ad4-live-toolpath-toggle").onchange=()=>{$("ad4-live-toolpath-toggle").checked?start():stop()};
 $("ad4-live-right").onclick=()=>renderer?.reset();
 $("ad4-live-fetch").onclick=async()=>{try{await fetchSource();await refresh()}catch(error){P.say(error.message,true)}};
 document.addEventListener("ad4:printer-view",event=>{
  if(event.detail?.view==="overview"&&manager.open&&!demo){
   $("ad4-live-toolpath-toggle").checked=true;cameraToggle.checked=true;
   start();camera();
  }else{stop();camera()}
 });
 manager.addEventListener("close",()=>{stop();camera()});
 $("ad4-live-toggle").addEventListener("click",()=>{cameraToggle.checked=false;camera()});
 document.addEventListener("visibilitychange",()=>{camera();if(document.hidden)controller?.abort();else if(viewing){controller=new AbortController();inFlight=false;nextReadAt=0;refresh()}});
 if(demo){$("ad4-live-toolpath-toggle").disabled=true;cameraToggle.disabled=true}
})();

