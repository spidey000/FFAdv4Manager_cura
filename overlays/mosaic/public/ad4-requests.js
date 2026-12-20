/* Shared read transport. One request per URL; mutations are never retried. */
(() => {
 "use strict";
 const cache=new Map(),pending=new Map();let epoch=0;
 const ttl=url=>/\/status$/.test(url)?1500:/\/current-job$/.test(url)?750:
  /\/(?:session|profiles|timelapses|files)(?:\?|$)/.test(url)?30000:
  /\/timelapse$/.test(url)?2000:/\/tools\/telemetry$/.test(url)?3000:0;
 const abortError=()=>new DOMException("Read cancelled","AbortError");
 function invalidate(){epoch++;cache.clear();for(const item of pending.values())item.controller.abort();pending.clear()}
 function join(item,signal){
  if(signal?.aborted)return Promise.reject(abortError());
  item.users++;
  return new Promise((resolve,reject)=>{
   let done=false;
   const finish=(fn,value)=>{if(done)return;done=true;signal?.removeEventListener("abort",cancel);item.users--;fn(value)};
   const cancel=()=>{finish(reject,abortError());if(!item.users)item.controller.abort()};
   signal?.addEventListener("abort",cancel,{once:true});
   item.promise.then(value=>finish(resolve,value),error=>finish(reject,error));
  });
 }
 async function request(url,options={}){
  const {force=false,attachment=false,...fetchOptions}=options,method=(options.method||"GET").toUpperCase();
  const read=method==="GET",key=String(url),entry=cache.get(key),lifetime=ttl(key);
  if(read&&options.signal?.aborted)throw abortError();
  if(read&&!force&&entry&&Date.now()-entry.at<lifetime)return entry.value;
  if(read&&pending.has(key))return join(pending.get(key),options.signal);
  const mutates=!read&&!/\/tools\/(?:inspect|convert|gx-name)(?:\?|$)/.test(key);
  if(mutates)invalidate();
  const controller=new AbortController(),generation=epoch;
  const item={controller,users:0,promise:null};
  // A retained toolpath can be tens of MiB; only this read needs more than
  // the normal fast printer-status deadline. Never retry a partial transfer.
  const timer=read?setTimeout(()=>controller.abort(),/\/files\/source\?/.test(key)?60000:15000):null;
  item.promise=(async()=>{
   try{
    const response=await fetch(url,{cache:"no-store",credentials:"same-origin",...fetchOptions,
      headers:{...fetchOptions.headers,...(read&&force?{"X-AD4-Refresh":"1"}:{})},
      signal:read?controller.signal:options.signal});
    const type=response.headers.get("Content-Type")||"";
    if(attachment){
     if(response.type==="opaqueredirect"||response.status===401||response.status===403)
      throw Error("Server access denied or expired. Reload the page to sign in and try again.");
     if(response.ok){
      const name=response.headers.get("Content-Disposition")?.match(/^attachment; filename="([^"]+)"$/i)?.[1];
      if(!name||!type.startsWith("application/octet-stream"))throw Error("Server did not return a GX download");
      return new File([await response.blob()],name,{type});
     }
    }
    const value=type.includes("json")?await response.json():await response.blob();
    if(read&&(generation!==epoch||controller.signal.aborted))throw abortError();
    if(!response.ok){const error=Error(value?.error||"Printer service HTTP "+response.status);error.status=response.status;throw error}
    if(read&&generation===epoch&&lifetime){
     if(cache.size>=32)cache.delete(cache.keys().next().value);
     cache.set(key,{at:Date.now(),value});
    }
    return value;
   }finally{
    if(timer!==null)clearTimeout(timer);
    if(pending.get(key)===item)pending.delete(key);
    if(mutates)invalidate();
   }
  })();
  if(read){pending.set(key,item);return join(item,options.signal)}
  return item.promise;
 }
 document.addEventListener("visibilitychange",()=>{if(document.hidden)invalidate()});
 globalThis.AD4Requests={request,invalidate};
})();
