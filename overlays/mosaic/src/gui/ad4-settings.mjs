/* Mosaic-native settings enhancements. CuraEngine always runs on the server. */
import {active_containers} from "../settings/index.mjs";
import {sections} from "./sidebar.mjs";
import {update_all} from "./actions.mjs";
import {models} from "./viewer/model_viewer.mjs";
import {cura_engine} from "./slicer.mjs";
import {installSettingHelp,openSettingHelp,helpIcon} from "./ad4-setting-help.mjs";
import {captureProfile,replaceProfile,selection,inheritedRule,settingOrigin,supportsFormula} from "../settings/ad4-profile.mjs";
import {installEditor,profileScope,requireValidSettings} from "./ad4-editor.mjs";
import {KEY,LEGACY_KEY,GROUPS,LEVELS,settingLevel,allowed,readLibrary,savePreset,configureCatalog,normalize,importLibrary} from "./ad4-presets.mjs";

const $=id=>document.getElementById(id);
const categories=["All",...Object.keys(GROUPS)];
const summarySettings=[
 ["Layer","layer_height"," mm"],["Walls","wall_line_count",""],["Infill","infill_sparse_density","%"],
 ["Speed","speed_print"," mm/s"],["Nozzle","material_print_temperature"," °C"],
 ["Bed","material_bed_temperature"," °C"],["Supports","support_enable",""]
];
const DEFAULT_TIER="Basic";
let selected="Quality",tier=DEFAULT_TIER,library={},editor,autoTimer;
const printer=()=>active_containers.containers.extruders[0];
const meta=id=>printer().settings[id]||active_containers.containers.global.settings[id];
const value=id=>{try{return printer().resolve_setting(id)}catch{return undefined}};
function storage(){try{return localStorage}catch{return null}}
function element(tag,attrs={},text){
 const e=document.createElement(tag);
 for(const [key,val]of Object.entries(attrs)){if(key==="class")e.className=val;else e.setAttribute(key,val)}
 if(text!==undefined)e.textContent=text;
 return e;
}
function persist(next){
 const store=storage();if(!store)throw Error("Browser storage unavailable");
 store.setItem(KEY,JSON.stringify(next));
 library=next;
}
function notice(text){$("ad4-preset-note").textContent=text}
function reSlice(){
 if(!$("ad4-auto-slice")?.checked)return;
 clearTimeout(autoTimer);
 autoTimer=setTimeout(()=>{
  if(cura_engine.active||!Object.keys(models).length)return;
  const button=$("slice-button");if(button&&!button.disabled)button.click();
 },1000);
}
function invalidate(){
 clearTimeout(autoTimer);
 notice("");
 cura_engine.cancel();
 $("slice-export-container")?.setAttribute("data-active","false");
 document.dispatchEvent(new Event("ad4:gcode-stale"));
}
function recalculate(){
 update_all(printer());
 refreshSettings();
 editor.render();
 if(!editor.error)reSlice();
}
function capture(type){
 requireValidSettings();
 return captureProfile(active_containers,allowed(type));
}
function drawPresets(){
 for(const type of ["process","material"]){
  const select=$("ad4-"+type+"-preset"),old=select.value;
  select.replaceChildren(element("option",{value:""},type==="material"?"Artillery PLA Basic":"Conservative · 0.20 mm"));
  if(type==="process"){
   select.append(element("option",{value:"builtin:0.30"},"Conservative · 0.30 mm"));
   // This machine definition fixes a 0.4 mm nozzle. A 0.4 mm layer is 100%
   // of the nozzle diameter; don't offer an unsafe print preset as usable.
   select.append(element("option",{value:"builtin:0.40",disabled:""},"0.40 mm · needs a larger nozzle"));
  }
  for(const p of library[type])select.append(element("option",{value:p.name},p.name));
  if(old==="builtin:0.30"||library[type].some(p=>p.name===old))select.value=old;
 }
}
function choose(type,name){
 const select=$("ad4-"+type+"-preset"),previous=selection(active_containers)[type];
 select.value=name;
 if(name==="builtin:0.40"){
  notice("0.40 mm layers need a verified larger nozzle and matching machine profile; this printer is configured for 0.4 mm.");
  select.value=previous;
  return false;
 }
 const item=library[type].find(p=>p.name===name);
 if(name&&!item&&name!=="builtin:0.30"){
  select.value=previous;
  notice("This profile is only available in the restored job. Save it as a new profile first.");
  return false;
 }
 const values=item?.values??(type==="process"&&name==="builtin:0.30"?{layer_height:0.3,layer_height_0:0.3}:{});
 const keys=allowed(type);
 editor.discard(keys);
 editor.flush();
 invalidate();
 const before=structuredClone(active_containers.export_prefs());
 try {
  replaceProfile(active_containers,type,name,keys,values);
  recalculate();
 } catch {
  active_containers.import_prefs(before);
  select.value=previous;
  recalculate();
  notice("Cura could not calculate this profile. Previous values restored.");
  return false;
 }
 notice(name==="builtin:0.30"?"Applied 0.30 mm process (0.4 mm nozzle); re-slice before uploading.":
  item?"Applied "+name+"; re-slice before uploading.":"Restored default "+type+" values.");
 return true;
}
function dialogHelp(id,trigger){
 const setting=meta(id);
 if(!setting)return;
 const origin=profileScope(id)?settingOrigin(active_containers,id):"Fixed";
 const {expression}=inheritedRule(active_containers,id);
 const rules=[origin+" · "+String(value(id))+" "+(setting.unit||"")];
 if(expression)rules.push("Inherited formula: "+expression);
 if(setting.resolve)rules.push("Resolution: "+setting.resolve);
 if(typeof setting.enabled==="string")rules.push("Enabled when: "+setting.enabled);
 const follow=printer().is_setting_enabled(id)&&origin!=="Auto"&&supportsFormula(id)?()=>editor.followFormula(id):null;
 openSettingHelp(id,setting,trigger,rules,follow);
}
function decorateRows(){
 for(const row of sections.querySelectorAll(".setting[data-setting_id]")){
  const id=row.dataset.setting_id,name=row.querySelector(".setting-name"),bar=row.querySelector(".setting-bar");
  if(!name||name.dataset.helpAttached)continue;
  row.dataset.ad4Level=settingLevel(id);
  name.dataset.helpAttached="1";name.tabIndex=0;name.setAttribute("role","button");name.title="Explain "+name.textContent;
  name.addEventListener("click",event=>{event.preventDefault();event.stopPropagation();dialogHelp(id,name)});
  name.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();e.stopPropagation();dialogHelp(id,name)}});
  if(bar && !bar.querySelector(".ad4-setting-label-wrap")){
    const wrap=element("span",{class:"ad4-setting-label-wrap"});
    name.before(wrap);
    const label=element("span",{class:"ad4-source-label"});
    const scope=profileScope(id);
    const detail=element("small",{class:"ad4-setting-detail",id:"ad4-detail-"+id});
    if(scope)detail.append(scope==="material"?"Material · ":"Process · ");
    detail.append(element("span",{class:"ad4-source",id:"ad4-source-"+id}));
    label.append(name,detail);
    wrap.append(label);
    const helpButton=element("button",{
      type:"button",class:"ad4-setting-help-trigger",
      "aria-label":"Read help for "+name.textContent.trim(),
      title:"Read detailed SettingsGuide explanation",
      "data-tooltip":"Read setting guide"
    });
    helpIcon(helpButton);
    helpButton.addEventListener("click",event=>{
      event.preventDefault();event.stopPropagation();dialogHelp(id,helpButton);
    });
    wrap.append(helpButton);
  }
  if(bar){
   const reset=element("button",{type:"button",class:"ad4-setting-reset","aria-label":"Reset "+name.textContent},"↺");
   reset.addEventListener("click",()=>editor.reset(id));
   bar.append(reset);
   if(id==="machine_start_gcode"||id==="machine_end_gcode"){
    // Single-line inputs strip the firmware command separators.
    const code=element("textarea",{name:id,rows:"4",readonly:""});
    code.value=value(id);
    bar.querySelector(".setting-value input").replaceWith(code);
   }
   const validation=element("small",{class:"ad4-validation",id:"ad4-check-"+id});
   validation.hidden=true;bar.after(validation);
    for(const input of bar.querySelectorAll("input,select,textarea")){
      input.setAttribute("aria-describedby","ad4-detail-"+id+" ad4-check-"+id);
      if(!input.getAttribute("aria-label")&&!input.getAttribute("aria-labelledby"))
        input.setAttribute("aria-label",(name.textContent||id).trim());
      if(input.matches('input[type="number"]')){
       input.classList.add("ad4-compact-number");
       input.inputMode="decimal";
       if(meta(id).type==="float")input.step="any";
       input.setAttribute("size","5");
      }
      if(input.matches('input[type="checkbox"]')){
       input.setAttribute("role","switch");
      }
    }
  }
 }
}
// Native Mosaic already constructs the full Cura hierarchy; preserve it.
function nativeSections(){return [...sections.querySelectorAll(":scope > .section[data-category_id]")]}
function nativeCategoryLabel(section){
 return section.querySelector(".section-title-container .left")?.textContent?.trim()||
        section.dataset.category_id||"Cura";
}
function groupContains(section,group){
 if(group==="All"||group==="All Cura")return true;
 const id=(section.dataset.category_id||"").toLowerCase();
 const label=nativeCategoryLabel(section).toLowerCase();
 return (GROUPS[group]||[]).some(word=>id===word||id.includes(word)||label.includes(word.replaceAll("_"," ")));
}
function filterRows(expandResults=false){
 const search=($("setting-search")?.value||"").trim().toLowerCase();
 const clear=$("ad4-search-clear");if(clear)clear.hidden=!search;
 const expert=tier==="Expert";
 sections.dataset.ad4Tier=tier;
 let visibleCount=0,hiddenMatch=false;
 for(const section of nativeSections()){
  const inGroup=Boolean(search)||groupContains(section,selected);
  const rows=section.querySelectorAll(".setting[data-setting_id]");
  const ancestors=new Set();
  let shown=0;
  // A nested match needs its container, never the parent's edit control.
  for(let index=rows.length-1;index>=0;index--){
   const row=rows[index],id=row.dataset.setting_id;
   const level=settingLevel(id);
   const allowedAtLevel=expert||level==="Basic"||(tier==="Advanced"&&level==="Advanced");
   const matches=inGroup&&(!search||id.includes(search)||meta(id)?.label?.toLowerCase().includes(search));
   const show=matches&&allowedAtLevel&&(expert||row.dataset.is_enabled==="true");
   if(search&&matches&&!show)hiddenMatch=true;
   const keep=show||ancestors.has(row);
   if(keep)ancestors.add(row.parentElement);
   if(row.hidden===keep)row.hidden=!keep;
   row.classList.toggle("ad4-ancestor",keep&&!show);
   if(row.dataset.should_show!==String(keep))row.dataset.should_show=String(keep);
   if(show)shown++;
  }
  section.hidden=!shown;
  section.dataset.should_show=String(shown>0);
  section.dataset.is_enabled=String(shown>0);
  section.classList.toggle("ad4-single-setting",shown===1);
  if(shown){
   visibleCount+=shown;
   if(search&&expandResults){
    section.dataset.closed="false";
    section.querySelector(".section-title-container")?.setAttribute("aria-expanded","true");
   }
   section.style.removeProperty("height");section.style.removeProperty("max-height");
  }
 }
 $("ad4-tuning-empty").hidden=visibleCount>0;
 $("ad4-tuning-empty").textContent=hiddenMatch?"Select Expert to see matching settings.":
   search?"No settings match your search":"No parameters available in this category";
}
function refreshSettingSummary(){
 const parts=[];
 for(const [label,id,unit] of summarySettings){
  const current=value(id);
  if(current==null||current==="")continue;
  const text=id==="support_enable"?(current===true||current==="true"?"On":"Off"):current+unit;
  parts.push(label+" "+text);
 }
 const summary=$("ad4-preset-summary"),text=parts.join(" ; ");
 if(summary.textContent!==text)summary.textContent=text;
}
function refreshSettings(){
 refreshSettingSummary();filterRows();
}
function selectTab(nav,label){
 for(const child of nav.children)child.setAttribute("aria-pressed",String(child.dataset.name===label));
}
function installTabs(nav,labels,current,choose){
 for(const label of labels){
  const b=element("button",{type:"button","data-name":label},label);
  b.addEventListener("click",()=>{choose(label);selectTab(nav,label);filterRows(true)});
  nav.append(b);
 }
 selectTab(nav,current);
}
export function install_ad4_features(){
 if(!$("sidebar")||!active_containers)return;
 configureCatalog(active_containers.definitions.printer,{
  ...active_containers.containers.global.settings,...printer().settings
 });
 library=readLibrary(storage());

 const root=element("div",{id:"ad4-tuning-controls"});
 const toggle=element("button",{id:"ad4-presets-toggle",type:"button","aria-expanded":"false","aria-controls":"ad4-presets-panel"},"Profiles & filters");
 root.append(toggle,element("p",{id:"ad4-preset-summary"}));
 const panel=element("div",{id:"ad4-presets-panel"});panel.hidden=true;
 const printerName=element("div",{class:"ad4-printer-fixed"},"Adventurer 4 · 0.4 mm nozzle");panel.append(printerName);
 for(const type of ["process","material"]){
  const label=element("label",{},type==="material"?"Material":"Process");
  label.append(element("select",{id:"ad4-"+type+"-preset","aria-label":type+" profile"}));
  if(type==="process")label.append(element("small",{class:"ad4-process-limit"},
   "0.40 mm layers are unavailable with the configured 0.4 mm nozzle."));
  panel.append(label);
 }
 const custom=element("details",{id:"ad4-custom-presets"});
 custom.append(element("summary",{},"Manage custom presets"));
 const saveRow=element("div",{class:"ad4-preset-row"});
 const kind=element("select",{id:"ad4-preset-type","aria-label":"Preset type"});
 for(const type of ["process","material"])kind.append(element("option",{value:type},type==="process"?"Process preset":"Material preset"));
 saveRow.append(kind,element("input",{id:"ad4-preset-name",placeholder:"New preset name",maxlength:"49","aria-label":"New preset name"}),
   element("button",{id:"ad4-save-preset",type:"button"}));
 custom.append(saveRow);
 const tools=element("div",{class:"ad4-preset-row"});
 tools.append(element("button",{id:"ad4-update-preset",type:"button"}),
   element("button",{id:"ad4-delete-preset",type:"button",class:"ad4-danger-action"}));
 custom.append(tools);panel.append(custom);
 // All spans categories. Expert unlocks the complete catalog.
 root.append(panel,element("nav",{id:"ad4-categories","aria-label":"Cura setting categories"}),
  element("nav",{id:"ad4-complexity","aria-label":"Slicing complexity"}),
  element("p",{id:"ad4-tuning-empty"},"No parameters for this filter"),
  element("p",{id:"ad4-validation",role:"alert"}),
  element("p",{id:"ad4-preset-note",role:"status"}));
 const sidebar=$("sidebar");sidebar.insertBefore(root,$("profile-selector-div"));
 const sticky=element("footer",{id:"ad4-settings-footer"});
 for(const type of ["process","material"]){
  const prefix=type==="process"?"ad4-settings-":"ad4-material-";
  const row=element("div",{class:"ad4-profile-actions"});
  const saveButton=element("button",{type:"button",id:prefix+"save"},"Save "+type);
  const resetButton=element("button",{type:"button",id:prefix+"reset"},"Reset "+type);
  row.append(saveButton,resetButton);sticky.append(row);
  saveButton.addEventListener("click",()=>{
   const name=prompt("Name this "+type+" profile:")?.trim();
   if(!name)return;
   kind.value=type;
   syncCustomActions();
   save(type,name);
  });
  resetButton.addEventListener("click",()=>{
   if(!confirm("Restore all default "+type+" values?"))return;
   choose(type,"");syncCustomActions();
  });
 }
 sidebar.append(sticky);
 
 const legacy=$("profile-selector-div");
 if(legacy){legacy.hidden=true;legacy.setAttribute("aria-hidden","true")}
 $("profile-selector")?.setAttribute("aria-label","Process profile");
 const searchInput=$("setting-search");searchInput.setAttribute("aria-label","Search Cura settings at this level");
 searchInput.placeholder="Search within level";
 const clearSearch=element("button",{id:"ad4-search-clear",type:"button","aria-label":"Clear settings search"},"×");
 clearSearch.hidden=true;searchInput.after(clearSearch);
 clearSearch.addEventListener("click",()=>{searchInput.value="";searchInput.dispatchEvent(new Event("input"));searchInput.focus()});
 const familyTabs=$("ad4-categories"),levelTabs=$("ad4-complexity");
 installTabs(familyTabs,categories,selected,name=>selected=name);
 installTabs(levelTabs,LEVELS,tier,name=>tier=name);
 function closeAllGroups(){
  for(const section of nativeSections()){
   section.dataset.closed="true";
   section.style.removeProperty("height");section.style.removeProperty("max-height");
   const header=section.querySelector(".section-title-container");
   if(header){header.setAttribute("role","button");header.tabIndex=0;header.setAttribute("aria-expanded","false")}
  }
 }
 document.addEventListener("ad4:enter-settings",event=>{
  selected=event.detail.screen==="filament"?"Material":"Quality";
  tier=DEFAULT_TIER;
  if(searchInput.value){searchInput.value="";searchInput.dispatchEvent(new Event("input"))}
  selectTab(familyTabs,selected);selectTab(levelTabs,tier);
  closeAllGroups();refreshSettings();
 });
 sections.addEventListener("keydown",event=>{
  const title=event.target.closest(".section-title-container");
  if(title&&(event.key==="Enter"||event.key===" ")){event.preventDefault();title.click()}
 });
 closeAllGroups();
 sections.addEventListener("click",event=>{
  const header=event.target.closest(".section-title-container");
  if(!header)return;
  const section=header.closest(".section");
  if(section)queueMicrotask(()=>header.setAttribute("aria-expanded",String(section.dataset.closed!=="true")));
 });
 toggle.addEventListener("click",()=>{
  panel.hidden=!panel.hidden;
  toggle.setAttribute("aria-expanded",String(!panel.hidden));
 });

 editor=installEditor(active_containers,sections,recalculate,invalidate);
 drawPresets();
 for(const type of ["process","material"])$("ad4-"+type+"-preset").addEventListener("change",e=>{
  choose(type,e.target.value);syncCustomActions();
 });
 function selectedPreset(){const type=kind.value;return {type,name:$("ad4-"+type+"-preset").value}}
 function syncCustomActions(){
  const {type,name}=selectedPreset(),isCustom=library[type].some(p=>p.name===name);
  $("ad4-save-preset").textContent="Save new "+type;
  $("ad4-update-preset").textContent="Update selected "+type;
  $("ad4-delete-preset").textContent="Delete selected "+type;
  $("ad4-update-preset").disabled=!isCustom;
  $("ad4-delete-preset").disabled=!isCustom;
 }
 kind.addEventListener("change",syncCustomActions);syncCustomActions();
 function save(type,name,replace=false){
  try{
   persist(savePreset(library,type,name,capture(type),replace));drawPresets();
   if(!choose(type,name))return;
   $("ad4-preset-name").value="";
   syncCustomActions();notice("Saved "+type+" profile "+name+" in this browser.");
  }catch(e){notice(e.message)}
 }
 $("ad4-save-preset").addEventListener("click",()=>save(kind.value,$("ad4-preset-name").value.trim()));
 $("ad4-update-preset").addEventListener("click",()=>{const {type,name}=selectedPreset();
  if(!library[type].some(p=>p.name===name)){notice("Select a custom preset first");return}save(type,name,true)});
 $("ad4-delete-preset").addEventListener("click",()=>{const {type,name}=selectedPreset();
  if(!library[type].some(p=>p.name===name)||!confirm("Delete "+name+"?"))return;
  try{
   persist({...library,[type]:library[type].filter(p=>p.name!==name)});
   drawPresets();choose(type,"");syncCustomActions();notice("Deleted "+name)
  }
  catch(e){notice(e.message)}
 });
 installSettingHelp();
 const auto=element("label",{id:"ad4-auto-slice-label"},"Auto slice ");
 auto.append(element("input",{id:"ad4-auto-slice",type:"checkbox",tabindex:"-1"}));
 auto.hidden=true;auto.setAttribute("aria-hidden","true");
 const actions=$("slice-button-container");actions?.parentNode?.insertBefore(auto,actions);
 searchInput.addEventListener("input",()=>filterRows(true));
 function restoreControls(){
  editor.discard(new Set([...allowed("process"),...allowed("material")]));
  const selected=selection(active_containers);
  for(const type of ["process","material"]){
   const select=$("ad4-"+type+"-preset"),name=selected[type];
   if(name&&![...select.options].some(o=>o.value===name))
    select.append(element("option",{value:name},name));
   select.value=name;
  }
  syncCustomActions();
  decorateRows();refreshSettings();
  editor.render();
 }
 document.addEventListener("ad4:profiles-restored",restoreControls);
 installProfileTransfer(custom,()=>{drawPresets();syncCustomActions()});
 $("stl-file")?.addEventListener("change",()=>setTimeout(reSlice,900));
 const observer=new MutationObserver(()=>{decorateRows();refreshSettings();editor.render()});
 observer.observe(sections,{childList:true});
 restoreControls();
}

// v1 could contain both manually edited values and a whole resolved snapshot.
// Those are indistinguishable after saving. Keep the v1 source intact and
// require a review before replacing any local profiles with migrated data.
function installProfileTransfer(custom,redraw){
 // Only compare with the initial state when reviewing a v1 snapshot. These
 // values are never written back as a profile or used to resolve settings.
 const defaults=new Map();
 for(const type of ["process","material"])
  for(const id of allowed(type))defaults.set(id,JSON.stringify(value(id)));
 function replace(next){
  persist(next);
  for(const type of ["process","material"])choose(type,"");
  redraw();
  notice("Imported profiles. Select one to apply it.");
 }
 function review(raw){
  if(!Array.isArray(raw?.process)||!Array.isArray(raw?.material))throw Error("Invalid profile lists");
  const next=normalize(raw);
  const dialog=element("dialog",{id:"ad4-profile-review","aria-label":"Review legacy profiles"});
  dialog.append(element("h2",{},"Review legacy profiles"),
   element("p",{},"Checked values stay fixed. Uncheck a value to inherit it from Cura. Large snapshots start with matching defaults unchecked. Your original v1 data is kept separately."));
  const choices=[];
  for(const type of ["process","material"]){
   for(const item of next[type]){
    const details=element("details",{}),keys=Object.keys(item.values);
    const snapshot=keys.length>allowed(type).size/2;
    details.append(element("summary",{},item.name+" · "+type+" ("+keys.length+")"+(snapshot?" · possible snapshot":"")));
    for(const id of keys){
     const label=element("label",{}),check=element("input",{type:"checkbox"});
     const derived=Boolean(inheritedRule(active_containers,id).expression);
     check.checked=!snapshot||JSON.stringify(item.values[id])!==defaults.get(id);
     check.dataset.setting=id;
     label.append(check,document.createTextNode(meta(id).label+" · "+JSON.stringify(item.values[id])+(derived?" (calculated)":"")));
     details.append(label);
     choices.push({check,item,id,derived});
    }
    dialog.append(details);
   }
  }
  const oldKeys=["process","material"].flatMap(type=>raw[type]).reduce((total,item)=>total+Object.keys(item?.values||{}).length,0);
  if(next.process.length+next.material.length!==raw.process.length+raw.material.length||oldKeys!==choices.length)
   dialog.append(element("p",{},"Unsupported, invalid or hardware-specific entries have been excluded. Check the list before importing."));
  const auto=element("button",{type:"button"},"Inherit calculated settings");
  auto.onclick=()=>{for(const {check,derived} of choices)if(derived)check.checked=false};
  const all=element("button",{type:"button"},"Keep all values");
  all.onclick=()=>{for(const {check} of choices)check.checked=true};
  const save=element("button",{type:"button"},"Replace local profiles");
  const cancel=element("button",{type:"button"},"Cancel");
  const problem=element("p",{role:"alert"});
  save.onclick=()=>{
   try{
    const migrated=structuredClone(next);
    for(const {check,item,id} of choices){
     if(check.checked)continue;
     const type=next.process.includes(item)?"process":"material";
     delete migrated[type][next[type].indexOf(item)].values[id];
    }
    replace(importLibrary(migrated));
    dialog.close();
   }catch(error){problem.textContent=error.message}
  };
  cancel.onclick=()=>dialog.close();
  dialog.append(problem,auto,all,save,cancel);
  dialog.addEventListener("close",()=>dialog.remove(),{once:true});
  document.body.append(dialog);dialog.showModal();
 }
 const legacy=storage()?.getItem(LEGACY_KEY);
 if(legacy){
  const button=element("button",{type:"button",id:"ad4-review-legacy"},"Review legacy profiles");
  button.onclick=()=>{try{review(JSON.parse(legacy))}catch(error){notice(error.message)}};
  custom.append(button);
  if(!storage()?.getItem(KEY))notice("Previous profiles are available in Manage custom presets → Review legacy profiles.");
 }
 globalThis.AD4Profiles={
  export:()=>JSON.stringify(library),
  import(raw){
   if(raw?.version==null||raw.version===1){review(raw);return}
   const next=importLibrary(raw);
   if(confirm("Replace local profiles and reset the current settings?"))replace(next);
  }
 };
}
