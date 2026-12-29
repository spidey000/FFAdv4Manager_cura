/* Unified mobile-first Printer workspace. The existing authenticated
 * controller owns every hardware operation; navigation only rearranges DOM. */
(() => {
 "use strict";
 const page=document.getElementById("ad4-v3-printer-page");
 const manager=document.getElementById("ad4-manager");
 if(!page||!manager)return;
 const $=id=>document.getElementById(id);
 const demo=globalThis.__AD4_STATIC_PREVIEW__===true;
 const icon=name=>'<span class="ad4-printer-icon" data-ad4-icon="'+name+'" aria-hidden="true"></span>';
 const route=(key,label,iconName)=>'<button type="button" data-printer-go="'+key+'" aria-pressed="false">'+icon(iconName)+'<span>'+label+'</span></button>';
 page.dataset.printerView="overview";
 page.innerHTML=
  '<details class="ad4-printer-shell" id="ad4-printer-shell">'+
   '<summary class="ad4-printer-header" aria-label="Printer status and navigation">'+
    '<span class="ad4-printer-ident"><span class="ad4-printer-logo">'+icon("printer")+'</span>'+
     '<span class="ad4-printer-header-copy"><span class="ad4-printer-eyebrow">Adventurer 4</span>'+
      '<strong id="ad4-v3-printer-page-state" role="status" aria-live="polite">Checking connection…</strong></span>'+
      '<span class="ad4-printer-connect-dot" aria-hidden="true"></span></span>'+
    icon("chevron-right")+
   '</summary>'+
   '<div class="ad4-printer-shell-body">'+
    '<div class="ad4-printer-shell-toolbar"><span id="ad4-printer-updated">Not updated</span></div>'+
    '<div class="ad4-printer-facts">'+
     '<div class="ad4-printer-fact"><span>Machine</span><strong id="ad4-printer-machine">—</strong></div>'+
     '<div class="ad4-printer-fact"><span>Nozzle / target</span><strong id="ad4-printer-nozzle">—</strong></div>'+
     '<div class="ad4-printer-fact"><span>Bed / target</span><strong id="ad4-printer-bed">—</strong></div>'+
    '</div>'+
    '<p id="ad4-printer-connection-note">Connection profiles select a network address, not another printer model.</p>'+
    '<nav class="ad4-printer-nav" aria-label="Printer sections">'+
     route("overview","Overview","layout-grid")+route("files","Files","file")+
     route("media","Timelapses","camera")+route("diagnostics","Diagnostics","wrench")+
    '</nav>'+
   '</div>'+
  '</details>'+
  '<div class="ad4-printer-overview-content" data-printer-overview>'+
   '<section class="ad4-printer-current" aria-label="Current print summary">'+
    '<div class="ad4-printer-section-title"><div class="ad4-printer-current-title">'+icon("layers")+
     '<h3>Current print</h3></div><span id="ad4-printer-job-status" class="ad4-printer-status">Unavailable</span></div>'+
    '<strong id="ad4-printer-job-name" title="Current job">No active job reported</strong>'+
    '<div class="ad4-printer-progress-inline">'+
     '<div class="ad4-printer-progress-track" id="ad4-printer-progress-track" role="progressbar" aria-label="Print progress" aria-valuemin="0" aria-valuemax="100"><span id="ad4-printer-progress-fill"></span></div>'+
     '<strong id="ad4-printer-progress-text">—</strong></div>'+
    '<div class="ad4-printer-job-metrics">'+
     '<div class="ad4-printer-print-time">'+icon("clock")+
      '<div><span id="ad4-printer-elapsed-label">Elapsed</span><strong id="ad4-printer-elapsed">—</strong></div></div>'+
     '<div class="ad4-printer-print-time">'+icon("hourglass")+
      '<div><span id="ad4-printer-remaining-label">Remaining</span><strong id="ad4-printer-remaining">—</strong></div></div>'+
    '</div>'+
   '</section>'+
   '<section class="ad4-printer-scheduled" id="ad4-printer-scheduled" aria-label="Scheduled print management" hidden>'+
    '<div class="ad4-printer-section-title"><div class="ad4-printer-current-title">'+icon("clock")+
     '<h3>Scheduled print</h3></div><span class="ad4-printer-status" data-state="scheduled">Scheduled</span></div>'+
    '<strong id="ad4-schedule-job-name" title="Scheduled job">—</strong>'+
    '<p class="ad4-printer-scheduled-time" id="ad4-schedule-job-time"></p>'+
    '<div class="ad4-schedule-manage">'+
     '<label>New date and time<input id="ad4-schedule-reschedule-at" type="datetime-local"></label>'+
     '<button type="button" id="ad4-schedule-reschedule">Reschedule</button>'+
     '<button type="button" id="ad4-schedule-cancel" class="ad4-destructive">Cancel schedule</button>'+
    '</div>'+
    '<p id="ad4-schedule-manage-status" class="ad4-printer-schedule-status" role="status"></p>'+
   '</section>'+

  '</div>';
 page.append(manager);
 const printerShell=$("ad4-printer-shell");
 const section=key=>manager.querySelector('[data-printer-feature="'+key+'"]');
 const views={};
 for(const key of ["overview","files","media","diagnostics"]){
  const div=document.createElement("div");div.className="ad4-printer-internal-view";
  div.dataset.printerPanel=key;div.hidden=key!=="overview";
  manager.append(div);views[key]=div;
 }
 const add=(view,node)=>{if(node)views[view].append(node)};
 // Each existing element, ID and listener survives its move to a logical view.
 add("overview",section("live"));
 add("overview",section("controls"));
 add("files",section("files"));
 const tools=section("tools");
 add("files",tools);
 add("media",section("timelapse"));
 const connections=section("connection");
 if(connections){
  connections.open=false;
  connections.querySelector("summary").textContent="Connections · choose printer address";
  add("diagnostics",connections);
  const active=document.createElement("p");
  active.id="ad4-active-connection";active.className="ad4-diagnostic-context";
  active.setAttribute("role","status");active.textContent="Selected connection: not checked";
  connections.querySelector("summary").after(active);
  const settings=$("ad4-profile-detail")?.parentElement;
  if(settings){
   const details=document.createElement("details");details.className="ad4-printer-network-settings";
   details.innerHTML="<summary>Advanced network settings · server defaults</summary>"+
    "<p class=\"ad4-diagnostic-context\">Change ports or persistent defaults only when the printer address requires it. Saving defaults affects future CLI/server requests.</p>";
   settings.before(details);details.append(settings);
  }
  const checks=$("ad4-diagnostic-doctor")?.parentElement;
  const result=$("ad4-diagnostic-result");
  if(checks&&result){
   const group=document.createElement("section");
   group.className="ad4-section ad4-printer-checks";
   group.innerHTML="<h3>Read-only checks</h3>"+
    "<p class=\"ad4-diagnostic-context\">Test connectivity, read reported machine information or read reported coordinates. No movement commands.</p>";
   group.append(checks,result);add("diagnostics",group);
  }
 }
 // The tools section mixes file upload with diagnostic details. Retain all
 // operations, but place advanced tools into the diagnostics view.
 if(tools){
  const advanced=document.createElement("section");advanced.className="ad4-section ad4-printer-advanced";
  advanced.innerHTML="<h3>Optional diagnostics</h3>"+
   "<p class=\"ad4-diagnostic-context\">These tools are separate from print controls. Open only the task you need.</p>";
  const descriptions=[
   ["Printer file list &amp; identity","Read raw file names, or deliberately rename the physical printer (changes the printer)."],
   ["Status history &amp; alerts","Optional server recording; the printer continues to run independently."],
   ["Wait for a condition","Server-side watch for temperature or state; it does not pause or move the printer."]
  ];
  for(const [index,details] of [...tools.children].filter(x=>x.tagName==="DETAILS").entries()){
   details.open=false;
   const [label,description]=descriptions[index];
   details.querySelector("summary").innerHTML=label+
    (index===0?"":' <span class="ad4-diagnostic-state">Not checked</span>');
   const context=document.createElement("p");context.className="ad4-diagnostic-context";
   context.textContent=description;details.querySelector("summary").after(context);
   advanced.append(details);
  }
  add("diagnostics",advanced);
  const heading=tools.querySelector("h3");if(heading)heading.textContent="Upload & convert";
 }
 // Every action gets a separate help target. Native title tooltips are not
 // exposed on touch screens, and disabled actions cannot receive keyboard focus.
 const diagnosticTips={
  "ad4-profile-use":"Select this saved network connection for future printer requests.",
  "ad4-profile-delete":"Delete this saved connection profile; does not change the printer.",
  "ad4-profile-add":"Save the entered printer address as a new connection profile.",
  "ad4-diagnostic-doctor":"Run the CLI connection and configuration checks; does not move the printer.",
  "ad4-diagnostic-info":"Read the printer's reported model and firmware information.",
  "ad4-diagnostic-position":"Read the firmware-reported X/Y/Z position (M114); does not move the printer.",
  "ad4-profile-detail":"Load the selected profile into the editable connection fields.",
  "ad4-profile-update":"Save edited address and ports to the selected connection profile.",
  "ad4-config-show":"Read persistent CLI/server connection defaults into the fields.",
  "ad4-config-save":"Replace persistent CLI/server connection defaults after confirmation.",
  "ad4-config-reset":"Clear persistent CLI/server connection defaults after confirmation.",
  "ad4-raw-list":"Read the printer's unformatted file listing; does not download GX data.",
  "ad4-rename-machine":"Rename the physical printer after confirmation; network connection may reset.",
  "ad4-monitor-start":"Record status snapshots to a server log for up to one hour.",
  "ad4-monitor-stop":"Stop recording new status snapshots; keep the existing log.",
  "ad4-wait-start":"Start a non-motion wait for the chosen bed temperature or machine state.",
  "ad4-wait-stop":"Cancel the active server-side wait without changing printer state."
 };
 let activeHelp=null,pinnedHelp=false;
 function hideHelp(){
  if(!activeHelp)return;
  activeHelp.note.hidden=true;activeHelp.trigger.setAttribute("aria-expanded","false");
  activeHelp=null;pinnedHelp=false;
 }
 for(const [id,tip] of Object.entries(diagnosticTips)){
  const action=$(id);if(!action)continue;
  const wrapper=document.createElement("span");wrapper.className="ad4-diagnostic-control";
  const trigger=document.createElement("button");trigger.type="button";
  trigger.className="ad4-diagnostic-explain";trigger.textContent="?";
  trigger.title=tip;trigger.setAttribute("aria-label","What does "+action.textContent.trim()+" do? "+tip);
  trigger.setAttribute("aria-expanded","false");
  const note=document.createElement("span");note.id="ad4-tip-"+id;
  note.className="ad4-diagnostic-note";note.setAttribute("role","tooltip");
  note.textContent=tip;note.hidden=true;
  trigger.setAttribute("aria-controls",note.id);
  action.title=tip;action.setAttribute("aria-description",tip);
  action.before(wrapper);wrapper.append(action,trigger,note);
  const show=()=>{
   if(activeHelp?.note!==note)hideHelp();
   note.hidden=false;trigger.setAttribute("aria-expanded","true");
   activeHelp={note,trigger};
  };
  action.addEventListener("focus",show);
  action.addEventListener("pointerenter",event=>{if(event.pointerType==="mouse")show()});
  action.addEventListener("pointerleave",event=>{
   if(event.pointerType==="mouse"&&!pinnedHelp&&!wrapper.contains(document.activeElement))hideHelp()
  });
  trigger.addEventListener("pointerenter",event=>{if(event.pointerType==="mouse")show()});
  trigger.addEventListener("pointerleave",event=>{
   if(event.pointerType==="mouse"&&!pinnedHelp&&!wrapper.contains(document.activeElement))hideHelp()
  });
  wrapper.addEventListener("focusout",event=>{
   if(!pinnedHelp&&!wrapper.contains(event.relatedTarget))hideHelp()
  });
  trigger.addEventListener("click",()=>{
   if(activeHelp?.note===note&&pinnedHelp)hideHelp();
   else{
    show();pinnedHelp=true;
    note.scrollIntoView({block:"nearest",behavior:"auto"});
   }
  });
 }
 document.addEventListener("pointerdown",event=>{
  if(activeHelp&&!activeHelp.trigger.closest(".ad4-diagnostic-control")?.contains(event.target))hideHelp();
 });
 document.addEventListener("keydown",event=>{if(event.key==="Escape")hideHelp()});
 document.addEventListener("ad4:printer-view",event=>{if(event.detail?.view!=="diagnostics")hideHelp()});
 $("ad4-config-reset")?.classList.add("ad4-destructive");
 const live=section("live");
 if(live){
  const printSummary=page.querySelector(".ad4-printer-current");
  if(printSummary)live.prepend(printSummary);
  // Both streams are controlled by their switches, never by the canvas itself.
 }
 const control=section("controls");
 if(control){
  const heading=control.querySelector("h3");
  if(heading){heading.textContent=heading.textContent.replace("Print controls","Printer controls");const iconEl=document.createElement("span");iconEl.dataset.ad4Icon="play";iconEl.className="ad4-printer-heading-icon";heading.prepend(iconEl)}
  // Network discovery and refresh remain available from the expanded header,
  // while printer controls show only the three actions affecting the print.
  const shellToolbar=printerShell.querySelector(".ad4-printer-shell-toolbar");
  for(const id of ["ad4-refresh","ad4-discover"]){
   const action=$(id);if(action)shellToolbar.append(action);
  }
  const discoveries=$("ad4-discovered-printers");
  if(discoveries)shellToolbar.after(discoveries);
  const tools=control.querySelector(".ad4-tools");
  if(tools){
   for(const id of ["ad4-pause","ad4-resume","ad4-cancel"]){
    const b=$(id);if(!b)continue;
    b.classList.add("ad4-printer-command");
    const symbolic={ "ad4-pause":"pause", "ad4-resume":"play", "ad4-cancel":"square" }[id];
    if(!b.querySelector(".ad4-printer-action-glyph")){
     const i=document.createElement("span");i.className="ad4-printer-action-glyph";
     i.dataset.ad4Icon=symbolic;b.prepend(i);
    }
    if(id==="ad4-cancel")b.classList.add("ad4-destructive");
   }
   const fanLabel=document.createElement("p");
   fanLabel.className="ad4-printer-subheading";fanLabel.textContent="Cooling fan";
   const fanOff=$("ad4-fan_off"),fanOn=$("ad4-fan_on");
   if(fanOff&&fanOn){
    const fan=document.createElement("div");fan.className="ad4-printer-fan-controls";
    fan.append(fanOff,fanOn);tools.after(fan);fan.before(fanLabel);
   }
  }
 }
 const fileSection=section("files");
 if(fileSection){
  const filters=fileSection.querySelector(".ad4-file-filters");
  if(filters){
   const search=document.createElement("label");search.className="ad4-printer-search";
   search.innerHTML=icon("file")+'<input id="ad4-file-search" type="search" aria-label="Search all printer files" placeholder="Search printer files…">';
   filters.before(search);
   $("ad4-file-search").addEventListener("input",()=>globalThis.AD4Printer?.setFileSearch?.());
  }
  const pagination=fileSection.querySelector(".ad4-pagination");
  if(pagination){pagination.classList.add("ad4-printer-pagination");}
 }

 // Keep legacy camera controls in the DOM for their existing backend listeners,
 // but never render a second camera preview/stream in the media view.
 const cameraSection=section("camera");
 if(cameraSection){
  cameraSection.hidden=true;cameraSection.style.display="none";
  const snap=$("ad4-snapshot");
  live?.querySelector(".ad4-monitor-controls")?.append(snap);
 }
 // Use the app's native modal language, not fullscreen navigation or extra
 // renderers: move the SAME Three.js canvas / MJPEG view into the dialog.
 const monitorModal=document.createElement("dialog");
 monitorModal.id="ad4-printer-monitor-modal";
 monitorModal.className="ad4-printer-monitor-modal";
 monitorModal.setAttribute("aria-label","Expanded print monitoring");
 monitorModal.innerHTML='<header class="ad4-printer-modal-head"><h3 id="ad4-printer-modal-title">Monitoring</h3>'+
  '<button type="button" id="ad4-printer-modal-close" aria-label="Close expanded monitoring">'+icon("x")+'</button></header>'+
  '<div class="ad4-printer-modal-content"></div>';
 document.body.append(monitorModal);
 globalThis.AD4Icons?.hydrate?.(monitorModal);
 document.addEventListener("ad4:icons-ready",()=>globalThis.AD4Icons?.hydrate?.(monitorModal),{once:true});
 const modalContent=monitorModal.querySelector(".ad4-printer-modal-content");
 let expanded=null,parent=null,next=null,opener=null;
 function closeMonitor(){if(monitorModal.open){monitorModal.close();restoreMonitor()}}
 function expandMonitor(kind){
  if(monitorModal.open)return;
  const node=kind==="toolpath"?$("ad4-live-canvas"):$("ad4-live-camera")?.closest(".ad4-live-camera-wrap");
  if(!node)return;
  opener=kind==="toolpath"?$("ad4-live-toolpath-expand"):$("ad4-live-camera-expand");
  expanded=node;parent=node.parentNode;next=node.nextSibling;
  modalContent.append(node);
  $("ad4-printer-modal-title").textContent=kind==="toolpath"?"Toolpath":"Live preview";
  monitorModal.showModal();
  $("ad4-printer-modal-close").focus();
 }
 function restoreMonitor(){
  if(!expanded||!parent)return;
  if(next?.parentNode===parent)parent.insertBefore(expanded,next);
  else parent.append(expanded);
  expanded=null;parent=null;next=null;
  if(opener?.isConnected&&document.body.dataset.ad4Screen==="printer")opener.focus();
  opener=null;
 }
 monitorModal.addEventListener("close",()=>{if(!monitorModal.open)restoreMonitor()});
 $("ad4-printer-modal-close").addEventListener("click",closeMonitor);
 $("ad4-live-toolpath-expand")?.addEventListener("click",()=>expandMonitor("toolpath"));
 $("ad4-live-camera-expand")?.addEventListener("click",()=>expandMonitor("camera"));
 manager.addEventListener("close",closeMonitor);
 function navigate(view,{scroll=true}={}){
  if(!views[view])view="overview";
  closeMonitor();
  if(view==="overview")printerShell.open=false;
  page.dataset.printerView=view;
  for(const [key,node] of Object.entries(views))node.hidden=key!==view;
  for(const link of page.querySelectorAll("[data-printer-go]")){
   const selected=link.dataset.printerGo===view;
   link.setAttribute("aria-pressed",String(selected));
  }
  if(scroll)page.scrollTop=0;
  document.dispatchEvent(new CustomEvent("ad4:printer-view",{detail:{view}}));
 }
 page.addEventListener("click",event=>{
  const target=event.target.closest("[data-printer-go]");
  if(target){navigate(target.dataset.printerGo);return}
 });
 document.addEventListener("ad4:printer-reset",()=>navigate("overview"));
 document.addEventListener("ad4:printer-navigate",event=>{
  const view=event.detail?.view||"overview";
  navigate(view);
  const target=event.detail?.target&&$(event.detail.target);
  if(target){if(target.closest("details"))target.closest("details").open=true;
   requestAnimationFrame(()=>target.scrollIntoView({block:"nearest",behavior:"smooth"}))}
 });
 // Status is published by the shared controller or live viewer. This
 // dashboard never starts a second poller or downloads hidden resources.
 const fmt=(v,suffix="")=>v===null||v===undefined||v===""?"—":String(v)+suffix;
 const seconds=(v,precise=false)=>{
  if(!Number.isFinite(v)||v<0)return "—";
  const n=Math.round(v),h=Math.floor(n/3600),m=Math.floor(n%3600/60),s=n%60;
  if(precise)return [h?h+"h":null,m?m+"m":null,s||!h&&!m?s+"s":null].filter(Boolean).join(" ");
  return h?h+"h "+m+"m":Math.floor(n/60)+"m";
 };
 const printTime=(real,estimate)=>{
  const measured=seconds(real);
  if(measured!=="—")return {value:measured,estimated:false};
  const approximate=seconds(estimate,true);
  return approximate==="—"?{value:"—",estimated:false}:{value:"≈ "+approximate,estimated:true};
 };
 let latestStatus=null;
 function isActiveStatus(state){
  return Boolean(state?.status_available!==false&&state?.machine_status&&
   /^(BUILDING|BUILDING_FROM_SD|PRINTING|PAUSED|PAUSED_FROM_SD)$/i.test(String(state.machine_status)));
 }
 function scheduleCountdown(value){
  const due=new Date(value).getTime();
  if(!Number.isFinite(due))return "—";
  const left=Math.max(0,Math.round((due-Date.now())/1000));
  if(left<60)return left+"s";
  const minutes=Math.floor(left/60),hours=Math.floor(minutes/60),days=Math.floor(hours/24);
  if(days)return days+"d "+(hours%24)+"h";
  return hours?hours+"h "+(minutes%60)+"m":minutes+"m";
 }
 function formatScheduled(value){
  const date=new Date(value);
  return Number.isNaN(date.getTime())?"—":date.toLocaleString(undefined,
   {weekday:"short",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit"});
 }
 function renderScheduleCard(){
  const card=$("ad4-printer-scheduled");
  if(!card)return;
  const scheduled=globalThis.AD4Schedule?.scheduled;
  card.hidden=!scheduled;
  if(!scheduled)return;
  $("ad4-schedule-job-name").textContent=scheduled.name;
  $("ad4-schedule-job-time").textContent="Starts "+formatScheduled(scheduled.due_at)+" · in "+scheduleCountdown(scheduled.due_at);
  const input=$("ad4-schedule-reschedule-at");
  if(input&&document.activeElement!==input){
   const due=new Date(scheduled.due_at);
   if(!Number.isNaN(due.getTime())){
    const pad=n=>String(n).padStart(2,"0");
    input.value=due.getFullYear()+"-"+pad(due.getMonth()+1)+"-"+pad(due.getDate())+"T"+pad(due.getHours())+":"+pad(due.getMinutes());
   }
  }
 }
 function renderStatus(state){
   latestStatus=state;
   const backend=Boolean(state);
   const connected=Boolean(state?.status_available!==false&&state?.machine_status&&!/OFFLINE|DISCONNECT|UNAVAILABLE|ERROR|UNKNOWN|NOT CONNECTED/i.test(String(state.machine_status)));
   const raw=fmt(state?.machine_status);
   const active=connected&&/^(BUILDING|BUILDING_FROM_SD|PRINTING|PAUSED|PAUSED_FROM_SD)$/i.test(raw);
   const paused=active&&/^PAUSED/i.test(raw);
   const scheduled=!active&&globalThis.AD4Schedule?.scheduled?globalThis.AD4Schedule.scheduled:null;
   $("ad4-v3-printer-page-state").textContent=connected?"Connected":state?.connection_status==="partial"?"Partial response · status unavailable":backend?"Printer status unavailable":"Server unavailable";
   page.dataset.printerConnection=connected?"connected":backend?"unavailable":"error";
   $("ad4-printer-machine").textContent=raw;
   $("ad4-printer-nozzle").textContent=connected?fmt(state.nozzle_current,"°")+" / "+fmt(state.nozzle_target,"°"):"—";
   $("ad4-printer-bed").textContent=connected?fmt(state.bed_current,"°")+" / "+fmt(state.bed_target,"°"):"—";
   const job=$("ad4-printer-job-name"),jobText=active?fmt(state.current_file):scheduled?scheduled.name:connected?"No active job reported":"Current job unavailable";
   job.textContent=jobText;job.title=jobText;
   const badge=$("ad4-printer-job-status");
   badge.textContent=scheduled?"Scheduled":paused?"Paused":active?"Printing":connected?raw:"Status unavailable";
   badge.dataset.state=scheduled?"scheduled":paused?"paused":active?"printing":connected?"idle":"offline";
   const percent=Number(state?.progress_percent),valid=active&&state?.progress_percent!=null&&state.progress_percent!==""&&Number.isFinite(percent)&&percent>=0&&percent<=100;
   $("ad4-printer-progress-fill").style.width=valid?percent+"%":"0%";
   $("ad4-printer-progress-text").textContent=valid?Math.round(percent)+"%":"—";
   const track=$("ad4-printer-progress-track");
   if(valid)track.setAttribute("aria-valuenow",String(percent));else track.removeAttribute("aria-valuenow");
   // Measured times win; estimates are visibly identified, never presented as telemetry.
   // Stale and incomplete responses must not leave plausible-looking times onscreen.
   const elapsed=active&&!state.stale?printTime(state.elapsed_seconds,state.elapsed_seconds_estimate):{value:"—",estimated:false};
   const remaining=active&&!state.stale?printTime(state.remaining_seconds,state.remaining_seconds_estimate):{value:"—",estimated:false};
   $("ad4-printer-elapsed").textContent=scheduled?formatScheduled(scheduled.due_at):elapsed.value;
   $("ad4-printer-remaining").textContent=scheduled?scheduleCountdown(scheduled.due_at):remaining.value;
   $("ad4-printer-elapsed-label").textContent=scheduled?"Scheduled for":"Elapsed"+(elapsed.estimated?" · estimated":"");
   $("ad4-printer-remaining-label").textContent=scheduled?"Starts in":"Remaining"+(remaining.estimated?" · estimated":"");

   $("ad4-printer-updated").textContent=(state?.stale?"Waiting for status · ":"Updated ")+new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});
 }
  document.addEventListener("ad4:printer-state",event=>renderStatus(event.detail));
 document.addEventListener("ad4:schedule-state",()=>{renderScheduleCard();if(latestStatus)renderStatus(latestStatus)});
 $("ad4-schedule-cancel")?.addEventListener("click",async()=>{
  const scheduled=globalThis.AD4Schedule?.scheduled;
  if(!scheduled||!confirm("Cancel the scheduled print "+scheduled.name+"?"))return;
  const status=$("ad4-schedule-manage-status");
  try{
   await globalThis.AD4Schedule.mutate("cancel",{id:scheduled.id});
   document.dispatchEvent(new CustomEvent("ad4:printer-feedback",{detail:{phase:"success",message:"Schedule canceled"}}));
  }catch(error){status.textContent=error.message}
 });
 $("ad4-schedule-reschedule")?.addEventListener("click",async()=>{
  const scheduled=globalThis.AD4Schedule?.scheduled;
  const input=$("ad4-schedule-reschedule-at"),status=$("ad4-schedule-manage-status");
  if(!scheduled||!input?.value){status.textContent="Choose a new date and time";return}
  const due=new Date(input.value);
  if(Number.isNaN(due.getTime())||due.getTime()<=Date.now()+1000){status.textContent="Choose a future date and time";return}
  try{
   await globalThis.AD4Schedule.mutate("reschedule",{id:scheduled.id,due_at:due.toISOString()});
   status.textContent="Scheduled time updated";
   document.dispatchEvent(new CustomEvent("ad4:printer-feedback",{detail:{phase:"success",message:"Scheduled time updated"}}));
  }catch(error){status.textContent=error.message}
 });
 document.addEventListener("ad4:printer-session",event=>{
  const connection=event.detail.profile||event.detail.host;
  $("ad4-printer-connection-note").textContent=connection?
   "Selected connection: "+fmt(connection)+". Profiles choose an address and camera configuration.":
   "No printer connection selected. Configure one in Diagnostics.";
 });
 if(demo){
  if($("ad4-file-list"))$("ad4-file-list").textContent="Files unavailable · Public preview";
  if($("ad4-gallery"))$("ad4-gallery").textContent="Saved recordings require the authenticated server";
  $("ad4-v3-printer-page-state").textContent="Public preview · Printer offline";
  page.dataset.printerConnection="disconnected";
  for(const id of ["ad4-refresh","ad4-discover"]){
   if($(id))$(id).disabled=true;
  }
 }
  if(globalThis.AD4Printer?.status)renderStatus(globalThis.AD4Printer.status);
 renderScheduleCard();
 setInterval(()=>{
  if(globalThis.AD4Schedule?.scheduled&&!isActiveStatus(latestStatus))renderScheduleCard();
  if(latestStatus&&globalThis.AD4Schedule?.scheduled&&!isActiveStatus(latestStatus)){
   $("ad4-printer-remaining").textContent=scheduleCountdown(globalThis.AD4Schedule.scheduled.due_at);
  }
 },1000);
 document.addEventListener("ad4:icons-ready",()=>globalThis.AD4Icons?.hydrate?.(page),{once:true});
 navigate("overview",{scroll:false});
 globalThis.AD4Icons?.hydrate?.(page);
})();
